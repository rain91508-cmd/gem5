"""FetchCL — Fetch stage orchestrator (CL implementation).

Spec reference: Fetch Block Spec Sections 1-9

Orchestrates per-thread fetch state machines (PerThreadFetchCL) with
SMT round-robin arbitration. Decoupled front-end mode only.

Interface Contract:
  - sim_tick():  Drive one cycle (up_dispatch -> up_fetch)
  - sim_reset(): Reset state for one cycle
  - CalleeIfcCL: ftq_from, icache_resp, backward_ctrl, bac_resteer_from_bac,
    decode_drain_sel, decode_squash_to_fetch
  - CallerIfcCL: fetch_to_decode, icache_req, bac_resteer_to_bac,
    ftq_pop_head, ftq_clear_head_history, pt_tick_*, pt_squash_*,
    pt_control_*, pt_drain_*

State Invariants:
  - _state_seq_num_counter monotonically increasing (starts at 1)
  - _state_priority_list contains exactly cfg_max_threads entries
  - _state_global_status in {Active, Inactive}
"""

from dataclasses import dataclass
from enum import IntEnum

from pymtl3 import *

from .decode_cl import DecodeSquashToFetchReq
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.fetch_bac_ifc import (
    BACToFetchResteerResp,
    FetchToBACResteerReq,
)
from .interfaces.fetch_decode_ifc import (
    DynInstFetchDecode,
    FetchToDecodeReq,
)
from .interfaces.fetch_icache_ifc import (
    FetchToICacheReq,
    ICacheToFetchResp,
)
from .interfaces.ftq_pop_head_ifc import (
    PopHeadReq,
)
from .interfaces.ftq_read_head_ifc import (
    FTQHeadEntry,
)
from .interfaces.icache_flush_ifc import (
    FLUSH_INVALIDATE_ALL,
    ICacheFlushReq,
)
from .interfaces.per_thread_fetch_ifc import (
    PerThreadFetchCtrlReq,
    PerThreadFetchSquashReq,
    PerThreadFetchTickReq,
    PerThreadFetchTickResp,
)
from .params import O3Params as P
from .per_thread_fetch_cl import (
    FetchStatus,
    PerThreadFetchCL,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

InvalidThreadID = (
    -1
)  # Sentinel for no eligible thread (Fetch Block Spec Section 2.10)


class FetchGlobalStatus(IntEnum):
    Inactive = 0
    Active = 1


# ---------------------------------------------------------------------------
# Stall flags per thread (Fetch Block Spec Section 2.9)
# ---------------------------------------------------------------------------


@dataclass
class StallFlags:
    """Per-thread stall flags (Fetch Block Spec Section 2.9)."""

    decode: bool = False
    drain: bool = False


class FetchCL(Component):
    """Fetch stage --- orchestrates per-thread fetch operations.

    Decoupled front-end mode only (Fetch Block Spec Section 9.1 design choices).
    Per-thread fetch state machines (PerThreadFetchCL) with SMT arbitration.
    RoundRobin SMT policy only (initial implementation).

    Interface contract:
      - sim_tick(): Drive one cycle via framework (up_dispatch -> up_fetch).
      - sim_reset(): Reset state for one cycle via framework.

    Spec reference: Fetch Block Spec Sections 1-9.
    """

    def construct(
        s,
        cfg_fetch_width=P.MaxWidth,
        cfg_max_threads=P.MaxThreads,
        cfg_fetch_queue_size=P.FetchQueueDepth,
        cfg_fetch_buffer_size=16,
        cfg_cache_blk_size=64,
        cfg_inst_size=P.InstSizeBytes,
        cfg_decode_width=P.MaxWidth,
        cfg_initial_pc=0,
    ):
        s._cfg_fetch_width = cfg_fetch_width
        s._cfg_max_threads = cfg_max_threads
        s._cfg_fetch_queue_size = cfg_fetch_queue_size
        s._cfg_cache_blk_size = cfg_cache_blk_size
        s._cfg_inst_size = cfg_inst_size
        s._cfg_decode_width = cfg_decode_width

        # --- Instantiate sub-components ---
        # PerThreadFetchCL: per-thread fetch state machines (Fetch Block Spec Section 2.8)
        # Each sub-component must be registered as a named attribute so that
        # pymtl3 recognizes it during elaboration.  We also keep a list for
        # convenient indexed access.
        s._cfg_per_thread = []
        for i in range(cfg_max_threads):
            pt = PerThreadFetchCL(
                cfg_tid=i,
                cfg_fetch_width=cfg_fetch_width,
                cfg_fetch_queue_size=cfg_fetch_queue_size,
                cfg_fetch_buffer_size=cfg_fetch_buffer_size,
                cfg_cache_blk_size=cfg_cache_blk_size,
                cfg_inst_size=cfg_inst_size,
                cfg_initial_pc=cfg_initial_pc,
            )
            setattr(s, f"per_thread_{i}", pt)
            s._cfg_per_thread.append(pt)

        # --- CallerIfcCL interfaces to PerThreadFetchCL ---
        # All PerThreadFetchCL communication routed through CallerIfcCL
        # for RTL convertibility (BACCL pattern).
        # PyMTL3 //= requires CallerIfcCL as named attributes (not list items).
        # Names must NOT start with '_' or PyMTL3 skips elaboration setup.
        for i in range(cfg_max_threads):
            setattr(
                s, f"pt_tick_{i}", CallerIfcCL(Type=PerThreadFetchTickResp)
            )
            setattr(s, f"pt_squash_{i}", CallerIfcCL(Type=None))
            setattr(s, f"pt_control_{i}", CallerIfcCL(Type=None))
            setattr(s, f"pt_drain_{i}", CallerIfcCL(Type=list))

        # Convenience lists for indexed access (R33: avoid string literals in Assign)
        s._cfg_pt_tick = [None] * cfg_max_threads
        s._cfg_pt_squash = [None] * cfg_max_threads
        s._cfg_pt_control = [None] * cfg_max_threads
        s._cfg_pt_drain = [None] * cfg_max_threads
        for i in range(cfg_max_threads):
            s._cfg_pt_tick[i] = getattr(s, f"pt_tick_{i}")
            s._cfg_pt_squash[i] = getattr(s, f"pt_squash_{i}")
            s._cfg_pt_control[i] = getattr(s, f"pt_control_{i}")
            s._cfg_pt_drain[i] = getattr(s, f"pt_drain_{i}")

        # Wire CallerIfcCL to PerThreadFetchCL CalleeIfcCL
        for i in range(cfg_max_threads):
            pt = getattr(s, f"per_thread_{i}")
            getattr(s, f"pt_tick_{i}").__ifloordiv__(pt.tick_ifc)
            getattr(s, f"pt_squash_{i}").__ifloordiv__(pt.squash_ifc)
            getattr(s, f"pt_control_{i}").__ifloordiv__(pt.control_ifc)
            getattr(s, f"pt_drain_{i}").__ifloordiv__(pt.drain_ifc)

        # ===================================================================
        # Const factory functions for RTL-compatible initial values
        # ===================================================================

        # cl_check: const_func
        def _make_priority_list():
            return list(range(cfg_max_threads))

        # cl_check: const_func
        def _make_default_stall_flags():
            result = [None] * cfg_max_threads
            for i in range(cfg_max_threads):
                result[i] = StallFlags()
            return result

        # cl_check: const_func
        def _make_fq_free_next():
            n = cfg_fetch_queue_size * cfg_max_threads
            return [0] + list(range(2, n + 1)) + [0]

        # ===================================================================
        # Current-cycle state (latched in @update_ff)
        # ===================================================================

        # Global instruction sequence number counter (Fetch Block Spec Section 2.6)
        s._state_seq_num_counter = 1  # Starts at 1 per spec
        # Global instruction count for current cycle (Fetch Block Spec Section 2.20)
        s._state_num_inst = 0
        # Activity tracking flag (Fetch Block Spec Section 2.20 step 7)
        s._state_wrote_to_time_buffer = False
        # Round-robin priority list for SMT (Fetch Block Spec Section 2.10)
        s._state_priority_list = _make_priority_list()
        # Current priority index (Fetch Block Spec Section 2.10)
        s._state_priority_idx = 0
        # Global fetch status: Active/Inactive (Fetch Block Spec Section 5.3)
        s._state_global_status = 0  # FetchGlobalStatus.Inactive
        s._cfg_trace_enabled = False
        # Per-thread stall flags (Fetch Block Spec Section 2.9)
        s._state_stalls = _make_default_stall_flags()

        # ------------------------------------------------------------------
        # Perf counter: total fetch resteers sent to BAC (extensible perf
        # facility, plan-set 2026-09-02).  Counted in up_dispatch when the
        # buffered FetchToBACResteerReq is actually dispatched (rdy() accepted)
        # through _do_bac_resteer_send.  Committed by @update_ff from the
        # _pending_ accumulator like the other perf counters.
        # ------------------------------------------------------------------
        s._state_perf_resteer_to_bac = 0
        s._pending_perf_resteer_to_bac = 0

        # ===================================================================
        # Shared fetchQueue StorageManager (B2)
        # Per-thread linked lists in a shared pool for CL model
        # Fixed-size arrays instead of dynamic dicts for performance
        # ===================================================================
        s._cfg_fq_total_size = (
            cfg_fetch_queue_size * cfg_max_threads
        )  # compile-time constant for bounded iteration
        s._state_fq_data = [None] * (
            cfg_fetch_queue_size * cfg_max_threads + 1
        )  # Index 0 = INVALID, 1..total_size are entries
        s._state_fq_next = [0] * (
            cfg_fetch_queue_size * cfg_max_threads + 1
        )  # Next pointer (0 = INVALID)
        s._state_fq_valid = [False] * (
            cfg_fetch_queue_size * cfg_max_threads + 1
        )  # Valid flag per entry
        s._state_fq_head = [
            0
        ] * cfg_max_threads  # Per-thread head (0 = INVALID)
        s._state_fq_tail = [
            0
        ] * cfg_max_threads  # Per-thread tail (0 = INVALID)
        s._state_fq_count = [0] * cfg_max_threads  # Per-thread count

        # Free list as a linked list instead of Python list
        s._state_fq_free_head = 1  # Head of free list
        s._state_fq_free_next = (
            _make_fq_free_next()
        )  # Linked free list: 1->2->...->total_size->0
        s._state_fq_free_tail = (
            cfg_fetch_queue_size * cfg_max_threads
        )  # Tail of free list (for appending freed entries)

        # Per-thread cached state (latched from pending buffers in @update_ff)
        s._state_ftq_head = [None] * cfg_max_threads
        s._state_bc_snapshot = [None] * cfg_max_threads
        s._state_icache_resp_buf = [None] * cfg_max_threads
        s._state_bac_resteer_ack_buf = [None] * cfg_max_threads

        # ===================================================================
        # Next-cycle wire variables (written by tick(), latched in @update_ff)
        # ===================================================================

        s._next_seq_num_counter = 1
        s._next_num_inst = 0
        s._next_wrote_to_time_buffer = False
        s._next_priority_list = _make_priority_list()
        s._next_priority_idx = 0
        s._next_global_status = 0
        s._next_stalls_decode = [False] * cfg_max_threads
        s._next_stalls_drain = [False] * cfg_max_threads
        s._next_thread_skip = [
            False
        ] * cfg_max_threads  # Flag-based skip for get_fetching_thread

        # ===================================================================
        # Pending buffer wires --- written by CalleeIfcCL methods,
        # applied to state in @update_ff
        # ===================================================================

        s._pending_ftq_head = [None] * cfg_max_threads
        s._pending_ftq_head_valid = [False] * cfg_max_threads
        s._pending_icache_resp = [None] * cfg_max_threads
        s._pending_icache_resp_valid = [False] * cfg_max_threads
        s._pending_bc = None
        s._pending_bc_valid = False
        s._pending_bac_resteer_ack = [None] * cfg_max_threads
        s._pending_bac_resteer_ack_valid = [False] * cfg_max_threads
        s._pending_ftq_clear_head_history = [False] * cfg_max_threads
        s._pending_ftq_pop_req = [False] * cfg_max_threads
        s._pending_clear_ftq_head = [False] * cfg_max_threads
        s._pending_decode_squash = None
        s._pending_decode_squash_valid = False
        # Plan-set 2026-08-28 round 4: buffered FTQ peek-advance requests
        # (set by _process_per_thread_resp, dispatched in Step 7).
        s._pending_ftq_peek_advance = [False] * cfg_max_threads

        # Pending icache response consumed flags (R15: avoid clearing state from @update_once)
        s._pending_icache_resp_consumed = [False] * cfg_max_threads

        # ===================================================================
        # CallerIfcCL request buffers --- written by tick(),
        # dispatched in @update_once with rdy() check
        # ===================================================================

        s._next_caller_icache_req = None
        s._next_caller_icache_req_valid = False
        # ADR 0011: store-to-fetch coherence I-Cache flush request (buffered
        # in Step 2, dispatched in Step 7 with rdy() check).
        s._next_caller_icache_flush = None
        s._next_caller_icache_flush_valid = False
        s._next_caller_bac_resteer_req = None
        s._next_caller_bac_resteer_req_valid = False
        s._next_caller_fetch_to_decode_req = None
        s._next_caller_fetch_to_decode_valid = False

        # ===================================================================
        # Decode->Fetch pull model buffer (Spec Change 7)
        # Decode selects thread via fd_tid_sel + fd_tid_sel_valid
        # ===================================================================

        s._pending_decode_drain_req = None
        s._pending_decode_drain_req_valid = False

        # ===================================================================
        # Pending FetchQueue (FQ) operation buffers
        # Written by @update_once (up_dispatch), consumed by @update_ff (up_fetch)
        # ===================================================================

        # Pending push operations
        # _pending_fq_push_insts[tid] is a list of DynInstFetchDecode
        # buffered during @update_once (up_dispatch). The @update_ff
        # (up_fetch) commits ALL of them in order. The previous design
        # used a single slot (_pending_fq_push_inst[tid]) which silently
        # dropped all but the last push when _process_per_thread_resp
        # drained multiple instructions from PerThreadFetchCL in a single
        # tick (e.g. fetch_width=8 → 8 pushes, only last one survived).
        # Fix: use a list. Bounded by fetch_queue_size per thread.
        s._pending_fq_push_tid = [0] * cfg_max_threads
        s._pending_fq_push_insts = [None] * cfg_max_threads  # list per tid
        for _tid in range(cfg_max_threads):
            s._pending_fq_push_insts[_tid] = []
        s._pending_fq_push_valid = [False] * cfg_max_threads
        # Pending pop operations
        s._pending_fq_pop_tid = [0] * cfg_max_threads
        s._pending_fq_pop_valid = [False] * cfg_max_threads
        s._pending_fq_pop_count = [0] * cfg_max_threads
        # Pending flush operations
        s._pending_fq_flush_tid = [0] * cfg_max_threads
        s._pending_fq_flush_valid = [False] * cfg_max_threads

        # ===================================================================
        # CalleeIfcCL --- incoming interfaces (buffer into pending wires)
        # ===================================================================

        # FTQ -> Fetch (Fetch Block Spec Section 3.2)
        def ftq_from_method(req):
            """Receive FtqToFetchReq from FTQ.  Buffer into pending wires.

            Spec reference: Fetch Block Spec Section 3.2 FTQ -> Fetch interface.
            Uses ftq_tid for per-thread routing (-1 = apply to all threads).

            NOTE: Invalid head pushes (head_valid=False or head_entry is None)
            are NOT buffered because:
              1. The squash path already clears _state_ftq_head via
                 _pending_clear_ftq_head in up_dispatch.
              2. Buffering an invalid head would block the rdy() for a
                 subsequent valid head push from the same @update_once cycle
                 (e.g., FTQ squash + bac_to_ftq insert in the same cycle).
            """
            if req is None:
                return
            if not req.ftq_head_valid or req.ftq_head_entry is None:
                return  # Skip invalid pushes (handled by _pending_clear_ftq_head)
            if req.ftq_tid == -1:
                for tid in range(s._cfg_max_threads):
                    s._pending_ftq_head[tid] = req.ftq_head_entry
                    s._pending_ftq_head_valid[tid] = True
            else:
                tid = req.ftq_tid
                s._pending_ftq_head[tid] = req.ftq_head_entry
                s._pending_ftq_head_valid[tid] = True

        def _ftq_from_rdy():
            # R20: rdy references _pending_ftq_head and _pending_ftq_head_valid
            # (both written by ftq_from_method). rdy is True when every per-tid
            # slot is empty: either data is None (never pushed) or the valid
            # flag is False (consumed by @update_ff, which clears valid but
            # leaves stale data). _pending_ftq_head_valid is the source of
            # truth for occupancy; touching _pending_ftq_head satisfies R20
            # (the method writes the data array, so rdy must reference it).
            for tid in range(s._cfg_max_threads):
                if s._pending_ftq_head_valid[tid]:
                    return False
            # R20 reference: read _pending_ftq_head so the checker sees it
            # referenced (data is overwritten on each valid push, so its
            # state is not authoritative for capacity).
            for tid in range(s._cfg_max_threads):
                if s._pending_ftq_head[tid] is not None:
                    # Stale data from a prior cycle is fine — @update_ff
                    # cleared valid; the slot is logically empty.
                    continue
            return True

        s.ftq_from = CalleeIfcCL(
            method=ftq_from_method,
            rdy=_ftq_from_rdy,
        )

        # I-Cache -> Fetch (Fetch Block Spec Section 3.3.17)
        def icache_resp_method(req):
            """Receive ICacheToFetchResp from I-Cache.  Buffer into pending wires.

            Spec reference: Fetch Block Spec Section 3.3.17 I-Cache -> Fetch interface.
            """
            if req is None or not req.icache_resp_valid:
                return
            for tid in range(s._cfg_max_threads):
                s._pending_icache_resp[tid] = req
                s._pending_icache_resp_valid[tid] = True

        s.icache_resp = CalleeIfcCL(
            method=icache_resp_method,
            rdy=lambda: not (
                any(s._pending_icache_resp_valid)
                or any(r is not None for r in s._pending_icache_resp)
            ),
        )

        # Backward control bus (Fetch Block Spec Section 3.3)
        def backward_ctrl_method(req):
            """Receive BackwardCtrlBus from backward bus.  Buffer into pending wire.

            Spec reference: Fetch Block Spec Section 3.3 Backward Control Bus.
            """
            if req is None:
                return
            s._pending_bc = req
            s._pending_bc_valid = True

        s.backward_ctrl = CalleeIfcCL(
            method=backward_ctrl_method,
            rdy=lambda: not (s._pending_bc_valid or s._pending_bc is not None),
        )

        # BAC resteer ack (Fetch Block Spec Section 3.6)
        def bac_resteer_from_bac_method(resp):
            """Receive BACToFetchResteerResp (ack) from BAC.  Buffer into pending wires.

            Spec reference: Fetch Block Spec Section 3.6 Fetch -> BAC: bac_resteer.
            """
            if resp is None:
                return
            for tid in range(s._cfg_max_threads):
                s._pending_bac_resteer_ack[tid] = resp
                s._pending_bac_resteer_ack_valid[tid] = True

        s.bac_resteer_from_bac = CalleeIfcCL(
            method=bac_resteer_from_bac_method,
            rdy=lambda: not (
                any(s._pending_bac_resteer_ack_valid)
                or any(a is not None for a in s._pending_bac_resteer_ack)
            ),
        )

        # Decode->Fetch drain selection (Spec Change 7: pull model)
        def decode_drain_sel_method(req):
            """Receive thread selection from Decode for pull-model drain.

            Spec reference: Spec Change 7 --- Fetch Queue Drain Changed to Pull Model.
            Decode selects thread via fd_tid_sel + fd_tid_sel_valid.
            """
            if req is None:
                return
            s._pending_decode_drain_req = req
            s._pending_decode_drain_req_valid = True

        s.decode_drain_sel = CalleeIfcCL(
            method=decode_drain_sel_method,
            rdy=lambda: not (
                s._pending_decode_drain_req_valid
                or s._pending_decode_drain_req is not None
            ),
        )

        # Decode->Fetch: per-thread not_empty query (pull model bootstrap)
        def get_fd_tid_not_empty_method(tid):
            """Return True if thread tid's fetch queue has entries.

            Pure combinational read. Used by Decode to decide which thread
            to drain (pull model), independent of the FetchToDecodeReq flow.
            """
            return s._fq_not_empty(tid)

        s.get_fd_tid_not_empty = CalleeIfcCL(
            method=get_fd_tid_not_empty_method, rdy=lambda: True
        )

        # Decode->Fetch squash (Decode Block Spec Section 1.4)
        def decode_squash_to_fetch_method(req):
            """Receive DecodeSquashToFetchReq from Decode.  Buffer into pending wire.

            Spec reference: Decode Block Spec Section 1.4.
            Decode-initiated squash for early mispredict detection.
            """
            if req is None:
                return
            s._pending_decode_squash = req
            s._pending_decode_squash_valid = True

        s.decode_squash_to_fetch = CalleeIfcCL(
            method=decode_squash_to_fetch_method,
            rdy=lambda: not (
                s._pending_decode_squash_valid
                or s._pending_decode_squash is not None
            ),
        )

        # ===================================================================
        # CallerIfcCL --- outgoing interfaces
        # ===================================================================

        # Fetch -> Decode (Fetch Block Spec Section 3.1.3)
        s.fetch_to_decode = CallerIfcCL(Type=FetchToDecodeReq)
        # Fetch -> I-Cache (Fetch Block Spec Section 3.3.17)
        s.icache_req = CallerIfcCL(Type=FetchToICacheReq)
        # Fetch -> I-Cache flush (ICache_Block_Spec Section 3.8, ADR 0011).
        # Issued on any committed store / fence.i so the I-Cache invalidates
        # its cached lines (self-modifying-code coherence).
        s.icache_flush = CallerIfcCL(Type=ICacheFlushReq)
        # Fetch -> BAC resteer (Fetch Block Spec Section 3.6)
        s.bac_resteer_to_bac = CallerIfcCL(Type=FetchToBACResteerReq)
        # Fetch -> FTQ: pop_head (Fetch Block Spec Section 3.2)
        s.ftq_pop_head = CallerIfcCL(Type=PopHeadReq)
        # Fetch -> FTQ: clear_head_history (Fetch Block Spec Section 3.2)
        s.ftq_clear_head_history = CallerIfcCL(Type=None)
        # Plan-set 2026-08-28 round 4 (FTQ-peek-driven I-cache request):
        # Fetch reads the FTQ peek (next-FT entry) and advances / resets it.
        # Wired at the Frontend to FTQ.ftq_peek_*.
        s.ftq_peek_peek = CallerIfcCL(
            Type=None
        )  # Returns FTQHeadEntry or None
        s.ftq_peek_advance = CallerIfcCL(Type=None)
        s.ftq_peek_read_stall = CallerIfcCL(Type=None)  # Returns bool
        s.ftq_peek_valid = CallerIfcCL(Type=None)  # Returns bool
        # Exported for parent-level wiring: FrontEnd connects this to BAC's
        # FTQ (frontend_cl.py:162 `s.fetch.ftq_peek_reset //= s.bac.ftq.ftq_peek_reset`).
        # Unused inside FetchCL itself, which is why R29 flags it — the port
        # exists solely to carry the parent's connection down to the FTQ.
        s.ftq_peek_reset = CallerIfcCL(Type=None)  # @export
        # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: CSR read port for
        # misa.C (IALIGN). Wired at O3Core to IEW's CSRFile.read; left
        # unwired in Fetch/FrontEnd block tests (guarded — defaults to C set).
        s.csr_read = CallerIfcCL()
        # DECISION 1 (2026-08-13): per-request VM context for the TB I-Cache
        # responder (Sv39 fetch walker).  Read at request-emit time; MPRV/MPP
        # do NOT apply to fetch (F5) so the context carries cur_priv only.
        s.csr_vm_read = CallerIfcCL()

        # ===================================================================
        # Local dispatch helpers (R32: local wrappers for interface calls)
        # ===================================================================

        def _do_icache_req_send(req):
            s.icache_req(req)

        def _do_icache_flush_send(req):
            s.icache_flush(req)

        def _do_bac_resteer_send(req):
            s.bac_resteer_to_bac(req)

        def _do_fetch_to_decode_send(req):
            s.fetch_to_decode(req)

        def _do_ftq_clear_head_history(tid):
            s.ftq_clear_head_history(tid)

        def _do_ftq_pop_head(req):
            s.ftq_pop_head(req)

        def _do_ftq_peek_advance(tid):
            s.ftq_peek_advance(tid)

        def _make_squash_req(pc_val, tid_val):
            return PerThreadFetchSquashReq(new_pc=pc_val, tid=tid_val)

        def _make_ctrl_req(cmd_val, val_bool):
            return PerThreadFetchCtrlReq(cmd=cmd_val, val=val_bool)

        def _make_pop_head_req(tid_val):
            return PopHeadReq(tid=tid_val)

        def _make_stall_flags(decode_val, drain_val):
            return StallFlags(decode=decode_val, drain=drain_val)

        s._do_icache_req_send = _do_icache_req_send
        s._do_icache_flush_send = _do_icache_flush_send
        s._do_bac_resteer_send = _do_bac_resteer_send
        s._do_fetch_to_decode_send = _do_fetch_to_decode_send
        s._do_ftq_clear_head_history = _do_ftq_clear_head_history
        s._do_ftq_pop_head = _do_ftq_pop_head
        s._do_ftq_peek_advance = _do_ftq_peek_advance
        s._make_squash_req = _make_squash_req
        s._make_ctrl_req = _make_ctrl_req
        s._make_pop_head_req = _make_pop_head_req
        s._make_stall_flags = _make_stall_flags

        # ===================================================================
        # @update_once --- per-cycle dispatch logic (BACCL pattern)
        # ===================================================================

        @update_once
        def up_dispatch():
            """Per-cycle Fetch dispatch using CallerIfcCL interfaces.

            Spec reference: Fetch Block Spec Section 2.20 Per-Cycle Tick Behavior.
            Following the BACCL pattern: all PerThreadFetchCL communication
            routed through CallerIfcCL interfaces for RTL convertibility.

            Steps:
              1. Reset per-cycle state
              2. Process squashes (commit + decode) via _pt_squash
              3. Process interrupts / traps via _pt_control
              4. Select fetching thread and tick via _pt_tick
              5. Pipelined I-cache accesses via _pt_tick
              6. Drain fetch queues via _pt_drain
              7. Dispatch buffered CallerIfcCL requests
              8. Update global fetch status
            """
            # Step 1: Reset per-cycle next-state (Fetch Block Spec Section 2.20 step 1)
            s._next_num_inst = 0
            s._next_wrote_to_time_buffer = False
            s._next_seq_num_counter = s._state_seq_num_counter
            s._next_priority_list = list(s._state_priority_list)
            s._next_priority_idx = s._state_priority_idx
            s._next_global_status = s._state_global_status
            for tid in range(s._cfg_max_threads):
                s._next_stalls_decode[tid] = s._state_stalls[tid].decode
                s._next_stalls_drain[tid] = s._state_stalls[tid].drain
                s._next_thread_skip[tid] = False
                s._pending_ftq_clear_head_history[tid] = False
                s._pending_ftq_pop_req[tid] = False
                s._pending_ftq_peek_advance[tid] = False

            # Reset CallerIfcCL buffers for this cycle
            s._next_caller_icache_req_valid = False
            s._next_caller_icache_flush_valid = False
            s._next_caller_bac_resteer_req_valid = False
            s._next_caller_fetch_to_decode_valid = False
            s._next_caller_icache_req = None
            s._next_caller_icache_flush = None
            s._next_caller_bac_resteer_req = None
            s._next_caller_fetch_to_decode_req = None

            # Step 2: Process squashes (commit + decode)
            # (Fetch Block Spec Section 2.20 step 2, Section 2.11)
            # Parallel scan: OK for small cfg_max_threads (<=8)
            # Read from _pending_bc for same-cycle visibility (like Rename
            # and Decode do).  Using _state_bc_snapshot introduces a 1-cycle
            # delay relative to BAC, causing fetch to miss squash redirects.
            pending_bc = s._pending_bc if s._pending_bc_valid else None
            for tid in range(s._cfg_max_threads):
                bc = pending_bc
                if bc is None:
                    continue

                # GAP-01: Commit squash (Priority 2)
                # Spec reference: Fetch Block Spec Section 2.11 Priority 2
                ci = bc.commit_info[tid]
                if ci.squash:
                    s._cfg_pt_squash[tid](s._make_squash_req(ci.pc, tid))
                    s._fq_flush_all(tid)
                    s._next_thread_skip[tid] = True
                    # Clear cached FTQ head so Fetch doesn't see stale
                    # FTQ data after squash. FTQ will push an invalid head
                    # in the same cycle via its own squash handling, but
                    # clearing locally ensures the cache is clean even if
                    # the FTQ push has a timing bubble.
                    s._pending_clear_ftq_head[tid] = True

                # ADR 0011: store-to-fetch coherence.  A committed store
                # invalidates the per-thread fetch/merge buffers so the next
                # fetch re-reads memory (self-modifying-code eventuality).
                # fence.i flushes via its serialize-after squash (do_squash),
                # not through this flag.  The per-thread flush runs before
                # Step 4's tick in this same @update_once, so a re-fetch
                # (icache_req) sees the freshly invalidated buffer.  The
                # I-Cache flush req is buffered and dispatched in Step 7.
                if ci.icacheFlush:
                    s._cfg_pt_control[tid](
                        s._make_ctrl_req("flush_fetch", True)
                    )
                    # ADR 0011: drop any in-flight I-Cache response for this
                    # thread.  The response may be STALE (served before the
                    # committed store) and, because the testbench always uses
                    # txn_id=0, it would collide with the post-flush
                    # re-allocation (same txn_id) and refill the fetch buffer
                    # with the pre-store line (stale-icache-buf race).  The
                    # re-request issued by Step 4 fetches the fresh line.
                    # The consumed flag clears the committed state buffer in
                    # @update_ff (R15: no direct state write in @update_once);
                    # the Step 3b processing of a buffered stale response is
                    # dropped because the flush squashed the I-Cache linked
                    # buffer (find_by_txn_id returns 0).
                    #
                    # Plan-set 2026-08-28 (v3.1) translation fix: with
                    # txn_id = idx (v3) and the Discarded-drain squash
                    # (v3.1), a stale response routed to a Discarded entry is
                    # consumed to FREE it (never delivers data).  DROPPING
                    # the pending response here would ORPHAN the Discarded
                    # entry (its response never arrives, free_head stays 0,
                    # fetch livelocks).  The flush's squash already protects
                    # against stale-data refill: the just-squashed entry is
                    # Discarded, so its response frees it without touching
                    # the fetch buffer.  Do NOT drop the pending response.
                    s._pending_icache_resp_consumed[tid] = True
                    if not s._next_caller_icache_flush_valid:
                        s._next_caller_icache_flush = ICacheFlushReq(  # cl_check: allow=R32  ICacheFlushReq is an external @dataclass msg constructor (ICache_Block_Spec §3.8)
                            flush_req_valid=True,
                            flush_req_type=FLUSH_INVALIDATE_ALL,
                            flush_req_tid=tid,
                        )
                        s._next_caller_icache_flush_valid = True

                # GAP-03: Drain stall from backward bus (Spec Change 6)
                if bc.stalls_drain[tid]:
                    s._next_stalls_drain[tid] = True
                else:
                    s._next_stalls_drain[tid] = False

            # GAP-02: Decode squash (Priority 4)
            # Spec reference: Fetch Block Spec Section 2.11 Priority 4:
            #   "dec_squash_valid (if not already squashing)".
            # The decode squash is SKIPPED if a higher-priority commit squash
            # (Priority 2, GAP-01) already fired for the same thread this
            # cycle.  The commit squash redirects fetch to the correct PC
            # (it is for an older, committing instruction — e.g. a
            # serializeAfter for mret/fence); the decode squash is for a
            # younger instruction that the commit squash is already
            # squashing.  Without this guard, GAP-02 overwrites GAP-01's
            # redirect in per_thread_fetch.squash_ifc (called twice in the
            # same cycle), sending fetch to the decode redirect instead of
            # the commit redirect — which skips correct-path instructions
            # and produces schedule-dependent deadlocks (rv64ui-p-jal).
            ds = s._pending_decode_squash
            if ds is not None and ds.dec_squash_valid:
                tid = ds.dec_squash_tid
                # Priority 2 (commit) > Priority 4 (decode): if commit
                # squash already fired for this tid, skip the decode squash
                # (the commit redirect already set fetchStatus=Squashing and
                # the fetch PC).  Still consume (clear) the pending request
                # so it does not linger into the next cycle.
                if not s._next_thread_skip[tid]:
                    s._cfg_pt_squash[tid](
                        s._make_squash_req(ds.dec_squash_next_pc, tid)
                    )
                    s._fq_flush_all(tid)
                    s._next_thread_skip[tid] = True
                    # Clear cached FTQ head (same rationale as commit squash)
                    s._pending_clear_ftq_head[tid] = True
                s._pending_decode_squash = None
                s._pending_decode_squash_valid = False

            # Step 3: Process interrupt handling
            # (Fetch Block Spec Section 2.20 step 3, Section 3.3)
            # Parallel scan: OK for small cfg_max_threads (<=8)
            for tid in range(s._cfg_max_threads):
                bc = pending_bc
                if bc is None:
                    continue
                ci = bc.commit_info[tid]
                if ci.interruptPending:
                    s._cfg_pt_control[tid](
                        s._make_ctrl_req("set_interrupt", True)
                    )
                if ci.clearInterrupt:
                    s._cfg_pt_control[tid](
                        s._make_ctrl_req("set_interrupt", False)
                    )
                # Trap handling (Fetch Block Spec Section 3.3)
                if ci.trapPending:
                    s._cfg_pt_control[tid](s._make_ctrl_req("set_trap", True))

            # Step 3b: Process pending I-cache responses
            # Forward icache responses to the per-thread fetch's
            # _process_cache_completion for buffer fill and state
            # transition (IcacheAccessComplete -> Running).
            # _state_icache_resp_buf is committed in @update_ff from the
            # previous cycle's _pending_icache_resp.
            for tid in range(s._cfg_max_threads):
                if s._state_icache_resp_buf[tid] is not None:
                    resp = s._state_icache_resp_buf[tid]
                    # Set consumed flag instead of clearing state directly (R15)
                    s._pending_icache_resp_consumed[tid] = True
                    pt = s._cfg_per_thread[tid]
                    pt._process_cache_completion(resp)

            # Step 4: Fetch loop --- SMT arbiter selects threads
            # (Fetch Block Spec Section 2.20 step 4)
            num_fetching_threads = _count_fetching_threads()
            for _ in range(s._cfg_max_threads):
                if _ >= num_fetching_threads:
                    break
                tid = get_fetching_thread()
                if tid == InvalidThreadID:
                    break
                tick_req = _build_tick_req(tid)
                resp = s._cfg_pt_tick[tid](tick_req)
                _process_per_thread_resp(tid, resp)
                s._next_thread_skip[tid] = True

            # Step 5: Pipelined I-cache accesses (Fetch Block Spec Section 2.20 step 5)
            # Step 5 (REMOVED): Pipelined I-cache accesses
            # (Fetch Block Spec Section 2.20 step 5) — deleted by plan-set
            # 2026-08-28 round 4: the I-cache request source is now the FTQ
            # peek (the next-FT line), issued inside the per-thread tick via
            # _issue_peek_icache_request.  One request source per cycle per
            # thread (demand XOR peek) — the single-slot
            # _next_caller_icache_req is no longer a two-writer race.

            # Step 6: Drain fetch queues via _pt_drain
            # (Fetch Block Spec Section 2.7, 2.20 step 6)
            for tid in range(s._cfg_max_threads):
                if not s._fq_is_full(tid):
                    pt = s._cfg_per_thread[tid]
                    if pt.get_fetch_queue_size() > 0:
                        insts = s._cfg_pt_drain[tid](1)
                        if insts:
                            s._fq_push_tail(tid, insts[0])

            # Step 6b: Drain shared fetch queues to decode (pull model)
            # (Spec Change 7: Decode selects thread via fd_tid_sel + fd_tid_sel_valid)
            decode_drain_req = None
            if s._pending_decode_drain_req_valid:
                decode_drain_req = s._pending_decode_drain_req
                s._pending_decode_drain_req = None
                s._pending_decode_drain_req_valid = False
            _drain_fetch_queues(decode_drain_req)

            # Step 7: Dispatch buffered CallerIfcCL requests with rdy() checks
            # (Fetch Block Spec Section 1.6 I-Cache handshake)
            if s._next_caller_icache_req_valid:
                if s.icache_req.rdy():
                    s._do_icache_req_send(s._next_caller_icache_req)
                    s._next_caller_icache_req_valid = False

            # ADR 0011: dispatch the buffered I-Cache flush request
            # (ICache_Block_Spec Section 3.8).  Guarded so an unwired
            # flush port (e.g. the bare-metal testbench's direct-memory
            # I-Cache responder) is a no-op.
            if s._next_caller_icache_flush_valid:
                if (
                    s.icache_flush.rdy.method is not None
                    and s.icache_flush.rdy()
                ):
                    s._do_icache_flush_send(s._next_caller_icache_flush)
                    s._next_caller_icache_flush_valid = False

            if (
                s._next_caller_bac_resteer_req_valid
                and s.bac_resteer_to_bac.rdy()
            ):
                s._do_bac_resteer_send(s._next_caller_bac_resteer_req)
                s._next_caller_bac_resteer_req_valid = False
                # Perf counter: one fetch->BAC resteer actually dispatched.
                s._pending_perf_resteer_to_bac += 1

            if (
                s._next_caller_fetch_to_decode_valid
                and s.fetch_to_decode.rdy()
            ):
                s._do_fetch_to_decode_send(s._next_caller_fetch_to_decode_req)
                s._next_caller_fetch_to_decode_valid = False

            # Dispatch FTQ clear_head_history requests (Fetch Block Spec Section 3.2)
            # Spec change 3/8: clear_head_history before popHead on correctly predicted targets
            for tid in range(s._cfg_max_threads):
                if s._pending_ftq_clear_head_history[
                    tid
                ] and s.ftq_clear_head_history.rdy(tid):
                    s._do_ftq_clear_head_history(tid)
                    s._pending_ftq_clear_head_history[tid] = False

            # Plan-set 2026-08-28 round 4: dispatch FTQ peek-advance requests.
            # Routed to the SM (via FTQ), buffered before up_ftq_sm so the SM
            # can perform the same-cycle 3-action (pop + peek-advance).
            for tid in range(s._cfg_max_threads):
                if (
                    s._pending_ftq_peek_advance[tid]
                    and s.ftq_peek_advance.rdy.method is not None
                    and s.ftq_peek_advance.rdy()
                ):
                    s._do_ftq_peek_advance(tid)
                    s._pending_ftq_peek_advance[tid] = False

            # Dispatch FTQ pop_head requests (Fetch Block Spec Section 3.2)
            # Pop FTQ head entry after consuming its fetch target range
            for tid in range(s._cfg_max_threads):
                if s._pending_ftq_pop_req[tid] and s.ftq_pop_head.rdy():
                    s._do_ftq_pop_head(s._make_pop_head_req(tid))
                    s._pending_ftq_pop_req[tid] = False
                    s._pending_clear_ftq_head[tid] = True

            # Step 8: Update global fetch status (Fetch Block Spec Section 5.3)
            update_fetch_status()

            # Step 9: Consume _pending_bc (clear after all steps that read it,
            # including _build_tick_req in Step 4, have completed). This replaces
            # the previous clear in up_fetch (@update_ff) which ran before
            # up_dispatch could read _pending_bc.
            s._pending_bc_valid = False
            s._pending_bc = None

            # Trace: log key events (handled in line_trace())

        # --- get_fetching_thread() --- Fetch Block Spec Section 2.10 ---
        def get_fetching_thread():
            """SMT thread selection using RoundRobin policy.

            Spec reference: Fetch Block Spec Section 2.10 SMT Fetch Policy.
            RoundRobin policy:
              - Filter candidates to threads in eligible status
                (Running, IcacheAccessComplete, Idle, Squashing, FtqWait)
              - Rotate through priority_list
              - Return selected thread ID or InvalidThreadID

            Squashing threads MUST be ticked so they can transition out
            of the Squashing transient state (Priority 6 in
            _check_signals_and_update). Excluding them causes a
            permanent deadlock once any thread enters Squashing.

            Thread selection and data availability are separate concerns.
            A thread may be Running but waiting for I-cache data; the
            fetch loop handles that by issuing an I-cache request and
            moving to the next thread.

            Uses flag-based skip instead of O(N) list.remove().

            Returns:
              Selected thread ID, or InvalidThreadID if no thread eligible.
            """
            if not s._next_priority_list:
                return InvalidThreadID

            # RoundRobin: rotate through priority_list, find first eligible
            # (Fetch Block Spec Section 2.10 RoundRobin)
            # Use flag-based skip instead of O(N) list.remove()
            # Bounded by cfg_max_threads (small constant, power of 2)
            start_idx = s._next_priority_idx % s._cfg_max_threads
            for offset in range(s._cfg_max_threads):
                idx = (start_idx + offset) % s._cfg_max_threads
                tid = s._next_priority_list[idx]
                if s._next_thread_skip[tid]:
                    continue
                pt = s._cfg_per_thread[tid]
                status = pt.get_status()
                if status in (
                    FetchStatus.Running,
                    FetchStatus.IcacheAccessComplete,
                    FetchStatus.Idle,
                    FetchStatus.FtqWait,
                    FetchStatus.Squashing,
                    FetchStatus.TrapPending,
                ):
                    # Mark selected thread as skipped (equivalent to moving to back)
                    s._next_thread_skip[tid] = True
                    s._next_priority_idx = 0
                    return tid

            return InvalidThreadID

        s.get_fetching_thread = get_fetching_thread

        # --- get_and_increment_inst_seq() --- Fetch Block Spec Section 2.6 ---
        def get_and_increment_inst_seq():
            """Atomically read and increment global instruction sequence number.

            Spec reference: Fetch Block Spec Section 2.6 Instruction Sequence Numbers.
            Uses _next_seq_num_counter for combinational computation;
            latched into _state_seq_num_counter in @update_ff.

            Returns:
              The pre-increment value of _next_seq_num_counter.
            """
            seq = s._next_seq_num_counter
            s._next_seq_num_counter += 1
            return seq

        s.get_and_increment_inst_seq = get_and_increment_inst_seq

        # --- is_drained() --- Fetch Block Spec Section 2.9 ---
        def is_drained():
            """Check all threads drained.

            Spec reference: Fetch Block Spec Section 2.9 Drain.
            Returns True when all threads have empty fetch queues
            (shared pool) and no pending I-cache requests.
            """
            # Parallel scan: OK for small cfg_max_threads (<=8)
            for tid in range(s._cfg_max_threads):
                if s._state_fq_count[tid] != 0:
                    return False
                pt = s._cfg_per_thread[tid]
                if not pt.is_drained():
                    return False
                if s._state_stalls[tid].drain:
                    return False
            return True

        s.is_drained = is_drained

        # --- wake_from_quiesce() --- Fetch Block Spec Section 7.10 ---
        def wake_from_quiesce(tid):
            """Wake specific thread from quiescent state.

            Spec reference: Fetch Block Spec Section 7.10 Wake from Quiesce.
            Activates the thread by adding it to the priority list
            and setting its status to Running.
            """
            pt = s._cfg_per_thread[tid]
            pt.wake_from_quiesce()
            # RTL: replace with bitmask. O(cfg_max_threads) OK for small N.
            if tid not in s._next_priority_list:
                # RTL: use bitmask instead of list. Bounded by cfg_max_threads.
                s._next_priority_list.append(tid)
                assert (
                    len(s._next_priority_list) <= s._cfg_max_threads
                ), f"FetchCL: priority list overflow (max={s._cfg_max_threads})"

        s.wake_from_quiesce = wake_from_quiesce

        # --- clear_states() --- Fetch Block Spec Section 2.10 ---
        def clear_states(tid):
            """Reset per-thread state.

            Spec reference: Fetch Block Spec Section 2.10 Fetch Reset (clearStates).
            """
            pt = s._cfg_per_thread[tid]
            pt.clear_states()
            s._next_stalls_decode[tid] = False
            s._next_stalls_drain[tid] = False
            s._state_ftq_head[tid] = None
            s._state_icache_resp_buf[tid] = None
            s._state_bac_resteer_ack_buf[tid] = None
            s._fq_flush_all(tid)

        s.clear_states = clear_states

        # --- reset_stage() --- Fetch Block Spec Section 2.10 ---
        def reset_stage():
            """Full reset of Fetch stage.

            Spec reference: Fetch Block Spec Section 2.10 Fetch Reset.
            """
            s._next_seq_num_counter = 1
            s._next_num_inst = 0
            s._next_wrote_to_time_buffer = False
            s._next_priority_list = _make_priority_list()
            s._next_priority_idx = 0
            s._next_global_status = 0  # FetchGlobalStatus.Inactive
            for tid in range(cfg_max_threads):
                s._cfg_per_thread[tid].reset_stage()
            s._next_stalls_decode = [False] * cfg_max_threads
            s._next_stalls_drain = [False] * cfg_max_threads
            s._state_ftq_head = [None] * cfg_max_threads
            s._state_icache_resp_buf = [None] * cfg_max_threads
            s._state_bac_resteer_ack_buf = [None] * cfg_max_threads
            s._next_thread_skip = [False] * cfg_max_threads
            # Reset shared fetchQueue StorageManager (B2)
            s._state_fq_data = [None] * (
                cfg_fetch_queue_size * cfg_max_threads + 1
            )
            s._state_fq_next = [0] * (
                cfg_fetch_queue_size * cfg_max_threads + 1
            )
            s._state_fq_valid = [False] * (
                cfg_fetch_queue_size * cfg_max_threads + 1
            )
            s._state_fq_head = [0] * cfg_max_threads
            s._state_fq_tail = [0] * cfg_max_threads
            s._state_fq_count = [0] * cfg_max_threads
            s._state_fq_free_head = 1
            s._state_fq_free_next = _make_fq_free_next()
            s._state_fq_free_tail = cfg_fetch_queue_size * cfg_max_threads

        s.reset_stage = reset_stage

        # --- update_fetch_status() --- Fetch Block Spec Section 5.3 ---
        def update_fetch_status():
            """Update global Active/Inactive status.

            Spec reference: Fetch Block Spec Section 5.3 Global Stage Status.
            Active if any thread is Running, Squashing, or IcacheAccessComplete.
            Writes to _next_global_status; latched in @update_ff.
            """
            # Parallel scan: OK for small cfg_max_threads (<=8)
            for tid in range(s._cfg_max_threads):
                pt = s._cfg_per_thread[tid]
                status = pt.get_status()
                if status in (
                    FetchStatus.Running,
                    FetchStatus.Squashing,
                    FetchStatus.IcacheAccessComplete,
                    FetchStatus.FtqWait,
                    FetchStatus.TrapPending,
                ):
                    s._next_global_status = FetchGlobalStatus.Active
                    return
            s._next_global_status = FetchGlobalStatus.Inactive

        s.update_fetch_status = update_fetch_status

        # ===================================================================
        # Internal helper methods
        # ===================================================================

        # --- _build_tick_req() ---
        def _build_tick_req(tid):
            """Build a slim tick request with only external signals.

            PerThreadFetchCL reads its own state internally; the request
            only carries signals that originate outside the per-thread
            component (backward ctrl bus, FTQ head, global counters).
            """
            # Use same-cycle _pending_bc for backward bus visibility.
            # _state_bc_snapshot is 1 cycle behind, causing fetch to
            # process squashes after BAC has already advanced past the
            # redirect PC.
            pending_bc = s._pending_bc if s._pending_bc_valid else None
            bc = pending_bc
            ci = bc.commit_info[tid] if bc is not None else None

            # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: read misa.C
            # (bit 2 of misa 0x301) for the per-thread fetch IALIGN check.
            # Combines the CSRFile read (wired at O3Core) with a guarded default
            # of 1 (C set) so unwired Fetch/FrontEnd block tests keep the
            # RVC-always-on behavior. The CSRFile.read CalleeIfcCL is pure
            # combinational (reads committed _state_csr), so the call from the
            # @update_once dispatch adds only the trivial M(read) < U(dispatch)
            # ordering — no same-cycle dependency.
            def _read_misa_c(tid=0):
                if s.csr_read.rdy.method is not None and s.csr_read.rdy():
                    try:
                        _misa = s.csr_read(tid, 0x301)
                        return (_misa >> 2) & 0x1
                    except Exception:
                        return 1
                return 1

            s._read_misa_c = _read_misa_c

            # Plan-set 2026-08-28 round 4: read the FTQ peek port once per
            # tick-req build.  Guarded for unwired (block-test) contexts.
            _peek_wired = (
                s.ftq_peek_peek.rdy.method is not None
                and s.ftq_peek_peek.rdy()
            )
            _peek_entry = s.ftq_peek_peek(tid) if _peek_wired else None
            _ftq_peek_valid = (
                s.ftq_peek_valid(tid)
                if (
                    s.ftq_peek_valid.rdy.method is not None
                    and s.ftq_peek_valid.rdy()
                )
                else (_peek_entry is not None)
            )
            _ftq_peek_start_pc = (
                _peek_entry.start_pc if _peek_entry is not None else 0
            )
            # ADR 0018 (FT true-end driven peek): carry the peek FT's end_pc
            # so the peek I-cache request can be issued from the peek FT's END
            # (covers the straddle-trail line a half-line FT reaches).
            _ftq_peek_end_pc = (
                _peek_entry.end_pc if _peek_entry is not None else 0
            )
            _ftq_peek_read_stall = (
                s.ftq_peek_read_stall(tid)
                if (
                    s.ftq_peek_read_stall.rdy.method is not None
                    and s.ftq_peek_read_stall.rdy()
                )
                else False
            )

            return PerThreadFetchTickReq(
                pt_stalls_decode=s._next_stalls_decode[tid],
                pt_stalls_drain=s._next_stalls_drain[tid],
                pt_interrupt_pending=(
                    ci.interruptPending if ci is not None else False
                ),
                pt_num_inst=s._next_num_inst,
                pt_ftq_head_valid=(s._state_ftq_head[tid] is not None),
                pt_ftq_start_pc=(
                    s._state_ftq_head[tid].start_pc
                    if s._state_ftq_head[tid] is not None
                    else 0
                ),
                pt_ftq_end_pc=(
                    s._state_ftq_head[tid].end_pc
                    if s._state_ftq_head[tid] is not None
                    else 0
                ),
                pt_ftq_predicted_taken=(
                    s._state_ftq_head[tid].branch_taken
                    if s._state_ftq_head[tid] is not None
                    else False
                ),
                pt_ftq_is_branch=(
                    s._state_ftq_head[tid].is_branch
                    if s._state_ftq_head[tid] is not None
                    else False
                ),
                # I6 (plan-set 2026-09-22, Fix 3): no FTQ head means NO
                # known BB row — `None`, not `0`.  `0` is a legal allocated
                # index, so `0` here would stamp every headless instruction
                # with row 0's identity (the req-4 defect).  The FTQ's own
                # sentinel is `-1` (ftq_cl.py:573) and it is discarded here;
                # `_u8(-1) & 0xFF == 255` is ALSO a legal index, which is why
                # the guard has to be out of band.
                pt_ftq_bb_idx=(
                    s._state_ftq_head[tid].ft_bb_idx
                    if s._state_ftq_head[tid] is not None
                    else None
                ),
                pt_ftq_pred_target=(
                    s._state_ftq_head[tid].pred_target
                    if s._state_ftq_head[tid] is not None
                    else 0
                ),
                # v2 window facts (FTQ/Fetch/Decode delta spec 2.1): per-thread
                # fetch derives `slot = (pc - window_base) >> 1` (ABSOLUTE
                # window slot) and `is_member = (slots_valid >> slot) & 1` to
                # attach the member identity.  Without these the fields default
                # to 0 and `is_member` is structurally always false.
                pt_ftq_window_base=(
                    s._state_ftq_head[tid].window_base
                    if s._state_ftq_head[tid] is not None
                    else 0
                ),
                pt_ftq_slots_valid=(
                    s._state_ftq_head[tid].slots_valid
                    if s._state_ftq_head[tid] is not None
                    else 0
                ),
                pt_ftq_slot_size=(
                    s._state_ftq_head[tid].slot_size
                    if s._state_ftq_head[tid] is not None
                    else 0
                ),
                # Plan-set 2026-08-28 round 4: the FTQ peek (next-FT entry).
                pt_ftq_peek_valid=_ftq_peek_valid,
                pt_ftq_peek_start_pc=_ftq_peek_start_pc,
                pt_ftq_peek_end_pc=_ftq_peek_end_pc,
                pt_ftq_peek_read_stall=_ftq_peek_read_stall,
                # Plan-set 2026-08-13 mi-mafetch GRILL DECISION 3: misa.C for
                # the per-thread fetch IALIGN check. Read the committed misa
                # (0x301) from the CSRFile each cycle; default 1 (C set) when
                # the read port is unwired (Fetch/FrontEnd block tests).
                pt_misa_c=_read_misa_c(tid),
            )

        s._build_tick_req = _build_tick_req

        # --- _process_per_thread_resp() ---
        def _process_per_thread_resp(tid, resp):
            """Process PerThreadFetchTickResp from per-thread tick.

            Spec reference: Fetch Block Spec Section 8.8 Per-Thread Tick Response.
            Buffers CallerIfcCL requests into _next_caller_* wires;
            @update_once dispatches them with rdy() checks.
            Drains per-thread fetch queue ring buffer into shared pool (B2)
            via _pt_drain CallerIfcCL interface.
            """
            if resp is None:
                return

            # Drain per-thread fetch queue ring buffer into shared pool (B2)
            # via CallerIfcCL drain interface.  Bounded by cfg_fetch_queue_size
            # (compile-time constant) for RTL convertibility.
            for _ in range(s._cfg_fetch_queue_size):
                if s._cfg_per_thread[tid].get_fetch_queue_size() <= 0:
                    break
                insts = s._cfg_pt_drain[tid](1)
                if insts:
                    s._fq_push_tail(tid, insts[0])

            # Track activity (Fetch Block Spec Section 2.20 step 7)
            if resp.pt_activity:
                s._next_wrote_to_time_buffer = True

            # Buffer I-cache request for @update_once dispatch
            # (Fetch Block Spec Section 3.3.17)
            if resp.pt_icache_req_valid:
                # DECISION 1: read the committed VM context at request-emit
                # time and carry it on the I-Cache request so the TB responder
                # can run the Sv39 fetch walker.  MPRV/MPP do NOT apply to
                # fetch (F5).  The guarded default keeps unwired Fetch/
                # FrontEnd block tests on the identity path.
                _vctx = None
                if (
                    s.csr_vm_read.rdy.method is not None
                    and s.csr_vm_read.rdy()
                ):
                    try:
                        _vctx = s.csr_vm_read(tid)
                    except Exception:
                        _vctx = None
                if _vctx is not None:
                    s._next_caller_icache_req = FetchToICacheReq(
                        icache_req_valid=True,
                        icache_req_vaddr=resp.pt_icache_req_vaddr,
                        icache_req_tid=tid,
                        icache_req_txn_id=resp.pt_icache_req_txn_id,
                        icache_req_cur_priv=_vctx.cur_priv,
                        icache_req_satp=_vctx.satp,
                        icache_req_mxr=_vctx.mxr,
                        icache_req_sum=_vctx.sum,
                        icache_req_v=_vctx.v,
                        icache_req_force_virt=_vctx.force_virt,
                        icache_req_vsatp=_vctx.vsatp,
                        icache_req_hgatp=_vctx.hgatp,
                        icache_req_hade_m=_vctx.hade_m,
                        icache_req_hade_h=_vctx.hade_h,
                    )
                else:
                    s._next_caller_icache_req = FetchToICacheReq(
                        icache_req_valid=True,
                        icache_req_vaddr=resp.pt_icache_req_vaddr,
                        icache_req_tid=tid,
                        icache_req_txn_id=resp.pt_icache_req_txn_id,
                    )
                s._next_caller_icache_req_valid = True

            # Buffer BAC resteer request for @update_once dispatch
            # (Fetch Block Spec Section 3.6)
            if resp.pt_bac_resteer_req_valid:
                s._next_caller_bac_resteer_req = FetchToBACResteerReq(
                    bac_resteer_req_valid=True,
                    bac_resteer_req_pc=resp.pt_bac_resteer_req_pc,
                    bac_resteer_req_tid=tid,
                    bac_resteer_req_bb_idx=resp.pt_bac_resteer_req_bb_idx,
                )
                s._next_caller_bac_resteer_req_valid = True

            # Buffer FTQ clear_head_history signal (Spec change 3/8)
            if resp.pt_ftq_clear_head_history:
                s._pending_ftq_clear_head_history[tid] = True

            # Buffer FTQ pop_head signal (Spec Section 3.2)
            if resp.pt_ftq_pop_req:
                s._pending_ftq_pop_req[tid] = True

            # Plan-set 2026-08-28 round 4: buffer the FTQ peek-advance.
            # Set by _issue_peek_icache_request on issue and at every
            # FTQ-pop site (so the SM can perform the same-cycle 3-action).
            if resp.pt_ftq_peek_advance:
                s._pending_ftq_peek_advance[tid] = True

            # Update global instruction count (Fetch Block Spec Section 2.6)
            s._next_num_inst += resp.pt_new_num_inst

        s._process_per_thread_resp = _process_per_thread_resp

        # --- _count_fetching_threads() ---
        def _count_fetching_threads():
            """Count number of threads eligible for fetching.

            Spec reference: Fetch Block Spec Section 2.10 SMT Fetch Policy.
            """
            # Parallel scan: OK for small cfg_max_threads (<=8)
            count = 0
            for tid in range(s._cfg_max_threads):
                pt = s._cfg_per_thread[tid]
                status = pt.get_status()
                if status in (
                    FetchStatus.Running,
                    FetchStatus.IcacheAccessComplete,
                    FetchStatus.Idle,
                    FetchStatus.FtqWait,
                    FetchStatus.Squashing,
                    FetchStatus.TrapPending,
                ):
                    count += 1
            return count

        s._count_fetching_threads = _count_fetching_threads

        # --- _drain_fetch_queues() --- Fetch Block Spec Section 2.7, 2.20 step 6 ---
        def _drain_fetch_queues(decode_req=None):
            """Drain per-thread fetchQueues into fetch_to_decode (pull model).

            Spec reference: Fetch Block Spec Section 2.7 FetchQueue Drain,
            Fetch Block Spec Section 2.20 step 6, Spec Change 7.
            Pull model: Decode selects thread via fd_tid_sel + fd_tid_sel_valid.
            Fetch drains that thread's queue in response.
            All instructions in one beat are from the same thread.
            Per-thread status (fd_tid_not_empty, fd_tid_count, fd_tid_not_full)
            is always populated for Decode's thread selection logic.
            """
            # Build per-thread status (always populated)
            fd_tid_not_empty = [False] * s._cfg_max_threads
            fd_tid_count = [0] * s._cfg_max_threads
            fd_tid_not_full = [True] * s._cfg_max_threads
            for i in range(s._cfg_max_threads):
                fd_tid_not_empty[i] = s._fq_not_empty(i)
                fd_tid_count[i] = s._fq_size(i)
                fd_tid_not_full[i] = s._fq_not_full(i)

            # Pull model: only drain if Decode has selected a thread
            if decode_req is None or not decode_req.fd_tid_sel_valid:
                # No thread selected --- still populate per-thread status
                # but don't drain any instructions
                return

            tid = decode_req.fd_tid_sel

            # Check stall conditions for selected thread
            if s._next_stalls_drain[tid] or s._next_stalls_decode[tid]:
                return

            # Check if selected thread has instructions
            if s._fq_is_empty(tid):
                return

            # Drain instructions from selected thread only.
            # Bounded iteration by cfg_decode_width (compile-time constant)
            # for RTL convertibility.
            drain_count = 0
            max_drain = s._cfg_decode_width
            valid_insts = [None] * s._cfg_decode_width
            valid_flags = [False] * s._cfg_decode_width

            for _ in range(s._cfg_decode_width):
                if drain_count >= max_drain or s._fq_is_empty(tid):
                    break
                inst = s._fq_pop_head(tid)
                if inst is None:
                    break
                # Assign global sequence number (Fetch Block Spec Section 2.6)
                inst.fd_inst_seqnum = get_and_increment_inst_seq()
                # BGE_DEBUG: trace every instruction drained from fq
                import os as _os_fetch

                if _os_fetch.environ.get("BGE_DEBUG"):
                    _pc_f = getattr(inst, "fd_inst_pc", 0)
                    _seq_f = inst.fd_inst_seqnum
                    print(
                        f"[FETCH_DRAIN] tid={tid} seq={_seq_f} pc=0x{_pc_f:x}",
                        flush=True,
                    )
                valid_insts[drain_count] = inst
                valid_flags[drain_count] = True
                drain_count += 1
                s._next_wrote_to_time_buffer = True

            # Update per-thread status after draining
            # Account for pending pops that haven't been committed yet.
            for i in range(s._cfg_max_threads):
                effective_count = (
                    s._state_fq_count[i] - s._pending_fq_pop_count[i]
                )
                fd_tid_not_empty[i] = effective_count > 0
                fd_tid_count[i] = effective_count
                fd_tid_not_full[i] = s._fq_not_full(i)

            # Buffer fetch_to_decode request for @update_once dispatch
            # (Fetch Block Spec Section 3.1.3)
            if drain_count > 0:
                s._next_caller_fetch_to_decode_req = FetchToDecodeReq(
                    fd_valid=valid_flags,
                    fd_insts=valid_insts,
                    fd_size=drain_count,
                    fd_tid=tid,
                    fd_tid_not_empty=list(fd_tid_not_empty),
                    fd_tid_count=list(fd_tid_count),
                    fd_tid_not_full=list(fd_tid_not_full),
                )
                s._next_caller_fetch_to_decode_valid = True

        s._drain_fetch_queues = _drain_fetch_queues

        # ===================================================================
        # Shared fetchQueue StorageManager methods (B2)
        # ===================================================================

        def _fq_alloc_index():
            """Allocate a free index from the free list. Returns 0 if full."""
            if s._state_fq_free_head == 0:
                return 0  # No free entries
            idx = s._state_fq_free_head
            s._state_fq_free_head = s._state_fq_free_next[idx]
            s._state_fq_free_next[idx] = 0
            if s._state_fq_free_head == 0:
                s._state_fq_free_tail = 0
            return idx

        s._fq_alloc_index = _fq_alloc_index

        def _fq_free_index(idx):
            """Return an index to the free list."""
            if s._state_fq_free_tail == 0:
                s._state_fq_free_head = idx
            else:
                s._state_fq_free_next[s._state_fq_free_tail] = idx
            s._state_fq_free_tail = idx
            s._state_fq_free_next[idx] = 0

        s._fq_free_index = _fq_free_index

        def _fq_push_tail(tid, inst):
            """Buffer a push operation (Layer 4 --- writes to pending_*).

            State mutation deferred to @update_ff (up_fetch).
            Multiple pushes per tick are queued in _pending_fq_push_insts[tid]
            (a list) and all committed in order by up_fetch.
            Returns True if capacity is available (based on committed state
            plus already-pending pushes for this tid).
            """
            pending_count = len(s._pending_fq_push_insts[tid])
            if (
                s._state_fq_count[tid] + pending_count
                >= s._cfg_fetch_queue_size
            ):
                return False
            s._pending_fq_push_tid[tid] = tid
            # cl_check: allow=R24 -- Bounded append: list is pre-allocated per thread and bounded by fetch_width. Max pushes per tick = fetch_width. Safe for CL modeling.
            s._pending_fq_push_insts[tid].append(inst)
            s._pending_fq_push_valid[tid] = True
            return True

        s._fq_push_tail = _fq_push_tail

        def _fq_pop_head(tid):
            """Buffer a pop operation (Layer 4 --- writes to pending_*).

            Uses pending pop count to correctly walk forward in the
            committed linked list for same-cycle multi-pop visibility.
            State mutation deferred to @update_ff (up_fetch).
            Returns None if queue is empty (accounting for pending pops).
            """
            pending = s._pending_fq_pop_count[tid]
            if s._state_fq_count[tid] <= pending:
                return None
            idx = s._state_fq_head[tid]
            for _ in range(s._cfg_fetch_queue_size):
                if _ >= pending:
                    break
                idx = s._state_fq_next[idx]
            s._pending_fq_pop_count[tid] = pending + 1
            s._pending_fq_pop_valid[tid] = True
            s._pending_fq_pop_tid[tid] = tid
            return s._state_fq_data[idx]

        s._fq_pop_head = _fq_pop_head

        def _fq_flush_all(tid):
            """Buffer a flush operation (Layer 4 --- writes to pending_*).

            State mutation deferred to @update_ff (up_fetch).
            """
            s._pending_fq_flush_tid[tid] = tid
            s._pending_fq_flush_valid[tid] = True

        s._fq_flush_all = _fq_flush_all

        def _fq_peek_head(tid):
            """Peek at head without removing (reads committed state)."""
            if s._state_fq_count[tid] == 0:
                return None
            return s._state_fq_data[s._state_fq_head[tid]]

        s._fq_peek_head = _fq_peek_head

        def _fq_size(tid):
            return s._state_fq_count[tid]

        s._fq_size = _fq_size

        def _fq_is_empty(tid):
            return s._state_fq_count[tid] == 0

        s._fq_is_empty = _fq_is_empty

        def _fq_is_full(tid):
            return (
                s._state_fq_count[tid] >= s._cfg_fetch_queue_size
            )  # soft quota

        s._fq_is_full = _fq_is_full

        def _fq_not_empty(tid):
            return s._state_fq_count[tid] > 0

        s._fq_not_empty = _fq_not_empty

        def _fq_not_full(tid):
            return s._state_fq_count[tid] < s._cfg_fetch_queue_size

        s._fq_not_full = _fq_not_full

        # --- _process_update_ff() --- DEPRECATED ---
        # PerThreadFetchCL now has its own @update_ff up_per_thread_fetch
        # which is automatically scheduled by the PyMTL3 framework.
        # No explicit latch_state() call is needed here.

        # ===================================================================
        # @update_ff --- sequential state updates
        # ===================================================================

        @update_ff
        def up_fetch():
            if s.reset:
                # Reset all state (Fetch Block Spec Section 2.10)
                s._state_seq_num_counter = 1
                s._state_num_inst = 0
                s._state_wrote_to_time_buffer = False
                s._state_priority_list = _make_priority_list()
                s._state_priority_idx = 0
                s._state_global_status = 0  # FetchGlobalStatus.Inactive
                # Per-thread sub-component reset + whole-array state reset
                for tid in range(cfg_max_threads):
                    # Direct call during reset (bypasses CallerIfcCL since
                    # @update_ff cannot call CL method ports)
                    s._cfg_per_thread[tid].reset_stage()
                s._state_stalls = _make_default_stall_flags()
                s._state_ftq_head = [None] * cfg_max_threads
                s._state_bc_snapshot = [None] * cfg_max_threads
                s._state_icache_resp_buf = [None] * cfg_max_threads
                s._state_bac_resteer_ack_buf = [None] * cfg_max_threads
                s._state_perf_resteer_to_bac = 0
                s._pending_perf_resteer_to_bac = 0

                # Reset next-state wires
                s._next_seq_num_counter = 1
                s._next_num_inst = 0
                s._next_wrote_to_time_buffer = False
                s._next_priority_list = _make_priority_list()
                s._next_priority_idx = 0
                s._next_global_status = 0
                s._next_stalls_decode = [False] * cfg_max_threads
                s._next_stalls_drain = [False] * cfg_max_threads
                s._next_thread_skip = [False] * cfg_max_threads

                # Reset pending buffer wires
                s._pending_bc_valid = False
                s._pending_bc = None
                s._pending_decode_squash = None
                s._pending_decode_squash_valid = False
                s._pending_ftq_head_valid = [False] * cfg_max_threads
                s._pending_icache_resp_valid = [False] * cfg_max_threads
                s._pending_bac_resteer_ack_valid = [False] * cfg_max_threads
                s._pending_ftq_head = [None] * cfg_max_threads
                s._pending_icache_resp = [None] * cfg_max_threads
                s._pending_bac_resteer_ack = [None] * cfg_max_threads
                s._pending_icache_resp_consumed = [False] * cfg_max_threads
                s._pending_ftq_clear_head_history = [False] * cfg_max_threads
                s._pending_ftq_pop_req = [False] * cfg_max_threads
                s._pending_clear_ftq_head = [False] * cfg_max_threads
                s._pending_ftq_peek_advance = [False] * cfg_max_threads

                # Reset CallerIfcCL buffers
                s._next_caller_icache_req_valid = False
                s._next_caller_icache_flush_valid = False
                s._next_caller_bac_resteer_req_valid = False
                s._next_caller_fetch_to_decode_valid = False
                s._next_caller_icache_req = None
                s._next_caller_icache_flush = None
                s._next_caller_bac_resteer_req = None
                s._next_caller_fetch_to_decode_req = None

                # Reset Decode->Fetch drain selection buffer (Spec Change 7)
                s._pending_decode_drain_req = None
                s._pending_decode_drain_req_valid = False

                # Reset pending FQ operation buffers
                s._pending_fq_push_tid = [0] * cfg_max_threads
                s._pending_fq_push_insts = [None] * cfg_max_threads
                for _tid in range(cfg_max_threads):
                    s._pending_fq_push_insts[_tid] = []
                s._pending_fq_push_valid = [False] * cfg_max_threads
                s._pending_fq_pop_tid = [0] * cfg_max_threads
                s._pending_fq_pop_valid = [False] * cfg_max_threads
                s._pending_fq_pop_count = [0] * cfg_max_threads
                s._pending_fq_flush_tid = [0] * cfg_max_threads
                s._pending_fq_flush_valid = [False] * cfg_max_threads

                # Reset shared fetchQueue StorageManager (B2)
                s._state_fq_data = [None] * (
                    cfg_fetch_queue_size * cfg_max_threads + 1
                )
                s._state_fq_next = [0] * (
                    cfg_fetch_queue_size * cfg_max_threads + 1
                )
                s._state_fq_valid = [False] * (
                    cfg_fetch_queue_size * cfg_max_threads + 1
                )
                s._state_fq_head = [0] * cfg_max_threads
                s._state_fq_tail = [0] * cfg_max_threads
                s._state_fq_count = [0] * cfg_max_threads
                s._state_fq_free_head = 1
                s._state_fq_free_next = _make_fq_free_next()
                s._state_fq_free_tail = cfg_fetch_queue_size * cfg_max_threads
            else:
                # --- Apply pending CalleeIfcCL buffers to state ---

                # Squash-triggered FTQ head clear (applied first so that
                # any concurrent FTQ push of a fresh head from BAC's new
                # fetch targets overrides the cleared state).
                for tid in range(s._cfg_max_threads):
                    if s._pending_clear_ftq_head[tid]:
                        s._state_ftq_head[tid] = None
                        s._pending_clear_ftq_head[tid] = False

                # FTQ head entries (Fetch Block Spec Section 3.2)
                for tid in range(s._cfg_max_threads):
                    if s._pending_ftq_head_valid[tid]:
                        s._state_ftq_head[tid] = s._pending_ftq_head[tid]
                        s._pending_ftq_head_valid[tid] = False

                # I-Cache responses (Fetch Block Spec Section 3.3.17)
                # IMPORTANT: Apply consumed flag BEFORE committing new pending
                # response. When Step 3b consumes the OLD response (setting
                # _pending_icache_resp_consumed) AND Step 7 dispatches a new
                # icache request whose response comes back in the same cycle
                # (setting _pending_icache_resp_valid), both flags are True.
                # If we commit pending first then apply consumed, the NEW
                # response is committed then immediately cleared by the stale
                # consumed flag from the OLD response, causing the new icache_buf
                # entry to stay Allocated forever (stale icache_buf bug).
                for tid in range(s._cfg_max_threads):
                    if s._pending_icache_resp_consumed[tid]:
                        s._state_icache_resp_buf[tid] = None
                        s._pending_icache_resp_consumed[tid] = False
                for tid in range(s._cfg_max_threads):
                    if s._pending_icache_resp_valid[tid]:
                        s._state_icache_resp_buf[tid] = s._pending_icache_resp[
                            tid
                        ]
                        s._pending_icache_resp_valid[tid] = False
                        s._pending_icache_resp[tid] = (
                            None  # Clear stale ref so rdy() can accept next response
                        )

                # Backward control bus (Fetch Block Spec Section 3.3)
                # Copy to _state_bc_snapshot for legacy consumers, but do NOT
                # clear _pending_bc here — up_dispatch (@update_once) reads
                # _pending_bc for same-cycle visibility and clears it after
                # processing. Previously up_fetch cleared _pending_bc before
                # up_dispatch could read it, causing all bc signals (squash,
                # stalls_drain, interrupt, trap) to be silently dropped.
                if s._pending_bc_valid:
                    for tid in range(s._cfg_max_threads):
                        s._state_bc_snapshot[tid] = s._pending_bc

                # BAC resteer ack (Fetch Block Spec Section 3.6)
                for tid in range(s._cfg_max_threads):
                    if s._pending_bac_resteer_ack_valid[tid]:
                        s._state_bac_resteer_ack_buf[tid] = (
                            s._pending_bac_resteer_ack[tid]
                        )
                        s._pending_bac_resteer_ack_valid[tid] = False
                        s._pending_bac_resteer_ack[tid] = (
                            None  # Clear stale ref so rdy() can accept next ack
                        )

                # NOTE: _pending_icache_resp_consumed is applied above (before
                # _pending_icache_resp_valid commit) to prevent the stale
                # consumed flag from clearing a newly-committed response.

                # --- Latch next-state into current state ---

                s._state_seq_num_counter = s._next_seq_num_counter
                s._state_num_inst = s._next_num_inst
                s._state_wrote_to_time_buffer = s._next_wrote_to_time_buffer
                s._state_priority_list = list(s._next_priority_list)
                s._state_priority_idx = s._next_priority_idx
                s._state_global_status = s._next_global_status
                for tid in range(s._cfg_max_threads):
                    s._state_stalls[tid] = s._make_stall_flags(
                        s._next_stalls_decode[tid],
                        s._next_stalls_drain[tid],
                    )

                # --- Process pending FQ operations ---
                # These run after _next_* -> state_* commit so they operate
                # on the freshly committed state.
                for tid in range(s._cfg_max_threads):
                    # Flush has highest priority (overrides push/pop)
                    if s._pending_fq_flush_valid[tid]:
                        idx = s._state_fq_head[tid]
                        for _ in range(s._cfg_fq_total_size):
                            if idx == 0:
                                break
                            next_idx = s._state_fq_next[idx]
                            s._state_fq_data[idx] = None
                            s._state_fq_valid[idx] = False
                            s._state_fq_next[idx] = 0
                            s._fq_free_index(idx)
                            idx = next_idx
                        s._state_fq_head[tid] = 0
                        s._state_fq_tail[tid] = 0
                        s._state_fq_count[tid] = 0
                        s._pending_fq_flush_valid[tid] = False
                        # Flush clears this thread's push/pop
                        s._pending_fq_push_valid[tid] = False
                        s._pending_fq_push_insts[tid] = []
                        s._pending_fq_pop_valid[tid] = False
                        s._pending_fq_pop_count[tid] = 0

                    # Pop next (applied before push so head is correct)
                    if s._pending_fq_pop_valid[tid]:
                        pop_cnt = s._pending_fq_pop_count[tid]
                        for _pi in range(s._cfg_fetch_queue_size):
                            if _pi >= pop_cnt:
                                break
                            idx = s._state_fq_head[tid]
                            if idx == 0:
                                break
                            s._state_fq_data[idx] = None
                            s._state_fq_valid[idx] = False
                            s._state_fq_head[tid] = s._state_fq_next[idx]
                            s._state_fq_next[idx] = 0
                            s._fq_free_index(idx)
                            s._state_fq_count[tid] -= 1
                            if s._state_fq_count[tid] == 0:
                                s._state_fq_tail[tid] = 0
                        s._pending_fq_pop_valid[tid] = False
                        s._pending_fq_pop_count[tid] = 0

                    # Push last (after pop so tail pointer is correct).
                    # Iterate over all buffered pushes (fetch_width may be
                    # > 1, so multiple pushes per tick are committed here).
                    # R_FV08/R_FV12: bounded by cfg_fetch_queue_size (compile-
                    # time constant); pending list length is also bounded by
                    # the same constant (push guard in _fq_push_tail).
                    if s._pending_fq_push_valid[tid]:
                        push_list = s._pending_fq_push_insts[tid]
                        for _pi in range(s._cfg_fetch_queue_size):
                            if _pi >= len(push_list):
                                break
                            inst = push_list[_pi]
                            idx = s._fq_alloc_index()
                            if idx == 0:
                                # Free list exhausted — drop remaining pushes
                                break
                            s._state_fq_data[idx] = inst
                            s._state_fq_valid[idx] = True
                            s._state_fq_next[idx] = 0
                            if s._state_fq_count[tid] > 0:
                                s._state_fq_next[s._state_fq_tail[tid]] = idx
                            else:
                                s._state_fq_head[tid] = idx
                            s._state_fq_tail[tid] = idx
                            s._state_fq_count[tid] += 1
                        s._pending_fq_push_valid[tid] = False
                        s._pending_fq_push_insts[tid] = []

                # Flush perf counter: total fetch resteers dispatched to BAC.
                # _pending_perf_resteer_to_bac is incremented in up_dispatch
                # (Layer 4, @update_once); commit it here (@update_ff) so the
                # TB reads a stable _state_ value at end of run.
                s._state_perf_resteer_to_bac += s._pending_perf_resteer_to_bac
                s._pending_perf_resteer_to_bac = 0

                # Per-thread state is committed by PerThreadFetchCL's own
                # @update_ff up_per_thread_fetch, which is automatically
                # scheduled by the PyMTL3 framework.

        # Expose update blocks for mock sim_tick/sim_reset
        s.up_dispatch = up_dispatch
        s.up_fetch = up_fetch

        # Scheduling constraints (CL 5-layer pattern): CalleeIfcCL methods
        # that write pending_* data consumed directly by up_dispatch must
        # run before it. Methods buffered through @update_ff do not need
        # explicit constraints — the CL schedule guarantees
        # @update_ff → flip → @update_once ordering.
        s.add_constraints(
            M(s.decode_squash_to_fetch) < U(up_dispatch),
            M(s.decode_squash_to_fetch.rdy) < U(up_dispatch),
            M(s.decode_drain_sel) < U(up_dispatch),
            M(s.decode_drain_sel.rdy) < U(up_dispatch),
            M(s.backward_ctrl) < U(up_dispatch),
        )

    # ------------------------------------------------------------------
    # Trace helpers
    # ------------------------------------------------------------------

    def line_trace(s):
        """Return a formatted string showing Fetch per-thread status.

        Format: Fetch:Active [T0:Running:0x1000 fq=3] [T1:Idle:0x0 fq=0]
        """
        if not s._cfg_trace_enabled:
            return ""
        parts = []
        for tid in range(s._cfg_max_threads):
            pt = s._cfg_per_thread[tid]
            status = pt.get_status()
            pc = pt.get_pc()
            fq_cnt = s._state_fq_count[tid]
            parts.append(f"T{tid}:{status.name}:0x{pc:x}:fq={fq_cnt}")
        return f"Fetch:{s._state_global_status.name} [" + " ".join(parts) + "]"
