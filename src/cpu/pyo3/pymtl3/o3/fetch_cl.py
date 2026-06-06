import os
import sys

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
    """Fetch stage — orchestrates per-thread fetch operations.

    Decoupled front-end mode only (Section 9.1 design choices).
    Per-thread fetch state machines (PerThreadFetchCL) with SMT arbitration.
    RoundRobin SMT policy only (initial implementation).

    Spec reference: Fetch Block Spec Sections 1–9.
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
        s._max_ft_per_cycle = max_ft_per_cycle
        s._max_taken_pred_per_cycle = max_taken_pred_per_cycle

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

        # --- Internal state ---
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
        s._global_status = "Inactive"
        # Per-thread pipelined prefetch flags (Section 2.20 step 5)
        s._issue_pipelined_ifetch = [False] * max_threads
        # Rotating priority counter for drain (Section 2.7)
        s._drain_priority_counter = 0
        # Per-thread stall flags (Section 2.9)
        s._stalls = [StallFlags() for _ in range(max_threads)]
        # Per-thread cached FTQ head entry (Section 2.1)
        s._ftq_head = [None] * max_threads
        # Per-thread cached backward ctrl snapshot (Section 2.2)
        s._bc_snapshot = [None] * max_threads
        # Per-thread I-cache response buffer (Section 2.4)
        s._icache_resp_buf = [None] * max_threads
        # Per-thread ITLB response buffer (Section 2.4)
        s._itlb_resp_buf = [None] * max_threads
        # Per-thread BAC resteer ack buffer (Section 3.6)
        s._bac_resteer_ack_buf = [None] * max_threads

        # --- Incoming interfaces (CalleeIfcCL) ---

        # FTQ -> Fetch (Section 3.2)
        def ftq_from_method(req):
            """Receive FtqToFetchReq from FTQ.

            Spec reference: Section 3.2 FTQ -> Fetch interface.
            Caches the head entry for each thread.
            """
            if req is None:
                return
            for tid in range(s._max_threads):
                if req.ftq_head_valid and req.ftq_head_entry is not None:
                    s._ftq_head[tid] = req.ftq_head_entry
                else:
                    s._ftq_head[tid] = None

        s.ftq_from = CalleeIfcCL(method=ftq_from_method, rdy=lambda: True)

        # I-Cache -> Fetch (Section 3.3.17)
        def icache_resp_method(req):
            """Receive ICacheToFetchResp from I-Cache.

            Spec reference: Section 3.3.17 I-Cache -> Fetch interface.
            Buffers response for per-thread processing.
            """
            if req is None or not req.icache_resp_valid:
                return
            # Route to all threads; per-thread logic checks mem_req_id
            for tid in range(s._max_threads):
                s._icache_resp_buf[tid] = req

        s.icache_resp = CalleeIfcCL(
            method=icache_resp_method, rdy=lambda: True
        )

        # ITLB -> Fetch (Section 3.3.16)
        def itlb_resp_method(req):
            """Receive ITLBToFetchResp from ITLB.

            Spec reference: Section 3.3.16 ITLB -> Fetch interface.
            Buffers response for per-thread processing.
            """
            if req is None or not req.itlb_resp_valid:
                return
            for tid in range(s._max_threads):
                s._itlb_resp_buf[tid] = req

        s.itlb_resp = CalleeIfcCL(method=itlb_resp_method, rdy=lambda: True)

        # Backward control bus (Section 3.3)
        def backward_ctrl_method(req):
            """Receive BackwardCtrlBus from backward bus.

            Spec reference: Section 3.3 Backward Control Bus.
            Snapshots the bus for per-thread processing.
            """
            if req is None:
                return
            for tid in range(s._max_threads):
                s._bc_snapshot[tid] = req

        s.backward_ctrl = CalleeIfcCL(
            method=backward_ctrl_method, rdy=lambda: True
        )

        # BAC resteer ack (Section 3.6)
        def bac_resteer_from_bac_method(resp):
            """Receive BACToFetchResteerResp (ack) from BAC.

            Spec reference: Section 3.6 Fetch -> BAC: bac_resteer.
            Buffers ack for per-thread processing.
            """
            if resp is None:
                return
            for tid in range(s._max_threads):
                s._bac_resteer_ack_buf[tid] = resp

        s.bac_resteer_from_bac = CalleeIfcCL(
            method=bac_resteer_from_bac_method, rdy=lambda: True
        )

        # --- Outgoing interfaces (CallerIfcCL) ---

        # Fetch -> Decode (Section 3.1.3)
        s.fetch_to_decode = CallerIfcCL(Type=None)
        # Fetch -> I-Cache (Section 3.3.17)
        s.icache_req = CallerIfcCL(Type=None)
        # Fetch -> ITLB (Section 3.3.16)
        s.itlb_req = CallerIfcCL(Type=None)
        # Fetch -> BAC resteer (Section 3.6)
        s.bac_resteer_to_bac = CallerIfcCL(Type=None)

        # ===================================================================
        # Core Fetch methods
        # ===================================================================

        # --- tick() — Section 2.20 ---
        def tick():
            """Main per-cycle Fetch operation.

            Spec reference: Section 2.20 Per-Cycle Tick Behavior.
            Decoupled mode only.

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
            # Step 1: Reset per-cycle state (Section 2.20 step 1)
            s._num_inst = 0
            s._wrote_to_time_buffer = False
            for tid in range(s._max_threads):
                s._issue_pipelined_ifetch[tid] = False

            # Step 2: Check signals and update for each thread
            # (Section 2.20 step 2)
            for tid in range(s._max_threads):
                pt = s._per_thread[tid]
                bc = s._bc_snapshot[tid]

                # Process backward ctrl bus signals before per-thread
                # signal check (Section 2.11 Squash Handling).
                # Commit squash, decode squash, trap pending, and
                # decode block/unblock are handled here at the
                # FetchCL level, which then calls do_squash() or
                # updates stall flags on the per-thread component.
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
                        s._stalls[tid].decode = True
                    if bc.bc_decode_unblock_to_fetch[tid]:
                        s._stalls[tid].decode = False

                # Build PerThreadFetchTickReq from cached state
                tick_req = _build_per_thread_tick_req(tid)
                pt._check_signals_and_update(tick_req)

            # Step 3: Process interrupt handling (Section 2.20 step 3)
            _process_interrupts()

            # Step 4: Fetch loop — SMT arbiter selects threads
            # (Section 2.20 step 4)
            num_fetching_threads = _count_fetching_threads()
            for _ in range(num_fetching_threads):
                tid = s.get_fetching_thread()
                if tid == InvalidThreadID:
                    break
                pt = s._per_thread[tid]
                tick_req = _build_per_thread_tick_req(tid)
                resp = pt.tick(tick_req)
                _process_per_thread_resp(tid, resp)

            # Step 5: Pipelined I-cache accesses (Section 2.20 step 5)
            for tid in range(s._max_threads):
                if s._issue_pipelined_ifetch[tid]:
                    pt = s._per_thread[tid]
                    pt._pipeline_icache_accesses()

            # Step 6: FetchQueue drain to decode (Section 2.7, 2.20 step 6)
            _drain_fetch_queues()

            # Step 7: Activity tracking (Section 2.20 step 7)
            if s._wrote_to_time_buffer:
                # Signal activity to time buffer
                pass  # Placeholder for time buffer write

            # Step 8: Update global fetch status (Section 5.3)
            s.update_fetch_status()

        s.tick = tick

        # --- get_fetching_thread() — Section 2.10 ---
        def get_fetching_thread():
            """SMT thread selection using RoundRobin policy.

            Spec reference: Section 2.10 SMT Fetch Policy.
            RoundRobin policy:
              - Filter candidates to threads in Running, IcacheAccessComplete,
                or Idle status
              - Rotate through priority_list
              - Return selected thread ID or InvalidThreadID

            Returns:
              Selected thread ID, or InvalidThreadID if no thread eligible.
            """
            if not s._priority_list:
                return InvalidThreadID

            # Filter eligible threads (Section 2.10 eligibility)
            eligible = []
            for tid in s._priority_list:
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
            start_idx = s._priority_idx % len(s._priority_list)
            for offset in range(len(s._priority_list)):
                idx = (start_idx + offset) % len(s._priority_list)
                tid = s._priority_list[idx]
                if tid in eligible:
                    # Move selected thread to back of list (Section 2.10)
                    s._priority_list.remove(tid)
                    s._priority_list.append(tid)
                    s._priority_idx = 0
                    return tid

            return InvalidThreadID

        s.get_fetching_thread = get_fetching_thread

        # --- get_and_increment_inst_seq() — Section 2.6 ---
        def get_and_increment_inst_seq():
            """Atomically read and increment global instruction sequence number.

            Spec reference: Section 2.6 Instruction Sequence Numbers.
            Global per-CPU monotonically increasing counter.

            Returns:
              The pre-increment value of _seq_num_counter.
            """
            seq = s._seq_num_counter
            s._seq_num_counter += 1
            return seq

        s.get_and_increment_inst_seq = get_and_increment_inst_seq

        # --- drain_stall() — Section 2.9 ---
        def drain_stall(tid):
            """Set stalls[tid].drain = true.

            Spec reference: Section 2.9 Stall Sources.
            """
            s._stalls[tid].drain = True

        s.drain_stall = drain_stall

        # --- drain_resume() — Section 2.9 ---
        def drain_resume():
            """Clear stalls[tid].drain for all threads.

            Spec reference: Section 2.9 Stall Sources.
            """
            for tid in range(s._max_threads):
                s._stalls[tid].drain = False

        s.drain_resume = drain_resume

        # --- is_drained() — Section 2.9 ---
        def is_drained():
            """Check all threads drained.

            Spec reference: Section 2.9 Drain.
            Returns True when all threads have empty fetch queues
            and no pending I-cache requests.
            """
            for tid in range(s._max_threads):
                pt = s._per_thread[tid]
                if not pt.is_drained():
                    return False
                if s._stalls[tid].drain:
                    # Still draining if stall flag is set but not yet empty
                    return False
            return True

        s.is_drained = is_drained

        # --- wake_from_quiesce() — Section 7.10 ---
        def wake_from_quiesce(tid):
            """Wake specific thread from quiescent state.

            Spec reference: Section 7.10 Wake from Quiesce.
            Activates the thread by adding it to the priority list
            and setting its status to Running.
            """
            pt = s._per_thread[tid]
            pt.wake_from_quiesce()
            # Always add activated thread to priority_list
            # (Spec normative requirement, Section 2.10)
            if tid not in s._priority_list:
                s._priority_list.append(tid)

        s.wake_from_quiesce = wake_from_quiesce

        # --- clear_states() — Section 2.10 ---
        def clear_states(tid):
            """Reset per-thread state.

            Spec reference: Section 2.10 Fetch Reset (clearStates).
            Called after complex instruction completes and during
            resetStage().
            """
            pt = s._per_thread[tid]
            pt.clear_states()
            s._stalls[tid].decode = False
            s._stalls[tid].drain = False
            s._ftq_head[tid] = None
            s._icache_resp_buf[tid] = None
            s._itlb_resp_buf[tid] = None
            s._bac_resteer_ack_buf[tid] = None
            s._issue_pipelined_ifetch[tid] = False

        s.clear_states = clear_states

        # --- reset_stage() — Section 2.10 ---
        def reset_stage():
            """Full reset of Fetch stage.

            Spec reference: Section 2.10 Fetch Reset.
            Resets all per-thread state and global counters.
            """
            s._seq_num_counter = 1
            s._num_inst = 0
            s._wrote_to_time_buffer = False
            s._priority_list = list(range(s._max_threads))
            s._priority_idx = 0
            s._global_status = "Inactive"
            s._drain_priority_counter = 0
            for tid in range(s._max_threads):
                s._per_thread[tid].reset_stage()
                s._stalls[tid].decode = False
                s._stalls[tid].drain = False
                s._ftq_head[tid] = None
                s._icache_resp_buf[tid] = None
                s._itlb_resp_buf[tid] = None
                s._bac_resteer_ack_buf[tid] = None
                s._issue_pipelined_ifetch[tid] = False

        s.reset_stage = reset_stage

        # --- update_fetch_status() — Section 5.3 ---
        def update_fetch_status():
            """Update global Active/Inactive status.

            Spec reference: Section 5.3 Global Stage Status.
            Active if any thread is Running or IcacheAccessComplete.
            """
            for tid in range(s._max_threads):
                pt = s._per_thread[tid]
                status = pt.get_status()
                if status in (
                    FetchStatus.Running,
                    FetchStatus.IcacheAccessComplete,
                ):
                    s._global_status = "Active"
                    return
            s._global_status = "Inactive"

        s.update_fetch_status = update_fetch_status

        # ===================================================================
        # Internal helper methods
        # ===================================================================

        # --- _build_per_thread_tick_req() ---
        def _build_per_thread_tick_req(tid):
            """Build PerThreadFetchTickReq from cached state for thread tid.

            Spec reference: Section 8.8 Per-Thread Tick Request.
            Assembles the current per-thread state into a request
            object for PerThreadFetchCL.tick().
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
                pt_stalls_decode=s._stalls[tid].decode,
                pt_stalls_drain=s._stalls[tid].drain,
                pt_fault_pending_valid=pt.get_fault_pending_valid(),
                pt_fault_pending_data=pt.get_fault_pending_data(),
                pt_resteering=pt.get_resteering(),
                pt_cache_line_valid=pt.get_cache_line_valid(),
                pt_cache_line_pc=pt.get_cache_line_pc(),
                pt_predicted_branch=pt.get_predicted_branch(),
                pt_num_inst=s._num_inst,
                pt_fetch_queue_size=pt.get_fetch_queue_size(),
                pt_issue_pipelined_ifetch=s._issue_pipelined_ifetch[tid],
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
            Dispatches I-cache requests, ITLB requests, BAC resteering,
            and FTQ operations based on the response.
            """
            if resp is None:
                return

            # Update per-thread state from response
            pt = s._per_thread[tid]
            pt.apply_tick_resp(resp)

            # Track pipelined ifetch flag (Section 2.20 step 5)
            if resp.pt_new_issue_pipelined_ifetch:
                s._issue_pipelined_ifetch[tid] = True

            # Track activity (Section 2.20 step 7)
            if resp.pt_activity:
                s._wrote_to_time_buffer = True

            # Dispatch I-cache request (Section 3.3.17)
            if resp.pt_icache_req_valid:
                s.icache_req(
                    FetchToICacheReq(
                        icache_req_valid=True,
                        icache_req_paddr=resp.pt_icache_req_paddr,
                        icache_req_tid=tid,
                    )
                )

            # Dispatch ITLB request (Section 3.3.16)
            if resp.pt_itlb_req_valid:
                s.itlb_req(
                    FetchToITLBReq(
                        itlb_req_valid=True,
                        itlb_req_vaddr=resp.pt_itlb_req_vaddr,
                        itlb_req_tid=tid,
                    )
                )

            # Dispatch BAC resteer request (Section 3.6)
            if resp.pt_bac_resteer_req_valid:
                s.bac_resteer_to_bac(
                    FetchToBACResteerReq(
                        bac_resteer_req_valid=True,
                        bac_resteer_req_pc=resp.pt_bac_resteer_req_pc,
                        bac_resteer_req_tid=tid,
                        bac_resteer_req_invalidate_ftq=(
                            resp.pt_bac_resteer_req_invalidate_ftq
                        ),
                    )
                )

            # Update global instruction count (Section 2.6)
            s._num_inst += resp.pt_new_num_inst

        s._process_per_thread_resp = _process_per_thread_resp

        # --- _process_interrupts() — Section 2.20 step 3 ---
        def _process_interrupts():
            """Process interrupt handling from backward_ctrl.

            Spec reference: Section 2.20 step 3, Section 3.3.
            For each thread with a pending interrupt, signal the
            per-thread state machine to handle it.
            """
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
            Returns the number of threads in Running,
            IcacheAccessComplete, or Idle status.
            """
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

        # --- _drain_fetch_queues() — Section 2.7, 2.20 step 6 ---
        def _drain_fetch_queues():
            """Drain per-thread fetchQueues into fetch_to_decode.

            Spec reference: Section 2.7 FetchQueue Drain, Section 2.20 step 6.
            Up to decodeWidth instructions per cycle.
            Round-robin across active, non-stalled threads with
            rotating priority.
            """
            total_drained = 0
            max_drain = s._decode_width

            # Build list of threads with non-empty fetch queues
            # and not stalled (Section 2.7)
            drainable_threads = []
            for offset in range(s._max_threads):
                # Rotating priority (Section 2.7)
                tid = (offset + s._drain_priority_counter) % s._max_threads
                pt = s._per_thread[tid]
                if (
                    pt.get_fetch_queue_size() > 0
                    and not s._stalls[tid].drain
                    and not s._stalls[tid].decode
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
                    inst.fd_inst_seqnum = s.get_and_increment_inst_seq()
                    valid_insts.append(inst)
                    valid_flags[total_drained] = True
                    total_drained += 1
                    s._wrote_to_time_buffer = True

            # Rotate drain priority counter (Section 2.7)
            s._drain_priority_counter = (
                s._drain_priority_counter + 1
            ) % s._max_threads

            # Send to decode if any instructions drained (Section 3.1.3)
            if total_drained > 0:
                s.fetch_to_decode(
                    FetchToDecodeReq(
                        fd_valid=valid_flags,
                        fd_insts=valid_insts,
                        fd_size=total_drained,
                    )
                )

        s._drain_fetch_queues = _drain_fetch_queues

        # --- _process_update_ff() ---
        def _process_update_ff():
            """Process sequential state updates for @update_ff.

            Spec reference: Section 2.20 sequential state.
            Latches per-cycle state changes into registers.
            """
            # Process per-thread state updates
            for tid in range(s._max_threads):
                pt = s._per_thread[tid]
                pt.latch_state()

        s._process_update_ff = _process_update_ff

        # ===================================================================
        # @update_ff — sequential state updates
        # ===================================================================

        @update_ff
        def up_fetch():
            if s.reset:
                # Reset all state (Section 2.10)
                # Use plain Python assignment (=) for non-PyMTL-signal state
                s._seq_num_counter = 1
                s._num_inst = 0
                s._wrote_to_time_buffer = False
                s._priority_list = list(range(s._max_threads))
                s._priority_idx = 0
                s._global_status = "Inactive"
                s._drain_priority_counter = 0
                for tid in range(s._max_threads):
                    s._per_thread[tid].reset_stage()
                    s._stalls[tid].decode = False
                    s._stalls[tid].drain = False
                    s._ftq_head[tid] = None
                    s._icache_resp_buf[tid] = None
                    s._itlb_resp_buf[tid] = None
                    s._bac_resteer_ack_buf[tid] = None
                    s._issue_pipelined_ifetch[tid] = False
            else:
                s._process_update_ff()
