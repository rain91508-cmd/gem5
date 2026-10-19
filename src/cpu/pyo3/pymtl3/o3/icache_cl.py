"""ICacheCL — Cycle-level instruction cache model.

Spec reference: /home/cp/gem5/src/cpu/pyo3/docs/block_spec_cl/ICache_Block_Spec.md

Design choices:
  - Monolithic ICacheCL containing VIVT tag/data arrays, MSHRs, PLRU, and
    per-thread ASID state.
  - ITLB is modeled as an external block per project direction.  ICacheCL has
    CallerIfcCL `itlb_req` (fire-and-forget lookup request) and CalleeIfcCL
    `itlb_resp` (late translation response identified by MSHR ID).
  - ITLB lookup is performed only on a cache miss.  The cache tag stores the
    execute permission returned by the ITLB, so cache hits validate permission
    without an additional ITLB lookup.
  - All responses to Fetch flow through an internal fixed-size response queue
    to handle coalesced waiter responses and backpressure.
  - 5-layer CL pattern: callee methods buffer pending inputs, @update_once
    blocks compute next_* outputs, @update_ff commits persistent state.
"""

from dataclasses import dataclass
from typing import List

from pymtl3 import *

from .interfaces.fetch_icache_ifc import FetchToICacheReq, ICacheToFetchResp
from .interfaces.icache_flush_ifc import (
    FLUSH_INVALIDATE_ALL,
    FLUSH_INVALIDATE_BY_RANGE,
    FLUSH_INVALIDATE_BY_VA,
    ICacheFlushAck,
    ICacheFlushReq,
)
from .interfaces.icache_itlb_ifc import ICacheITLBReq, ICacheITLBResp
from .interfaces.icache_mem_ifc import ICacheMemReq, ICacheMemResp
from .params import O3Params as P


# Fault codes (Spec Section 3.1)
# NOTE: These module-level constants are kept for backward compatibility
# with external code that imports them.  The CL model uses s.* class
# constants internally for checker compliance.
FAULT_NONE = 0
FAULT_PERM_DENIED = 1
FAULT_PAGE_FAULT = 2
FAULT_MEMORY_ERROR = 3

INVALID_MSHR_ID = -1

# Permission bit for execute access
PERM_EXECUTE = 0x4


@dataclass
class _MSHREntry:
    """Internal MSHR state (Spec Section 2.3)."""

    valid: bool = False
    paddr: int = 0
    perm: int = 0
    vaddr: int = 0
    # ADR-0052 D2: the width the waiters of this outstanding miss asked for. The
    # fill is always a whole line, so this is not about memory traffic -- it is
    # about what the response payload carries. 0 means "not yet assigned".
    # Two requests for one line with DIFFERENT widths must not coalesce, or the
    # second waiter is answered with a payload it did not ask for.
    size: int = 0
    index: int = 0
    vtag: int = 0
    tid: int = 0
    waiters: List[int] = None
    # ADR-0052 D2: which window each waiter asked for. One line holds
    # `CacheBlkSize / FT_SIZE` windows, so waiters coalesced into one MSHR can
    # want DIFFERENT windows of the same fill -- answering them all from
    # `m.vaddr` hands the second window the first one's bytes. Consecutive fetch
    # targets in one line hit this constantly, which is exactly the straddle case.
    waiter_vaddrs: List[int] = None
    num_waiters: int = 0
    issued: bool = False
    itlb_hit: bool = False
    fault: int = FAULT_NONE


class ICacheCL(Component):
    """Instruction Cache CL model.

    Interface contract:
      - icache_from_fetch: CalleeIfcCL(Type=FetchToICacheReq)
      - icache_to_fetch:   CallerIfcCL(Type=ICacheToFetchResp)
      - itlb_req:          CallerIfcCL(Type=ICacheITLBReq)
      - itlb_resp:         CalleeIfcCL(Type=ICacheITLBResp)
      - mem_req:           CallerIfcCL(Type=ICacheMemReq)
      - mem_resp:          CalleeIfcCL(Type=ICacheMemResp)
      - flush_req:         CalleeIfcCL(Type=ICacheFlushReq)
      - flush_ack:         CallerIfcCL(Type=ICacheFlushAck)

    Spec reference: ICache_Block_Spec.md Sections 1-7.
    """

    def construct(
        s,
        cfg_addr_width=P.AddrWidth,
        cfg_cache_size=256,
        cfg_assoc=2,
        cfg_cache_line_width=P.CacheBlkSize,
        cfg_itlb_size=16,
        cfg_num_mshrs=4,
        cfg_max_waiters=8,
        cfg_page_offset_width=12,
        cfg_asid_width=16,
        cfg_fault_width=8,
        cfg_txn_id_width=16,
        cfg_max_threads=P.MaxThreads,
        cfg_thread_id_width=P.ThreadIdWidth,
    ):
        # ------------------------------------------------------------------
        # Class-level constants (for checker compliance)
        # ------------------------------------------------------------------
        s._cfg_INVALID_MSHR_ID = -1
        s._cfg_FLUSH_INVALIDATE_ALL = 0
        s._cfg_FLUSH_INVALIDATE_BY_VA = 1
        s._cfg_FLUSH_INVALIDATE_BY_RANGE = 2
        s._cfg_FAULT_NONE = 0
        s._cfg_FAULT_PERM_DENIED = 1
        s._cfg_FAULT_PAGE_FAULT = 2
        s._cfg_FAULT_MEMORY_ERROR = 3
        s._cfg_PERM_EXECUTE = 0x4

        # ------------------------------------------------------------------
        # Derived parameters (Spec Section 2.1)
        # ------------------------------------------------------------------
        s._cfg_addr_width = cfg_addr_width
        s._cfg_cache_size = cfg_cache_size
        s._cfg_assoc = cfg_assoc
        s._cfg_assoc_levels = (cfg_assoc - 1).bit_length()
        s._cfg_cache_line_width = cfg_cache_line_width
        s._cfg_num_sets = cfg_cache_size // (cfg_assoc * cfg_cache_line_width)
        s._cfg_index_width = max(1, (s._cfg_num_sets - 1).bit_length())
        s._cfg_block_offset_width = (cfg_cache_line_width - 1).bit_length()
        s._cfg_vtag_width = (
            cfg_addr_width - s._cfg_index_width - s._cfg_block_offset_width
        )
        s._cfg_itlb_size = cfg_itlb_size
        s._cfg_num_mshrs = cfg_num_mshrs
        s._cfg_max_waiters = cfg_max_waiters
        s._cfg_mshr_id_width = max(1, (cfg_num_mshrs - 1).bit_length())
        s._cfg_page_offset_width = cfg_page_offset_width
        s._cfg_vpn_width = cfg_addr_width - cfg_page_offset_width
        s._cfg_ppn_width = cfg_addr_width - cfg_page_offset_width
        s._cfg_asid_width = cfg_asid_width
        s._cfg_fault_width = cfg_fault_width
        s._cfg_txn_id_width = cfg_txn_id_width
        s._cfg_max_threads = cfg_max_threads
        s._cfg_thread_id_width = cfg_thread_id_width

        # ------------------------------------------------------------------
        # External interfaces (Spec Section 1)
        # ------------------------------------------------------------------
        s.icache_to_fetch = CallerIfcCL(Type=ICacheToFetchResp)
        s.itlb_req = CallerIfcCL(Type=ICacheITLBReq)
        s.mem_req = CallerIfcCL(Type=ICacheMemReq)
        s.flush_ack = CallerIfcCL(Type=ICacheFlushAck)

        # CalleeIfcCL are assigned below with rdy guards after methods are
        # defined.

        # ------------------------------------------------------------------
        # Const factory functions for initializers (checker-compliant)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_tag_row():
            return [0] * cfg_assoc

        # cl_check: const_func
        def _make_tag_valid_row():
            return [False] * cfg_assoc

        # cl_check: const_func
        def _make_tag_array():
            result = [None] * s._cfg_num_sets
            for i in range(s._cfg_num_sets):
                result[i] = [0] * cfg_assoc
            return result

        # cl_check: const_func
        def _make_tag_valid_array():
            result = [None] * s._cfg_num_sets
            for i in range(s._cfg_num_sets):
                result[i] = [False] * cfg_assoc
            return result

        # cl_check: const_func
        def _make_default_mshr_entry():
            return _MSHREntry(
                waiters=[0] * cfg_max_waiters,
                waiter_vaddrs=[0] * cfg_max_waiters,
            )

        # cl_check: const_func
        def _make_mshr_entries():
            result = [None] * cfg_num_mshrs
            for i in range(cfg_num_mshrs):
                result[i] = _make_default_mshr_entry()
            return result

        # cl_check: const_func
        def _make_mshr_free_list():
            result = [0] * cfg_num_mshrs
            for i in range(cfg_num_mshrs):
                result[i] = cfg_num_mshrs - 1 - i
            return result

        # cl_check: const_func
        def _make_default_resp():
            return ICacheToFetchResp()

        # cl_check: const_func
        def _make_resp_queue():
            n = cfg_num_mshrs * cfg_max_waiters * 2
            result = [None] * n
            for i in range(cfg_num_mshrs * cfg_max_waiters * 2):
                result[i] = _make_default_resp()
            return result

        # cl_check: const_func
        def _make_resp_push_data():
            result = [None] * cfg_max_waiters
            for i in range(cfg_max_waiters):
                result[i] = _make_default_resp()
            return result

        # cl_check: const_func
        def _make_plru_bits():
            return [0] * s._cfg_num_sets

        # cl_check: const_func
        def _make_asid_array():
            return [0] * cfg_max_threads

        # ------------------------------------------------------------------
        # State: VIVT tag/data arrays (Spec Section 2.1)
        # ------------------------------------------------------------------
        s._state_tag_vtag = _make_tag_array()
        s._state_tag_valid = _make_tag_valid_array()
        s._state_tag_perm = _make_tag_array()
        s._state_data = _make_tag_array()
        s._state_repl_bits = _make_plru_bits()

        # ------------------------------------------------------------------
        # State: MSHRs (Spec Section 2.3)
        # ------------------------------------------------------------------
        s._state_mshr = _make_mshr_entries()
        s._state_mshr_free_list = _make_mshr_free_list()
        s._state_mshr_free_count = cfg_num_mshrs

        # ------------------------------------------------------------------
        # State: response queue for coalesced responses and backpressure
        # ------------------------------------------------------------------
        s._state_resp_queue_data = _make_resp_queue()
        s._state_resp_queue_count = 0
        s._state_resp_queue_head = 0
        s._state_resp_queue_tail = 0

        # ------------------------------------------------------------------
        # State: per-thread ASID and global flags (Spec Section 2.4-2.5)
        # ------------------------------------------------------------------
        s._state_asid = _make_asid_array()
        s._state_cache_active = False
        s._state_flush_in_progress = False

        # ------------------------------------------------------------------
        # Pending buffers (5-layer CL pattern)
        # ------------------------------------------------------------------
        s._pending_fetch_req = None
        s._pending_flush_req = None
        s._pending_mem_resp = None
        s._pending_itlb_resp = None

        # ------------------------------------------------------------------
        # Next-state outputs produced by @update_once and consumed by @update_ff
        # ------------------------------------------------------------------
        # Consumed flags — set by @update_once, reset at start of @update_once
        s._next_fetch_consumed = False
        s._next_mem_resp_consumed = False
        s._next_itlb_resp_consumed = False
        s._next_flush_consumed = False

        s._next_resp_push_valid = False
        s._next_resp_push_count = 0
        s._next_resp_push_data = _make_resp_push_data()
        s._next_resp_push_forwarded_count = 0

        s._next_resp_pop_valid = False

        s._next_mshr_alloc = None
        s._next_mshr_coalesce = None
        s._next_mshr_issue_id = s._cfg_INVALID_MSHR_ID
        s._next_mem_req = None
        s._next_mem_req_sent = False
        s._next_mshr_fill = None
        s._next_mshr_free_id = s._cfg_INVALID_MSHR_ID
        s._next_mshr_itlb_hit = None
        s._next_repl_update = None
        s._next_flush_ack = False
        s._next_flush_ack_sent = False
        s._next_flush_type = s._cfg_FLUSH_INVALIDATE_ALL
        s._next_flush_vaddr = 0
        s._next_flush_vaddr_end = 0

        # ==================================================================
        # Layer 1: callee methods (buffer inputs to pending_*)
        # ==================================================================

        def _icache_req_method(req: FetchToICacheReq):
            s._pending_fetch_req = req

        def _icache_req_rdy():
            # Accept a new fetch only if the pending slot is empty and there is
            # at least one free MSHR for a potential miss.  (Cache hits could be
            # accepted without a free MSHR, but the tag lookup happens after the
            # request is buffered.)
            return (
                s._pending_fetch_req is None
                and s._state_mshr_free_count > 0
            )

        def _mem_resp_method(resp: ICacheMemResp):
            s._pending_mem_resp = resp

        def _mem_resp_rdy():
            return s._pending_mem_resp is None

        def _itlb_resp_method(resp: ICacheITLBResp):
            s._pending_itlb_resp = resp

        def _itlb_resp_rdy():
            return s._pending_itlb_resp is None

        def _flush_req_method(req: ICacheFlushReq):
            s._pending_flush_req = req

        def _flush_req_rdy():
            return s._pending_flush_req is None

        s.icache_from_fetch = CalleeIfcCL(
            method=_icache_req_method,
            rdy=_icache_req_rdy,
            Type=FetchToICacheReq,
        )
        s.itlb_resp = CalleeIfcCL(
            method=_itlb_resp_method,
            rdy=_itlb_resp_rdy,
            Type=ICacheITLBResp,
        )
        s.mem_resp = CalleeIfcCL(
            method=_mem_resp_method,
            rdy=_mem_resp_rdy,
            Type=ICacheMemResp,
        )
        s.flush_req = CalleeIfcCL(
            method=_flush_req_method,
            rdy=_flush_req_rdy,
            Type=ICacheFlushReq,
        )

        # ==================================================================
        # Helper methods (combinational, no state mutation)
        # ==================================================================

        def _extract_index(vaddr: int) -> int:
            return (
                vaddr >> s._cfg_block_offset_width
            ) & ((1 << s._cfg_index_width) - 1)

        def _extract_vtag(vaddr: int) -> int:
            return vaddr >> (
                s._cfg_block_offset_width + s._cfg_index_width
            )

        def _line_base_vaddr(vaddr: int) -> int:
            return vaddr & ~((1 << s._cfg_block_offset_width) - 1)

        def _line_base_paddr(paddr: int) -> int:
            return paddr & ~((1 << s._cfg_block_offset_width) - 1)

        def _extract_window(line_data: int, vaddr: int, size: int) -> int:
            """The `size` bytes of a full-line payload that `vaddr` names.

            ADR-0052 D2: the cache fills and stores whole lines; the response is
            the requested window of one. `size` must divide the line and the
            request must be `size`-aligned, which is why this is a shift and a
            mask rather than a byte-level gather -- and why the front end can ask
            for a window without having to describe it as a range.
            """
            if size == s._cfg_cache_line_width:
                # A full-line request has no window to be aligned to, and the
                # pre-existing semantics are "the stored line, whatever byte of
                # it the caller named" (I-27 coalesces a waiter at base+4). The
                # alignment law below belongs to NARROWER requests only, so
                # applying it here would retroactively break that case.
                return line_data
            if size <= 0 or size > s._cfg_cache_line_width:
                raise ValueError(
                    f"ICacheCL: request size {size} outside (0, "
                    f"{s._cfg_cache_line_width}] -- a read cannot be wider than "
                    "the line the cache stores"
                )
            if size & (size - 1):
                raise ValueError(
                    f"ICacheCL: request size {size} is not a power of two, so it "
                    "is not a line-aligned window of the line"
                )
            offset = vaddr & (s._cfg_cache_line_width - 1)
            if offset % size:
                raise ValueError(
                    f"ICacheCL: vaddr {hex(vaddr)} is not {size}-aligned inside "
                    f"the line (offset {offset})"
                )
            return (line_data >> (offset * 8)) & ((1 << (size * 8)) - 1)

        def _plru_replace(index: int) -> int:
            """Tree-based pseudo-LRU replacement (Spec Section 3.7).

            Returns the leaf way (0 .. Assoc-1) selected by the tree bits.
            Internal nodes are indexed in level order; the leaf number is the
            final internal node index minus (Assoc - 1).
            """
            node = 0
            for _ in range(s._cfg_assoc_levels):
                bit = (s._state_repl_bits[index] >> node) & 1
                node = node * 2 + 1 + bit
            return node - (s._cfg_assoc - 1)

        def _plru_update(index: int, accessed_way: int):
            """Update PLRU to point away from accessed way (Spec Section 3.7)."""
            way = 0
            for level in range(s._cfg_assoc_levels):
                bit = (accessed_way >> (s._cfg_assoc_levels - 1 - level)) & 1
                s._state_repl_bits[index] &= ~(1 << way)
                s._state_repl_bits[index] |= ((1 - bit) << way)
                way = way * 2 + 1 + bit

        def _enqueue_response(resp: ICacheToFetchResp):
            """Buffer a response into the next-cycle push slot."""
            if s._next_resp_push_count < s._cfg_max_waiters:
                s._next_resp_push_data[s._next_resp_push_count] = resp
                s._next_resp_push_count += 1
                s._next_resp_push_valid = True

        def _make_response(txn_id: int, data: int, fault: int):
            return ICacheToFetchResp(
                icache_resp_valid=True,
                icache_resp_data=data,
                icache_resp_txn_id=txn_id,
                icache_resp_fault=fault,
            )

        def _make_itlb_req(mshr_id: int, vaddr: int, tid: int):
            return ICacheITLBReq(
                itlb_req_valid=True,
                itlb_req_mshr_id=mshr_id,
                itlb_req_vaddr=vaddr,
                itlb_req_tid=tid,
                itlb_req_type=0,
            )

        def _make_mem_req(paddr: int, mshr_id: int, tid: int):
            return ICacheMemReq(
                mem_req_valid=True,
                mem_req_paddr=paddr,
                mem_req_size=s._cfg_cache_line_width,
                mem_req_mshr_id=mshr_id,
                mem_req_tid=tid,
            )

        def _make_flush_ack():
            return ICacheFlushAck(flush_ack=True)

        def _make_mshr_entry():
            return _MSHREntry()

        s._extract_index = _extract_index
        s._extract_vtag = _extract_vtag
        s._line_base_vaddr = _line_base_vaddr
        s._line_base_paddr = _line_base_paddr
        s._extract_window = _extract_window
        s._plru_replace = _plru_replace
        s._plru_update = _plru_update
        s._enqueue_response = _enqueue_response
        s._make_response = _make_response
        s._make_itlb_req = _make_itlb_req
        s._make_mem_req = _make_mem_req
        s._make_flush_ack = _make_flush_ack
        s._make_mshr_entry = _make_mshr_entry

        # ==================================================================
        # Layer 2-4: @update_once blocks
        # ==================================================================

        @update_once
        def up_process_request():
            """Process pending fetch, mem_resp, itlb_resp, and flush inputs.

            All next-state outputs are reset to defaults at the start of this
            block (5-layer CL pattern: @update_once drives all _next_* values).
            """
            # Reset next-state outputs for this cycle (no @update_ff clearing)
            s._next_fetch_consumed = False
            s._next_mem_resp_consumed = False
            s._next_itlb_resp_consumed = False
            s._next_flush_consumed = False
            s._next_mshr_alloc = None
            s._next_mshr_coalesce = None
            s._next_mshr_free_id = s._cfg_INVALID_MSHR_ID
            s._next_mshr_itlb_hit = None
            s._next_repl_update = None
            s._next_flush_ack = False
            s._next_flush_type = s._cfg_FLUSH_INVALIDATE_ALL
            s._next_flush_vaddr = 0
            s._next_flush_vaddr_end = 0
            s._next_resp_push_valid = False
            s._next_resp_push_count = 0
            s._next_mshr_fill = None

            # ----------------------------------------------------------------
            # Process pending memory response (cache fill)
            # ----------------------------------------------------------------
            if s._pending_mem_resp is not None and not s._next_mem_resp_consumed:
                resp = s._pending_mem_resp
                s._next_mem_resp_consumed = True
                if resp.mem_resp_valid:
                    mshr_id = resp.mem_resp_mshr_id
                    if 0 <= mshr_id < s._cfg_num_mshrs:
                        m = s._state_mshr[mshr_id]
                        if m.valid and m.itlb_hit:
                            if resp.mem_resp_error:
                                # Memory error: fault all waiters (Spec Section 3.6)
                                for w in range(s._cfg_max_waiters):
                                    if w < m.num_waiters:
                                        s._enqueue_response(
                                            s._make_response(
                                                m.waiters[w],
                                                0,
                                                s._cfg_FAULT_MEMORY_ERROR,
                                            )
                                        )
                                s._next_mshr_free_id = mshr_id
                            else:
                                # Normal cache fill: respond to all waiters and
                                # mark the MSHR for cache write + free
                                # (Spec Section 3.6).
                                for w in range(s._cfg_max_waiters):
                                    if w < m.num_waiters:
                                        s._enqueue_response(
                                            s._make_response(
                                                m.waiters[w],
                                                s._extract_window(
                                                    resp.mem_resp_data,
                                                    m.waiter_vaddrs[w]
                                                    or m.vaddr,
                                                    m.size
                                                    or s._cfg_cache_line_width,
                                                ),
                                                s._cfg_FAULT_NONE,
                                            )
                                        )
                                s._next_mshr_fill = (
                                    mshr_id,
                                    resp.mem_resp_data,
                                )
                                s._next_mshr_free_id = mshr_id

            # ----------------------------------------------------------------
            # Process pending external ITLB response (late translation)
            # ----------------------------------------------------------------
            if s._pending_itlb_resp is not None and not s._next_itlb_resp_consumed:
                resp = s._pending_itlb_resp
                s._next_itlb_resp_consumed = True
                if resp.itlb_resp_valid:
                    mshr_id = resp.itlb_resp_mshr_id
                    if 0 <= mshr_id < s._cfg_num_mshrs:
                        m = s._state_mshr[mshr_id]
                        if m.valid and not m.itlb_hit:
                            if resp.itlb_resp_fault != s._cfg_FAULT_NONE:
                                for w in range(s._cfg_max_waiters):
                                    if w < m.num_waiters:
                                        s._enqueue_response(
                                            s._make_response(
                                                m.waiters[w],
                                                0,
                                                resp.itlb_resp_fault,
                                            )
                                        )
                                s._next_mshr_free_id = mshr_id
                            elif (resp.itlb_resp_perm & s._cfg_PERM_EXECUTE) == 0:
                                for w in range(s._cfg_max_waiters):
                                    if w < m.num_waiters:
                                        s._enqueue_response(
                                            s._make_response(
                                                m.waiters[w],
                                                0,
                                                s._cfg_FAULT_PERM_DENIED,
                                            )
                                        )
                                s._next_mshr_free_id = mshr_id
                            else:
                                # Translation OK: store paddr and perm, issue mem fetch
                                s._next_mshr_itlb_hit = (
                                    mshr_id,
                                    resp.itlb_resp_paddr,
                                    resp.itlb_resp_perm,
                                )

            # ----------------------------------------------------------------
            # Process pending flush request
            # ----------------------------------------------------------------
            if (
                s._pending_flush_req is not None
                and s._pending_flush_req.flush_req_valid
                and not s._next_flush_consumed
            ):
                flush = s._pending_flush_req
                s._next_flush_consumed = True
                s._next_flush_ack = True
                ftype = flush.flush_req_type
                if ftype == s._cfg_FLUSH_INVALIDATE_ALL:
                    s._next_flush_type = s._cfg_FLUSH_INVALIDATE_ALL
                elif ftype == s._cfg_FLUSH_INVALIDATE_BY_VA:
                    s._next_flush_vaddr = flush.flush_req_vaddr
                    s._next_flush_type = s._cfg_FLUSH_INVALIDATE_BY_VA
                elif ftype == s._cfg_FLUSH_INVALIDATE_BY_RANGE:
                    s._next_flush_vaddr = flush.flush_req_vaddr
                    s._next_flush_vaddr_end = flush.flush_req_vaddr_end
                    s._next_flush_type = s._cfg_FLUSH_INVALIDATE_BY_RANGE

            # ----------------------------------------------------------------
            # Process pending fetch request
            # ----------------------------------------------------------------
            if s._pending_fetch_req is not None and not s._next_fetch_consumed:
                req = s._pending_fetch_req
                vaddr = req.icache_req_vaddr
                tid = req.icache_req_tid
                txn_id = req.icache_req_txn_id
                index = s._extract_index(vaddr)
                vtag = s._extract_vtag(vaddr)

                # Cache tag comparison (Spec Section 3.1)
                hit_way = -1
                for way in range(s._cfg_assoc):
                    if (
                        s._state_tag_valid[index][way]
                        and s._state_tag_vtag[index][way] == vtag
                    ):
                        hit_way = way
                        break

                if hit_way >= 0:
                    # Cache hit: validate stored execute permission
                    s._next_fetch_consumed = True
                    if (s._state_tag_perm[index][hit_way] & s._cfg_PERM_EXECUTE) == 0:
                        s._enqueue_response(
                            s._make_response(txn_id, 0, s._cfg_FAULT_PERM_DENIED)
                        )
                    else:
                        data = s._extract_window(
                            s._state_data[index][hit_way],
                            vaddr,
                            req.icache_req_size,
                        )
                        s._enqueue_response(
                            s._make_response(txn_id, data, s._cfg_FAULT_NONE)
                        )
                        s._next_repl_update = (index, hit_way)
                else:
                    # Cache miss: try to allocate MSHR and issue ITLB request
                    # Coalesce with an existing MSHR for the same line if any
                    coalesce_mshr_id = s._cfg_INVALID_MSHR_ID
                    for i in range(s._cfg_num_mshrs):
                        m = s._state_mshr[i]
                        if (
                            m.valid
                            and m.index == index
                            and s._extract_vtag(m.vaddr) == vtag
                            # ADR-0052 D2: same line, different width is not the
                            # same request -- the fill is one line but the
                            # response is one window, so a mismatched waiter
                            # would be handed bytes it never asked for.
                            and m.size == req.icache_req_size
                        ):
                            if m.num_waiters < s._cfg_max_waiters:
                                coalesce_mshr_id = i
                            break

                    if coalesce_mshr_id != s._cfg_INVALID_MSHR_ID:
                        # Coalesce: add the new waiter to the existing MSHR.
                        # State mutation is deferred to @update_ff.
                        s._next_fetch_consumed = True
                        s._next_mshr_coalesce = (coalesce_mshr_id, txn_id, vaddr)
                    elif (
                        s._state_mshr_free_count > 0
                        and s.itlb_req.rdy()
                    ):
                        s._next_fetch_consumed = True
                        mshr_id = s._state_mshr_free_list[
                            s._state_mshr_free_count - 1
                        ]
                        # Issue ITLB request (Spec Section 3.4).  The external
                        # ITLB may respond immediately via the return value or
                        # later via the itlb_resp CalleeIfcCL.
                        itlb_resp = s.itlb_req(
                            s._make_itlb_req(mshr_id, vaddr, tid)
                        )
                        if (
                            itlb_resp is not None
                            and itlb_resp.itlb_resp_valid
                        ):
                            if itlb_resp.itlb_resp_fault != s._cfg_FAULT_NONE:
                                s._enqueue_response(
                                    s._make_response(
                                        txn_id, 0, itlb_resp.itlb_resp_fault
                                    )
                                )
                            elif (itlb_resp.itlb_resp_perm & s._cfg_PERM_EXECUTE) == 0:
                                s._enqueue_response(
                                    s._make_response(
                                        txn_id, 0, s._cfg_FAULT_PERM_DENIED
                                    )
                                )
                            else:
                                # Allocate MSHR with translation already known
                                s._next_mshr_alloc = (
                                    mshr_id,
                                    req,
                                    index,
                                    vtag,
                                    itlb_resp.itlb_resp_paddr,
                                    itlb_resp.itlb_resp_perm,
                                )
                        else:
                            # Allocate MSHR and wait for late ITLB response
                            s._next_mshr_alloc = (mshr_id, req, index, vtag)
                    # else: leave pending_fetch_req set and retry next cycle

        @update_once
        def up_issue_requests():
            """Issue memory requests for MSHRs that have ITLB translation.

            Next-state outputs are reset at the start of this block
            (5-layer CL pattern: @update_once drives all _next_* values).
            """
            s._next_mem_req = None
            s._next_mshr_issue_id = s._cfg_INVALID_MSHR_ID

            for i in range(s._cfg_num_mshrs):
                m = s._state_mshr[i]
                if m.valid and not m.issued and m.itlb_hit:
                    if s.mem_req.rdy():
                        s._next_mem_req = s._make_mem_req(
                            s._line_base_paddr(m.paddr), i, m.tid
                        )
                        s._next_mshr_issue_id = i
                    break

        @update_once
        def up_forward_outputs():
            """Forward queued responses, memory requests, and flush acks.

            Next-state outputs are reset at the start of this block
            (5-layer CL pattern: @update_once drives all _next_* values).
            """
            s._next_mem_req_sent = False
            s._next_resp_push_forwarded_count = 0
            s._next_resp_pop_valid = False

            # Send responses to Fetch.  Drain the queued responses first;
            # if the queue is empty, bypass any responses produced this cycle
            # (cache hits / fill responses) directly to Fetch.
            if s._state_resp_queue_count > 0 and not s._next_resp_pop_valid:
                resp = s._state_resp_queue_data[s._state_resp_queue_head]
                if s.icache_to_fetch.rdy():
                    s.icache_to_fetch(resp)
                    s._next_resp_pop_valid = True
            elif (
                s._next_resp_push_valid
                and s._next_resp_push_count > 0
                and s._next_resp_push_forwarded_count == 0
            ):
                forwarded = 0
                for i in range(s._cfg_max_waiters):
                    if forwarded < s._next_resp_push_count and s.icache_to_fetch.rdy():
                        s.icache_to_fetch(s._next_resp_push_data[forwarded])
                        forwarded += 1
                    else:
                        break
                s._next_resp_push_forwarded_count = forwarded

            # Forward memory request
            if (
                s._next_mem_req is not None
                and s.mem_req.rdy()
                and not s._next_mem_req_sent
            ):
                s.mem_req(s._next_mem_req)
                s._next_mem_req_sent = True

            # Forward flush acknowledge
            if (
                s._next_flush_ack
                and s.flush_ack.rdy()
                and not s._next_flush_ack_sent
            ):
                s.flush_ack(s._make_flush_ack())
                s._next_flush_ack_sent = True

        # Expose update blocks so the test harness can add scheduling constraints.
        s.up_process_request = up_process_request
        s.up_issue_requests = up_issue_requests
        s.up_forward_outputs = up_forward_outputs

        # ==================================================================
        # Layer 5: @update_ff state commit
        # ==================================================================

        @update_ff
        def up_commit():
            if s.reset:
                # Reset VIVT arrays and PLRU (Spec Section 6.6)
                s._state_tag_vtag = _make_tag_array()
                s._state_tag_valid = _make_tag_valid_array()
                s._state_tag_perm = _make_tag_array()
                s._state_data = _make_tag_array()
                s._state_repl_bits = _make_plru_bits()

                # Reset MSHRs (Spec Section 6.6)
                s._state_mshr = _make_mshr_entries()
                s._state_mshr_free_list = _make_mshr_free_list()
                s._state_mshr_free_count = cfg_num_mshrs

                # Reset response queue
                s._state_resp_queue_data = _make_resp_queue()
                s._state_resp_queue_count = 0
                s._state_resp_queue_head = 0
                s._state_resp_queue_tail = 0

                # Reset ASIDs and global flags (Spec Section 6.6)
                s._state_asid = _make_asid_array()
                s._state_cache_active = False
                s._state_flush_in_progress = False

                # Clear pending buffers
                s._pending_fetch_req = None
                s._pending_mem_resp = None
                s._pending_itlb_resp = None
                s._pending_flush_req = None

                # Clear next-state outputs
                s._next_resp_push_valid = False
                s._next_resp_push_count = 0
                s._next_resp_push_data = _make_resp_push_data()
                s._next_resp_push_forwarded_count = 0
                s._next_resp_pop_valid = False
                s._next_mshr_alloc = None
                s._next_mshr_coalesce = None
                s._next_mshr_issue_id = s._cfg_INVALID_MSHR_ID
                s._next_mem_req = None
                s._next_mem_req_sent = False
                s._next_mshr_fill = None
                s._next_mshr_free_id = s._cfg_INVALID_MSHR_ID
                s._next_mshr_itlb_hit = None
                s._next_repl_update = None
                s._next_flush_ack = False
                s._next_flush_ack_sent = False
                s._next_flush_type = s._cfg_FLUSH_INVALIDATE_ALL
                s._next_flush_vaddr = 0
                s._next_flush_vaddr_end = 0
                s._next_fetch_consumed = False
                s._next_mem_resp_consumed = False
                s._next_itlb_resp_consumed = False
                s._next_flush_consumed = False
            else:
                # Apply PLRU update from cache hit
                if s._next_repl_update is not None:
                    idx, way = s._next_repl_update
                    s._plru_update(idx, way)

                # Apply cache fill from memory response (Spec Section 3.6)
                if s._next_mshr_fill is not None:
                    mshr_id, fill_data = s._next_mshr_fill
                    m = s._state_mshr[mshr_id]
                    victim_way = s._plru_replace(m.index)
                    s._state_tag_vtag[m.index][victim_way] = m.vtag
                    s._state_tag_valid[m.index][victim_way] = True
                    s._state_tag_perm[m.index][victim_way] = m.perm
                    s._state_data[m.index][victim_way] = fill_data
                    s._plru_update(m.index, victim_way)

                # Apply external ITLB translation to waiting MSHR
                if s._next_mshr_itlb_hit is not None:
                    mshr_id, paddr, perm = s._next_mshr_itlb_hit
                    m = s._state_mshr[mshr_id]
                    m.itlb_hit = True
                    m.paddr = paddr
                    m.perm = perm
                    m.issued = False

                # Free completed MSHR
                if s._next_mshr_free_id != s._cfg_INVALID_MSHR_ID:
                    mshr_id = s._next_mshr_free_id
                    m = s._state_mshr[mshr_id]
                    m.valid = False
                    m.num_waiters = 0
                    m.issued = False
                    m.itlb_hit = False
                    m.fault = s._cfg_FAULT_NONE
                    m.paddr = 0
                    m.perm = 0
                    s._state_mshr_free_list[s._state_mshr_free_count] = mshr_id
                    s._state_mshr_free_count += 1

                # Coalesce a new waiter into an existing MSHR (Spec Section 3.4)
                if s._next_mshr_coalesce is not None:
                    mshr_id, waiter_txn_id, waiter_vaddr = (
                        s._next_mshr_coalesce
                    )
                    m = s._state_mshr[mshr_id]
                    if m.num_waiters < s._cfg_max_waiters:
                        m.waiters[m.num_waiters] = waiter_txn_id
                        m.waiter_vaddrs[m.num_waiters] = waiter_vaddr
                        m.num_waiters += 1

                # Allocate MSHR for pending miss (Spec Section 3.4)
                if s._next_mshr_alloc is not None:
                    if len(s._next_mshr_alloc) == 4:
                        mshr_id, req, index, vtag = s._next_mshr_alloc
                        paddr = 0
                        perm = 0
                        itlb_hit = False
                    else:
                        (
                            mshr_id,
                            req,
                            index,
                            vtag,
                            paddr,
                            perm,
                        ) = s._next_mshr_alloc
                        itlb_hit = True

                    tid = req.icache_req_tid
                    txn_id = req.icache_req_txn_id
                    vaddr = req.icache_req_vaddr

                    s._state_mshr_free_count -= 1

                    m = s._state_mshr[mshr_id]
                    m.valid = True
                    m.vaddr = vaddr
                    m.size = req.icache_req_size
                    m.index = index
                    m.vtag = vtag
                    m.tid = tid
                    m.num_waiters = 1
                    m.waiters[0] = txn_id
                    m.waiter_vaddrs[0] = vaddr
                    m.issued = False
                    m.itlb_hit = itlb_hit
                    m.fault = s._cfg_FAULT_NONE
                    m.paddr = paddr
                    m.perm = perm

                # Mark issued MSHR
                if s._next_mshr_issue_id != s._cfg_INVALID_MSHR_ID:
                    s._state_mshr[s._next_mshr_issue_id].issued = True

                # Push responses produced by @update_once (skip any already
                # forwarded directly to Fetch in up_forward_outputs)
                if s._next_resp_push_valid:
                    for w in range(s._cfg_max_waiters):
                        if w < s._next_resp_push_forwarded_count:
                            continue
                        if w < s._next_resp_push_count:
                            q = s._state_resp_queue_tail
                            s._state_resp_queue_data[q] = s._next_resp_push_data[w]
                            s._state_resp_queue_tail = (
                                q + 1
                            ) % len(s._state_resp_queue_data)
                            s._state_resp_queue_count += 1

                # Pop response consumed by @update_once
                if s._next_resp_pop_valid and s._state_resp_queue_count > 0:
                    s._state_resp_queue_head = (
                        s._state_resp_queue_head + 1
                    ) % len(s._state_resp_queue_data)
                    s._state_resp_queue_count -= 1

                # Apply flush (Spec Section 3.8)
                if s._next_flush_ack:
                    s._state_flush_in_progress = True
                    ftype = s._next_flush_type
                    if ftype == s._cfg_FLUSH_INVALIDATE_ALL:
                        for st in range(s._cfg_num_sets):
                            for way in range(s._cfg_assoc):
                                s._state_tag_valid[st][way] = False
                    elif ftype == s._cfg_FLUSH_INVALIDATE_BY_VA:
                        vaddr = s._next_flush_vaddr
                        index = s._extract_index(vaddr)
                        vtag = s._extract_vtag(vaddr)
                        for way in range(s._cfg_assoc):
                            if (
                                s._state_tag_valid[index][way]
                                and s._state_tag_vtag[index][way] == vtag
                            ):
                                s._state_tag_valid[index][way] = False
                    elif ftype == s._cfg_FLUSH_INVALIDATE_BY_RANGE:
                        vstart = s._next_flush_vaddr
                        vend = s._next_flush_vaddr_end
                        for st in range(s._cfg_num_sets):
                            for way in range(s._cfg_assoc):
                                if s._state_tag_valid[st][way]:
                                    line_vaddr = (
                                        s._state_tag_vtag[st][way]
                                        << (
                                            s._cfg_index_width
                                            + s._cfg_block_offset_width
                                        )
                                    ) | (st << s._cfg_block_offset_width)
                                    if vstart <= line_vaddr < vend:
                                        s._state_tag_valid[st][way] = False
                    s._state_flush_in_progress = False

                # Clear consumed pending inputs for the next cycle
                if s._next_fetch_consumed:
                    s._pending_fetch_req = None
                if s._next_mem_resp_consumed:
                    s._pending_mem_resp = None
                if s._next_itlb_resp_consumed:
                    s._pending_itlb_resp = None
                if s._next_flush_consumed:
                    s._pending_flush_req = None

                # Update cache active flag
                active = False
                for i in range(s._cfg_num_mshrs):
                    if s._state_mshr[i].valid:
                        active = True
                        break
                s._state_cache_active = active

        # ==================================================================
        # Scheduling constraints
        # ==================================================================
        # Callee methods buffer inputs that up_process_request reads, so the
        # methods must execute before up_process_request.  up_forward_outputs
        # must see the outputs produced by the other @update_once blocks in
        # the same cycle.
        s.add_constraints(
            M(s.icache_from_fetch) < U(up_process_request),
            M(s.mem_resp) < U(up_process_request),
            M(s.itlb_resp) < U(up_process_request),
            M(s.flush_req) < U(up_process_request),
            U(up_process_request) < U(up_issue_requests),
            U(up_issue_requests) < U(up_forward_outputs),
        )
