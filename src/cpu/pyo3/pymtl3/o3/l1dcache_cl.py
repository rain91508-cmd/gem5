"""L1DCacheCL — cycle-level L1 data cache (VIPT, write-through, never dirty).

Spec: docs/block_spec_cl/L1DCache_Block_Spec.md — §0 (invariants I1–I10 and
shared protocol rules P1–P8) and §1 (the complete 15-port census) are
normative.  Field semantics ride the LSQv2 §3.1 census of ADR 0044
(`cflow_hint := lrq_idx`, echoed end-to-end; load-req `data` unpopulated).

Purpose
-------
The L1 data cache between the LSQ (LSQv2) and the private L2 (PL2).  It
serves the two-phase VIPT VA-probe path and the load/store PA-access path,
and is a buffered write-through, never-dirty cache (ADR 0045): every store
is ABSORBED by the Sbuffer (§3.9) at its accept cycle and completes at
absorb (P1); same-line stores byte-merge per byte in arrival (program)
order and drain as fire-and-forget masked cacheline writes to PL2 (§1.10
kind 1).  Lines are allocated ONLY from the PL2 refill push (I3/I4); the
arrays hold clean line copies updated at Sbuffer drain merges and refill
commits.  Every read path (load-hit extraction, load-miss response relay,
VAProbe words, peek_line) and every array-write commit applies the
freshest-view overlay (§3.9 (f)): arrays/staged content overlaid with the
line's live Sbuffer + same-cycle intake bytes (buffer wins where masked).
Victims are always clean: departures are dropped with an `evict_notify`
and zero memory traffic (P7, I8).

Port contract (§1; rdy conditions in brackets):
  CalleeIfcCL (Layer 1 buffers, one writer each):
    lsq_dcache_va_probe_req (VAProbeReq)      [free probe-track slot]
    lsq_dcache_va_probe_pa  (VAProbePA)       [FIFO admission]
    lsq_dcache_load_pa_req  (LoadToDCacheReq) [free slot + FIFO admission]
    lsq_dcache_store_pa_req (StoreToDCacheReq)[free slot + FIFO admission
                                               + Sbuffer free entry (§3.8)
                                               + evict-staging room]
    l1d_pl2_load_resp  (L1DPL2LoadResp)      [free slot + FIFO admission]
    l1d_pl2_store_resp (L1DPL2StoreResp)     [free slot + FIFO admission]
    pl2_refill_push    (PL2RefillPush)       [staged-refill slot free
                                               + evict-staging room]
    cache_ctrl_cmd     (CacheCtrlCmd)        [free slot + evict/ack room]
  CallerIfcCL (issued from @update_once only, each rdy()-guarded):
    lsq_dcache_va_probe_resp (VAProbeResp)   — response-FIFO drain
    lsq_dcache_load_resp     (LoadDCacheResp)— response-FIFO drain
    lsq_dcache_store_resp    (StoreDCacheResp)— response-FIFO drain
    l1d_pl2_load_req  (L1DPL2LoadReq)        — accept-cycle forwarding
    l1d_pl2_store_req (L1DPL2StoreReq)       — drain writes (Phase B2) +
                                               scalar NC/cbo beats
    cache_ctrl_ack    (CacheCtrlAck)         — cbo commit cycle (accept+1)
    evict_notify      (EvictNotify)          — every line departure (I8)
  Status output (OutPort, §1.17, driven by up_once_sbuf_status):
    sbuf_empty (Bits1)                       — 1 iff no live Sbuffer entry
                                               (the ADR-0045 fence-gate term)

Invariants (spec §0.2): I1 buffered write-through/never dirty (no dirty
bit; stores absorbed and drained exactly once); I2 no-alias VIPT
(NumSets*CacheBlkSize <= 4 KiB, enforced at construct); I3 no MSHR / no
fill-request port / no per-request tracking (the miss-response overlay
span rides the response — span echo, §1.9); I4 push-only fills (misses
never allocate); I5 drain-merge only (data writes = refill commit + the
Sbuffer drain merge into a valid line; absorb writes no array byte); I6
NC/IO exclusion (never cached, never buffered, want_refill forced False,
probes can never hit); I7 fault pass-through (absorb-completed stores
carry fault 0; NC/IO and cbo completions relay the PL2 fault verbatim);
I8 clean drop + exactly one evict_notify per departure; I9/P4 same-cycle
ordering (refill accept before access classification; every read and
every array-write commit sees/commits the freshest view); I10 exactly one
LSQ response per accepted request (absorb-completion for cacheable
stores; drain writes are fire-and-forget and produce no response); I11
WAR safety of the freshest-wins overlay (retire-gated PSQ drain).

CL layering (5-layer pattern, spec §4.1/§4.3):
  Layer 1   callee methods buffer into pending_* only (R19/R20).
  Layer 2-4 @update_once: up_once_stage_refill (Phase A: victim choice)
            -> up_once_classify (Phase B: classification, store absorb,
            cbo pre-reactions, forwarding, FIFO staging) ->
            up_once_sbuf_drain (Phase B2: one fire-and-forget drain write,
            §3.9 (b)) -> up_once_drain (Phase C: response delivery +
            notifications).
  Layer 5   @update_ff up_ff_commit is the SOLE state mutator; it commits
            the staged responses/refill/merges/touches/invalidations and
            performs the synchronous reset (§6.3).  No interface call is
            ever made from @update_ff.
  Per-cycle ordering (§4.1): M(recv) < U(stage_refill) < U(classify) <
  U(drain).  @update_ff runs before @update_once in a sim_tick.

Data structures (spec §2; all fixed-size, occupancy by valid/count — R24):
  state_tag_valid/tag[set][way]  {valid, tag} — no dirty bit (I1)
  state_data[set][way]           512-bit line
  _state_repl_bits[set]          Assoc-1 tree-PLRU replacement bits
                                 (tree-PLRU bits are NOT a permutation)
  state_sbuf[NumSbufLines]       the Sbuffer (§2/§3.9): {valid, line_addr,
                                 line_data(512), line_mask(64), ordered,
                                 stamp}; CAM on line_addr, one entry per
                                 line, byte-merged at absorb
  state_sbuf_stamp               creation-order counter (the ORDERED-oldest
                                 gate, §3.9 (d))
  state_sbuf_sel                 tree-PLRU bits over the Sbuffer entries —
                                 the free/PLRU drain-victim choice (§3.9
                                 (b); XiangShan LSQ §6.7 literal)
  pending_refill                 1-entry staged push (§2.3; P4 visibility);
                                 consumed by up_once_stage_refill, which
                                 stages the whole entry as next_refill_target
                                 (victim/evict capture also via next_*)
  pending_probe_req[N_rd]        probe track Phase A leg (§2.4)
  pending_probe_pa[N_rd]         probe track Phase B leg (§2.4)
  pending_load_req[N_rd], pending_store_req[N_wr], pending_pl2_*_resp,
  pending_ctrl_cmd               Layer-1 intake slots (§2.7)
  state_fifo_*                   response FIFO, depth D_resp (§2.5);
                                 delivery = enqueue + 1 cycle
  state_evict_* / state_ack_*    notification staging queues drained on
                                 the commit cycle (§2.6/§1.14/§1.15)

Bounded-staging scans (cl_check note, pl2_cache_cl.py convention): the
next_* per-tick staging buffers are fixed-size (resp-depth FIFO pushes /
_EVICT_STAGE_CAP-wide evict staging / 1-wide ack staging / read+write-port
touches / dual cbo invals) and every scan over one is a bounded
`for i in range(N)` with N a cfg-derived constant plus an occupancy guard
— bounded parallel scans over bounded per-tick staging by construction.
Inline waiver comments (allow=R23/R24 style) would refer back to this
note; the constant-bound guard form above needs none.
"""

from dataclasses import dataclass
from typing import List, Optional, Tuple

from pymtl3 import *

from .interfaces.cache_ctrl_ifc import (
    CacheCtrlAck,
    CacheCtrlCmd,
    EvictNotify,
)
from .interfaces.l1d_pl2_ifc import (
    L1DPL2LoadReq,
    L1DPL2LoadResp,
    L1DPL2StoreReq,
    L1DPL2StoreResp,
    PL2RefillPush,
)
from .interfaces.lsq_dcache_ifc import (
    CboType,
    LoadDCacheResp,
    LoadToDCacheReq,
    MemoryType,
    StoreDCacheResp,
    StoreToDCacheReq,
    VAProbeCancel,
    VAProbePA,
    VAProbeReq,
    VAProbeResp,
)
from .params import O3Params as P

# Response-FIFO channel codes (§2.5 `chan`).
_CHAN_PROBE = 0
_CHAN_LOAD = 1
_CHAN_STORE = 2

# Lookup source codes (P4 §4.3 (4): staged content beats committed arrays).
_SRC_NONE = 0
_SRC_ARRAY = 1
_SRC_STAGED = 2

# Max same-cycle departures staged for evict_notify (§6.2: one refill
# victim + one store-channel cbo + one CacheCtrl cbo).
_EVICT_STAGE_CAP = 3

# Sbuffer entries (§7 NumSbufLines, ADR 0045).
_NUM_SBUF_LINES = 16


# ---------------------------------------------------------------------------
# Internal data structures (spec §2, R28)
# ---------------------------------------------------------------------------


@dataclass
class _StagedRefill:
    """pending_refill entry (§2.3) — the P4 staged (pending) refill line.

    Victim choice / evict capture (§3.4 (a)) is staged by
    up_once_stage_refill into the next_refill_* staging wires instead of
    into this pending entry (Layer 1 buffers are only written by recv).
    That block also consumes the entry itself (R5): it stages a copy in
    next_refill_target and clears pending_refill, so the commit and the
    later phases read the staged copy, never the Layer-1 slot.
    """

    valid: bool = False
    line_addr: int = 0  # 64 B-aligned byte address
    line_data: int = 0  # 512-bit line; P4 same-cycle store merge target


@dataclass
class _ProbeEntry:
    """pending_probe entry (§2.4) — the two-phase VIPT probe track."""

    valid: bool = False
    tag: int = 0  # probe txn key (matched on the PA leg)
    index: int = 0  # set index extracted from vaddr at Phase A
    has_pa: bool = False  # Phase B leg received
    paddr: int = 0  # Phase B physical address (tag compare + word offset)
    pa_mem_type: int = 0  # PA-leg MemoryType (the meaningful one, B5)


@dataclass
class _RespEntry:
    """pending_resp_fifo entry (§2.5)."""

    chan: int = _CHAN_PROBE  # PROBE | LOAD | STORE
    key: int = 0  # tag (probe) or idx (load/store)
    is_frag1: bool = False
    data: int = 0
    hit: bool = False  # aux: PROBE hit flag
    fault: int = 0  # I7 relay; 0 for PROBE
    cflow_hint: int = 0  # LOAD only (G-41 payload relay, not tracking)


@dataclass
class _NotifyEntry:
    """evict_notify staging entry (§2.6/§3.7)."""

    line_addr: int = 0  # 64 B-aligned byte address of the departed line


@dataclass
class _AckEntry:
    """cache_ctrl_ack staging entry (§2.6/§3.6)."""

    tag: int = 0  # echo of CacheCtrlCmd.tag


@dataclass
class _SbufEntry:
    """state_sbuf entry (§2/§3.9 (a)) — the Sbuffer line record.

    One entry per line_addr (CAM); byte-merged at absorb in arrival
    (= program) order, later-wins per overlapping byte.  `ordered` marks
    an ORDERED entry (barrier store) that drains only when it is the
    oldest live entry (§3.9 (d)); `stamp` is the creation-order tag.
    """

    valid: bool = False
    line_addr: int = 0  # 64 B-aligned byte address
    line_data: int = 0  # 512-bit line; masked bytes are the buffered write
    line_mask: int = 0  # byte-valid mask (bit i = line byte i); ~0 = full line
    ordered: bool = False
    stamp: int = 0


@dataclass
class _SbufAbsorb:
    """Staged Sbuffer absorb (§3.2 step 2b), committed by @update_ff.

    `alloc` distinguishes a free-entry allocation (§3.9 (a): a live entry
    is never replaced) from a CAM-merge into `entry_idx`; the masked bytes
    merge in arrival order (later-wins)."""

    line_addr: int = 0
    entry_idx: int = -1
    alloc: bool = False
    offset: int = 0  # byte offset within the line
    size: int = 0  # bytes merged
    data: int = 0  # right-justified store data (ZERO block: 0)
    ordered: bool = False  # barrier marking (§3.9 (d))


@dataclass
class _DrainOp:
    """Staged Sbuffer drain (§3.9 (b)): entry free + local masked merge.

    The merge lands in (merge_index, merge_way) only when the line is
    still valid at the commit edge (I5 — never allocates); merge_index
    < 0 = no valid line (the bytes already rode the fire-and-forget
    drain write)."""

    entry_idx: int = -1
    merge_index: int = -1
    merge_way: int = -1
    line_data: int = 0  # effective entry content (post absorb-then-may-drain)
    line_mask: int = 0  # byte-valid mask of line_data


@dataclass
class _TouchOp:
    """Staged PLRU touch (§2.2: load/store PA hits only)."""

    index: int = 0
    way: int = 0


@dataclass
class _InvalOp:
    """Staged cbo invalidation target (§3.6), committed by @update_ff."""

    index: int = 0
    way: int = 0
    line_addr: int = 0


class L1DCacheCL(Component):
    """VIPT, write-through, never-dirty L1 D-cache (spec L1DCache_Block_Spec)."""

    def construct(
        s,
        cfg_l1d_size=32 * 1024,
        cfg_assoc=8,
        cfg_cache_line_width=P.CacheBlkSize,
        cfg_page_offset_width=12,
        cfg_read_ports=P.DcacheReadPorts,
        cfg_write_ports=P.DcacheWritePorts,
        cfg_resp_depth=P.ResponseBufferDepth,
        cfg_addr_width=P.AddrWidth,
        cfg_data_width=P.DataWidth,
        cfg_fault_width=P.FaultCodeWidth,
    ):
        # ------------------------------------------------------------------
        # Derived parameters (§2.1, §7)
        # ------------------------------------------------------------------
        s._cfg_l1d_size = cfg_l1d_size
        s._cfg_assoc = cfg_assoc
        s._cfg_cache_line_width = cfg_cache_line_width
        s._cfg_page_offset_width = cfg_page_offset_width
        s._cfg_read_ports = cfg_read_ports
        s._cfg_write_ports = cfg_write_ports
        s._cfg_resp_depth = cfg_resp_depth
        s._cfg_addr_width = cfg_addr_width
        s._cfg_data_width = cfg_data_width
        s._cfg_fault_width = cfg_fault_width
        s._cfg_num_sets = cfg_l1d_size // (cfg_assoc * cfg_cache_line_width)
        s._cfg_block_offset_width = (cfg_cache_line_width - 1).bit_length()
        s._cfg_index_width = max(1, (s._cfg_num_sets - 1).bit_length())
        s._cfg_tag_width = (
            cfg_addr_width - s._cfg_index_width - s._cfg_block_offset_width
        )
        s._cfg_line_data_width = cfg_cache_line_width * 8
        s._cfg_assoc_levels = (cfg_assoc - 1).bit_length()  # PLRU tree depth
        s._cfg_num_sbuf_lines = _NUM_SBUF_LINES  # §7 NumSbufLines
        s._cfg_sbuf_levels = (s._cfg_num_sbuf_lines - 1).bit_length()
        s._cfg_evict_stage_cap = _EVICT_STAGE_CAP  # scan bound (R_FV02)
        s._cfg_evict_q_depth = 4  # staging slack beyond the 3-wide push cap
        s._cfg_ack_q_depth = 1  # at most one CacheCtrl cbo per cycle

        # ------------------------------------------------------------------
        # Construct-time validation (§7.1)
        # ------------------------------------------------------------------
        if P.L2_HIT_LAT < P.L1_HIT_LAT:
            raise ValueError(
                "L1DCacheCL: L2_HIT_LAT < L1_HIT_LAT violates the params "
                "invariant (§7.1)"
            )
        if s._cfg_num_sets * cfg_cache_line_width > 4096:
            raise ValueError(
                "L1DCacheCL: no-alias VIPT violated (I2/§7.1): "
                f"NumSets*CacheBlkSize = {s._cfg_num_sets * cfg_cache_line_width} "
                "> 4096 (per-way size must fit in one page)"
            )
        if s._cfg_block_offset_width + s._cfg_index_width > cfg_page_offset_width:
            raise ValueError(
                "L1DCacheCL: BlockOffsetWidth + IndexWidth > PageOffsetWidth "
                "(I2/§7.1 equivalent form)"
            )
        if cfg_l1d_size != s._cfg_num_sets * cfg_assoc * cfg_cache_line_width:
            raise ValueError(
                "L1DCacheCL: L1DSize != NumSets*Assoc*CacheBlkSize (§7.1)"
            )
        if (s._cfg_num_sets & (s._cfg_num_sets - 1)) != 0:
            raise ValueError("L1DCacheCL: NumSets must be a power of two (§7.1)")
        if (cfg_assoc & (cfg_assoc - 1)) != 0:
            raise ValueError("L1DCacheCL: Assoc must be a power of two (§7.1)")
        if cfg_resp_depth < 1:
            raise ValueError("L1DCacheCL: ResponseBufferDepth >= 1 (§7.1)")
        # R6 (2026-11-02): the store path is built for ONE write port --
        # `pending_store_req[0]`, one PL2 store request and one merge per
        # cycle (§3.2, §4.3).  The multi-port store datapath (per-port
        # classification/merging and N_wr-wide forwarding) is a TODO, so a
        # wider configuration must fail loudly here instead of silently
        # behaving like a single port.
        assert cfg_write_ports == 1, (
            "L1DCacheCL: cfg_write_ports != 1 -- the multi-port store "
            f"datapath is not implemented (TODO), got {cfg_write_ports}"
        )

        # ------------------------------------------------------------------
        # Const factory functions for initializers (checker-compliant)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_tag_valid():
            result = [None] * s._cfg_num_sets
            for i in range(s._cfg_num_sets):
                result[i] = [False] * s._cfg_assoc
            return result

        # cl_check: const_func
        def _make_tag_tag():
            result = [None] * s._cfg_num_sets
            for i in range(s._cfg_num_sets):
                result[i] = [0] * s._cfg_assoc
            return result

        # cl_check: const_func
        def _make_data():
            result = [None] * s._cfg_num_sets
            for i in range(s._cfg_num_sets):
                result[i] = [0] * s._cfg_assoc
            return result

        # cl_check: const_func
        def _make_sbuf():
            result = [None] * s._cfg_num_sbuf_lines
            for i in range(s._cfg_num_sbuf_lines):
                result[i] = _SbufEntry()
            return result

        # cl_check: const_func
        def _make_repl_bits():
            return [0] * s._cfg_num_sets

        # cl_check: const_func
        def _make_fifo():
            result = [None] * s._cfg_resp_depth
            for i in range(s._cfg_resp_depth):
                result[i] = _RespEntry()
            return result

        # cl_check: const_func
        def _make_evict_q():
            result = [None] * s._cfg_evict_q_depth
            for i in range(s._cfg_evict_q_depth):
                result[i] = _NotifyEntry()
            return result

        # cl_check: const_func
        def _make_ack_q():
            result = [None] * s._cfg_ack_q_depth
            for i in range(s._cfg_ack_q_depth):
                result[i] = _AckEntry()
            return result

        # cl_check: const_func
        def _make_probe_req_slots() -> List[Optional[_ProbeEntry]]:
            return [None] * s._cfg_read_ports

        # cl_check: const_func
        def _make_probe_pa_slots() -> List[Optional[VAProbePA]]:
            return [None] * s._cfg_read_ports

        # cl_check: const_func
        def _make_probe_cancel_slots() -> List[Optional[VAProbeCancel]]:
            return [None] * s._cfg_read_ports

        # cl_check: const_func
        def _make_load_slots() -> List[Optional[LoadToDCacheReq]]:
            return [None] * s._cfg_read_ports

        # cl_check: const_func
        def _make_store_slots() -> List[Optional[StoreToDCacheReq]]:
            return [None] * s._cfg_write_ports

        # cl_check: const_func
        def _make_fifo_push():
            result = [None] * s._cfg_resp_depth
            for i in range(s._cfg_resp_depth):
                result[i] = _RespEntry()
            return result

        # cl_check: const_func
        def _make_evict_push():
            result = [None] * s._cfg_evict_stage_cap
            for i in range(s._cfg_evict_stage_cap):
                result[i] = _NotifyEntry()
            return result

        # cl_check: const_func
        def _make_ack_push():
            result = [None] * s._cfg_ack_q_depth
            for i in range(s._cfg_ack_q_depth):
                result[i] = _AckEntry()
            return result

        # cl_check: const_func
        def _make_sbuf_absorb(
            line_addr, entry_idx, alloc, offset, size, data, ordered
        ):
            """Wrap _SbufAbsorb (R32: construct-local factory)."""
            return _SbufAbsorb(
                line_addr=line_addr,
                entry_idx=entry_idx,
                alloc=alloc,
                offset=offset,
                size=size,
                data=data,
                ordered=ordered,
            )

        # cl_check: const_func
        def _make_drain_op(entry_idx, merge_index, merge_way, line_data, line_mask):
            """Wrap _DrainOp (R32: construct-local factory)."""
            return _DrainOp(
                entry_idx=entry_idx,
                merge_index=merge_index,
                merge_way=merge_way,
                line_data=line_data,
                line_mask=line_mask,
            )

        # cl_check: const_func
        def _make_touches():
            result = [None] * (s._cfg_read_ports + s._cfg_write_ports)
            for i in range(s._cfg_read_ports + s._cfg_write_ports):
                result[i] = _TouchOp()
            return result

        # cl_check: const_func
        def _make_invals():
            result = [None] * 2  # dual cbo triggers (§3.6)
            for i in range(2):
                result[i] = _InvalOp()
            return result

        # ------------------------------------------------------------------
        # Payload factories (R32: the decorated blocks and the callee methods
        # may only call construct-local helpers, never imported constructors)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_probe_entry(valid, tag, index):
            """Wrap _ProbeEntry (R32: construct-local factory)."""
            return _ProbeEntry(valid=valid, tag=tag, index=index)

        # cl_check: const_func
        def _make_staged_refill(valid, line_addr, line_data):
            """Wrap _StagedRefill (R32: construct-local factory)."""
            return _StagedRefill(
                valid=valid, line_addr=line_addr, line_data=line_data
            )

        # cl_check: const_func
        def _make_l1d_pl2_load_req(
            phys_addr, size, idx, is_frag1, memory_type, want_refill, cflow_hint
        ):
            """Wrap L1DPL2LoadReq (R32: construct-local factory)."""
            return L1DPL2LoadReq(
                phys_addr=phys_addr,
                size=size,
                idx=idx,
                is_frag1=is_frag1,
                memory_type=memory_type,
                want_refill=want_refill,
                cflow_hint=cflow_hint,
            )

        # cl_check: const_func
        def _make_l1d_pl2_store_req(
            phys_addr,
            size,
            data,
            cbo_type,
            idx,
            is_frag1,
            memory_type,
            line_data=0,
            line_mask=0,
        ):
            """Wrap L1DPL2StoreReq (R32: construct-local factory).

            `line_data`/`line_mask` carry the §1.10 kind-1 drain write
            (masked cacheline write, ADR 0045); 0 on scalar beats.  No
            `want_refill` (§1.10 field list — removed with P3)."""
            return L1DPL2StoreReq(
                phys_addr=phys_addr,
                size=size,
                data=data,
                cbo_type=cbo_type,
                idx=idx,
                is_frag1=is_frag1,
                memory_type=memory_type,
                line_data=line_data,
                line_mask=line_mask,
            )

        # cl_check: const_func
        def _make_cache_ctrl_ack(tag):
            """Wrap CacheCtrlAck (R32: construct-local factory)."""
            return CacheCtrlAck(tag=tag)

        # cl_check: const_func
        def _make_evict_notify(line_addr):
            """Wrap EvictNotify (R32: construct-local factory)."""
            return EvictNotify(line_addr=line_addr)

        # cl_check: const_func
        def _make_va_probe_resp(tag, hit, data):
            """Wrap VAProbeResp (R32: construct-local factory)."""
            return VAProbeResp(tag=tag, hit=hit, data=data)

        # cl_check: const_func
        def _make_load_dcache_resp(idx, is_frag1, data, fault, cflow_hint):
            """Wrap LoadDCacheResp (R32: construct-local factory)."""
            return LoadDCacheResp(
                idx=idx,
                is_frag1=is_frag1,
                data=data,
                fault=fault,
                cflow_hint=cflow_hint,
            )

        # cl_check: const_func
        def _make_store_dcache_resp(idx, is_frag1, fault):
            """Wrap StoreDCacheResp (R32: construct-local factory)."""
            return StoreDCacheResp(idx=idx, is_frag1=is_frag1, fault=fault)

        # ------------------------------------------------------------------
        # State (§2) — mutated only in up_ff_commit (Layer 5)
        # ------------------------------------------------------------------
        s.state_tag_valid = _make_tag_valid()
        s.state_tag_tag = _make_tag_tag()
        s.state_data = _make_data()
        s._state_repl_bits = _make_repl_bits()

        s.state_sbuf = _make_sbuf()
        s.state_sbuf_stamp = 0  # next creation stamp (§3.9 (a))
        s.state_sbuf_sel = 0  # tree-PLRU bits (§3.9 (b) free/PLRU choice)

        s.state_fifo_data = _make_fifo()
        s.state_fifo_head = 0
        s.state_fifo_count = 0
        s.state_fifo_epoch = 0  # staging-generation counter (see _fifo_admit)

        s.state_evict_data = _make_evict_q()
        s.state_evict_head = 0
        s.state_evict_count = 0

        s.state_ack_data = _make_ack_q()
        s.state_ack_head = 0
        s.state_ack_count = 0

        # ------------------------------------------------------------------
        # Layer-1 pending buffers (§2.3/§2.4/§2.7) — written by recv only
        # ------------------------------------------------------------------
        s.pending_refill = None
        s.pending_probe_req = _make_probe_req_slots()
        s.pending_probe_pa = _make_probe_pa_slots()
        # ADR 0059 cancel leg: N_rd intake slots for probe cancellations
        # (consumed by up_once_classify — frees the track entry and stages
        # the synthesized hit=False abort).
        s.pending_probe_cancel = _make_probe_cancel_slots()
        s.pending_load_req = _make_load_slots()
        s.pending_store_req = _make_store_slots()
        s.pending_pl2_load_resp = None
        s.pending_pl2_store_resp = None
        s.pending_ctrl_cmd = None

        # ------------------------------------------------------------------
        # Next-state staging (§2) — each var written by exactly ONE
        # @update_once block (which resets it every tick) and only READ by
        # @update_ff (single-writer discipline R14b/R_VAR)
        # ------------------------------------------------------------------
        s.next_fifo_push = _make_fifo_push()
        s.next_fifo_push_count = 0
        s.next_fifo_push_epoch = 0  # epoch stamp of the staged pushes
        s.next_fifo_pop_count = 0
        s.next_evict_push = _make_evict_push()
        s.next_evict_push_count = 0
        s.next_evict_pop_count = 0
        s.next_ack_push = _make_ack_push()
        s.next_ack_push_count = 0
        s.next_ack_pop_count = 0
        s.next_sbuf_absorb = None  # staged absorb (§3.2 step 2b)
        s.next_sbuf_free = None  # staged drain free + local merge (§3.9 (b))
        s.next_sbuf_drop_idx = -1  # staged INVAL entry drop (§3.9 (c))
        s.next_sbuf_prio_idx = -1  # CLEAN/FLUSH drain-priority mark (§3.9 (c))
        s.next_store_beat = False  # scalar beat issued this tick (ch arbitration)
        s.next_refill_fresh_data = 0  # refill commit content, overlaid (P4)
        s.next_plru_touch = _make_touches()
        s.next_plru_touch_count = 0
        s.next_ctrl_inval = _make_invals()
        s.next_ctrl_inval_count = 0
        s.next_refill_suppress = False
        s.next_refill_target = None  # Phase A's copy of pending_refill (R5)
        s.next_refill_victim_way = 0  # staged victim (refresh way or PLRU)
        s.next_refill_evict_valid = False  # commit will drop a valid victim
        s.next_refill_evict_line_addr = 0  # victim line (captured pre-overwrite)
        s.next_refill_line_data = 0  # staged line after the P4 same-cycle merge

        # ==================================================================
        # Helper methods (pure combinational; no state mutation except the
        # explicitly staged next_* writers below)
        # ==================================================================

        def _line_addr_of(addr: int) -> int:
            return addr & ~(s._cfg_cache_line_width - 1)

        def _extract_index(addr: int) -> int:
            return (addr >> s._cfg_block_offset_width) & (
                (1 << s._cfg_index_width) - 1
            )

        def _extract_tag(addr: int) -> int:
            return addr >> (
                s._cfg_block_offset_width + s._cfg_index_width
            )

        def _line_addr_from(index: int, way: int) -> int:
            return (s.state_tag_tag[index][way] << (
                s._cfg_block_offset_width + s._cfg_index_width
            )) | (index << s._cfg_block_offset_width)

        def _byte_offset(addr: int) -> int:
            return addr & (s._cfg_cache_line_width - 1)

        def _extract_bytes(line: int, addr: int, size: int) -> int:
            """The `size` bytes at `addr`, right-justified, upper bits zero (§1.6)."""
            off = _byte_offset(addr)
            return (line >> (off * 8)) & (((1 << (size * 4)) - 1) * ((1 << (size * 4)) + 1))

        def _extract_word(line: int, addr: int) -> int:
            """The 64-bit word containing `addr` (§1.3 / §11.2 decision 3)."""
            off = _byte_offset(addr) & ~(s._cfg_data_width // 8 - 1)
            return (line >> (off * 8)) & (((1 << (s._cfg_data_width // 2)) - 1) * ((1 << (s._cfg_data_width // 2)) + 1))

        def _merge_bytes(line: int, addr: int, size: int, data: int) -> int:
            off = _byte_offset(addr)
            mask = (((1 << (size * 4)) - 1) * ((1 << (size * 4)) + 1)) << (off * 8)
            return (line & ~mask) | ((data << (off * 8)) & mask)

        def _store_effect(req):
            """(addr, size, data) of a store's data merge (§3.2 step 2c).

            cbo.zero block form (size == CacheBlkSize): zeroes the block
            CONTAINING phys_addr (base = phys_addr & ~(CacheBlkSize-1)),
            payload ignored (block size == line width here).  Scalar stores
            (and scalar ZERO) merge their own bytes at their own offset.
            """
            if (
                req.cbo_type == CboType.ZERO.value
                and req.size == s._cfg_cache_line_width
            ):
                return (_line_addr_of(req.phys_addr), req.size, 0)
            return (req.phys_addr, req.size, req.data)

        def _is_zero_block(req) -> bool:
            return (
                req.cbo_type == CboType.ZERO.value
                and req.size == s._cfg_cache_line_width
            )

        def _is_absorbable(req) -> bool:
            """Cacheable NONE/ZERO data store (§3.2 step 2b) — the only
            kind that enters the Sbuffer (P5: NC/IO never do)."""
            return (
                req.memory_type == MemoryType.CACHEABLE.value
                and req.cbo_type in (CboType.NONE.value, CboType.ZERO.value)
            )

        def _byte_mask_to_bits(mask: int) -> int:
            """Byte-valid mask (bit i = line byte i) -> data-bit mask."""
            bits = 0
            for i in range(s._cfg_cache_line_width):
                if (mask >> i) & 1:
                    bits |= 0xFF << (8 * i)
            return bits

        def _sbuf_cam(line_addr: int) -> int:
            """Live Sbuffer entry for the line (§3.9 (a) CAM) or -1."""
            for i in range(s._cfg_num_sbuf_lines):
                e = s.state_sbuf[i]
                if e.valid and e.line_addr == line_addr:
                    return i
            return -1

        def _sbuf_first_free() -> int:
            """A FREE entry to allocate (§3.9 (a): a live entry is never
            replaced)."""
            for i in range(s._cfg_num_sbuf_lines):
                if not s.state_sbuf[i].valid:
                    return i
            return -1

        def _sbuf_effective(idx: int):
            """(data, byte_mask) of entry `idx` with this tick's staged
            absorb merge applied — absorb-then-may-drain (§4.3 hazard (4):
            the Phase-B2 victim postdates the Phase-B absorb)."""
            e = s.state_sbuf[idx]
            data, mask = e.line_data, e.line_mask
            a = s.next_sbuf_absorb
            if a is not None and a.entry_idx == idx:
                data = _merge_bytes(data, a.offset, a.size, a.data)
                mask |= ((1 << a.size) - 1) << a.offset
            return data, mask

        def _sbuf_fresh(line_addr: int):
            """(data, bit_mask) of the freshest buffered bytes for the line
            (§3.9 (f)): the live entry, this tick's staged absorb, and the
            same-cycle intake store slot (P4 hazard (2) — same-cycle reads
            see the store's bytes regardless of block order).  Uncovered
            bits are zero — callers fill them from the arrays/staged/payload
            (buffer wins where masked)."""
            data = 0
            mask = 0
            for i in range(s._cfg_num_sbuf_lines):
                e = s.state_sbuf[i]
                if e.valid and e.line_addr == line_addr:
                    m = _byte_mask_to_bits(e.line_mask)
                    data = (data & ~m) | (e.line_data & m)
                    mask |= m
                    break  # one entry per line (CAM, §3.9 (a))
            a = s.next_sbuf_absorb
            if a is not None and a.line_addr == line_addr:
                # Absorbed this tick: its bytes are the entry's at the edge.
                m = (((1 << (a.size * 4)) - 1) * ((1 << (a.size * 4)) + 1)) << (a.offset * 8)
                data = (data & ~m) | ((a.data << (a.offset * 8)) & m)
                mask |= m
            # P3R (revision round 1): the intake arm is NOT conditioned
            # on the absorb arm.  Pre-classify a stale staged absorb
            # (already committed into the entry at the previous edge) and
            # a NEWER request in the intake slot can both be visible; the
            # intake is the fresher source and must win per lane.
            # Post-classify the two are mutually exclusive (the staged
            # absorb consumed the slot), so the composition is identical
            # in the common case.
            st = s.pending_store_req[0] if s._cfg_write_ports == 1 else None
            if st is not None and _is_absorbable(st) and (
                _line_addr_of(st.phys_addr) == line_addr
            ):
                ea, es, ed = _store_effect(st)
                off = _byte_offset(ea)
                m = (((1 << (es * 4)) - 1) * ((1 << (es * 4)) + 1)) << (off * 8)
                data = (data & ~m) | ((ed << (off * 8)) & m)
                mask |= m
            return data, mask

        def _sbuf_touch_bits(bits: int, idx: int) -> int:
            """Tree-PLRU bits with the tree pointed away from `idx`
            (§2.2 algorithm, Sbuffer-entries parameterization)."""
            node = 0
            for level in range(s._cfg_sbuf_levels):
                bit = (idx >> (s._cfg_sbuf_levels - 1 - level)) & 1
                bits &= ~(1 << node)
                bits |= (1 - bit) << node
                node = node * 2 + 1 + bit
            return bits

        def _sbuf_subtree_any(node: int, depth: int, drainable) -> bool:
            span = 1 << (s._cfg_sbuf_levels - depth)
            base = (node - ((1 << depth) - 1)) * span
            # Constant-bound scan (R_FV02/R23) with the leaf range inside.
            for i in range(s._cfg_num_sbuf_lines):
                if base <= i < base + span and drainable[i]:
                    return True
            return False

        def _sbuf_victim(drainable) -> int:
            """Free/PLRU drain victim among the drainable entries (§3.9 (b)
            — XiangShan LSQ §6.7 literal: PLRU picks the drain victim among
            the rows sendable to DCache).  Cross-line drain order is
            deliberately NOT program order (the D4 TSO relaxation)."""
            node = 0
            for d in range(s._cfg_sbuf_levels):
                bit = (s.state_sbuf_sel >> node) & 1
                pref = node * 2 + 1 + bit
                other = node * 2 + 2 - bit
                node = pref if _sbuf_subtree_any(pref, d + 1, drainable) else other
            return node - (s._cfg_num_sbuf_lines - 1)

        def _sbuf_oldest_clear() -> bool:
            """NC/IO gate (§3.9 (d)): no older live Sbuffer entry remains.
            Under the asserted N_wr=1 no entry can be created while the
            one-shot holds the intake slot, so "no older live entry" is
            exactly "no live entry"."""
            for i in range(s._cfg_num_sbuf_lines):
                if s.state_sbuf[i].valid:
                    return False
            return True

        def _stage_sbuf_absorb(req):
            """Stage the absorb (§3.2 step 2b / §3.9 (a)): byte-merge into
            the live CAM entry (later-wins in arrival order) or allocate a
            FREE entry.  R20: the store rdy() gates on a free entry."""
            line = _line_addr_of(req.phys_addr)
            ea, es, ed = _store_effect(req)  # ZERO block form normalized
            eidx = _sbuf_cam(line)
            alloc = eidx < 0
            if alloc:
                eidx = _sbuf_first_free()
                assert eidx >= 0, "Sbuffer absorb without a free entry"
            s.next_sbuf_absorb = _make_sbuf_absorb(
                line_addr=line,
                entry_idx=eidx,
                alloc=alloc,
                offset=_byte_offset(ea),
                size=es,
                data=ed,
                ordered=bool(req.barrier),
            )

        def _plru_walk(index: int) -> int:
            """Tree-PLRU victim way (§2.2 / ICache §3.7)."""
            node = 0
            for _ in range(s._cfg_assoc_levels):
                bit = (s._state_repl_bits[index] >> node) & 1
                node = node * 2 + 1 + bit
            return node - (s._cfg_assoc - 1)

        def _plru_touch_bits(bits: int, way: int) -> int:
            """Return the tree-PLRU replacement bits with the tree pointed
            away from `way` (§2.2).  Pure (PL2 `_plru_touch_bits` pattern):
            the single @update_ff commit site writes the returned value."""
            node = 0
            for level in range(s._cfg_assoc_levels):
                bit = (way >> (s._cfg_assoc_levels - 1 - level)) & 1
                bits &= ~(1 << node)
                bits |= (1 - bit) << node
                node = node * 2 + 1 + bit
            return bits

        def _lookup(addr: int):
            """(hit, src, way, line) — staged refill first (P4 §4.3 (4))."""
            la = _line_addr_of(addr)
            r = s.next_refill_target
            if r is not None and r.line_addr == la:
                return (
                    True,
                    _SRC_STAGED,
                    s.next_refill_victim_way,
                    s.next_refill_line_data,
                )
            index = _extract_index(addr)
            tg = _extract_tag(addr)
            # Parallel scan: OK for small N (8-way CAM tag compare, §4.4/§8)
            for way in range(s._cfg_assoc):
                if (
                    s.state_tag_valid[index][way]
                    and s.state_tag_tag[index][way] == tg
                ):
                    return (True, _SRC_ARRAY, way, s.state_data[index][way])
            return (False, _SRC_NONE, -1, 0)

        def _fifo_admit() -> bool:
            """Response-FIFO admission (§3.8): registered occupancy only.

            Contract (R7, 2026-11-02): the admission lookahead a peer sees
            through the Layer-1 `rdy()`s reflects REGISTERED occupancy —
            `state_fifo_count`, the count committed at the last edge.  Every
            intake `rdy()` that calls this is ordered BEFORE
            up_once_classify (`M(rdy) < U(up_once_classify)`), because the
            opposite order (staged pushes visible in the same tick's rdy)
            is a combinational loop in hardware: recv -> pending slot ->
            classify -> next_fifo_push_count -> rdy -> recv.

            Reserving for THIS tick's pushes is therefore the push site's
            job, not the lookahead's: `_fifo_push` re-checks the same
            predicate against the staged count and returns False when the
            entry does not fit, and every caller then KEEPS its `pending_*`
            slot and retries next cycle (I10: nothing is ever dropped).  The
            staged count still counts here inside the tick that staged it and
            between ticks (the epoch stamp matches), so a producer never
            over-reserves; only the mid-tick peer view is the registered one.
            """
            staged = s.next_fifo_push_count
            if s.next_fifo_push_epoch != s.state_fifo_epoch:
                staged = 0
            return s.state_fifo_count + staged < s._cfg_resp_depth

        def _fifo_push(
            chan: int,
            key: int,
            is_frag1: bool,
            data: int,
            hit: bool,
            fault: int,
            cflow_hint: int,
        ) -> bool:
            """Stage one response-FIFO push; False = no room (caller holds)."""
            if not _fifo_admit():
                return False
            e = s.next_fifo_push[s.next_fifo_push_count]
            e.chan = chan
            e.key = key
            e.is_frag1 = bool(is_frag1)
            e.data = data
            e.hit = bool(hit)
            e.fault = fault
            e.cflow_hint = cflow_hint
            s.next_fifo_push_count += 1
            # Not-lossy invariant: the admit re-check above bounds the staged
            # pushes by the committed count, so the staging array can never
            # overrun (a producer that cannot stage keeps its pending slot).
            assert s.next_fifo_push_count <= s._cfg_resp_depth
            return True

        def _stage_touch(index: int, way: int):
            i = s.next_plru_touch_count
            if i < len(s.next_plru_touch):
                s.next_plru_touch[i].index = index
                s.next_plru_touch[i].way = way
                s.next_plru_touch_count = i + 1

        def _overlay_payload(r: Optional[L1DPL2LoadResp]):
            """Freshest-view overlay of a miss-response payload (§3.5 step
            2; span echo — gap ruling 2026-11-08): map the payload's `size`
            right-justified bytes onto line bytes at `phys_addr mod 64` and
            overlay the live Sbuffer + intake bytes on exactly that span
            (buffer wins where masked; the payload fills the rest)."""
            off = _byte_offset(r.phys_addr)
            span = (((1 << (r.size * 4)) - 1) * ((1 << (r.size * 4)) + 1)) << (off * 8)
            fd, fm = _sbuf_fresh(_line_addr_of(r.phys_addr))
            use = fm & span
            payload_line = (r.data << (off * 8)) & span
            merged = (payload_line & ~use) | (fd & use)
            return (merged >> (off * 8)) & (((1 << (r.size * 4)) - 1) * ((1 << (r.size * 4)) + 1))

        def _stage_evict(line_addr: int):
            """Stage one evict_notify, deduped by line_addr (§3.7/I8).

            Bounded staging scan (cl_check): constant bound over the fixed
            _EVICT_STAGE_CAP-wide staging array with an occupancy guard —
            see module header.
            """
            for i in range(s._cfg_evict_stage_cap):
                if i >= s.next_evict_push_count:
                    break
                if s.next_evict_push[i].line_addr == line_addr:
                    return
            i = s.next_evict_push_count
            if i < s._cfg_evict_stage_cap:
                s.next_evict_push[i].line_addr = line_addr
                s.next_evict_push_count = i + 1

        def _cancel_evict(line_addr: int):
            """Drop a staged evict entry (suppressed refill commit, §3.4 (c)).

            Bounded staging scans (cl_check): constant bounds over the
            fixed staging array with occupancy guards — see module header.
            """
            for i in range(s._cfg_evict_stage_cap):
                if i >= s.next_evict_push_count:
                    break
                if s.next_evict_push[i].line_addr == line_addr:
                    for j in range(s._cfg_evict_stage_cap):
                        if j < i or j + 1 >= s.next_evict_push_count:
                            continue
                        s.next_evict_push[j].line_addr = (
                            s.next_evict_push[j + 1].line_addr
                        )
                    s.next_evict_push_count -= 1
                    return

        def _stage_inval(index: int, way: int, line_addr: int):
            i = s.next_ctrl_inval_count
            if i < len(s.next_ctrl_inval):
                e = s.next_ctrl_inval[i]
                e.index = index
                e.way = way
                e.line_addr = line_addr
                s.next_ctrl_inval_count = i + 1

        def _stage_ack(tag: int):
            i = s.next_ack_push_count
            if i < len(s.next_ack_push):
                s.next_ack_push[i].tag = tag
                s.next_ack_push_count = i + 1

        def _cbo_react(
            op: int,
            line_addr: int,
            ack: bool,
            ack_tag: int,
            victim_open: bool,
        ):
            """The dual-trigger local reaction table (§3.6).

            INVAL/FLUSH invalidate the named line if present and valid
            (+ evict_notify); CLEAN is a local no-op (never dirty, I1).
            A same-cycle staged refill of the line is suppressed (the cbo
            wins, §6.2 priority 1); a line that never landed departs
            nothing.  The CacheCtrl trigger completes with the ack; the
            store-channel trigger completes via lsq_dcache_store_resp.

            `victim_open` is the staged refill's evict-capture guard as
            computed by up_once_classify's refill bookkeeping (the
            next_refill_evict_valid capture, not yet cancelled).
            """
            r = s.next_refill_target
            staged_match = r is not None and r.line_addr == line_addr
            if staged_match:
                s.next_refill_suppress = True
                if victim_open:
                    # The suppressed commit evicts nothing — the victim stays.
                    _cancel_evict(s.next_refill_evict_line_addr)
            if op in (CboType.INVAL.value, CboType.FLUSH.value):
                index = _extract_index(line_addr)
                tg = _extract_tag(line_addr)
                for way in range(s._cfg_assoc):
                    if (
                        s.state_tag_valid[index][way]
                        and s.state_tag_tag[index][way] == tg
                    ):
                        _stage_inval(index, way, line_addr)
                        _stage_evict(line_addr)  # deduped (I8: one per line)
                        break
            # CLEAN: local no-op — L1D is never dirty (I1).
            if ack:
                _stage_ack(ack_tag)

        # Expose the address helpers for block tests (gray-box preloading).
        s._line_addr_of = _line_addr_of
        s._extract_index = _extract_index
        s._extract_tag = _extract_tag
        s._line_addr_from = _line_addr_from
        s._plru_walk = _plru_walk
        s._store_effect = _store_effect
        s._sbuf_fresh = _sbuf_fresh
        s._sbuf_cam = _sbuf_cam

        # ==================================================================
        # Layer 1: CalleeIfcCL methods (buffer-only; R19/R20)
        # ==================================================================

        def _load_pa_req_recv(msg: LoadToDCacheReq):
            # R1 (2026-11-01): any line-contained size 1..8 is accepted — the
            # 2-frag line split yields non-scalar pieces (e.g. lw@+61 -> 3+1).
            assert 1 <= msg.size <= 8  # §11.2 decision 8 (amended)
            assert _byte_offset(msg.paddr) + msg.size <= s._cfg_cache_line_width
            assert msg.memory_type in (
                MemoryType.CACHEABLE.value,
                MemoryType.NC.value,
                MemoryType.IO.value,
            )
            for i in range(s._cfg_read_ports):
                if s.pending_load_req[i] is None:
                    s.pending_load_req[i] = msg  # R14a: one writer
                    return
            raise AssertionError("load_pa_req recv without a free slot")

        def _load_pa_req_rdy():
            _free = False
            for x in s.pending_load_req:
                if x is None:
                    _free = True
                    break
            return _free and _fifo_admit()  # admission control (§3.8)

        def _store_pa_req_recv(msg: StoreToDCacheReq):
            # cbo.zero block form (size == CacheBlkSize) is line-contained by
            # construction (its base is line-aligned); other stores: R1
            # (2026-11-01) any line-contained size 1..8 (non-scalar split
            # pieces included).
            assert (1 <= msg.size <= 8) or _is_zero_block(msg)
            assert _is_zero_block(msg) or (
                _byte_offset(msg.phys_addr) + msg.size <= s._cfg_cache_line_width
            )
            assert msg.memory_type in (
                MemoryType.CACHEABLE.value,
                MemoryType.NC.value,
                MemoryType.IO.value,
            )
            assert msg.cbo_type in (
                CboType.NONE.value,
                CboType.INVAL.value,
                CboType.CLEAN.value,
                CboType.FLUSH.value,
                CboType.ZERO.value,
            )
            for i in range(s._cfg_write_ports):
                if s.pending_store_req[i] is None:
                    s.pending_store_req[i] = msg
                    return
            raise AssertionError("store_pa_req recv without a free slot")

        def _store_pa_req_rdy():
            _free = False
            for x in s.pending_store_req:
                if x is None:
                    _free = True
                    break
            return (
                _free
                and _fifo_admit()
                and _evict_room(2)  # a store cbo may depart one line
                and _sbuf_admit()  # §3.8: Sbuffer full => backpressure
            )

        def _sbuf_admit() -> bool:
            """Sbuffer-full backpressure (§3.8, ADR 0045): the store rdy()
            deasserts when no entry would be free for an arriving line —
            never a drop (I10).  The msg-less `rdy()` (R20) cannot see the
            arriving line, so the check is the conservative free-entry form
            of the spec's "no free entry and no mergeable entry".  Same-
            cycle reservations are the absorb site's job (one store slot,
            one absorb per tick)."""
            for e in s.state_sbuf:
                if not e.valid:
                    return True
            return False

        def _va_probe_req_recv(msg: VAProbeReq):
            # Phase A (§1.1): buffer {tag, index} in the req leg; the key
            # must be unique across in-flight probes.
            for i in range(s._cfg_read_ports):
                e = s.pending_probe_req[i]
                assert e is None or e.tag != msg.tag  # unique in-flight key
            for i in range(s._cfg_read_ports):
                if s.pending_probe_req[i] is None:
                    s.pending_probe_req[i] = _make_probe_entry(
                        valid=True,
                        tag=msg.tag,
                        index=_extract_index(msg.vaddr),
                    )
                    return
            raise AssertionError("va_probe_req recv without a free slot")

        def _va_probe_req_rdy():
            for x in s.pending_probe_req:
                if x is None:
                    return True
            return False

        def _va_probe_pa_recv(msg: VAProbePA):
            # Phase B (§1.2): buffered into its own intake leg; the key must
            # match an in-flight Phase A track (missing key = hard error).
            assert msg.memory_type in (
                MemoryType.CACHEABLE.value,
                MemoryType.NC.value,
                MemoryType.IO.value,
            )
            for i in range(s._cfg_read_ports):
                e = s.pending_probe_pa[i]
                if e is not None and e.tag == msg.tag:
                    raise AssertionError(
                        "VAProbePA without a matching in-flight VAProbeReq"
                    )
            for i in range(s._cfg_read_ports):
                e = s.pending_probe_req[i]
                if e is not None and e.tag == msg.tag:
                    for j in range(s._cfg_read_ports):
                        if s.pending_probe_pa[j] is None:
                            s.pending_probe_pa[j] = msg
                            return
                    raise AssertionError("va_probe_pa recv without a free slot")
            raise AssertionError(
                "VAProbePA without a matching in-flight VAProbeReq"
            )

        def _va_probe_pa_rdy():
            # Guards the pending_probe_pa intake slot AND the FIFO entry
            # the probe response will need (R20, §3.8).
            _free = False
            for x in s.pending_probe_pa:
                if x is None:
                    _free = True
                    break
            return _fifo_admit() and _free

        def _va_probe_cancel_recv(msg: VAProbeCancel):
            # ADR 0059 cancel leg: the producer cancels a parked probe
            # (fault / DTLB-miss recovery) — no PA leg will ever complete
            # it.  The key must match an in-flight Phase A track entry
            # (missing key = hard protocol error, like VAProbePA).  One
            # slot per read port (the producer's outstanding-probe cap
            # bounds same-cycle cancels by N_rd).
            for i in range(s._cfg_read_ports):
                e = s.pending_probe_cancel[i]
                if e is not None and e.tag == msg.tag:
                    raise AssertionError(
                        "duplicate VAProbeCancel for one probe key"
                    )
            for i in range(s._cfg_read_ports):
                e = s.pending_probe_req[i]
                if e is not None and e.tag == msg.tag:
                    for j in range(s._cfg_read_ports):
                        if s.pending_probe_cancel[j] is None:
                            s.pending_probe_cancel[j] = msg
                            return
                    raise AssertionError(
                        "va_probe_cancel recv without a free slot"
                    )
            raise AssertionError(
                "VAProbeCancel without a matching in-flight VAProbeReq"
            )

        def _va_probe_cancel_rdy():
            # Guards the cancel intake slot AND the FIFO entry the
            # synthesized abort response will need (R20, §3.8).
            _free = False
            for x in s.pending_probe_cancel:
                if x is None:
                    _free = True
                    break
            return _fifo_admit() and _free

        def _pl2_load_resp_recv(msg: L1DPL2LoadResp):
            s.pending_pl2_load_resp = msg

        def _pl2_load_resp_rdy():
            return s.pending_pl2_load_resp is None and _fifo_admit()

        def _pl2_store_resp_recv(msg: L1DPL2StoreResp):
            s.pending_pl2_store_resp = msg

        def _pl2_store_resp_rdy():
            return s.pending_pl2_store_resp is None and _fifo_admit()

        def _refill_push_recv(msg: PL2RefillPush):
            assert msg.line_addr & (s._cfg_cache_line_width - 1) == 0  # §1.12
            s.pending_refill = _make_staged_refill(
                valid=True,
                line_addr=msg.line_addr,
                line_data=msg.line_data,
            )

        def _refill_push_rdy():
            return s.pending_refill is None and _evict_room(1)

        def _ctrl_cmd_recv(msg: CacheCtrlCmd):
            assert msg.op in (
                CboType.INVAL.value,
                CboType.CLEAN.value,
                CboType.FLUSH.value,
            )  # NONE/ZERO invalid (§1.13)
            assert msg.line_addr & (s._cfg_cache_line_width - 1) == 0
            s.pending_ctrl_cmd = msg

        def _ctrl_cmd_rdy():
            return (
                s.pending_ctrl_cmd is None
                and _evict_room(3)
                and _ack_room()
            )

        def _evict_room(threshold: int) -> bool:
            """Evict-staging room for a potential departure (§3.7, I8).

            Thresholds 1/2/3 for the refill / store / cmd intakes make the
            three same-cycle acceptors collectively airtight: any passing
            subset sees at least as much room as the number of departures
            it can produce at the next commit edge (the +1 accounts for the
            notify the drain stages this cycle).
            """
            free = s._cfg_evict_q_depth - s.state_evict_count
            if s.state_evict_count > 0 and s.evict_notify.rdy():
                free += 1
            return free >= threshold

        def _ack_room() -> bool:
            free = s._cfg_ack_q_depth - s.state_ack_count
            if s.state_ack_count > 0 and s.cache_ctrl_ack.rdy():
                free += 1
            return free >= 1

        s.lsq_dcache_load_pa_req = CalleeIfcCL(
            method=_load_pa_req_recv,
            rdy=_load_pa_req_rdy,
            Type=LoadToDCacheReq,
        )
        s.lsq_dcache_store_pa_req = CalleeIfcCL(
            method=_store_pa_req_recv,
            rdy=_store_pa_req_rdy,
            Type=StoreToDCacheReq,
        )
        s.lsq_dcache_va_probe_req = CalleeIfcCL(
            method=_va_probe_req_recv,
            rdy=_va_probe_req_rdy,
            Type=VAProbeReq,
        )
        s.lsq_dcache_va_probe_pa = CalleeIfcCL(
            method=_va_probe_pa_recv,
            rdy=_va_probe_pa_rdy,
            Type=VAProbePA,
        )
        s.lsq_dcache_va_probe_cancel = CalleeIfcCL(
            method=_va_probe_cancel_recv,
            rdy=_va_probe_cancel_rdy,
            Type=VAProbeCancel,
        )
        s.l1d_pl2_load_resp = CalleeIfcCL(
            method=_pl2_load_resp_recv,
            rdy=_pl2_load_resp_rdy,
            Type=L1DPL2LoadResp,
        )
        s.l1d_pl2_store_resp = CalleeIfcCL(
            method=_pl2_store_resp_recv,
            rdy=_pl2_store_resp_rdy,
            Type=L1DPL2StoreResp,
        )
        s.pl2_refill_push = CalleeIfcCL(
            method=_refill_push_recv,
            rdy=_refill_push_rdy,
            Type=PL2RefillPush,
        )
        s.cache_ctrl_cmd = CalleeIfcCL(
            method=_ctrl_cmd_recv,
            rdy=_ctrl_cmd_rdy,
            Type=CacheCtrlCmd,
        )

        # CallerIfcCL (issued from @update_once only)
        s.lsq_dcache_va_probe_resp = CallerIfcCL(Type=VAProbeResp)
        s.lsq_dcache_load_resp = CallerIfcCL(Type=LoadDCacheResp)
        s.lsq_dcache_store_resp = CallerIfcCL(Type=StoreDCacheResp)
        s.l1d_pl2_load_req = CallerIfcCL(Type=L1DPL2LoadReq)
        s.l1d_pl2_store_req = CallerIfcCL(Type=L1DPL2StoreReq)
        s.cache_ctrl_ack = CallerIfcCL(Type=CacheCtrlAck)
        s.evict_notify = CallerIfcCL(Type=EvictNotify)

        # Status output (§1.17): 1 iff no Sbuffer entry is live (absorbed-
        # but-undrained stores exist <=> 0).  The ADR 0045 fence-gate term
        # (P1 durability): feeds the parent's has_stores_to_wb aggregation
        # (PSQ §3.5 ADR-0045 amendment) across the TB boundary.  Driven by
        # up_once_sbuf_status below (combinational @update_once wire, not a
        # method call — it must not close a scheduling loop, §1.17).
        s.sbuf_empty = OutPort(Bits1)

        # ==================================================================
        # Layer 2-4: @update_once blocks (Phase A -> B -> C, §4.3)
        # ==================================================================

        @update_once
        def up_once_stage_refill():
            """Phase A (§3.4): refill staging — ordered BEFORE classification.

            (a) allocate-vs-refresh: a matching valid way refreshes (no
                eviction); otherwise the PLRU victim is chosen and any valid
                victim is captured (next_refill_evict_line_addr before the
                overwrite).  The victim's evict_notify and the (c) same-cycle
                cbo suppression are staged by up_once_classify, the single
                writer of next_evict_push / next_refill_suppress.
            (b) SUPERSEDED by the Sbuffer overlay (ADR 0045, §3.4 (b)): the
                staged line stays raw; the freshest-view overlay at the
                commit (Phase B2) and on every read path (§3.9 (f)) provides
                the same-cycle store visibility.

            R5 (2026-11-02): this block is pending_refill's last consumer, so
            it consumes the entry into next_refill_target and clears the
            Layer-1 slot itself.  pending_refill therefore never carries a
            value across a clock edge: the commit reads the staged copy, and
            a push that lands after Phase A is staged (and committed) one
            cycle later instead of being committed with stale staging.
            """
            r = s.pending_refill
            s.pending_refill = None  # last consumer clears (§2.3, R5)
            s.next_refill_target = None
            s.next_refill_victim_way = 0
            s.next_refill_evict_valid = False
            s.next_refill_evict_line_addr = 0
            s.next_refill_line_data = 0
            if r is None or not r.valid:
                return
            s.next_refill_target = r
            index = _extract_index(r.line_addr)
            tg = _extract_tag(r.line_addr)
            match = -1
            # Parallel scan: OK for small N (8-way CAM tag compare)
            for way in range(s._cfg_assoc):
                if (
                    s.state_tag_valid[index][way]
                    and s.state_tag_tag[index][way] == tg
                ):
                    match = way
                    break
            if match >= 0:
                # Refresh: data overwrite + PLRU touch, no eviction (§3.4).
                s.next_refill_victim_way = match
            else:
                way = _plru_walk(index)
                s.next_refill_victim_way = way
                if s.state_tag_valid[index][way]:
                    s.next_refill_evict_valid = True
                    s.next_refill_evict_line_addr = _line_addr_from(
                        index, way
                    )
            s.next_refill_line_data = r.line_data  # raw; overlay at commit (P4)

        @update_once
        def up_once_classify():
            """Phase B (§3.1–§3.3/§3.5/§3.6): classification, forwarding,
            FIFO staging, response relay, cbo reactions.

            Producer order when the FIFO is tight is fixed: load slots,
            the store slot, probe track, PL2 relays.  A producer whose
            response cannot be staged keeps its pending slot and retries
            next cycle (I10: nothing is ever dropped).
            """
            # Per-tick staging reset — this block is the single writer of
            # each of these next_* buffers (R14b/R_VAR).
            s.next_fifo_push_count = 0
            s.next_fifo_push_epoch = s.state_fifo_epoch
            s.next_evict_push_count = 0
            s.next_ack_push_count = 0
            s.next_sbuf_absorb = None
            s.next_sbuf_drop_idx = -1
            s.next_sbuf_prio_idx = -1
            s.next_store_beat = False
            s.next_plru_touch_count = 0
            s.next_ctrl_inval_count = 0
            s.next_refill_suppress = False

            # ---- Phase A (a)/(c) staged-refill bookkeeping (§3.4) ----
            # Stage the refill victim's evict_notify and apply the
            # same-cycle cbo suppression (either trigger naming the staged
            # line: the cbo wins, §6.2 priority 1).  Ordered exactly as the
            # old Phase A (a)/(c) did: victim add first, (c) cancel second,
            # before any _cbo_react add/cancel below.
            r = s.next_refill_target
            victim_open = False
            victim_line = 0
            if r is not None:
                if s.next_refill_evict_valid:
                    victim_line = s.next_refill_evict_line_addr
                    _stage_evict(victim_line)  # cancelled on suppression
                    victim_open = True
                la = r.line_addr
                st = s.pending_store_req[0] if s._cfg_write_ports == 1 else None
                cmd = s.pending_ctrl_cmd
                if (
                    st is not None
                    and st.cbo_type in (CboType.INVAL.value, CboType.FLUSH.value)
                    and _line_addr_of(st.phys_addr) == la
                ) or (
                    cmd is not None
                    and cmd.op in (CboType.INVAL.value, CboType.FLUSH.value)
                    and cmd.line_addr == la
                ):
                    s.next_refill_suppress = True
                    if victim_open:
                        _cancel_evict(victim_line)  # suppressed commit evicts
                        victim_open = False

            # ---- load classification (§3.1) ----
            for i in range(s._cfg_read_ports):
                req = s.pending_load_req[i]
                if req is None:
                    continue
                if req.memory_type != MemoryType.CACHEABLE.value:
                    # NC/IO (P5/I6): no array access, want_refill forced False.
                    if s.l1d_pl2_load_req.rdy():
                        s.l1d_pl2_load_req(
                            _make_l1d_pl2_load_req(
                                phys_addr=req.paddr,
                                size=req.size,
                                idx=req.idx,
                                is_frag1=req.is_frag1,
                                memory_type=req.memory_type,
                                want_refill=False,
                                cflow_hint=req.cflow_hint,
                            )
                        )
                        s.pending_load_req[i] = None
                    continue
                hit, src, way, line = _lookup(req.paddr)
                # Freshest view (§3.9 (f)): arrays/staged overlaid with the
                # line's buffered bytes.  Hit rule: arrays/staged hit OR the
                # buffer covers the whole queried size-byte span.
                fd, fm = _sbuf_fresh(_line_addr_of(req.paddr))
                off = _byte_offset(req.paddr)
                span = (((1 << (req.size * 4)) - 1) * ((1 << (req.size * 4)) + 1)) << (off * 8)
                if hit or (fm & span) == span:
                    base = line if hit else 0
                    fresh = (base & ~fm) | (fd & fm)
                    if _fifo_push(
                        _CHAN_LOAD,
                        req.idx,
                        req.is_frag1,
                        _extract_bytes(fresh, req.paddr, req.size),
                        False,
                        0,  # I7: hit => fault 0
                        req.cflow_hint,  # G-41 stamped from the request
                    ):
                        if src == _SRC_ARRAY:
                            _stage_touch(_extract_index(req.paddr), way)
                        s.pending_load_req[i] = None
                elif s.l1d_pl2_load_req.rdy():
                    # Miss (P2/I4): forward, no allocation, no array write.
                    s.l1d_pl2_load_req(
                        _make_l1d_pl2_load_req(
                            phys_addr=req.paddr,
                            size=req.size,
                            idx=req.idx,
                            is_frag1=req.is_frag1,
                            memory_type=req.memory_type,
                            want_refill=True,
                            cflow_hint=req.cflow_hint,
                        )
                    )
                    s.pending_load_req[i] = None

            # ---- store classification (§3.2 — Sbuffer absorb, P1) ----
            st = s.pending_store_req[0] if s._cfg_write_ports == 1 else None
            if st is not None:
                if st.memory_type != MemoryType.CACHEABLE.value:
                    # NC/IO (§3.2 step 2a, §3.9 (d)/(e)): never buffered;
                    # the one-shot beat issues only after every older live
                    # entry has drained (device-visible order).
                    if _sbuf_oldest_clear() and s.l1d_pl2_store_req.rdy():
                        s.l1d_pl2_store_req(
                            _make_l1d_pl2_store_req(
                                phys_addr=st.phys_addr,
                                size=st.size,
                                data=st.data,
                                cbo_type=st.cbo_type,
                                idx=st.idx,
                                is_frag1=st.is_frag1,
                                memory_type=st.memory_type,
                            )
                        )
                        s.next_store_beat = True
                        s.pending_store_req[0] = None
                elif st.cbo_type in (
                    CboType.INVAL.value,
                    CboType.CLEAN.value,
                    CboType.FLUSH.value,
                ):
                    # Store-channel cbo (§3.2 step 2c): Sbuffer
                    # pre-reaction (P8) THEN the scalar maintenance beat
                    # (§1.10 kind 2); completion via the §3.5 relay — NOT
                    # absorb-completed (I7: fault = the PL2 fault).
                    line = _line_addr_of(st.phys_addr)
                    eidx = _sbuf_cam(line)
                    if st.cbo_type == CboType.INVAL.value:
                        # INVAL: drop the line's entry (Zicbom-legal
                        # discard), then the local reaction (§3.6 table).
                        if s.l1d_pl2_store_req.rdy():
                            if eidx >= 0:
                                s.next_sbuf_drop_idx = eidx
                            _cbo_react(
                                st.cbo_type,
                                line,
                                ack=False,
                                ack_tag=0,
                                victim_open=victim_open,
                            )
                            s.l1d_pl2_store_req(
                                _make_l1d_pl2_store_req(
                                    phys_addr=st.phys_addr,
                                    size=st.size,
                                    data=st.data,
                                    cbo_type=st.cbo_type,
                                    idx=st.idx,
                                    is_frag1=st.is_frag1,
                                    memory_type=st.memory_type,
                                )
                            )
                            s.next_store_beat = True
                            s.pending_store_req[0] = None
                    else:
                        # CLEAN/FLUSH: drain the line's entry FIRST (§3.9
                        # (c) — the buffered bytes must survive the
                        # writeback), then the local reaction + beat.
                        if eidx >= 0:
                            s.next_sbuf_prio_idx = eidx  # hold the slot
                        elif s.l1d_pl2_store_req.rdy():
                            _cbo_react(
                                st.cbo_type,
                                line,
                                ack=False,
                                ack_tag=0,
                                victim_open=victim_open,
                            )
                            s.l1d_pl2_store_req(
                                _make_l1d_pl2_store_req(
                                    phys_addr=st.phys_addr,
                                    size=st.size,
                                    data=st.data,
                                    cbo_type=st.cbo_type,
                                    idx=st.idx,
                                    is_frag1=st.is_frag1,
                                    memory_type=st.memory_type,
                                )
                            )
                            s.next_store_beat = True
                            s.pending_store_req[0] = None
                else:
                    # NONE/ZERO data store: absorb + absorb-completion
                    # (§3.2 step 2b, P1).  No array write (I5), no PL2
                    # traffic, no plru_touch at absorb; the completion
                    # certifies absorption + program-order merge only.
                    if _fifo_push(
                        _CHAN_STORE, st.idx, st.is_frag1, 0, False, 0, 0
                    ):
                        _stage_sbuf_absorb(st)
                        s.pending_store_req[0] = None

            # ---- two-phase VIPT probe (§3.3, P6) ----
            # The two intake legs (pending_probe_req / pending_probe_pa)
            # merge here on the tag key; both clear together (I10).
            for i in range(s._cfg_read_ports):
                e = s.pending_probe_req[i]
                if e is None:
                    continue
                pa_j = -1
                for j in range(s._cfg_read_ports):
                    cand = s.pending_probe_pa[j]
                    if cand is not None and cand.tag == e.tag:
                        pa_j = j
                        break
                if pa_j < 0:
                    continue
                pa = s.pending_probe_pa[pa_j]
                hit = False
                data = 0
                # The PA leg's memory_type is the meaningful one (B5);
                # NC/IO can never hit (I6/P5).
                if pa.memory_type == MemoryType.CACHEABLE.value:
                    a_hit, _src, _way, line = _lookup(pa.paddr)
                    # §3.9 (f) hit rule: arrays/staged hit OR the buffer
                    # covers the whole 64-bit word; extract the freshest
                    # view (arrays/staged overlaid with buffered bytes).
                    fd, fm = _sbuf_fresh(_line_addr_of(pa.paddr))
                    woff = _byte_offset(pa.paddr) & ~(
                        s._cfg_data_width // 8 - 1
                    )
                    span = (((1 << (s._cfg_data_width // 2)) - 1) * ((1 << (s._cfg_data_width // 2)) + 1)) << (woff * 8)
                    if a_hit or (fm & span) == span:
                        base = line if a_hit else 0
                        fresh = (base & ~fm) | (fd & fm)
                        hit = True
                        data = _extract_word(fresh, pa.paddr)
                if _fifo_push(_CHAN_PROBE, e.tag, False, data, hit, 0, 0):
                    s.pending_probe_req[i] = None
                    s.pending_probe_pa[pa_j] = None
                # Probe hits do not touch PLRU (§11.2 decision 2).

            # ---- probe cancellation (ADR 0059 cancel leg) ----
            # A cancelled probe (translation fault / DTLB-miss recovery)
            # frees its parked track entry and completes with a synthesized
            # hit=False abort through the response FIFO (§3.3 abort
            # semantics — exactly one response per accepted probe, in
            # order per probe).  Never dropped: on FIFO push failure the
            # intake slot and the track entry are kept and retried next
            # cycle.  Ordered after the merge loop so a double completion
            # (PA + cancel for one key — a protocol violation) raises
            # here instead of parking a PA slot forever.
            for j in range(s._cfg_read_ports):
                cc = s.pending_probe_cancel[j]
                if cc is None:
                    continue
                idx = -1
                for i in range(s._cfg_read_ports):
                    e = s.pending_probe_req[i]
                    if e is not None and e.tag == cc.tag:
                        idx = i
                        break
                if idx < 0:
                    raise AssertionError(
                        "VAProbeCancel without a matching in-flight VAProbeReq"
                    )
                if _fifo_push(_CHAN_PROBE, cc.tag, False, 0, False, 0, 0):
                    s.pending_probe_req[idx] = None
                    s.pending_probe_cancel[j] = None

            # ---- PL2 response relay (§3.5; fault verbatim, I7) ----
            r = s.pending_pl2_load_resp
            if r is not None and _fifo_push(
                _CHAN_LOAD,
                r.idx,
                r.is_frag1,
                _overlay_payload(r),  # §3.5 step 2: freshest view over the
                # echoed span (span echo — G-span ruling 2026-11-08)
                False,
                r.fault,
                r.cflow_hint,
            ):
                s.pending_pl2_load_resp = None
            r = s.pending_pl2_store_resp
            if r is not None and _fifo_push(
                _CHAN_STORE, r.idx, r.is_frag1, 0, False, r.fault, 0
            ):
                s.pending_pl2_store_resp = None

            # ---- CacheCtrl cbo reaction (§3.6 dual trigger) ----
            # Same Sbuffer pre-reaction as the store-channel trigger (P8):
            # INVAL drops the line's entry first; CLEAN/FLUSH drain it
            # first (§3.9 (c)) — the ack fires after the reaction.
            cmd = s.pending_ctrl_cmd
            if cmd is not None:
                line = cmd.line_addr
                eidx = _sbuf_cam(line)
                if cmd.op == CboType.INVAL.value:
                    if eidx >= 0:
                        s.next_sbuf_drop_idx = eidx  # drop (P8), no writeback
                    _cbo_react(
                        cmd.op,
                        line,
                        ack=True,
                        ack_tag=cmd.tag,
                        victim_open=victim_open,
                    )
                    s.pending_ctrl_cmd = None
                elif eidx >= 0:
                    s.next_sbuf_prio_idx = eidx  # drain-first; hold the cmd
                else:
                    _cbo_react(
                        cmd.op,
                        line,
                        ack=True,
                        ack_tag=cmd.tag,
                        victim_open=victim_open,
                    )
                    s.pending_ctrl_cmd = None

        @update_once
        def up_once_sbuf_drain():
            """Phase B2 (§3.9 (b), §4.3): one fire-and-forget drain write.

            Victim = free/PLRU among the drainable entries (§3.9 (b);
            ORDERED only when oldest, §3.9 (d); the CLEAN/FLUSH
            drain-priority mark first, §3.9 (c)).  The entry frees at the
            PL2 rdy() accept + the local merge commit; the local merge
            writes the entry's masked bytes into the line only if it is
            valid in the arrays (I5 — never allocates)."""
            s.next_sbuf_free = None
            s.next_refill_fresh_data = 0

            # Refill commit content = the freshest view (P4: every
            # array-write commit commits arrays/staged content overlaid
            # with the line's buffered bytes — a stale fill can never
            # clobber them).
            r = s.next_refill_target
            if r is not None:
                fd, fm = _sbuf_fresh(r.line_addr)
                s.next_refill_fresh_data = (r.line_data & ~fm) | (fd & fm)

            # Drainable set (§3.9 (b)/(d)): non-ORDERED, or ORDERED and the
            # oldest live entry (creation stamp).
            oldest = -1
            for i in range(s._cfg_num_sbuf_lines):
                e = s.state_sbuf[i]
                if e.valid and (oldest < 0 or e.stamp < s.state_sbuf[oldest].stamp):
                    oldest = i
            drainable = [False] * s._cfg_num_sbuf_lines
            any_drainable = False
            for i in range(s._cfg_num_sbuf_lines):
                e = s.state_sbuf[i]
                # The INVAL-dropped entry never drains (§3.9 (c): no
                # writeback of dropped bytes) — excluded this tick.
                if (
                    e.valid
                    and i != s.next_sbuf_drop_idx
                    and (not e.ordered or i == oldest)
                ):
                    drainable[i] = True
                    any_drainable = True
            # One store-channel beat per cycle: a Phase-B scalar beat owns
            # the channel this tick (§1.10 — 1 accept/cycle at PL2).
            if (
                not any_drainable
                or s.next_store_beat
                or not s.l1d_pl2_store_req.rdy()
            ):
                return
            idx = s.next_sbuf_prio_idx  # §3.9 (c): drain-priority first
            if idx < 0 or not drainable[idx]:
                idx = _sbuf_victim(drainable)
            if idx < 0:
                return
            e = s.state_sbuf[idx]
            data, mask = _sbuf_effective(idx)  # absorb-then-may-drain (§4.3)
            s.l1d_pl2_store_req(
                _make_l1d_pl2_store_req(
                    phys_addr=e.line_addr,
                    size=s._cfg_cache_line_width,
                    data=0,
                    cbo_type=CboType.NONE.value,
                    idx=0,
                    is_frag1=False,
                    memory_type=MemoryType.CACHEABLE.value,
                    line_data=data,
                    line_mask=mask,
                )
            )
            index = _extract_index(e.line_addr)
            tg = _extract_tag(e.line_addr)
            mi, mw = -1, -1
            # Parallel scan: OK for small N (8-way CAM tag compare)
            for way in range(s._cfg_assoc):
                if (
                    s.state_tag_valid[index][way]
                    and s.state_tag_tag[index][way] == tg
                ):
                    mi, mw = index, way
                    break
            s.next_sbuf_free = _make_drain_op(idx, mi, mw, data, mask)

        @update_once
        def up_once_drain():
            """Phase C (§2.5/§2.6): response-FIFO drain + notifications.

            FIFO delivery is a strict-prefix drain (per-channel order is
            FIFO order and the cross-channel order is not architecturally
            visible, §2.5): up to D_resp entries per cycle with at most one
            STORE and one PROBE entry, each call rdy()-guarded.
            """
            s.next_ack_pop_count = 0
            s.next_evict_pop_count = 0
            s.next_fifo_pop_count = 0

            if s.state_ack_count > 0 and s.cache_ctrl_ack.rdy():
                s.cache_ctrl_ack(
                    _make_cache_ctrl_ack(s.state_ack_data[s.state_ack_head].tag)
                )
                s.next_ack_pop_count = 1

            if s.state_evict_count > 0 and s.evict_notify.rdy():
                s.evict_notify(
                    _make_evict_notify(
                        line_addr=s.state_evict_data[s.state_evict_head].line_addr
                    )
                )
                s.next_evict_pop_count = 1

            delivered = 0
            n_store = 0
            n_probe = 0
            # Bounded parallel scan (cl_check): constant bound with an
            # occupancy guard — see module header.
            for k in range(s._cfg_resp_depth):
                if k >= s.state_fifo_count:
                    break
                e = s.state_fifo_data[
                    (s.state_fifo_head + k) % s._cfg_resp_depth
                ]
                if e.chan == _CHAN_PROBE:
                    if n_probe >= 1:
                        break
                    if not s.lsq_dcache_va_probe_resp.rdy():
                        break
                    s.lsq_dcache_va_probe_resp(
                        _make_va_probe_resp(tag=e.key, hit=e.hit, data=e.data)
                    )
                    n_probe += 1
                elif e.chan == _CHAN_LOAD:
                    if not s.lsq_dcache_load_resp.rdy():
                        break
                    s.lsq_dcache_load_resp(
                        _make_load_dcache_resp(
                            idx=e.key,
                            is_frag1=e.is_frag1,
                            data=e.data,
                            fault=e.fault,
                            cflow_hint=e.cflow_hint,
                        )
                    )
                else:
                    if n_store >= 1:
                        break
                    if not s.lsq_dcache_store_resp.rdy():
                        break
                    s.lsq_dcache_store_resp(
                        _make_store_dcache_resp(
                            idx=e.key, is_frag1=e.is_frag1, fault=e.fault
                        )
                    )
                    n_store += 1
                delivered += 1
            s.next_fifo_pop_count = delivered

        # Expose blocks for testbench scheduling constraints (§4.1).
        s.up_once_stage_refill = up_once_stage_refill
        s.up_once_classify = up_once_classify
        s.up_once_sbuf_drain = up_once_sbuf_drain
        s.up_once_drain = up_once_drain

        @update_once
        def up_once_sbuf_status():
            """§1.17 sbuf_empty status output (combinational).

            1 iff state_sbuf holds no live entry; a staged absorb counts as
            absorbed (P1: the accept IS the absorb — its entry commits at
            the next edge), exactly the old observation-method semantics.
            Ordered after up_once_classify (the single writer of
            next_sbuf_absorb, R14b) so the staged absorb is visible in the
            same cycle it is staged.  The consumer is the parent-level
            has_stores_to_wb aggregation (PSQ §3.5 ADR-0045 amendment).
            """
            empty = 1
            for i in range(s._cfg_num_sbuf_lines):
                if s.state_sbuf[i].valid:
                    empty = 0
            if s.next_sbuf_absorb is not None:
                empty = 0
            s.sbuf_empty @= empty

        s.up_once_sbuf_status = up_once_sbuf_status

        # ==================================================================
        # Layer 5: @update_ff — the sole state mutator (R14/R16/R18)
        # ==================================================================

        @update_ff
        def up_ff_commit():
            if s.reset:
                # §6.3 reset table: every state_/pending_/next_ assigned.
                s.state_tag_valid = _make_tag_valid()
                s.state_tag_tag = _make_tag_tag()
                s.state_data = _make_data()
                s._state_repl_bits = _make_repl_bits()
                s.state_sbuf = _make_sbuf()
                s.state_sbuf_stamp = 0
                s.state_sbuf_sel = 0
                s.state_fifo_data = _make_fifo()
                s.state_fifo_head = 0
                s.state_fifo_count = 0
                s.state_fifo_epoch = 0
                s.state_evict_data = _make_evict_q()
                s.state_evict_head = 0
                s.state_evict_count = 0
                s.state_ack_data = _make_ack_q()
                s.state_ack_head = 0
                s.state_ack_count = 0

                s.pending_refill = None
                s.pending_probe_req = _make_probe_req_slots()
                s.pending_probe_pa = _make_probe_pa_slots()
                s.pending_probe_cancel = _make_probe_cancel_slots()
                s.pending_load_req = _make_load_slots()
                s.pending_store_req = _make_store_slots()
                s.pending_pl2_load_resp = None
                s.pending_pl2_store_resp = None
                s.pending_ctrl_cmd = None

                s.next_fifo_push = _make_fifo_push()
                s.next_fifo_push_count = 0
                s.next_fifo_push_epoch = 0
                s.next_fifo_pop_count = 0
                s.next_evict_push = _make_evict_push()
                s.next_evict_push_count = 0
                s.next_evict_pop_count = 0
                s.next_ack_push = _make_ack_push()
                s.next_ack_push_count = 0
                s.next_ack_pop_count = 0
                s.next_sbuf_absorb = None
                s.next_sbuf_free = None
                s.next_sbuf_drop_idx = -1
                s.next_sbuf_prio_idx = -1
                s.next_store_beat = False
                s.next_refill_fresh_data = 0
                s.next_plru_touch = _make_touches()
                s.next_plru_touch_count = 0
                s.next_ctrl_inval = _make_invals()
                s.next_ctrl_inval_count = 0
                s.next_refill_suppress = False
                s.next_refill_target = None
                s.next_refill_victim_way = 0
                s.next_refill_evict_valid = False
                s.next_refill_evict_line_addr = 0
                s.next_refill_line_data = 0
            else:
                # 1. Response FIFO: pops first, then staged pushes (§2.5).
                if s.next_fifo_pop_count > 0:
                    s.state_fifo_head = (
                        s.state_fifo_head + s.next_fifo_pop_count
                    ) % s._cfg_resp_depth
                    s.state_fifo_count -= s.next_fifo_pop_count
                # Bounded staging scans (cl_check): constant bounds with
                # occupancy guards — see module header.
                for i in range(s._cfg_resp_depth):
                    if i >= s.next_fifo_push_count:
                        break
                    src_e = s.next_fifo_push[i]
                    dst = s.state_fifo_data[
                        (s.state_fifo_head + s.state_fifo_count)
                        % s._cfg_resp_depth
                    ]
                    dst.chan = src_e.chan
                    dst.key = src_e.key
                    dst.is_frag1 = src_e.is_frag1
                    dst.data = src_e.data
                    dst.hit = src_e.hit
                    dst.fault = src_e.fault
                    dst.cflow_hint = src_e.cflow_hint
                    s.state_fifo_count += 1
                assert s.state_fifo_count <= s._cfg_resp_depth

                # 2. Notification queues: pops then staged pushes (§2.6).
                if s.next_evict_pop_count > 0:
                    s.state_evict_head = (
                        s.state_evict_head + s.next_evict_pop_count
                    ) % s._cfg_evict_q_depth
                    s.state_evict_count -= s.next_evict_pop_count
                for i in range(s._cfg_evict_stage_cap):
                    if i >= s.next_evict_push_count:
                        break
                    dst = s.state_evict_data[
                        (s.state_evict_head + s.state_evict_count)
                        % s._cfg_evict_q_depth
                    ]
                    dst.line_addr = s.next_evict_push[i].line_addr
                    s.state_evict_count += 1
                assert s.state_evict_count <= s._cfg_evict_q_depth

                if s.next_ack_pop_count > 0:
                    s.state_ack_head = (
                        s.state_ack_head + s.next_ack_pop_count
                    ) % s._cfg_ack_q_depth
                    s.state_ack_count -= s.next_ack_pop_count
                for i in range(s._cfg_ack_q_depth):
                    if i >= s.next_ack_push_count:
                        break
                    dst = s.state_ack_data[
                        (s.state_ack_head + s.state_ack_count)
                        % s._cfg_ack_q_depth
                    ]
                    dst.tag = s.next_ack_push[i].tag
                    s.state_ack_count += 1
                assert s.state_ack_count <= s._cfg_ack_q_depth

                # 3. cbo invalidations commit before the refill commit so a
                #    refill victim way survives the edge (§6.2 priority 1).
                for i in range(2):
                    if i >= s.next_ctrl_inval_count:
                        break
                    e = s.next_ctrl_inval[i]
                    s.state_tag_valid[e.index][e.way] = False

                # 4. Sbuffer commit (§4.3 step 4): absorb merges/allocation
                #    first, then the INVAL drop (§3.9 (c)) and the drain
                #    free + local masked merge (§3.9 (b)).  A same-cycle
                #    absorb into a draining entry lands before its free
                #    (absorb-then-may-drain — the bytes already rode the
                #    fire-and-forget drain write and the local merge).  A
                #    drain merge into a victim way dies with the victim at
                #    step 6 — its bytes already rode the beat.
                a = s.next_sbuf_absorb
                if a is not None:
                    e = s.state_sbuf[a.entry_idx]
                    if a.alloc:
                        e.valid = True
                        e.line_addr = a.line_addr
                        e.line_data = 0
                        e.line_mask = 0
                        e.ordered = a.ordered
                        e.stamp = s.state_sbuf_stamp
                        s.state_sbuf_stamp += 1
                    e.line_data = _merge_bytes(
                        e.line_data, a.offset, a.size, a.data
                    )
                    e.line_mask |= ((1 << a.size) - 1) << a.offset
                    e.ordered = e.ordered or a.ordered
                    s.state_sbuf_sel = _sbuf_touch_bits(
                        s.state_sbuf_sel, a.entry_idx
                    )
                if s.next_sbuf_drop_idx >= 0:
                    s.state_sbuf[s.next_sbuf_drop_idx].valid = False
                d = s.next_sbuf_free
                if d is not None:
                    s.state_sbuf[d.entry_idx].valid = False
                    if (
                        d.merge_index >= 0
                        and s.state_tag_valid[d.merge_index][d.merge_way]
                    ):
                        bits = _byte_mask_to_bits(d.line_mask)
                        i, w = d.merge_index, d.merge_way
                        s.state_data[i][w] = (
                            s.state_data[i][w] & ~bits
                        ) | (d.line_data & bits)

                # 5. Staged PLRU touches (load PA hits, §2.2).
                for i in range(s._cfg_read_ports + s._cfg_write_ports):
                    if i >= s.next_plru_touch_count:
                        break
                    t = s.next_plru_touch[i]
                    s._state_repl_bits[t.index] = _plru_touch_bits(
                        s._state_repl_bits[t.index], t.way
                    )

                # 6. Refill commit (§3.4) — a tag/data array write site
                #    besides the drain merge (I3/I5).  Reads Phase A's
                #    staged copy (R5) and commits the freshest view: the
                #    staged line overlaid with the line's buffered bytes
                #    (P4 — computed by Phase B2, a stale fill can never
                #    clobber them).
                r = s.next_refill_target
                if r is not None and not s.next_refill_suppress:
                    index = _extract_index(r.line_addr)
                    way = s.next_refill_victim_way
                    s.state_tag_tag[index][way] = _extract_tag(r.line_addr)
                    s.state_tag_valid[index][way] = True
                    s.state_data[index][way] = s.next_refill_fresh_data
                    s._state_repl_bits[index] = _plru_touch_bits(
                        s._state_repl_bits[index], way
                    )

                # 7. Advance the staging epoch: the commit above folded
                #    last tick's next_fifo_push_count into state_fifo_count,
                #    so the leftover count is stale for recv-time admission
                #    until up_once_classify re-stamps it (see _fifo_admit).
                s.state_fifo_epoch = s.state_fifo_epoch + 1

        # ==================================================================
        # Scheduling constraints (§4.1): M(recv) < U(A) < U(B) < U(C)
        # ==================================================================
        s.add_constraints(
            M(s.lsq_dcache_load_pa_req) < U(up_once_stage_refill),
            M(s.lsq_dcache_store_pa_req) < U(up_once_stage_refill),
            M(s.lsq_dcache_va_probe_req) < U(up_once_stage_refill),
            M(s.lsq_dcache_va_probe_pa) < U(up_once_stage_refill),
            M(s.lsq_dcache_va_probe_cancel) < U(up_once_stage_refill),
            M(s.l1d_pl2_load_resp) < U(up_once_stage_refill),
            M(s.l1d_pl2_store_resp) < U(up_once_stage_refill),
            M(s.pl2_refill_push) < U(up_once_stage_refill),
            M(s.cache_ctrl_cmd) < U(up_once_stage_refill),
            U(up_once_stage_refill) < U(up_once_classify),
            U(up_once_classify) < U(up_once_sbuf_drain),
            U(up_once_sbuf_drain) < U(up_once_drain),
            # §1.17: the sbuf_empty status reads next_sbuf_absorb, staged by
            # up_once_classify (its single writer, R14b) — same-cycle, so the
            # gate term sees the staged absorb in its accept cycle.
            U(up_once_classify) < U(up_once_sbuf_status),
            # R7 (2026-11-02): order the Layer-1 rdy lookaheads that read
            # same-tick state, so they are not schedule-lucky.  Both halves
            # order the rdy READ before the producer whose this-cycle effect
            # it must not see:
            #   (i) _fifo_admit() reads next_fifo_push_count/_epoch, staged
            #       by up_once_classify.  The producer-before-rdy order is a
            #       real combinational loop (recv -> pending slot ->
            #       classify -> next_fifo_push_count -> rdy -> recv), so the
            #       rdy observes REGISTERED occupancy only; see
            #       _fifo_admit's contract.
            #   (ii) _evict_room()/_ack_room() read the peers'
            #       evict_notify.rdy()/cache_ctrl_ack.rdy(), whose
            #       occupancy this cycle's drain call changes: the room
            #       computation must see the pre-call state, because its +1
            #       credit IS the pop the drain is about to make.
            M(s.lsq_dcache_load_pa_req.rdy) < U(up_once_classify),
            M(s.lsq_dcache_store_pa_req.rdy) < U(up_once_classify),
            M(s.lsq_dcache_va_probe_pa.rdy) < U(up_once_classify),
            M(s.lsq_dcache_va_probe_cancel.rdy) < U(up_once_classify),
            M(s.l1d_pl2_load_resp.rdy) < U(up_once_classify),
            M(s.l1d_pl2_store_resp.rdy) < U(up_once_classify),
            M(s.pl2_refill_push.rdy) < M(s.evict_notify),
            M(s.lsq_dcache_store_pa_req.rdy) < M(s.evict_notify),
            M(s.cache_ctrl_cmd.rdy) < M(s.evict_notify),
            M(s.cache_ctrl_cmd.rdy) < M(s.cache_ctrl_ack),
        )

    # ==================================================================
    # TB observation API (spec §1.16) — CL method calls, NOT ports.
    # (§1.17's sbuf_empty is the OutPort status output driven by
    # up_once_sbuf_status, not a method.)
    # ==================================================================

    def peek_line(
        s, line_addr: int
    ) -> Optional[Tuple[int, int]]:
        """Return ``(data, cover_mask)`` for the freshest 512-bit line
        content this block will commit for `line_addr` (byte *i* at bits
        [8i+7:8i]), or ``None`` if the block has zero knowledge of the
        line (spec §1.16, per-lane freshness contract).

        ``cover_mask`` (512-bit) has bits 8i..8i+7 set for every byte
        lane whose ``data`` byte is authoritative (covered by the
        arrays/staged or the Sbuffer).  Callers compose per byte lane:
        lanes where ``cover_mask`` is set take ``data``; uncovered lanes
        fall through to the next-freshest source (PL2 / memory).

        Read-only: no PLRU touch, no state change.  Returns the P4
        freshest view: arrays/staged content overlaid with the line's
        live Sbuffer entry bytes and same-cycle intake store bytes
        (§3.9 (f), buffer wins where masked).  Sbuffer-only content is
        partial-by-contract (``cover_mask`` reflects only the buffered
        bytes; callers needing the full line must apply the hit rule or
        compose per lane).  Pending maintenance ops (cbo) are not
        reflected — peek reports content knowledge, not validity futures.
        The TB checks L1D BEFORE PL2 (§0 note).
        """
        la = line_addr & ~(s._cfg_cache_line_width - 1)
        line = None
        r = s.next_refill_target
        if r is not None and r.line_addr == la:
            line = s.next_refill_line_data  # staged content (P4)
        else:
            index = (la >> s._cfg_block_offset_width) & (
                (1 << s._cfg_index_width) - 1
            )
            tg = la >> (s._cfg_block_offset_width + s._cfg_index_width)
            # Parallel scan: OK for small N (8-way CAM tag compare)
            for w in range(s._cfg_assoc):
                if (
                    s.state_tag_valid[index][w]
                    and s.state_tag_tag[index][w] == tg
                ):
                    line = s.state_data[index][w]
                    break
        fd, fm = s._sbuf_fresh(la)  # live entry + staged absorb + intake
        if line is None:
            # Sbuffer-only: partial cover (fm) over a zero base.
            return (fd, fm) if fm else None
        full = (1 << (s._cfg_cache_line_width * 8)) - 1
        data = (line & ~fm) | (fd & fm)
        return data, full
