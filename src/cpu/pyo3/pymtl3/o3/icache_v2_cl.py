"""ICacheV2CL — Cycle-level VIPT instruction cache model.

Spec reference: /home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/ICache_Block_Spec.md
(the 2026-10-31 VIPT restate; plan-set
docs/superpowers/plans/2026-10-31-plan-set-icache-vipt.md, rulings Q1-Q7).

Design (ruled mechanism):
  - VIPT: the set index comes from the virtual address, the tag compare is on
    the PHYSICAL tag.  Translation is issued on EVERY request (per-request,
    keyed by the fetch request's `txn_id`), and on translation arrival the
    cache runs a FRESH set read + physical tag compare in that same step
    (Q4: the set read is never held across cycles, so concurrent fills /
    evictions during a walk are automatically correct).
  - Execute permission is checked from the fresh translation response
    (`perm & X`); tags are `{ptag, valid}` only (Q6).
  - Geometry (Q3): `IndexWidth + BlockOffsetWidth <= PageOffsetWidth` is
    elaboration-enforced -- a violating configuration is refused at construct
    (same class of check as `FT_SIZE <= CacheBlkSize`).  The constraint keeps
    the set index inside the page offset, so synonyms cannot index different
    sets and no synonym machinery exists.
  - Late translations park in the translation-wait buffer (TWB, pinned by
    `txn_id`, Q4) and re-run the FULL lookup from scratch when the response
    arrives; out-of-order translation responses are matched by `txn_id`.
  - Misses (determined POST-translation, so `paddr` is known) allocate
    coalescing MSHRs keyed on the physical line + equal requested width (Q5,
    ADR-0052 D2); each coalesced waiter is answered with the window its OWN
    vaddr names out of the filled line.
  - Flush keeps all three types (Q7): 0 invalidate-all, 1 by VA, 2 by VA
    range; the VA types translate the flush VA(s) over the ITLB ports and
    invalidate ways whose physical tag matches (set index derived from the VA,
    legal by the geometry constraint).
  - Flush WINS over an in-flight fill (plan-set 2026-11-02 R1): a monotonic
    `_state_flush_epoch` is bumped when a flush leaves `FLUSH_IDLE`, every
    MSHR records the epoch it was allocated in, and a fill whose recorded
    epoch is stale answers its (pre-fence) waiters but never installs
    tag/valid/data -- pre-fence code is not served after `fence.i`.
  - The all-ones flush `txn_id` is reserved for the flush path: the fetch port
    never accepts a request that carries it (`icache_req_ready` stays low), so
    nothing can be routed into the flush branch and leak a TWB slot.
  - Fault codes are mcause values: 0 none, 12 instruction page fault (from
    translation), 1 instruction access fault (execute-permission denial or
    uncorrectable memory error).  `icache_resp_fault_addr` = faulting VA.

CL discipline (5-layer pattern, like neighboring components):
  Layer 1  callees (`icache_from_fetch`, `itlb_resp`, `mem_resp`,
           `flush_req`) buffer into ``_pending_*`` slots.
  Layer 2-4  ``up_process`` (accept / translation resolution / fill /
           flush FSM), ``up_issue`` (memory fetch), ``up_forward``
           (response delivery) write only ``_next_*``.
  Layer 5  ``up_commit`` is the ONLY writer of ``_state_*``.

The ITLB is a connected sibling reached over ``itlb_req``/``itlb_resp``; this
component instantiates nothing.
"""

from dataclasses import dataclass
from typing import List, Optional

from pymtl3 import *

from .interfaces.fetch_icache_ifc import FetchToICacheReq, ICacheToFetchResp
from .interfaces.icache_flush_ifc import (
    FLUSH_INVALIDATE_ALL,
    FLUSH_INVALIDATE_BY_RANGE,
    FLUSH_INVALIDATE_BY_VA,
    ICacheFlushAck,
    ICacheFlushReq,
)
from .interfaces.icache_mem_ifc import ICacheMemReq, ICacheMemResp
from .interfaces.itlb_ifc import (
    ITLB_ACCESS_EXECUTE,
    ITLB_PERM_X,
    ITLBReq,
    ITLBResp,
)
from .params import O3Params as P


# Fault codes (mcause values; Spec Section 1.2).
FAULT_NONE = 0
FAULT_INSTR_ACCESS = 1  # execute-permission denial or memory error
FAULT_INSTR_PAGE_FAULT = 12  # from translation (guest faults 0x14-0x17 pass through)

INVALID_MSHR_ID = -1

# Flush FSM stages (Spec Section 3.8).
FLUSH_IDLE = 0
FLUSH_TRANSLATE = 1
FLUSH_APPLY = 2
FLUSH_DONE = 3


@dataclass
class _MSHREntry:
    """Coalescing MSHR entry (Spec Section 2.3)."""

    valid: bool = False
    paddr: int = 0
    # Requested width shared by all waiters (ADR-0052 D2).  The memory fetch
    # is always a full line; this is what each waiter's response carries.
    size: int = 0
    vaddr: int = 0
    index: int = 0
    ptag: int = 0
    tid: int = 0
    # List of (txn_id, vaddr); each waiter is answered with the window its own
    # vaddr names (ADR-0052 D2).
    waiters: List = None
    num_waiters: int = 0
    issued: bool = False
    # Flush epoch this MSHR was allocated in (Spec Section 3.8).  A fill whose
    # epoch is stale predates a flush and must not install its line.
    epoch: int = 0


@dataclass
class _TWBEntry:
    """Translation-wait buffer slot (Spec Section 2.4).

    ``translated`` slots keep the translation result so a request that could
    not allocate an MSHR / coalesce can retry; every retry re-reads the set
    from committed state (Q4 fresh-read rule).
    """

    valid: bool = False
    txn_id: int = 0
    vaddr: int = 0
    tid: int = 0
    size: int = 0
    translated: bool = False
    paddr: int = 0


class ICacheV2CL(Component):
    """VIPT instruction cache CL model (Spec Sections 1-6, VIPT restate).

    Interface contract:
      - icache_from_fetch: CalleeIfcCL(Type=FetchToICacheReq)
      - icache_to_fetch:   CallerIfcCL(Type=ICacheToFetchResp)
      - itlb_req:          CallerIfcCL(Type=ITLBReq)
      - itlb_resp:         CalleeIfcCL(Type=ITLBResp)
      - mem_req:           CallerIfcCL(Type=ICacheMemReq)
      - mem_resp:          CalleeIfcCL(Type=ICacheMemResp)
      - flush_req:         CalleeIfcCL(Type=ICacheFlushReq)
      - flush_ack:         CallerIfcCL(Type=ICacheFlushAck)
    """

    def construct(
        s,
        cfg_addr_width=P.AddrWidth,
        cfg_cache_size=256,
        cfg_assoc=2,
        cfg_cache_line_width=P.CacheBlkSize,
        cfg_num_mshrs=4,
        cfg_max_waiters=8,
        cfg_twb_size=4,
        cfg_page_offset_width=12,
        cfg_asid_width=16,
        cfg_fault_width=8,
        cfg_txn_id_width=16,
        cfg_max_threads=P.MaxThreads,
        cfg_thread_id_width=P.ThreadIdWidth,
        cfg_resp_depth=None,
    ):
        # ------------------------------------------------------------------
        # Class-level constants (checker compliance, mirroring ICacheCL)
        # ------------------------------------------------------------------
        s._cfg_INVALID_MSHR_ID = INVALID_MSHR_ID
        s._cfg_FAULT_NONE = FAULT_NONE
        s._cfg_FAULT_INSTR_ACCESS = FAULT_INSTR_ACCESS
        s._cfg_FAULT_INSTR_PAGE_FAULT = FAULT_INSTR_PAGE_FAULT
        s._cfg_PERM_EXECUTE = ITLB_PERM_X
        s._cfg_FLUSH_INVALIDATE_ALL = FLUSH_INVALIDATE_ALL
        s._cfg_FLUSH_INVALIDATE_BY_VA = FLUSH_INVALIDATE_BY_VA
        s._cfg_FLUSH_INVALIDATE_BY_RANGE = FLUSH_INVALIDATE_BY_RANGE
        s._cfg_FLUSH_IDLE = FLUSH_IDLE
        s._cfg_FLUSH_TRANSLATE = FLUSH_TRANSLATE
        s._cfg_FLUSH_APPLY = FLUSH_APPLY
        s._cfg_FLUSH_DONE = FLUSH_DONE

        # ------------------------------------------------------------------
        # Derived parameters (Spec Section 2.1)
        # ------------------------------------------------------------------
        s._cfg_addr_width = cfg_addr_width
        s._cfg_cache_size = cfg_cache_size
        s._cfg_assoc = cfg_assoc
        s._cfg_assoc_levels = (cfg_assoc - 1).bit_length()
        s._cfg_cache_line_width = cfg_cache_line_width
        s._cfg_num_sets = cfg_cache_size // (cfg_assoc * cfg_cache_line_width)
        s._cfg_index_width = (s._cfg_num_sets - 1).bit_length()
        s._cfg_block_offset_width = (cfg_cache_line_width - 1).bit_length()
        s._cfg_ptag_width = (
            cfg_addr_width - s._cfg_index_width - s._cfg_block_offset_width
        )
        s._cfg_num_mshrs = cfg_num_mshrs
        s._cfg_max_waiters = cfg_max_waiters
        s._cfg_mshr_id_width = max(1, (cfg_num_mshrs - 1).bit_length())
        s._cfg_twb_size = cfg_twb_size
        s._cfg_page_offset_width = cfg_page_offset_width
        s._cfg_asid_width = cfg_asid_width
        s._cfg_fault_width = cfg_fault_width
        s._cfg_txn_id_width = cfg_txn_id_width
        s._cfg_max_threads = cfg_max_threads
        s._cfg_thread_id_width = cfg_thread_id_width
        s._cfg_flush_txn_id = (1 << cfg_txn_id_width) - 1
        # Response ring depth (Spec Section 2.5).  Every response belongs to an
        # already-accepted request, and an outstanding request either holds a
        # coalescing waiter slot (<= num_mshrs * max_waiters) or a TWB slot
        # (<= twb_size) -- so that is the most responses the ring can ever
        # hold.  Sizing it to that bound keeps a fill able to answer every
        # waiter it has: a memory response is already consumed and cannot be
        # backpressured.
        s._cfg_outstanding_capacity = (
            cfg_num_mshrs * cfg_max_waiters + cfg_twb_size
        )
        s._cfg_resp_depth = (
            s._cfg_outstanding_capacity
            if cfg_resp_depth is None
            else cfg_resp_depth
        )

        # -- Refuse impossible configurations at construct ------------------
        # VIPT geometry (Spec Section 2.1 / Q3): the set index must lie inside
        # the page offset so synonyms cannot index different sets.
        if s._cfg_index_width + s._cfg_block_offset_width > cfg_page_offset_width:
            raise ValueError(
                f"ICacheV2CL: VIPT geometry violated -- "
                f"IndexWidth({s._cfg_index_width}) + "
                f"BlockOffsetWidth({s._cfg_block_offset_width}) = "
                f"{s._cfg_index_width + s._cfg_block_offset_width} > "
                f"PageOffsetWidth({cfg_page_offset_width}); "
                f"NumSets x CacheLineWidth must be <= 4KB"
            )
        if s._cfg_num_sets < 1 or (
            s._cfg_num_sets & (s._cfg_num_sets - 1)
        ) != 0:
            raise ValueError(
                f"ICacheV2CL: NumSets({s._cfg_num_sets}) must be a power of two "
                "(Spec Section 2.1: IndexWidth = log2(NumSets))"
            )
        if cfg_cache_line_width < P.FtSize:
            raise ValueError(
                f"ICacheV2CL: cache line {cfg_cache_line_width} narrower than "
                f"the fetch window FT_SIZE={P.FtSize} (ADR-0052 D14)"
            )
        if s._cfg_resp_depth < s._cfg_outstanding_capacity:
            raise ValueError(
                f"ICacheV2CL: ResponseDepth({s._cfg_resp_depth}) < "
                f"outstanding request capacity "
                f"{s._cfg_outstanding_capacity} (NumMSHRs x MaxWaiters + "
                "TWBSize); a fill could then not answer every waiter it has"
            )

        # ------------------------------------------------------------------
        # External interfaces (Spec Section 1)
        # ------------------------------------------------------------------
        s.icache_to_fetch = CallerIfcCL(Type=ICacheToFetchResp)
        s.itlb_req = CallerIfcCL(Type=ITLBReq)
        s.mem_req = CallerIfcCL(Type=ICacheMemReq)
        s.flush_ack = CallerIfcCL(Type=ICacheFlushAck)

        # ------------------------------------------------------------------
        # Const factory functions for initializers (checker-compliant)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_tag_array():
            return [[0] * cfg_assoc for _ in range(s._cfg_num_sets)]

        # cl_check: const_func
        def _make_tag_valid_array():
            return [[False] * cfg_assoc for _ in range(s._cfg_num_sets)]

        # cl_check: const_func
        def _make_data_array():
            return [[0] * cfg_assoc for _ in range(s._cfg_num_sets)]

        # cl_check: const_func
        def _make_plru_bits():
            return [0] * s._cfg_num_sets

        # cl_check: const_func
        def _make_mshr_entries():
            return [
                _MSHREntry(waiters=[(0, 0)] * cfg_max_waiters)
                for _ in range(cfg_num_mshrs)
            ]

        # cl_check: const_func
        def _make_mshr_free_list():
            return [cfg_num_mshrs - 1 - i for i in range(cfg_num_mshrs)]

        # cl_check: const_func
        def _make_twb_entries():
            return [_TWBEntry() for _ in range(s._cfg_twb_size)]

        # cl_check: const_func
        def _make_twb_entry(valid=False, txn_id=0, vaddr=0, tid=0, size=0):
            """Blank or freshly accepted TWB slot (R32: no raw constructor
            calls inside update blocks)."""
            return _TWBEntry(
                valid=valid, txn_id=txn_id, vaddr=vaddr, tid=tid, size=size
            )

        # cl_check: const_func
        def _make_flush_ack():
            return ICacheFlushAck(flush_ack=True)

        # cl_check: const_func
        def _make_resp_q():
            return [None] * s._cfg_resp_depth

        # cl_check: const_func
        def _make_resp_push():
            # One coalesced fill answers every waiter it has, plus at most one
            # translation-resolution answer per cycle: that is the whole
            # per-cycle push bound (Spec Section 4.5).
            return [None] * (s._cfg_max_waiters + 1)

        # cl_check: const_func
        def _make_flush_inv_q():
            # A type-2 flush announces one page, scanned across every set and
            # way; that is the most ways one flush step can invalidate.
            return [(0, 0)] * (s._cfg_num_sets * s._cfg_assoc)

        # ------------------------------------------------------------------
        # State: VIPT tag/data arrays + PLRU (Spec Section 2.1)
        # ------------------------------------------------------------------
        s._state_tag_ptag = _make_tag_array()
        s._state_tag_valid = _make_tag_valid_array()
        s._state_data = _make_data_array()
        s._state_repl_bits = _make_plru_bits()

        # ------------------------------------------------------------------
        # State: coalescing MSHRs (Spec Section 2.3)
        # ------------------------------------------------------------------
        s._state_mshr = _make_mshr_entries()
        s._state_mshr_free_list = _make_mshr_free_list()
        s._state_mshr_free_count = cfg_num_mshrs

        # ------------------------------------------------------------------
        # State: translation-wait buffer (Spec Section 2.4)
        # ------------------------------------------------------------------
        s._state_twb = _make_twb_entries()

        # ------------------------------------------------------------------
        # State: response ring (fill responses + backpressure)
        # ------------------------------------------------------------------
        s._state_resp_q = _make_resp_q()
        s._state_resp_head = 0
        s._state_resp_count = 0

        # ------------------------------------------------------------------
        # State: flush FSM (Spec Section 2.6 / 3.8) and backpressure flag
        # ------------------------------------------------------------------
        s._state_flush_stage = s._cfg_FLUSH_IDLE
        s._state_flush_type = s._cfg_FLUSH_INVALIDATE_ALL
        s._state_flush_vaddr = 0
        s._state_flush_vaddr_end = 0
        s._state_flush_tid = 0
        s._state_flush_ctx = None  # ICacheFlushReq carrying the I-side VM context
        s._state_flush_page = 0
        s._state_flush_ptag = 0
        s._state_flush_req_sent = False
        s._state_stall_coalesce_full = False
        # Monotonic flush epoch (Spec Section 3.8, R1): bumped when a flush
        # leaves FLUSH_IDLE, recorded by every MSHR at allocation.
        s._state_flush_epoch = 0

        # ------------------------------------------------------------------
        # Pending buffers (Layer 1 -> Layer 2, cleared by the consumer)
        # ------------------------------------------------------------------
        s._pending_fetch_req = None
        s._pending_mem_resp = None
        s._pending_itlb_resp = None
        s._pending_flush_req = None

        # ------------------------------------------------------------------
        # Next-state outputs produced by @update_once, consumed by @update_ff
        # ------------------------------------------------------------------
        s._next_twb_push = None
        s._next_twb_translated = None  # (txn_id, paddr)
        s._next_twb_remove = -1  # txn_id to free from the TWB
        s._next_mshr_alloc = None
        s._next_mshr_coalesce = None
        s._next_mshr_free_id = s._cfg_INVALID_MSHR_ID
        s._next_mshr_fill = None
        s._next_mshr_issue_id = s._cfg_INVALID_MSHR_ID
        s._next_repl_update = None

        s._next_resp_push = _make_resp_push()
        s._next_resp_push_count = 0
        s._next_resp_pop = False
        s._next_resp_forwarded = 0

        s._next_mem_req = None
        s._next_mem_req_sent = False

        s._next_flush_stage = s._cfg_FLUSH_IDLE
        s._next_flush_type = s._cfg_FLUSH_INVALIDATE_ALL
        s._next_flush_vaddr = 0
        s._next_flush_vaddr_end = 0
        s._next_flush_tid = 0
        s._next_flush_ctx = None
        s._next_flush_page = 0
        s._next_flush_ptag = 0
        s._next_flush_req_sent = False
        s._next_flush_apply_all = False
        s._next_flush_inv = _make_flush_inv_q()
        s._next_flush_inv_count = 0
        s._next_flush_epoch = 0
        s._next_stall_coalesce_full = False

        # ==================================================================
        # Helper methods (combinational, no state mutation)
        # ==================================================================

        def _extract_index(vaddr: int) -> int:
            return (
                vaddr >> s._cfg_block_offset_width
            ) & ((1 << s._cfg_index_width) - 1)

        def _extract_ptag(paddr: int) -> int:
            return paddr >> (
                s._cfg_block_offset_width + s._cfg_index_width
            )

        def _line_base_paddr(paddr: int) -> int:
            return paddr & ~((1 << s._cfg_block_offset_width) - 1)

        def _extract_window(line_data: int, vaddr: int, size: int) -> int:
            """The `size` bytes of a full-line payload that `vaddr` names.

            ADR-0052 D2 (same rules as ICacheCL._extract_window): the cache
            fills and stores whole lines; the response is the requested window
            of one.  `size` must divide the line and the request must be
            `size`-aligned -- that is what lets a sized read be a shift and a
            mask instead of a byte gather.
            """
            if size == s._cfg_cache_line_width:
                return line_data
            if size <= 0 or size > s._cfg_cache_line_width:
                raise ValueError(
                    f"ICacheV2CL: request size {size} outside (0, "
                    f"{s._cfg_cache_line_width}] -- a read cannot be wider "
                    "than the line the cache stores"
                )
            if size & (size - 1):
                raise ValueError(
                    f"ICacheV2CL: request size {size} is not a power of two, "
                    "so it is not a line-aligned window of the line"
                )
            offset = vaddr & (s._cfg_cache_line_width - 1)
            if offset % size:
                raise ValueError(
                    f"ICacheV2CL: vaddr {vaddr:#x} is not {size}-aligned "
                    f"inside the line (offset {offset})"
                )
            return (line_data >> (offset * 8)) & ((1 << (size * 8)) - 1)

        def _plru_replace(index: int) -> int:
            """Tree pseudo-LRU victim way (Spec Section 3.7)."""
            node = 0
            for _ in range(s._cfg_assoc_levels):
                bit = (s._state_repl_bits[index] >> node) & 1
                node = node * 2 + 1 + bit
            return node - (s._cfg_assoc - 1)

        def _plru_update(index: int, accessed_way: int):
            """Point the tree AWAY from the accessed way (Spec Section 3.7)."""
            way = 0
            for level in range(s._cfg_assoc_levels):
                bit = (accessed_way >> (s._cfg_assoc_levels - 1 - level)) & 1
                s._state_repl_bits[index] &= ~(1 << way)
                s._state_repl_bits[index] |= (1 - bit) << way
                way = way * 2 + 1 + bit

        def _enqueue_response(txn_id: int, data: int, fault: int, fault_addr: int):
            """Stage one response for up_forward this cycle.

            Bounded by `_cfg_max_waiters + 1` pushes per cycle (a coalesced
            fill answers every waiter it has, plus one translation-resolution
            answer) -- the staging array's size (Spec Section 4.5).  Pushes are
            never dropped: up_commit folds the ones that could not be
            forwarded into the response ring, which is sized to hold every
            undelivered response (see `_cfg_resp_depth`).
            """
            i = s._next_resp_push_count
            s._next_resp_push[i] = ICacheToFetchResp(
                icache_resp_valid=True,
                icache_resp_data=data,
                icache_resp_txn_id=txn_id,
                icache_resp_fault=fault,
                icache_resp_fault_addr=fault_addr,
            )
            s._next_resp_push_count = i + 1

        def _make_itlb_req_flush(txn_id: int, vaddr: int, tid: int, req) -> ITLBReq:
            """Translation request carrying the I-side VM context (Spec 1.5/1.7).

            `req` is the FetchToICacheReq on the fetch path or the
            ICacheFlushReq on the flush path (type 1/2 flush translations,
            Spec 1.7).  Both carry the same ten I-side VM-context fields under
            their own prefixes; the context is copied verbatim into the
            translation request.
            """
            if req is not None:
                return ITLBReq(
                        itlb_req_valid=True,
                        itlb_req_txn_id=txn_id,
                        itlb_req_vaddr=vaddr,
                        itlb_req_tid=tid,
                        itlb_req_type=ITLB_ACCESS_EXECUTE,
                        itlb_req_cur_priv=req.flush_req_cur_priv,
                        itlb_req_satp=req.flush_req_satp,
                        itlb_req_mxr=req.flush_req_mxr,
                        itlb_req_sum=req.flush_req_sum,
                        itlb_req_v=req.flush_req_v,
                        itlb_req_force_virt=req.flush_req_force_virt,
                        itlb_req_vsatp=req.flush_req_vsatp,
                        itlb_req_hgatp=req.flush_req_hgatp,
                        itlb_req_hade_m=req.flush_req_hade_m,
                        itlb_req_hade_h=req.flush_req_hade_h,
                    )
            return ITLBReq(
                itlb_req_valid=True,
                itlb_req_txn_id=txn_id,
                itlb_req_vaddr=vaddr,
                itlb_req_tid=tid,
                itlb_req_type=ITLB_ACCESS_EXECUTE,
            )

        def _make_itlb_req_fetch(txn_id: int, vaddr: int, tid: int, req) -> ITLBReq:
            if req is not None:
                return ITLBReq(
                    itlb_req_valid=True,
                    itlb_req_txn_id=txn_id,
                    itlb_req_vaddr=vaddr,
                    itlb_req_tid=tid,
                    itlb_req_type=ITLB_ACCESS_EXECUTE,
                    itlb_req_cur_priv=req.icache_req_cur_priv,
                    itlb_req_satp=req.icache_req_satp,
                    itlb_req_mxr=req.icache_req_mxr,
                    itlb_req_sum=req.icache_req_sum,
                    itlb_req_v=req.icache_req_v,
                    itlb_req_force_virt=req.icache_req_force_virt,
                    itlb_req_vsatp=req.icache_req_vsatp,
                    itlb_req_hgatp=req.icache_req_hgatp,
                    itlb_req_hade_m=req.icache_req_hade_m,
                    itlb_req_hade_h=req.icache_req_hade_h,
                )
            return ITLBReq(
                itlb_req_valid=True,
                itlb_req_txn_id=txn_id,
                itlb_req_vaddr=vaddr,
                itlb_req_tid=tid,
                itlb_req_type=ITLB_ACCESS_EXECUTE,
            )

        def _make_mem_req(paddr: int, mshr_id: int, tid: int) -> ICacheMemReq:
            return ICacheMemReq(
                mem_req_valid=True,
                mem_req_paddr=paddr,
                mem_req_size=s._cfg_cache_line_width,
                mem_req_mshr_id=mshr_id,
                mem_req_tid=tid,
            )

        def _twb_free_count() -> int:
            return sum(1 for e in s._state_twb if not e.valid)

        def _twb_find(txn_id: int):
            for i in range(s._cfg_twb_size):
                e = s._state_twb[i]
                if e.valid and e.txn_id == txn_id:
                    return e
            return None

        s._extract_index = _extract_index
        s._extract_ptag = _extract_ptag
        s._line_base_paddr = _line_base_paddr
        s._extract_window = _extract_window
        s._plru_replace = _plru_replace
        s._plru_update = _plru_update
        s._twb_free_count = _twb_free_count

        # ---- Lookup resolution and flush page stepping ------------------
        # (construct-level helpers: pymtl3's update-block AST re-parse does
        # not accept nested `def`s inside an @update_once block)

        def _resolve_translated(entry, t_paddr):
            """Fresh set read + physical compare for one translated request.

            Spec Section 3.1 step 2.  The translation is already validated
            (fault + X-perm) by the caller.  Called at translation arrival and
            at parked retries -- every call re-reads committed state (Q4).
            """
            s._next_twb_translated = (entry.txn_id, t_paddr)
            index = _extract_index(entry.vaddr)
            ptag = _extract_ptag(t_paddr)
            hit_way = -1
            for way in range(s._cfg_assoc):
                if (
                    s._state_tag_valid[index][way]
                    and s._state_tag_ptag[index][way] == ptag
                ):
                    hit_way = way
                    break

            if hit_way >= 0:
                data = s._state_data[index][hit_way]
                _enqueue_response(
                    entry.txn_id,
                    _extract_window(data, entry.vaddr, entry.size),
                    s._cfg_FAULT_NONE,
                    0,
                )
                s._next_repl_update = (index, hit_way)
                s._next_twb_remove = entry.txn_id
                return

            # Miss: coalescing key = physical line + equal width
            # (Spec Section 3.5, ADR-0052 D2).
            line = _line_base_paddr(t_paddr)
            for i in range(s._cfg_num_mshrs):
                m = s._state_mshr[i]
                # A same-pass fill owns this MSHR: step (a) has already
                # answered its PRE-EDGE waiters and flagged it for freeing in
                # up_commit.  Coalescing here would append this waiter to the
                # freed entry (up_commit applies fill -> free -> coalesce) and
                # the request would never be answered (Spec 1.2: one response
                # per accepted request).  Skip it; the request parks and the
                # next pass's fresh lookup allocates or coalesces normally.
                if i == s._next_mshr_free_id:
                    continue
                if (
                    m.valid
                    and _line_base_paddr(m.paddr) == line
                    and m.size == entry.size
                ):
                    if m.num_waiters < s._cfg_max_waiters:
                        s._next_mshr_coalesce = (i, entry.txn_id, entry.vaddr)
                        s._next_twb_remove = entry.txn_id
                    else:
                        # Too many waiters: the request stays parked and
                        # `icache_req_ready` deasserts (Spec 3.5/3.9).
                        s._next_stall_coalesce_full = True
                    return

            if s._state_mshr_free_count > 0:
                mshr_id = s._state_mshr_free_list[s._state_mshr_free_count - 1]
                s._next_mshr_alloc = (
                    mshr_id,
                    entry.txn_id,
                    entry.vaddr,
                    entry.tid,
                    entry.size,
                    index,
                    ptag,
                    t_paddr,
                    s._state_flush_epoch,
                )
                s._next_twb_remove = entry.txn_id
                return

            # No capacity: parked, retried after a fresh set read.  The
            # MSHR-full backpressure keeps Fetch stalled meanwhile.

        def _flush_advance_page():
            """Type-2 range: step to the next page, or finish."""
            page = s._state_flush_page
            next_page = page + (1 << s._cfg_page_offset_width)
            if (
                s._state_flush_type == s._cfg_FLUSH_INVALIDATE_BY_RANGE
                and next_page < s._state_flush_vaddr_end
            ):
                s._next_flush_page = next_page
                s._next_flush_req_sent = False
                s._next_flush_stage = s._cfg_FLUSH_TRANSLATE
            else:
                s._next_flush_stage = s._cfg_FLUSH_DONE

        s._resolve_translated = _resolve_translated

        # ==================================================================
        # Layer 1: callee methods (buffer inputs into pending_* slots)
        # ==================================================================

        def _icache_req_method(req: FetchToICacheReq):
            s._pending_fetch_req = req

        def _icache_req_rdy():
            # Spec Section 3.9: deassert when the TWB is full, no MSHR can be
            # allocated (all in use), a coalescing target's waiter list is
            # full (stuck entry), or a flush owns the ITLB port.  The slot is
            # FREE unless it holds a live request: a valid=0 presentation is
            # not a fetch request (Spec Section 1.1), so it never blocks the
            # port, and a live request carrying the reserved all-ones flush
            # txn_id (Spec Section 3.8) is never accepted -- ready stays low
            # for it, which is how the fetch path rejects it.
            pending = s._pending_fetch_req
            if pending is not None and pending.icache_req_valid:
                return False
            return (
                s._twb_free_count() > 0
                and s._state_mshr_free_count > 0
                and not s._state_stall_coalesce_full
                and s._state_flush_stage == s._cfg_FLUSH_IDLE
            )

        def _mem_resp_method(resp: ICacheMemResp):
            s._pending_mem_resp = resp

        def _mem_resp_rdy():
            return s._pending_mem_resp is None

        def _itlb_resp_method(resp: ITLBResp):
            s._pending_itlb_resp = resp

        def _itlb_resp_rdy():
            return s._pending_itlb_resp is None

        def _flush_req_method(req: ICacheFlushReq):
            s._pending_flush_req = req

        def _flush_req_rdy():
            # A valid=0 presentation is not a flush request (Spec Section 1.7):
            # it leaves the slot free, so it can neither start the flush FSM
            # nor lock the port up (the next real request overwrites it).
            pending = s._pending_flush_req
            return pending is None or not pending.flush_req_valid

        s.icache_from_fetch = CalleeIfcCL(
            method=_icache_req_method,
            rdy=_icache_req_rdy,
            Type=FetchToICacheReq,
        )
        s.mem_resp = CalleeIfcCL(
            method=_mem_resp_method,
            rdy=_mem_resp_rdy,
            Type=ICacheMemResp,
        )
        s.itlb_resp = CalleeIfcCL(
            method=_itlb_resp_method,
            rdy=_itlb_resp_rdy,
            Type=ITLBResp,
        )
        s.flush_req = CalleeIfcCL(
            method=_flush_req_method,
            rdy=_flush_req_rdy,
            Type=ICacheFlushReq,
        )

        # ==================================================================
        # Layer 2-4: @update_once blocks
        # ==================================================================

        @update_once
        def up_process():
            """Accept / translate-resolve / fill / flush (Spec 3.1-3.8).

            At most ONE set-lookup resolution runs per cycle (a fresh
            translation response has priority over a parked retry), so an
            allocation and a coalescing match can never race in the same
            cycle.

            A consumed `_pending_*` slot is cleared HERE, in the cycle that
            consumes it (R5): the only `_pending_*` value that survives a
            clock edge is one this block deliberately keeps for retry (a live
            fetch/flush request whose capacity is not there yet) or a valid=0
            presentation, which is not a request at all.
            """
            # Carry the flush FSM fields; branches below override.
            s._next_twb_push = None
            s._next_twb_translated = None
            s._next_twb_remove = -1
            s._next_mshr_alloc = None
            s._next_mshr_coalesce = None
            s._next_mshr_free_id = s._cfg_INVALID_MSHR_ID
            s._next_mshr_fill = None
            s._next_repl_update = None
            s._next_resp_push_count = 0
            s._next_flush_stage = s._state_flush_stage
            s._next_flush_type = s._state_flush_type
            s._next_flush_vaddr = s._state_flush_vaddr
            s._next_flush_vaddr_end = s._state_flush_vaddr_end
            s._next_flush_tid = s._state_flush_tid
            s._next_flush_ctx = s._state_flush_ctx
            s._next_flush_page = s._state_flush_page
            s._next_flush_ptag = s._state_flush_ptag
            s._next_flush_req_sent = s._state_flush_req_sent
            s._next_flush_apply_all = False
            s._next_flush_inv_count = 0
            s._next_flush_epoch = s._state_flush_epoch
            s._next_stall_coalesce_full = False

            # ------------------------------------------------------------
            # (a) Memory response: cache fill / error (Spec Section 3.6)
            # ------------------------------------------------------------
            if s._pending_mem_resp is not None:
                resp = s._pending_mem_resp
                s._pending_mem_resp = None
                if resp.mem_resp_valid:
                    mshr_id = resp.mem_resp_mshr_id
                    if 0 <= mshr_id < s._cfg_num_mshrs:
                        m = s._state_mshr[mshr_id]
                        if m.valid:
                            # Flush epoch (Spec 3.8, R1): a fill whose
                            # mem_req predates a flush still answers its
                            # PRE-FENCE waiters (they were accepted before the
                            # fence) but must never install tag/valid/data --
                            # pre-fence code is not served after `fence.i`.
                            stale = m.epoch != s._state_flush_epoch
                            if resp.mem_resp_error:
                                # Uncorrectable memory error: instruction
                                # access fault to ALL waiters (Spec 3.6).
                                for w in range(s._cfg_max_waiters):
                                    if w < m.num_waiters:
                                        w_txn, w_vaddr = m.waiters[w]
                                        _enqueue_response(
                                            w_txn,
                                            0,
                                            s._cfg_FAULT_INSTR_ACCESS,
                                            w_vaddr,
                                        )
                                s._next_mshr_free_id = mshr_id
                            else:
                                # Fill {ptag, valid} + data (victim way
                                # chosen in up_commit), answer each waiter
                                # with the window its own vaddr names.
                                for w in range(s._cfg_max_waiters):
                                    if w < m.num_waiters:
                                        w_txn, w_vaddr = m.waiters[w]
                                        _enqueue_response(
                                            w_txn,
                                            _extract_window(
                                                resp.mem_resp_data,
                                                w_vaddr,
                                                m.size,
                                            ),
                                            s._cfg_FAULT_NONE,
                                            0,
                                        )
                                if not stale:
                                    s._next_mshr_fill = (
                                        mshr_id,
                                        resp.mem_resp_data,
                                    )
                                s._next_mshr_free_id = mshr_id

            # ------------------------------------------------------------
            # (b) Fetch accept: issue the translation and park (Spec 3.1
            # step 1 / 3.4).  The set read happens on translation arrival,
            # never here.  A valid=0 presentation is not a request (Spec 1.1)
            # and a request carrying the reserved all-ones flush txn_id
            # (Spec 3.8) is rejected -- `icache_req_ready` is low for both, so
            # neither is ever accepted (no accept-without-rdy).
            # ------------------------------------------------------------
            just_accepted = None
            if (
                s._pending_fetch_req is not None
                and s._pending_fetch_req.icache_req_valid
                and s._pending_fetch_req.icache_req_txn_id
                != s._cfg_flush_txn_id
                and s._state_flush_stage == s._cfg_FLUSH_IDLE
                and s._twb_free_count() > 0
                and s.itlb_req.rdy()
            ):
                req = s._pending_fetch_req
                # The reserved id belongs to the flush path; `_icache_req_rdy`
                # keeps Fetch from ever getting here with it.
                assert req.icache_req_txn_id != s._cfg_flush_txn_id, (
                    "ICacheV2CL: fetch request carried the reserved flush "
                    "txn_id (Spec 3.8 / 1.1)"
                )
                s._pending_fetch_req = None
                entry = _make_twb_entry(
                    valid=True,
                    txn_id=req.icache_req_txn_id,
                    vaddr=req.icache_req_vaddr,
                    tid=req.icache_req_tid,
                    size=req.icache_req_size,
                )
                s._next_twb_push = entry
                just_accepted = entry
                s.itlb_req(
                    _make_itlb_req_fetch(
                        req.icache_req_txn_id,
                        req.icache_req_vaddr,
                        req.icache_req_tid,
                        req,
                    )
                )

            # ------------------------------------------------------------
            # (c) Translation response (nominal or late, matched by txn_id;
            # Spec 3.1 step 2 / 3.4).  Out-of-order responses are matched by
            # txn_id alone.
            # ------------------------------------------------------------
            resolved = False
            if s._pending_itlb_resp is not None:
                t = s._pending_itlb_resp
                s._pending_itlb_resp = None
                if t.itlb_resp_valid:
                    if t.itlb_resp_txn_id == s._cfg_flush_txn_id:
                        # Flush-path translation result (flush FSM below).
                        resolved = True
                        if t.itlb_resp_fault != s._cfg_FAULT_NONE:
                            # Translation fault: nothing to invalidate.
                            # Type 1 is done; type 2 skips the page.
                            if (
                                s._state_flush_type
                                == s._cfg_FLUSH_INVALIDATE_BY_RANGE
                            ):
                                _flush_advance_page()
                            else:
                                s._next_flush_stage = s._cfg_FLUSH_DONE
                        else:
                            s._next_flush_stage = s._cfg_FLUSH_APPLY
                            s._next_flush_ptag = _extract_ptag(
                                t.itlb_resp_paddr
                            )
                    else:
                        entry = _twb_find(t.itlb_resp_txn_id)
                        if (
                            entry is None
                            and just_accepted is not None
                            and just_accepted.txn_id == t.itlb_resp_txn_id
                        ):
                            entry = just_accepted
                        if entry is not None:
                            resolved = True
                            if t.itlb_resp_fault != s._cfg_FAULT_NONE:
                                # Translation fault (mcause 12 / guest):
                                # fault_addr = the faulting VA (Spec 3.1).
                                _enqueue_response(
                                    entry.txn_id,
                                    0,
                                    t.itlb_resp_fault,
                                    t.itlb_resp_fault_addr,
                                )
                                s._next_twb_remove = entry.txn_id
                            elif (t.itlb_resp_perm & ITLB_PERM_X) == 0:
                                # Execute-permission denial: instruction
                                # access fault at the request VA (Spec 3.1).
                                _enqueue_response(
                                    entry.txn_id,
                                    0,
                                    s._cfg_FAULT_INSTR_ACCESS,
                                    entry.vaddr,
                                )
                                s._next_twb_remove = entry.txn_id
                            else:
                                _resolve_translated(
                                    entry, t.itlb_resp_paddr
                                )

            # ------------------------------------------------------------
            # (d) One parked retry per cycle: a translated TWB entry that
            # could not allocate/coalesce re-runs the FULL lookup (fresh set
            # read -- Spec 3.4 / Q4).
            # ------------------------------------------------------------
            if not resolved:
                for i in range(s._cfg_twb_size):
                    e = s._state_twb[i]
                    if e.valid and e.translated:
                        _resolve_translated(e, e.paddr)
                        break

            # ------------------------------------------------------------
            # (e) Flush FSM (Spec Section 3.8)
            # ------------------------------------------------------------
            stage = s._state_flush_stage

            if stage == s._cfg_FLUSH_DONE:
                # FENCE.I SERIALIZATION (P4 Q5): the flush must not
                # complete while any fill is in flight against the
                # affected lines (all lines for fence.i / type-0).  Gate
                # the ack on full MSHR drain so post-fence fetches never
                # coalesce onto stale (pre-fence) MSHRs.  Replaces the
                # former Q12 fire-and-forget semantics.
                effective_free = s._state_mshr_free_count
                if s._next_mshr_free_id != s._cfg_INVALID_MSHR_ID:
                    effective_free += 1
                if (
                    effective_free >= s._cfg_num_mshrs
                    and s.flush_ack.rdy()
                ):
                    s.flush_ack(_make_flush_ack())
                    s._next_flush_stage = s._cfg_FLUSH_IDLE
                    s._next_flush_req_sent = False

            elif (
                stage == s._cfg_FLUSH_IDLE
                and s._pending_flush_req is not None
                and s._pending_flush_req.flush_req_valid
            ):
                freq = s._pending_flush_req
                s._pending_flush_req = None
                ftype = freq.flush_req_type
                # This is the flush leaving FLUSH_IDLE: bump the epoch so
                # every MSHR allocated before it is recognisable as pre-fence
                # at fill time (Spec 3.8, R1).
                s._next_flush_epoch = s._state_flush_epoch + 1
                s._next_flush_type = ftype
                s._next_flush_vaddr = freq.flush_req_vaddr
                s._next_flush_vaddr_end = freq.flush_req_vaddr_end
                s._next_flush_tid = freq.flush_req_tid
                s._next_flush_ctx = freq
                s._next_flush_req_sent = False
                if ftype == s._cfg_FLUSH_INVALIDATE_ALL:
                    # No translation needed.
                    s._next_flush_apply_all = True
                    s._next_flush_stage = s._cfg_FLUSH_DONE
                elif ftype == s._cfg_FLUSH_INVALIDATE_BY_VA:
                    s._next_flush_page = freq.flush_req_vaddr
                    s._next_flush_stage = s._cfg_FLUSH_TRANSLATE
                else:  # FLUSH_INVALIDATE_BY_RANGE
                    s._next_flush_page = freq.flush_req_vaddr & ~(
                        (1 << s._cfg_page_offset_width) - 1
                    )
                    s._next_flush_stage = s._cfg_FLUSH_TRANSLATE

            elif (
                stage == s._cfg_FLUSH_TRANSLATE
                and not s._state_flush_req_sent
            ):
                # Translate the current page VA through the ITLB sibling
                # (walk if needed -- the ITLB owns the walker), carrying the
                # flush request's I-side VM context (Spec 1.7).
                if s.itlb_req.rdy():
                    s.itlb_req(
                        _make_itlb_req_flush(
                            s._cfg_flush_txn_id,
                            s._state_flush_page,
                            s._state_flush_tid,
                            s._state_flush_ctx,
                        )
                    )
                    s._next_flush_req_sent = True

            elif stage == s._cfg_FLUSH_APPLY:
                ptag = s._state_flush_ptag
                if s._state_flush_type == s._cfg_FLUSH_INVALIDATE_BY_VA:
                    index = _extract_index(s._state_flush_vaddr)
                    for way in range(s._cfg_assoc):
                        if (
                            s._state_tag_valid[index][way]
                            and s._state_tag_ptag[index][way] == ptag
                        ):
                            s._next_flush_inv[s._next_flush_inv_count] = (
                                index,
                                way,
                            )
                            s._next_flush_inv_count = (
                                s._next_flush_inv_count + 1
                            )
                else:
                    # Range: one page's ptag scanned across every set (Spec
                    # 3.8).  All lines of a 4KB page share one physical tag
                    # because the set index lies inside the page offset
                    # (Section 2.1 geometry).
                    for st in range(s._cfg_num_sets):
                        for way in range(s._cfg_assoc):
                            if (
                                s._state_tag_valid[st][way]
                                and s._state_tag_ptag[st][way] == ptag
                            ):
                                s._next_flush_inv[
                                    s._next_flush_inv_count
                                ] = (st, way)
                                s._next_flush_inv_count = (
                                    s._next_flush_inv_count + 1
                                )
                _flush_advance_page()

        @update_once
        def up_issue():
            """Issue the memory fetch for one unissued MSHR (Spec 3.5)."""
            s._next_mem_req = None
            s._next_mshr_issue_id = s._cfg_INVALID_MSHR_ID
            for i in range(s._cfg_num_mshrs):
                m = s._state_mshr[i]
                if m.valid and not m.issued:
                    if s.mem_req.rdy():
                        s._next_mem_req = _make_mem_req(
                            _line_base_paddr(m.paddr), i, m.tid
                        )
                        s._next_mshr_issue_id = i
                    break

        @update_once
        def up_forward():
            """Deliver responses and memory requests to the outside."""
            s._next_resp_pop = False
            s._next_resp_forwarded = 0
            s._next_mem_req_sent = False

            # Responses: drain the ring first; if it is empty, bypass this
            # cycle's fresh responses directly (keeps hit latency at 2).
            if s._state_resp_count > 0:
                if s.icache_to_fetch.rdy():
                    s.icache_to_fetch(s._state_resp_q[s._state_resp_head])
                    s._next_resp_pop = True
            else:
                forwarded = 0
                for i in range(s._cfg_max_waiters + 1):
                    if i >= s._next_resp_push_count:
                        break
                    if s.icache_to_fetch.rdy():
                        s.icache_to_fetch(s._next_resp_push[i])
                        forwarded = forwarded + 1
                    else:
                        break
                s._next_resp_forwarded = forwarded

            if s._next_mem_req is not None and s.mem_req.rdy():
                s.mem_req(s._next_mem_req)
                s._next_mem_req_sent = True

        # Expose update blocks so the test harness can add scheduling
        # constraints (same convention as ICacheCL / ITLBCL).
        s.up_process = up_process
        s.up_issue = up_issue
        s.up_forward = up_forward

        # ==================================================================
        # Layer 5: @update_ff state commit (the only _state_* writer)
        # ==================================================================

        @update_ff
        def up_commit():
            if s.reset:
                s._state_tag_ptag = _make_tag_array()
                s._state_tag_valid = _make_tag_valid_array()
                s._state_data = _make_data_array()
                s._state_repl_bits = _make_plru_bits()
                s._state_mshr = _make_mshr_entries()
                s._state_mshr_free_list = _make_mshr_free_list()
                s._state_mshr_free_count = cfg_num_mshrs
                s._state_twb = _make_twb_entries()
                s._state_resp_q = _make_resp_q()
                s._state_resp_head = 0
                s._state_resp_count = 0
                s._state_flush_stage = s._cfg_FLUSH_IDLE
                s._state_flush_type = s._cfg_FLUSH_INVALIDATE_ALL
                s._state_flush_vaddr = 0
                s._state_flush_vaddr_end = 0
                s._state_flush_tid = 0
                s._state_flush_ctx = None
                s._state_flush_page = 0
                s._state_flush_ptag = 0
                s._state_flush_req_sent = False
                s._state_stall_coalesce_full = False
                s._state_flush_epoch = 0

                s._pending_fetch_req = None
                s._pending_mem_resp = None
                s._pending_itlb_resp = None
                s._pending_flush_req = None

                s._next_twb_push = None
                s._next_twb_translated = None
                s._next_twb_remove = -1
                s._next_mshr_alloc = None
                s._next_mshr_coalesce = None
                s._next_mshr_free_id = s._cfg_INVALID_MSHR_ID
                s._next_mshr_fill = None
                s._next_mshr_issue_id = s._cfg_INVALID_MSHR_ID
                s._next_repl_update = None
                s._next_resp_push = _make_resp_push()
                s._next_resp_push_count = 0
                s._next_resp_pop = False
                s._next_resp_forwarded = 0
                s._next_mem_req = None
                s._next_mem_req_sent = False
                s._next_flush_stage = s._cfg_FLUSH_IDLE
                s._next_flush_type = s._cfg_FLUSH_INVALIDATE_ALL
                s._next_flush_vaddr = 0
                s._next_flush_vaddr_end = 0
                s._next_flush_tid = 0
                s._next_flush_ctx = None
                s._next_flush_page = 0
                s._next_flush_ptag = 0
                s._next_flush_req_sent = False
                s._next_flush_apply_all = False
                s._next_flush_inv = _make_flush_inv_q()
                s._next_flush_inv_count = 0
                s._next_flush_epoch = 0
                s._next_stall_coalesce_full = False
            else:
                # ---- TWB: push, then translation flag, then remove ----
                if s._next_twb_push is not None:
                    for i in range(s._cfg_twb_size):
                        if not s._state_twb[i].valid:
                            s._state_twb[i] = s._next_twb_push
                            break
                if s._next_twb_translated is not None:
                    t_txn, t_paddr = s._next_twb_translated
                    for i in range(s._cfg_twb_size):
                        e = s._state_twb[i]
                        if e.valid and e.txn_id == t_txn:
                            e.translated = True
                            e.paddr = t_paddr
                if s._next_twb_remove != -1:
                    for i in range(s._cfg_twb_size):
                        e = s._state_twb[i]
                        if e.valid and e.txn_id == s._next_twb_remove:
                            s._state_twb[i] = _make_twb_entry()

                # ---- PLRU touch on hit ------------------------------
                if s._next_repl_update is not None:
                    idx, way = s._next_repl_update
                    s._plru_update(idx, way)

                # ---- Cache fill (Spec Section 3.6) ------------------
                if s._next_mshr_fill is not None:
                    mshr_id, fill_data = s._next_mshr_fill
                    m = s._state_mshr[mshr_id]
                    victim_way = s._plru_replace(m.index)
                    s._state_tag_ptag[m.index][victim_way] = m.ptag
                    s._state_tag_valid[m.index][victim_way] = True
                    s._state_data[m.index][victim_way] = fill_data
                    s._plru_update(m.index, victim_way)

                # ---- MSHR coalesce (Spec Section 3.5) --------------
                # (up_process's step-(d) fix keeps this away from an MSHR
                # freed by a same-pass fill.)
                if s._next_mshr_coalesce is not None:
                    mshr_id, w_txn, w_vaddr = s._next_mshr_coalesce
                    m = s._state_mshr[mshr_id]
                    if m.num_waiters < s._cfg_max_waiters:
                        m.waiters[m.num_waiters] = (w_txn, w_vaddr)
                        m.num_waiters += 1

                # ---- MSHR allocate (paddr known -- post-translation) -
                if s._next_mshr_alloc is not None:
                    (
                        mshr_id,
                        txn_id,
                        vaddr,
                        tid,
                        size,
                        index,
                        ptag,
                        paddr,
                        epoch,
                    ) = s._next_mshr_alloc
                    s._state_mshr_free_count -= 1
                    m = s._state_mshr[mshr_id]
                    m.valid = True
                    m.paddr = paddr
                    m.size = size
                    m.vaddr = vaddr
                    m.index = index
                    m.ptag = ptag
                    m.tid = tid
                    m.waiters[0] = (txn_id, vaddr)
                    m.num_waiters = 1
                    m.issued = False
                    m.epoch = epoch

                # ---- MSHR issued flag ------------------------------
                if s._next_mshr_issue_id != s._cfg_INVALID_MSHR_ID:
                    s._state_mshr[s._next_mshr_issue_id].issued = True

                # ---- MSHR free (LAST of the MSHR ops) --------------
                # The alloc above pops the free-list top that up_process
                # computed from the PRE-EDGE count; freeing first would push
                # at that same top index and leave the allocated id sitting
                # in the stack region -- the next alloc would then hand out a
                # LIVE MSHR (two lines, one entry, lost waiters).  Free after
                # alloc keeps push-at-count / pop-at-count-1 consistent.
                if s._next_mshr_free_id != s._cfg_INVALID_MSHR_ID:
                    mshr_id = s._next_mshr_free_id
                    m = s._state_mshr[mshr_id]
                    m.valid = False
                    m.num_waiters = 0
                    m.issued = False
                    s._state_mshr_free_list[s._state_mshr_free_count] = mshr_id
                    s._state_mshr_free_count += 1

                # ---- Response ring: pops, then this cycle's pushes ---
                if s._next_resp_pop and s._state_resp_count > 0:
                    s._state_resp_q[s._state_resp_head] = None
                    s._state_resp_head = (
                        s._state_resp_head + 1
                    ) % s._cfg_resp_depth
                    s._state_resp_count -= 1
                for i in range(s._cfg_resp_depth):
                    if i >= s._next_resp_push_count:
                        break
                    if i < s._next_resp_forwarded:
                        continue
                    s._state_resp_q[
                        (s._state_resp_head + s._state_resp_count)
                        % s._cfg_resp_depth
                    ] = s._next_resp_push[i]
                    s._state_resp_count += 1
                assert s._state_resp_count <= s._cfg_resp_depth

                # ---- Flush application (Spec Section 3.8) ----------
                if s._next_flush_apply_all:
                    for st in range(s._cfg_num_sets):
                        for way in range(s._cfg_assoc):
                            s._state_tag_valid[st][way] = False
                for i in range(s._cfg_num_sets * s._cfg_assoc):
                    if i >= s._next_flush_inv_count:
                        break
                    st, way = s._next_flush_inv[i]
                    s._state_tag_valid[st][way] = False

                # ---- Flush FSM state -------------------------------
                s._state_flush_stage = s._next_flush_stage
                s._state_flush_type = s._next_flush_type
                s._state_flush_vaddr = s._next_flush_vaddr
                s._state_flush_vaddr_end = s._next_flush_vaddr_end
                s._state_flush_tid = s._next_flush_tid
                s._state_flush_ctx = s._next_flush_ctx
                s._state_flush_page = s._next_flush_page
                s._state_flush_ptag = s._next_flush_ptag
                s._state_flush_req_sent = s._next_flush_req_sent
                s._state_flush_epoch = s._next_flush_epoch

                # ---- Backpressure flag -----------------------------
                s._state_stall_coalesce_full = s._next_stall_coalesce_full

                # No pending_* clear here: each consuming @update_once clears
                # its own slot in the cycle it consumes it (R5), because
                # @update_ff runs BEFORE @update_once and would destroy a
                # same-cycle request.

        # ==================================================================
        # Scheduling constraints (SAME-CYCLE data dependencies only)
        # ==================================================================
        # Callee methods buffer into _pending_* which up_process reads in the
        # same cycle.  up_process produces the values up_issue / up_forward
        # consume in the same cycle.  Cross-cycle flow is the @update_ff
        # register boundary, NOT a constraint.
        s.add_constraints(
            M(s.icache_from_fetch) < U(up_process),
            M(s.mem_resp) < U(up_process),
            M(s.itlb_resp) < U(up_process),
            M(s.flush_req) < U(up_process),
            U(up_process) < U(up_issue),
            U(up_issue) < U(up_forward),
        )

    def line_trace(s):
        pending = s._pending_fetch_req
        live = pending is not None and pending.icache_req_valid
        return f"req({live}) twb({s._twb_free_count()}) resp({s._state_resp_count})"
