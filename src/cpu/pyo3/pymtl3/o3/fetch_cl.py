"""FetchCL — Fetch stage orchestrator (CL implementation).

Spec reference: Fetch Block Spec Sections 1-9

Orchestrates per-thread fetch state machines (PerThreadFetchCL) with
SMT round-robin arbitration. Decoupled front-end mode only.

Interface Contract:
  - sim_tick():  Drive one cycle (up_dispatch → up_tick → up_fetch)
  - sim_reset(): Reset state for one cycle
  - CalleeIfcCL: ftq_from, icache_resp, itlb_resp, backward_ctrl, bac_resteer_from_bac
  - CallerIfcCL: fetch_to_decode, icache_req, itlb_req, bac_resteer_to_bac

State Invariants:
  - _seq_num_counter monotonically increasing (starts at 1)
  - _priority_list contains exactly max_threads entries
  - _global_status in {Active, Inactive}
"""

import os
import sys
from enum import IntEnum

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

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
from .interfaces.fetch_itlb_ifc import (
    FetchToITLBReq,
    ITLBToFetchResp,
)
from .interfaces.ftq_fetch_ifc import (
    FtqHeadEntry,
    FtqToFetchReq,
)
from .interfaces.per_thread_fetch_ifc import (
    PerThreadFetchTickReq,
    PerThreadFetchTickResp,
)
from .interfaces.update_predecode_ifc import (
    UpdatePreDecodeReq,
    UpdatePreDecodeResp,
)
from .interfaces.updatepc_ifc import (
    UpdatePCReq,
    UpdatePCResp,
)
from .params import O3Params as P
from .per_thread_fetch_cl import (
    FetchStatus,
    PerThreadFetchCL,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

InvalidThreadID = -1  # Sentinel for no eligible thread (Section 2.10)


class FetchGlobalStatus(IntEnum):
    Inactive = 0
    Active = 1


# ---------------------------------------------------------------------------
# Stall flags per thread (Section 2.9)
# ---------------------------------------------------------------------------


class StallFlags:
    """Per-thread stall flags.

    Spec reference: Section 2.9 Stall Sources.
    """

    def __init__(self):
        self.decode = False
        self.drain = False


class FetchCL(Component):
    """Fetch stage --- orchestrates per-thread fetch operations.

    Decoupled front-end mode only (Section 9.1 design choices).
    Per-thread fetch state machines (PerThreadFetchCL) with SMT arbitration.
    RoundRobin SMT policy only (initial implementation).

    Interface contract:
      - sim_tick(): Drive one cycle via framework (up_dispatch → up_tick → up_fetch).
      - sim_reset(): Reset state for one cycle via framework.

    Architectural note — direct sub-component calls
    ------------------------------------------------
    This component directly calls PerThreadFetchCL methods (e.g.,
    ``pt.tick()``, ``pt.do_squash()``) instead of going through
    CallerIfcCL/CalleeIfcCL interfaces. This is an accepted pattern
    for CL simulation where the parent has full ownership of
    sub-components. For RTL conversion, these direct calls must be
    replaced with proper CallerIfcCL/CalleeIfcCL connections.

    Spec reference: Fetch Block Spec Sections 1-9.
    """

    def construct(
        s,
        fetch_width=P.MaxWidth,
        max_threads=P.MaxThreads,
        fetch_queue_size=P.FetchQueueDepth,
        fetch_buffer_size=16,
        cache_blk_size=64,
        inst_size=P.InstSizeBytes,
        decode_width=P.MaxWidth,
        max_ft_per_cycle=2,
        max_taken_pred_per_cycle=2,
    ):
        s._fetch_width = fetch_width
        s._max_threads = max_threads
        s._fetch_queue_size = fetch_queue_size
        s._fetch_buffer_size = fetch_buffer_size
        s._cache_blk_size = cache_blk_size
        s._inst_size = inst_size
        s._decode_width = decode_width
        s._max_ft_per_cycle = max_ft_per_cycle  # RESERVED for future fetch-width gating; not yet implemented
        s._max_taken_pred_per_cycle = max_taken_pred_per_cycle  # RESERVED for future fetch-width gating; not yet implemented

        # --- Instantiate sub-components ---
        # PerThreadFetchCL: per-thread fetch state machines (Section 2.8)
        s._per_thread = [
            PerThreadFetchCL(
                tid=i,
                fetch_width=fetch_width,
                fetch_queue_size=fetch_queue_size,
                fetch_buffer_size=fetch_buffer_size,
                cache_blk_size=cache_blk_size,
                inst_size=inst_size,
            )
            for i in range(max_threads)
        ]

        # ===================================================================
        # Current-cycle state (latched in @update_ff)
        # ===================================================================

        # Global instruction sequence number counter (Section 2.6)
        s._seq_num_counter = 1  # Starts at 1 per spec
        # Global instruction count for current cycle (Section 2.20)
        s._num_inst = 0
        # Activity tracking flag (Section 2.20 step 7)
        s._wrote_to_time_buffer = False
        # Round-robin priority list for SMT (Section 2.10)
        s._priority_list = list(range(max_threads))
        # Current priority index (Section 2.10)
        s._priority_idx = 0
        # Global fetch status: Active/Inactive (Section 5.3)
        s._global_status = FetchGlobalStatus.Inactive
        # Rotating priority counter for drain (Section 2.7)
        s._drain_priority_counter = 0
        # Per-thread stall flags (Section 2.9)
        s._stalls = [StallFlags() for _ in range(max_threads)]
        # Per-thread pipelined prefetch flags (Section 2.20 step 5)
        s._issue_pipelined_ifetch = [False] * max_threads

        # Per-thread cached state (latched from pending buffers in @update_ff)
        s._ftq_head = [None] * max_threads
        s._bc_snapshot = [None] * max_threads
        s._icache_resp_buf = [None] * max_threads
        s._itlb_resp_buf = [None] * max_threads
        s._bac_resteer_ack_buf = [None] * max_threads

        # ===================================================================
        # Next-cycle wire variables (written by tick(), latched in @update_ff)
        # ===================================================================

        s._next_seq_num_counter = s._seq_num_counter
        s._next_num_inst = 0
        s._next_wrote_to_time_buffer = False
        s._next_priority_list = list(s._priority_list)
        s._next_priority_idx = 0
        s._next_global_status = s._global_status
        s._next_drain_priority_counter = 0
        s._next_stalls_decode = [False] * max_threads
        s._next_stalls_drain = [False] * max_threads
        s._next_issue_pipelined_ifetch = [False] * max_threads

        # ===================================================================
        # Pending buffer wires --- written by CalleeIfcCL methods,
        # applied to state in @update_ff
        # ===================================================================

        s._pending_ftq_head = [None] * max_threads
        s._pending_ftq_head_valid = [False] * max_threads
        s._pending_icache_resp = [None] * max_threads
        s._pending_icache_resp_valid = [False] * max_threads
        s._pending_itlb_resp = [None] * max_threads
        s._pending_itlb_resp_valid = [False] * max_threads
        s._pending_bc = None
        s._pending_bc_valid = False
        s._pending_bac_resteer_ack = [None] * max_threads
        s._pending_bac_resteer_ack_valid = [False] * max_threads

        # ===================================================================
        # CallerIfcCL request buffers --- written by tick(),
        # dispatched in @update_once with rdy() check
        # ===================================================================

        s._caller_icache_req = None
        s._caller_icache_req_valid = False
        s._caller_itlb_req = None
        s._caller_itlb_req_valid = False
        s._caller_bac_resteer_req = None
        s._caller_bac_resteer_req_valid = False
        s._caller_fetch_to_decode_req = None
        s._caller_fetch_to_decode_valid = False

        # ===================================================================
        # CalleeIfcCL --- incoming interfaces (buffer into pending wires)
        # ===================================================================

        # FTQ -> Fetch (Section 3.2)
        def ftq_from_method(req):
            """Receive FtqToFetchReq from FTQ.  Buffer into pending wires.

            Spec reference: Section 3.2 FTQ -> Fetch interface.
            """
            if req is None:
                return
            for tid in range(s._max_threads):
                if req.ftq_head_valid and req.ftq_head_entry is not None:
                    s._pending_ftq_head[tid] = req.ftq_head_entry
                    s._pending_ftq_head_valid[tid] = True
                else:
                    s._pending_ftq_head[tid] = None
                    s._pending_ftq_head_valid[tid] = True

        s.ftq_from = CalleeIfcCL(method=ftq_from_method, rdy=lambda: True)

        # I-Cache -> Fetch (Section 3.3.17)
        def icache_resp_method(req):
            """Receive ICacheToFetchResp from I-Cache.  Buffer into pending wires.

            Spec reference: Section 3.3.17 I-Cache -> Fetch interface.
            """
            if req is None or not req.icache_resp_valid:
                return
            for tid in range(s._max_threads):
                s._pending_icache_resp[tid] = req
                s._pending_icache_resp_valid[tid] = True

        s.icache_resp = CalleeIfcCL(
            method=icache_resp_method, rdy=lambda: True
        )

        # ITLB -> Fetch (Section 3.3.16)
        def itlb_resp_method(req):
            """Receive ITLBToFetchResp from ITLB.  Buffer into pending wires.

            Spec reference: Section 3.3.16 ITLB -> Fetch interface.
            """
            if req is None or not req.itlb_resp_valid:
                return
            for tid in range(s._max_threads):
                s._pending_itlb_resp[tid] = req
                s._pending_itlb_resp_valid[tid] = True

        s.itlb_resp = CalleeIfcCL(method=itlb_resp_method, rdy=lambda: True)

        # Backward control bus (Section 3.3)
        def backward_ctrl_method(req):
            """Receive BackwardCtrlBus from backward bus.  Buffer into pending wire.

            Spec reference: Section 3.3 Backward Control Bus.
            """
            if req is None:
                return
            s._pending_bc = req
            s._pending_bc_valid = True

        s.backward_ctrl = CalleeIfcCL(
            method=backward_ctrl_method, rdy=lambda: True
        )

        # BAC resteer ack (Section 3.6)
        def bac_resteer_from_bac_method(resp):
            """Receive BACToFetchResteerResp (ack) from BAC.  Buffer into pending wires.

            Spec reference: Section 3.6 Fetch -> BAC: bac_resteer.
            """
            if resp is None:
                return
            for tid in range(s._max_threads):
                s._pending_bac_resteer_ack[tid] = resp
                s._pending_bac_resteer_ack_valid[tid] = True

        s.bac_resteer_from_bac = CalleeIfcCL(
            method=bac_resteer_from_bac_method, rdy=lambda: True
        )

        # ===================================================================
        # CallerIfcCL --- outgoing interfaces
        # ===================================================================

        # Fetch -> Decode (Section 3.1.3)
        s.fetch_to_decode = CallerIfcCL(Type=FetchToDecodeReq)
        # Fetch -> I-Cache (Section 3.3.17)
        s.icache_req = CallerIfcCL(Type=FetchToICacheReq)
        # Fetch -> ITLB (Section 3.3.16)
        s.itlb_req = CallerIfcCL(Type=FetchToITLBReq)
        # Fetch -> BAC resteer (Section 3.6)
        s.bac_resteer_to_bac = CallerIfcCL(Type=FetchToBACResteerReq)

        # ===================================================================
        # Core Fetch methods
        # ===================================================================

        # --- _process_cycle() --- Section 2.20 ---
        def _process_cycle():
            """Internal per-cycle Fetch operation.

            Spec reference: Section 2.20 Per-Cycle Tick Behavior.
            Called by @update_once up_tick during sim_tick().
            Decoupled mode only.  Writes next-state into _next_* wires;
            @update_ff latches them into state.  CallerIfcCL requests are
            buffered into _caller_* wires; @update_once dispatches with
            rdy() checks.

            Steps:
              1. Reset per-cycle state
              2. Check signals for each active thread
              3. Process interrupt handling
              4. Fetch loop: SMT arbiter selects threads
              5. Pipelined I-cache accesses
              6. FetchQueue drain to decode
              7. Activity tracking
              8. Update global fetch status
            """
            # Step 1: Reset per-cycle next-state (Section 2.20 step 1)
            s._next_num_inst = 0
            s._next_wrote_to_time_buffer = False
            s._next_seq_num_counter = s._seq_num_counter
            s._next_priority_list = list(s._priority_list)
            s._next_priority_idx = s._priority_idx
            s._next_drain_priority_counter = s._drain_priority_counter
            s._next_global_status = s._global_status
            for tid in range(s._max_threads):
                s._next_stalls_decode[tid] = s._stalls[tid].decode
                s._next_stalls_drain[tid] = s._stalls[tid].drain
                s._next_issue_pipelined_ifetch[tid] = (
                    s._issue_pipelined_ifetch[tid]
                )

            # Reset CallerIfcCL buffers for this cycle
            s._caller_icache_req_valid = False
            s._caller_itlb_req_valid = False
            s._caller_bac_resteer_req_valid = False
            s._caller_fetch_to_decode_valid = False
            s._caller_icache_req = None
            s._caller_itlb_req = None
            s._caller_bac_resteer_req = None
            s._caller_fetch_to_decode_req = None

            # Step 2: Check signals and update for each thread
            # (Section 2.20 step 2)
            # Parallel scan: OK for small MaxThreads (<=8)
            for tid in range(s._max_threads):
                pt = s._per_thread[tid]
                bc = s._bc_snapshot[tid]

                # Process backward ctrl bus signals before per-thread
                # signal check (Section 2.11 Squash Handling).
                if bc is not None:
                    # GAP-01: Commit squash (Priority 2)
                    # Spec reference: Section 2.11 Priority 2
                    if bc.bc_fetch_squash[tid]:
                        pt.do_squash(bc.bc_fetch_next_pc[tid], tid)

                    # GAP-02: Decode squash (Priority 4)
                    # Spec reference: Section 2.11 Priority 4
                    if bc.bc_decode_squash_to_fetch[tid]:
                        pt.do_squash(bc.bc_decode_next_pc[tid], tid)

                    # Trap pending (Priority 3)
                    # Spec reference: Section 2.11 Priority 3
                    if bc.bc_trap_pending[tid]:
                        pt.set_trap_pending(True)

                    # GAP-03: Decode block/unblock (Priority 1)
                    # Spec reference: Section 2.11 Priority 1
                    if bc.bc_decode_block_to_fetch[tid]:
                        s._next_stalls_decode[tid] = True
                    if bc.bc_decode_unblock_to_fetch[tid]:
                        s._next_stalls_decode[tid] = False

                # Build PerThreadFetchTickReq from cached state
                tick_req = _build_per_thread_tick_req(tid)
                pt._check_signals_and_update(tick_req)

            # Step 3: Process interrupt handling (Section 2.20 step 3)
            _process_interrupts()

            # Step 4: Fetch loop --- SMT arbiter selects threads
            # (Section 2.20 step 4)
            num_fetching_threads = _count_fetching_threads()
            for _ in range(num_fetching_threads):
                tid = get_fetching_thread()
                if tid == InvalidThreadID:
                    break
                pt = s._per_thread[tid]
                tick_req = _build_per_thread_tick_req(tid)
                resp = pt.tick(tick_req)
                _process_per_thread_resp(tid, resp)

            # Step 5: Pipelined I-cache accesses (Section 2.20 step 5)
            # Parallel scan: OK for small MaxThreads (<=8)
            for tid in range(s._max_threads):
                if s._next_issue_pipelined_ifetch[tid]:
                    pt = s._per_thread[tid]
                    pt._pipeline_icache_accesses()

            # Step 6: FetchQueue drain to decode (Section 2.7, 2.20 step 6)
            _drain_fetch_queues()

            # Step 7: Activity tracking (Section 2.20 step 7)
            if s._next_wrote_to_time_buffer:
                # Signal activity to time buffer
                pass  # Placeholder for time buffer write

            # Step 8: Update global fetch status (Section 5.3)
            update_fetch_status()

        # ===================================================================
        # @update_once --- per-cycle tick logic
        # ===================================================================

        @update_once
        def up_tick():
            """Per-cycle Fetch tick logic (replaces tick() method).

            Spec reference: Section 2.20 Per-Cycle Tick Behavior.
            Delegates to _process_cycle() for the main tick logic.
            Called by sim_tick() after up_dispatch().
            """
            _process_cycle()

        # --- get_fetching_thread() --- Section 2.10 ---
        def get_fetching_thread():
            """SMT thread selection using RoundRobin policy.

            Spec reference: Section 2.10 SMT Fetch Policy.
            RoundRobin policy:
              - Filter candidates to threads in Running, IcacheAccessComplete,
                or Idle status
              - Rotate through priority_list
              - Return selected thread ID or InvalidThreadID

            # Parallel scan: OK for small MaxThreads (<=16).
            # remove() is O(N) but N = MaxThreads is bounded and small.
            # For larger SMT widths, replace with circular pointer.

            Returns:
              Selected thread ID, or InvalidThreadID if no thread eligible.
            """
            if not s._next_priority_list:
                return InvalidThreadID

            # Filter eligible threads (Section 2.10 eligibility)
            eligible = []
            for tid in s._next_priority_list:
                pt = s._per_thread[tid]
                status = pt.get_status()
                if status in (
                    FetchStatus.Running,
                    FetchStatus.IcacheAccessComplete,
                    FetchStatus.Idle,
                ):
                    eligible.append(tid)

            if not eligible:
                return InvalidThreadID

            # RoundRobin: rotate through priority_list, find first eligible
            # (Section 2.10 RoundRobin)
            start_idx = s._next_priority_idx % len(s._next_priority_list)
            for offset in range(len(s._next_priority_list)):
                idx = (start_idx + offset) % len(s._next_priority_list)
                tid = s._next_priority_list[idx]
                if tid in eligible:
                    # Move selected thread to back of list (Section 2.10)
                    s._next_priority_list.remove(tid)
                    s._next_priority_list.append(tid)
                    s._next_priority_idx = 0
                    return tid

            return InvalidThreadID

        s.get_fetching_thread = get_fetching_thread

        # --- get_and_increment_inst_seq() --- Section 2.6 ---
        def get_and_increment_inst_seq():
            """Atomically read and increment global instruction sequence number.

            Spec reference: Section 2.6 Instruction Sequence Numbers.
            Uses _next_seq_num_counter for combinational computation;
            latched into _seq_num_counter in @update_ff.

            Returns:
              The pre-increment value of _next_seq_num_counter.
            """
            seq = s._next_seq_num_counter
            s._next_seq_num_counter += 1
            return seq

        s.get_and_increment_inst_seq = get_and_increment_inst_seq

        # --- drain_stall() --- Section 2.9 ---
        def drain_stall(tid):
            """Set stalls[tid].drain = true.

            Spec reference: Section 2.9 Stall Sources.
            """
            s._next_stalls_drain[tid] = True

        s.drain_stall = drain_stall

        # --- drain_resume() --- Section 2.9 ---
        def drain_resume():
            """Clear stalls[tid].drain for all threads.

            Spec reference: Section 2.9 Stall Sources.
            """
            # Parallel scan: OK for small MaxThreads (<=8)
            for tid in range(s._max_threads):
                s._next_stalls_drain[tid] = False

        s.drain_resume = drain_resume

        # --- is_drained() --- Section 2.9 ---
        def is_drained():
            """Check all threads drained.

            Spec reference: Section 2.9 Drain.
            Returns True when all threads have empty fetch queues
            and no pending I-cache requests.
            """
            # Parallel scan: OK for small MaxThreads (<=8)
            for tid in range(s._max_threads):
                pt = s._per_thread[tid]
                if not pt.is_drained():
                    return False
                if s._stalls[tid].drain:
                    return False
            return True

        s.is_drained = is_drained

        # --- wake_from_quiesce() --- Section 7.10 ---
        def wake_from_quiesce(tid):
            """Wake specific thread from quiescent state.

            Spec reference: Section 7.10 Wake from Quiesce.
            Activates the thread by adding it to the priority list
            and setting its status to Running.
            """
            pt = s._per_thread[tid]
            pt.wake_from_quiesce()
            if tid not in s._next_priority_list:
                s._next_priority_list.append(tid)

        s.wake_from_quiesce = wake_from_quiesce

        # --- clear_states() --- Section 2.10 ---
        def clear_states(tid):
            """Reset per-thread state.

            Spec reference: Section 2.10 Fetch Reset (clearStates).
            """
            pt = s._per_thread[tid]
            pt.clear_states()
            s._next_stalls_decode[tid] = False
            s._next_stalls_drain[tid] = False
            s._ftq_head[tid] = None
            s._icache_resp_buf[tid] = None
            s._itlb_resp_buf[tid] = None
            s._bac_resteer_ack_buf[tid] = None
            s._next_issue_pipelined_ifetch[tid] = False

        s.clear_states = clear_states

        # --- reset_stage() --- Section 2.10 ---
        def reset_stage():
            """Full reset of Fetch stage.

            Spec reference: Section 2.10 Fetch Reset.
            """
            s._next_seq_num_counter = 1
            s._next_num_inst = 0
            s._next_wrote_to_time_buffer = False
            s._next_priority_list = list(range(s._max_threads))
            s._next_priority_idx = 0
            s._next_global_status = FetchGlobalStatus.Inactive
            s._next_drain_priority_counter = 0
            for tid in range(s._max_threads):
                s._per_thread[tid].reset_stage()
                s._next_stalls_decode[tid] = False
                s._next_stalls_drain[tid] = False
                s._ftq_head[tid] = None
                s._icache_resp_buf[tid] = None
                s._itlb_resp_buf[tid] = None
                s._bac_resteer_ack_buf[tid] = None
                s._next_issue_pipelined_ifetch[tid] = False

        s.reset_stage = reset_stage

        # --- update_fetch_status() --- Section 5.3 ---
        def update_fetch_status():
            """Update global Active/Inactive status.

            Spec reference: Section 5.3 Global Stage Status.
            Active if any thread is Running or IcacheAccessComplete.
            Writes to _next_global_status; latched in @update_ff.
            """
            # Parallel scan: OK for small MaxThreads (<=8)
            for tid in range(s._max_threads):
                pt = s._per_thread[tid]
                status = pt.get_status()
                if status in (
                    FetchStatus.Running,
                    FetchStatus.IcacheAccessComplete,
                ):
                    s._next_global_status = FetchGlobalStatus.Active
                    return
            s._next_global_status = FetchGlobalStatus.Inactive

        s.update_fetch_status = update_fetch_status

        # ===================================================================
        # Internal helper methods
        # ===================================================================

        # --- _build_per_thread_tick_req() ---
        def _build_per_thread_tick_req(tid):
            """Build PerThreadFetchTickReq from cached state for thread tid.

            Spec reference: Section 8.8 Per-Thread Tick Request.
            Uses _next_* stall flags for current-cycle combinational state.
            """
            pt = s._per_thread[tid]
            bc = s._bc_snapshot[tid]

            req = PerThreadFetchTickReq(
                pt_fetch_status=pt.get_status(),
                pt_pc=pt.get_pc(),
                pt_fetch_offset=pt.get_fetch_offset(),
                pt_fetch_buffer_valid=pt.get_fetch_buffer_valid(),
                pt_fetch_buffer_pc=pt.get_fetch_buffer_pc(),
                pt_cache_blocked=pt.get_cache_blocked(),
                pt_mem_req_id=pt.get_mem_req_id(),
                pt_delayed_commit=pt.get_delayed_commit(),
                pt_interrupt_pending=(
                    bc.bc_interrupt_pending[tid] if bc is not None else False
                ),
                pt_stalls_decode=s._next_stalls_decode[tid],
                pt_stalls_drain=s._next_stalls_drain[tid],
                pt_fault_pending_valid=pt.get_fault_pending_valid(),
                pt_fault_pending_data=pt.get_fault_pending_data(),
                pt_resteering=pt.get_resteering(),
                pt_cache_line_valid=pt.get_cache_line_valid(),
                pt_cache_line_pc=pt.get_cache_line_pc(),
                pt_predicted_branch=pt.get_predicted_branch(),
                pt_num_inst=s._next_num_inst,
                pt_fetch_queue_size=pt.get_fetch_queue_size(),
                pt_issue_pipelined_ifetch=s._next_issue_pipelined_ifetch[tid],
                # FTQ head entry fields (Section 2.1)
                pt_ftq_head_valid=(s._ftq_head[tid] is not None),
                pt_ftq_start_pc=(
                    s._ftq_head[tid].start_pc
                    if s._ftq_head[tid] is not None
                    else 0
                ),
                pt_ftq_end_pc=(
                    s._ftq_head[tid].end_pc
                    if s._ftq_head[tid] is not None
                    else 0
                ),
                pt_ftq_predicted_taken=(
                    s._ftq_head[tid].branch_taken
                    if s._ftq_head[tid] is not None
                    else False
                ),
                # I-cache retry signal (Section 2.2 step 5)
                pt_icache_retry=False,
            )
            return req

        s._build_per_thread_tick_req = _build_per_thread_tick_req

        # --- _process_per_thread_resp() ---
        def _process_per_thread_resp(tid, resp):
            """Process PerThreadFetchTickResp from per-thread tick.

            Spec reference: Section 8.8 Per-Thread Tick Response.
            Buffers CallerIfcCL requests into _caller_* wires;
            @update_once dispatches them with rdy() checks.
            """
            if resp is None:
                return

            # Update per-thread state from response
            pt = s._per_thread[tid]
            pt.apply_tick_resp(resp)

            # Track pipelined ifetch flag (Section 2.20 step 5)
            if resp.pt_new_issue_pipelined_ifetch:
                s._next_issue_pipelined_ifetch[tid] = True

            # Track activity (Section 2.20 step 7)
            if resp.pt_activity:
                s._next_wrote_to_time_buffer = True

            # Buffer I-cache request for @update_once dispatch
            # (Section 3.3.17)
            if resp.pt_icache_req_valid:
                s._caller_icache_req = FetchToICacheReq(
                    icache_req_valid=True,
                    icache_req_paddr=resp.pt_icache_req_paddr,
                    icache_req_tid=tid,
                )
                s._caller_icache_req_valid = True

            # Buffer ITLB request for @update_once dispatch
            # (Section 3.3.16)
            if resp.pt_itlb_req_valid:
                s._caller_itlb_req = FetchToITLBReq(
                    itlb_req_valid=True,
                    itlb_req_vaddr=resp.pt_itlb_req_vaddr,
                    itlb_req_tid=tid,
                )
                s._caller_itlb_req_valid = True

            # Buffer BAC resteer request for @update_once dispatch
            # (Section 3.6)
            if resp.pt_bac_resteer_req_valid:
                s._caller_bac_resteer_req = FetchToBACResteerReq(
                    bac_resteer_req_valid=True,
                    bac_resteer_req_pc=resp.pt_bac_resteer_req_pc,
                    bac_resteer_req_tid=tid,
                    bac_resteer_req_invalidate_ftq=(
                        resp.pt_bac_resteer_req_invalidate_ftq
                    ),
                )
                s._caller_bac_resteer_req_valid = True

            # Update global instruction count (Section 2.6)
            s._next_num_inst += resp.pt_new_num_inst

        s._process_per_thread_resp = _process_per_thread_resp

        # --- _process_interrupts() --- Section 2.20 step 3 ---
        def _process_interrupts():
            """Process interrupt handling from backward_ctrl.

            Spec reference: Section 2.20 step 3, Section 3.3.
            """
            # Parallel scan: OK for small MaxThreads (<=8)
            for tid in range(s._max_threads):
                bc = s._bc_snapshot[tid]
                if bc is None:
                    continue
                if bc.bc_interrupt_pending[tid]:
                    pt = s._per_thread[tid]
                    pt.set_interrupt_pending(True)
                if bc.bc_clear_interrupt[tid]:
                    pt = s._per_thread[tid]
                    pt.set_interrupt_pending(False)
                # Trap handling (Section 3.3)
                if bc.bc_trap_pending[tid]:
                    pt = s._per_thread[tid]
                    pt.set_trap_pending(True)

        s._process_interrupts = _process_interrupts

        # --- _count_fetching_threads() ---
        def _count_fetching_threads():
            """Count number of threads eligible for fetching.

            Spec reference: Section 2.10 SMT Fetch Policy.
            """
            # Parallel scan: OK for small MaxThreads (<=8)
            count = 0
            for tid in range(s._max_threads):
                pt = s._per_thread[tid]
                status = pt.get_status()
                if status in (
                    FetchStatus.Running,
                    FetchStatus.IcacheAccessComplete,
                    FetchStatus.Idle,
                ):
                    count += 1
            return count

        s._count_fetching_threads = _count_fetching_threads

        # --- _drain_fetch_queues() --- Section 2.7, 2.20 step 6 ---
        def _drain_fetch_queues():
            """Drain per-thread fetchQueues into fetch_to_decode.

            Spec reference: Section 2.7 FetchQueue Drain, Section 2.20 step 6.
            Buffers request into _caller_fetch_to_decode_*; dispatched in
            @update_once with rdy() check.
            """
            total_drained = 0
            max_drain = s._decode_width

            # Build list of threads with non-empty fetch queues
            # and not stalled (Section 2.7)
            drainable_threads = []
            for offset in range(s._max_threads):
                # Rotating priority (Section 2.7)
                tid = (offset + s._next_drain_priority_counter) % s._max_threads
                pt = s._per_thread[tid]
                if (
                    pt.get_fetch_queue_size() > 0
                    and not s._next_stalls_drain[tid]
                    and not s._next_stalls_decode[tid]
                ):
                    drainable_threads.append(tid)

            # Drain instructions from eligible threads (Section 2.7)
            valid_insts = []
            valid_flags = [False] * s._decode_width

            for tid in drainable_threads:
                if total_drained >= max_drain:
                    break
                pt = s._per_thread[tid]
                insts = pt.drain_fetch_queue(max_drain - total_drained)
                for inst in insts:
                    if total_drained >= max_drain:
                        break
                    # Assign global sequence number (Section 2.6)
                    inst.fd_inst_seqnum = get_and_increment_inst_seq()
                    valid_insts.append(inst)
                    valid_flags[total_drained] = True
                    total_drained += 1
                    s._next_wrote_to_time_buffer = True

            # Rotate drain priority counter (Section 2.7)
            s._next_drain_priority_counter = (
                s._next_drain_priority_counter + 1
            ) % s._max_threads

            # Buffer fetch_to_decode request for @update_once dispatch
            # (Section 3.1.3)
            if total_drained > 0:
                s._caller_fetch_to_decode_req = FetchToDecodeReq(
                    fd_valid=valid_flags,
                    fd_insts=valid_insts,
                    fd_size=total_drained,
                )
                s._caller_fetch_to_decode_valid = True

        s._drain_fetch_queues = _drain_fetch_queues

        # --- _process_update_ff() ---
        def _process_update_ff():
            """Process sequential state updates for @update_ff.

            Spec reference: Section 2.20 sequential state.
            Latches per-cycle state changes into registers.
            """
            for tid in range(s._max_threads):
                pt = s._per_thread[tid]
                pt.latch_state()

        s._process_update_ff = _process_update_ff

        # ===================================================================
        # @update_once --- dispatch buffered CallerIfcCL requests
        # ===================================================================

        @update_once
        def up_dispatch():
            """Dispatch buffered CallerIfcCL requests with rdy() checks."""
            if s._caller_icache_req_valid and s.icache_req.rdy():
                s.icache_req(s._caller_icache_req)
                s._caller_icache_req_valid = False

            if s._caller_itlb_req_valid and s.itlb_req.rdy():
                s.itlb_req(s._caller_itlb_req)
                s._caller_itlb_req_valid = False

            if (
                s._caller_bac_resteer_req_valid
                and s.bac_resteer_to_bac.rdy()
            ):
                s.bac_resteer_to_bac(s._caller_bac_resteer_req)
                s._caller_bac_resteer_req_valid = False

            if (
                s._caller_fetch_to_decode_valid
                and s.fetch_to_decode.rdy()
            ):
                s.fetch_to_decode(s._caller_fetch_to_decode_req)
                s._caller_fetch_to_decode_valid = False

        # ===================================================================
        # @update_ff --- sequential state updates
        # ===================================================================

        @update_ff
        def up_fetch():
            if s.reset:
                # Reset all state (Section 2.10)
                s._seq_num_counter = 1
                s._num_inst = 0
                s._wrote_to_time_buffer = False
                s._priority_list = list(range(s._max_threads))
                s._priority_idx = 0
                s._global_status = FetchGlobalStatus.Inactive
                s._drain_priority_counter = 0
                for tid in range(s._max_threads):
                    s._per_thread[tid].reset_stage()
                    s._stalls[tid].decode = False
                    s._stalls[tid].drain = False
                    s._ftq_head[tid] = None
                    s._bc_snapshot[tid] = None
                    s._icache_resp_buf[tid] = None
                    s._itlb_resp_buf[tid] = None
                    s._bac_resteer_ack_buf[tid] = None
                    s._issue_pipelined_ifetch[tid] = False

                # Reset next-state wires
                s._next_seq_num_counter = 1
                s._next_num_inst = 0
                s._next_wrote_to_time_buffer = False
                s._next_priority_list = list(range(s._max_threads))
                s._next_priority_idx = 0
                s._next_global_status = FetchGlobalStatus.Inactive
                s._next_drain_priority_counter = 0
                for tid in range(s._max_threads):
                    s._next_stalls_decode[tid] = False
                    s._next_stalls_drain[tid] = False
                    s._next_issue_pipelined_ifetch[tid] = False

                # Reset pending buffer wires
                s._pending_bc_valid = False
                s._pending_bc = None
                for tid in range(s._max_threads):
                    s._pending_ftq_head_valid[tid] = False
                    s._pending_icache_resp_valid[tid] = False
                    s._pending_itlb_resp_valid[tid] = False
                    s._pending_bac_resteer_ack_valid[tid] = False
                    s._pending_ftq_head[tid] = None
                    s._pending_icache_resp[tid] = None
                    s._pending_itlb_resp[tid] = None
                    s._pending_bac_resteer_ack[tid] = None

                # Reset CallerIfcCL buffers
                s._caller_icache_req_valid = False
                s._caller_itlb_req_valid = False
                s._caller_bac_resteer_req_valid = False
                s._caller_fetch_to_decode_valid = False
                s._caller_icache_req = None
                s._caller_itlb_req = None
                s._caller_bac_resteer_req = None
                s._caller_fetch_to_decode_req = None
            else:
                # --- Apply pending CalleeIfcCL buffers to state ---

                # FTQ head entries (Section 3.2)
                for tid in range(s._max_threads):
                    if s._pending_ftq_head_valid[tid]:
                        s._ftq_head[tid] = s._pending_ftq_head[tid]
                        s._pending_ftq_head_valid[tid] = False

                # I-Cache responses (Section 3.3.17)
                for tid in range(s._max_threads):
                    if s._pending_icache_resp_valid[tid]:
                        s._icache_resp_buf[tid] = s._pending_icache_resp[tid]
                        s._pending_icache_resp_valid[tid] = False

                # ITLB responses (Section 3.3.16)
                for tid in range(s._max_threads):
                    if s._pending_itlb_resp_valid[tid]:
                        s._itlb_resp_buf[tid] = s._pending_itlb_resp[tid]
                        s._pending_itlb_resp_valid[tid] = False

                # Backward control bus (Section 3.3)
                if s._pending_bc_valid:
                    for tid in range(s._max_threads):
                        s._bc_snapshot[tid] = s._pending_bc
                    s._pending_bc_valid = False

                # BAC resteer ack (Section 3.6)
                for tid in range(s._max_threads):
                    if s._pending_bac_resteer_ack_valid[tid]:
                        s._bac_resteer_ack_buf[tid] = (
                            s._pending_bac_resteer_ack[tid]
                        )
                        s._pending_bac_resteer_ack_valid[tid] = False

                # --- Latch next-state into current state ---

                s._seq_num_counter = s._next_seq_num_counter
                s._num_inst = s._next_num_inst
                s._wrote_to_time_buffer = s._next_wrote_to_time_buffer
                s._priority_list = list(s._next_priority_list)
                s._priority_idx = s._next_priority_idx
                s._global_status = s._next_global_status
                s._drain_priority_counter = s._next_drain_priority_counter
                for tid in range(s._max_threads):
                    s._stalls[tid].decode = s._next_stalls_decode[tid]
                    s._stalls[tid].drain = s._next_stalls_drain[tid]
                    s._issue_pipelined_ifetch[tid] = (
                        s._next_issue_pipelined_ifetch[tid]
                    )

                # Per-thread state latch (Section 2.20)
                s._process_update_ff()

        # Expose update blocks for mock sim_tick/sim_reset
        s.up_dispatch = up_dispatch
        s.up_tick = up_tick
        s.up_fetch = up_fetch
