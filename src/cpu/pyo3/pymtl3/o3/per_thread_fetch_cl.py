import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from enum import IntEnum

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
from .params import O3Params as P

# ---------------------------------------------------------------------------
# FetchStatus Enum — Section 5.1
# ---------------------------------------------------------------------------


class FetchStatus(IntEnum):
    """Per-thread fetch FSM states.

    Spec reference: Section 5.1 Fetch Status.
    Fetching omitted as dead code.
    """

    Running = 0
    Idle = 1
    Squashing = 2
    Blocked = 3
    # 4 reserved (Fetching, dead code)
    TrapPending = 5
    QuiescePending = 6
    ItlbWait = 7
    IcacheWaitResponse = 8
    IcacheWaitRetry = 9
    IcacheAccessComplete = 10
    FtqWait = 11
    NoGoodAddr = 12


# ---------------------------------------------------------------------------
# PerThreadFetchCL — Section 2.8
# ---------------------------------------------------------------------------


class PerThreadFetchCL(Component):
    """Per-thread fetch state machine for the O3 CPU Fetch stage.

    Spec reference: Section 2.8 Per-Thread Fetch, Section 5.4 State.
    Decoupled front-end mode only.  RISC-V fixed-width instructions.
    Per-thread cacheBlocked (deviation from gem5 global flag).
    Full cache-line buffering for I-cache requests.
    """

    def construct(
        s,
        tid,
        fetch_width=P.MaxWidth,
        fetch_queue_size=P.FetchQueueDepth,
        fetch_buffer_size=16,
        cache_blk_size=64,
        inst_size=P.InstSizeBytes,
    ):
        s._tid = tid
        s._fetch_width = fetch_width
        s._fetch_queue_size = fetch_queue_size
        s._fetch_buffer_size = fetch_buffer_size
        s._cache_blk_size = cache_blk_size
        s._inst_size = inst_size
        s._num_insts = fetch_buffer_size // inst_size

        # ----------------------------------------------------------------
        # Internal state — Section 5.4
        # ----------------------------------------------------------------
        s._status = FetchStatus.Idle
        s._pc = 0
        s._fetch_offset = 0
        s._fetch_buffer_valid = False
        s._fetch_buffer_pc = 0
        s._fetch_buffer = bytearray(cache_blk_size)
        s._cache_blocked = False
        s._mem_req_id = 0
        s._delayed_commit = False
        s._interrupt_pending = False
        s._trap_pending = False
        s._fault_pending_valid = False
        s._fault_pending_data = 0
        s._resteering = False
        s._cache_line_valid = False
        s._cache_line_pc = 0
        s._predicted_branch = False
        s._itlb_req_pc = (
            0  # PC at time of ITLB request for stale check (Section 2.3)
        )
        s._fetch_queue = []

        # Next-cycle latched state (FETCH-N1 single-phase FSM update)
        s._next_status = FetchStatus.Idle
        s._next_pc = 0
        s._next_fetch_offset = 0
        s._next_fetch_buffer_valid = False
        s._next_fetch_buffer_pc = 0
        s._next_cache_blocked = False
        s._next_mem_req_id = 0
        s._next_delayed_commit = False
        s._next_fault_pending_valid = False
        s._next_fault_pending_data = 0
        s._next_resteering = False
        s._next_cache_line_valid = False
        s._next_cache_line_pc = 0
        s._next_predicted_branch = False
        s._next_itlb_req_pc = 0

        # Per-cycle response accumulator
        s._resp = None

    # ==================================================================
    # tick() — main per-cycle operation
    # Spec reference: Section 2.8, Section 2.20 step 4
    # ==================================================================

    def tick(s, tick_req):
        """Main per-cycle operation.

        Steps:
          Phase 1: _check_signals_and_update — process backward bus signals
          Phase 2: If Running or IcacheAccessComplete, call _fetch
          Phase 3: Return PerThreadFetchTickResp with all state changes

        Args:
            tick_req: PerThreadFetchTickReq with current per-thread state.

        Returns:
            PerThreadFetchTickResp with all state changes.
        """
        # Initialise next-cycle state from current state
        s._next_status = s._status
        s._next_pc = s._pc
        s._next_fetch_offset = s._fetch_offset
        s._next_fetch_buffer_valid = s._fetch_buffer_valid
        s._next_fetch_buffer_pc = s._fetch_buffer_pc
        s._next_cache_blocked = s._cache_blocked
        s._next_mem_req_id = s._mem_req_id
        s._next_delayed_commit = s._delayed_commit
        s._next_fault_pending_valid = s._fault_pending_valid
        s._next_fault_pending_data = s._fault_pending_data
        s._next_resteering = s._resteering
        s._next_cache_line_valid = s._cache_line_valid
        s._next_cache_line_pc = s._cache_line_pc
        s._next_predicted_branch = s._predicted_branch
        s._next_itlb_req_pc = s._itlb_req_pc

        # Initialise response accumulator
        s._resp = PerThreadFetchTickResp(
            pt_new_fetch_status=s._status.value,
            pt_new_pc=s._pc,
            pt_new_fetch_offset=s._fetch_offset,
            pt_new_fetch_buffer_valid=s._fetch_buffer_valid,
            pt_new_fetch_buffer_pc=s._fetch_buffer_pc,
            pt_new_cache_blocked=s._cache_blocked,
            pt_new_mem_req_id=s._mem_req_id,
            pt_new_delayed_commit=s._delayed_commit,
            pt_new_interrupt_pending=s._interrupt_pending,
            pt_new_stalls_decode=tick_req.pt_stalls_decode,
            pt_new_stalls_drain=tick_req.pt_stalls_drain,
            pt_new_fault_pending_valid=s._fault_pending_valid,
            pt_new_fault_pending_data=s._fault_pending_data,
            pt_new_resteering=s._resteering,
            pt_new_cache_line_valid=s._cache_line_valid,
            pt_new_cache_line_pc=s._cache_line_pc,
            pt_new_predicted_branch=s._predicted_branch,
            pt_new_num_inst=0,
            pt_new_fetch_queue_size=len(s._fetch_queue),
            pt_new_issue_pipelined_ifetch=False,
            pt_icache_req_valid=False,
            pt_icache_req_paddr=0,
            pt_itlb_req_valid=False,
            pt_itlb_req_vaddr=0,
            pt_bac_resteer_req_valid=False,
            pt_bac_resteer_req_pc=0,
            pt_bac_resteer_req_invalidate_ftq=False,
            pt_ftq_pop_req=False,
            pt_ftq_invalidate=False,
            pt_dyninsts=[],
            pt_status_change=False,
            pt_activity=False,
        )

        # Phase 1: Process backward bus signals
        # Spec reference: Section 2.11 Squash Handling
        status_changed = s._check_signals_and_update(tick_req)

        # Check for I-cache retry (Section 2.2 step 5)
        if (
            tick_req.pt_icache_retry
            and s._status == FetchStatus.IcacheWaitRetry
        ):
            s.process_icache_retry()

        # Phase 2: Fetch if in appropriate state
        # Spec reference: Section 2.4 Fetch Loop, Section 2.8
        # Use _next_status since _check_signals_and_update may have
        # changed the effective status for this cycle (e.g. drain stall)
        if s._next_status in (
            FetchStatus.Running,
            FetchStatus.IcacheAccessComplete,
        ):
            s._fetch(tick_req)

        # Phase 3: Build final response
        resp = s._resp
        resp.pt_new_fetch_status = s._next_status.value
        resp.pt_new_pc = s._next_pc
        resp.pt_new_fetch_offset = s._next_fetch_offset
        resp.pt_new_fetch_buffer_valid = s._next_fetch_buffer_valid
        resp.pt_new_fetch_buffer_pc = s._next_fetch_buffer_pc
        resp.pt_new_cache_blocked = s._next_cache_blocked
        resp.pt_new_mem_req_id = s._next_mem_req_id
        resp.pt_new_delayed_commit = s._next_delayed_commit
        resp.pt_new_interrupt_pending = s._interrupt_pending
        resp.pt_new_fault_pending_valid = s._next_fault_pending_valid
        resp.pt_new_fault_pending_data = s._next_fault_pending_data
        resp.pt_new_resteering = s._next_resteering
        resp.pt_new_cache_line_valid = s._next_cache_line_valid
        resp.pt_new_cache_line_pc = s._next_cache_line_pc
        resp.pt_new_predicted_branch = s._next_predicted_branch
        resp.pt_new_fetch_queue_size = len(s._fetch_queue)

        if status_changed or s._status != s._next_status:
            resp.pt_status_change = True

        return resp

    # ==================================================================
    # _check_signals_and_update() — Section 2.11
    # 7-priority chain for backward bus signal processing.
    # Returns True if status changed.
    # ==================================================================

    def _check_signals_and_update(s, tick_req):
        """Process backward bus signals in priority order.

        Spec reference: Section 2.11 Squash Handling.
        7-priority chain (returns True if status changed):
          Priority 1: decode block/unblock → update stalls.decode
          Priority 2: commit squash → do_squash(), return
          Priority 3: trap pending → set TrapPending, return
          Priority 4: decode squash → do_squash(), return
          Priority 5: drain stall check → Blocked (if not in wait states)
          Priority 6: Blocked/Squashing → Running (or FtqWait if FTQ empty)
          Priority 7: FtqWait → Running (if FTQ non-empty)

        Args:
            tick_req: PerThreadFetchTickReq with current backward bus state.

        Returns:
            True if the status was changed during signal processing.
        """
        old_status = s._status

        # Priority 1: decode block/unblock → update stalls.decode
        # Spec reference: Section 2.11 Priority 1
        if tick_req.pt_stalls_decode:
            # Decode is blocked — fetch may need to stall
            pass  # Stall flag is reflected in response; no status change here
        else:
            pass  # Decode unblocked

        # Priority 2: commit squash → do_squash(), return
        # Spec reference: Section 2.11 Priority 2
        # Commit squash is signalled via bc_fetch_squash[tid] and
        # bc_fetch_next_pc[tid] from the backward ctrl bus.
        # The tick_req carries pt_interrupt_pending which can also
        # trigger a squash from commit.  For the per-thread model,
        # we check for commit squash via the backward bus fields
        # embedded in the tick request.
        # Note: commit squash is handled at the FetchCL level which
        # calls do_squash() directly.  Here we check for the case
        # where the backward bus signals a commit squash.
        # This is a simplified check: the actual commit squash
        # arrives via bc_fetch_squash which is processed by FetchCL
        # before calling per-thread tick.  If FetchCL has already
        # called do_squash(), the status will be Squashing.

        # Priority 3: trap pending → set TrapPending, return
        # Spec reference: Section 2.11 Priority 3
        if s._trap_pending:
            s._next_status = FetchStatus.TrapPending
            s._trap_pending = False
            return True

        # Priority 4: decode squash → do_squash(), return
        # Spec reference: Section 2.11 Priority 4
        # Decode squash is also handled at the FetchCL level which
        # calls do_squash() directly before invoking per-thread tick.
        # If status is already Squashing from a prior do_squash(),
        # we fall through to Priority 5+.

        # Priority 5: drain stall check → Blocked (if not in wait states)
        # Spec reference: Section 2.11 Priority 5
        if tick_req.pt_stalls_drain:
            if s._status not in (
                FetchStatus.ItlbWait,
                FetchStatus.IcacheWaitResponse,
                FetchStatus.IcacheWaitRetry,
                FetchStatus.IcacheAccessComplete,
                FetchStatus.TrapPending,
                FetchStatus.FtqWait,
                FetchStatus.QuiescePending,
            ):
                s._next_status = FetchStatus.Blocked
                return s._status != FetchStatus.Blocked

        # Priority 6: Blocked/Squashing → Running (or FtqWait if FTQ empty)
        # Spec reference: Section 2.11 Priority 6
        if s._status in (FetchStatus.Blocked, FetchStatus.Squashing):
            if not tick_req.pt_stalls_drain:
                if (
                    tick_req.pt_fetch_queue_size == 0
                    and not tick_req.pt_stalls_decode
                ):
                    # FTQ may be empty; check if we have a valid PC
                    # In decoupled mode, we need FTQ entries to fetch
                    s._next_status = FetchStatus.FtqWait
                else:
                    s._next_status = FetchStatus.Running
                # Clear delayedCommit when leaving Squashing (Section 2.11)
                if s._status == FetchStatus.Squashing:
                    s._next_delayed_commit = False
                return True

        # Priority 7: FtqWait → Running (if FTQ non-empty)
        # Spec reference: Section 2.11 Priority 7
        if s._status == FetchStatus.FtqWait:
            if not tick_req.pt_stalls_drain:
                # FTQ non-empty check: if we have a valid fetch target
                # we can transition to Running
                s._next_status = FetchStatus.Running
                return True

        return s._status != old_status

    # ==================================================================
    # do_squash() — Section 2.11
    # ==================================================================

    def do_squash(s, new_pc, tid):
        """Squash the fetch pipeline and redirect to new_pc.

        Spec reference: Section 2.11 Squash Handling.
        Called by FetchCL when a commit or decode squash is signalled.

        Args:
            new_pc: The new PC to redirect fetch to.
            tid: Thread ID (must match s._tid for safety).
        """
        s._pc = new_pc
        s._fetch_offset = 0
        # Null out mem_req_id so stale responses are discarded
        s._mem_req_id = 0
        # Per-thread cacheBlocked clear (deviation from gem5 global flag)
        s._cache_blocked = False
        s._status = FetchStatus.Squashing
        s._fetch_queue.clear()
        s._delayed_commit = True
        s._resteering = False
        s._fetch_buffer_valid = False
        s._itlb_req_pc = 0  # Invalidate outstanding ITLB request
        s._fault_pending_valid = False
        s._fault_pending_data = 0
        # Also update next-cycle state
        s._next_pc = new_pc
        s._next_fetch_offset = 0
        s._next_mem_req_id = 0
        s._next_cache_blocked = False
        s._next_status = FetchStatus.Squashing
        s._next_delayed_commit = True
        s._next_resteering = False
        s._next_fetch_buffer_valid = False
        s._next_itlb_req_pc = 0
        s._next_fault_pending_valid = False
        s._next_fault_pending_data = 0

    # ==================================================================
    # _fetch() — Section 2.4, 2.8
    # Instruction extraction loop (simplified for RISC-V).
    # ==================================================================

    def _fetch(s, tick_req):
        """Instruction extraction loop.

        Spec reference: Section 2.4 Fetch Loop, Section 2.8 Per-Thread Fetch.
        Simplified for RISC-V: fixed 4-byte instructions, no macro-ops,
        no micro-op ROM, no variable-width.

        Args:
            tick_req: PerThreadFetchTickReq with current per-thread state.
        """
        # FETCH-N1: IcacheAccessComplete resolves to Running at next cycle
        # boundary (Section 5.1, single-phase FSM update)
        if s._status == FetchStatus.IcacheAccessComplete:
            s._next_status = FetchStatus.Running
            # Don't fetch this cycle; status transition is registered
            return

        # Only fetch in Running state
        if s._status != FetchStatus.Running:
            return

        # Check for pending fault from previous ITLB translation
        # Spec reference: Section 2.3 Fault Deferral
        if s._fault_pending_valid:
            # Retry fault delivery
            fault_inst = s.build_inst(
                pc=s._pc,
                next_pc=s._pc + s._inst_size,
                fault=s._fault_pending_data,
            )
            s._fault_pending_valid = False
            s._next_fault_pending_valid = False
            s._resp.pt_activity = True
            return

        # Check for pending interrupt (unless delayed_commit)
        # Spec reference: Section 2.11 Priority 3
        if s._interrupt_pending and not s._delayed_commit:
            # Cannot fetch while interrupt is pending
            s._next_status = FetchStatus.TrapPending
            return

        # Check FTQ head validity (decoupled mode)
        # Spec reference: Section 2.1 FTQ Entry Structure
        ftq_head = tick_req  # In decoupled mode, tick_req carries FTQ info
        # The FTQ head entry is provided by FetchCL; if no valid entry,
        # transition to FtqWait
        # Note: FTQ head validity is checked via the tick_req fields
        # that FetchCL populates from its cached ftq_head[tid]

        # Check FTQ range (decoupled mode, Section 2.1/2.9)
        # Spec reference: Section 2.9 BAC Resteer Protocol
        if tick_req.pt_ftq_head_valid:
            if s._pc >= tick_req.pt_ftq_end_pc:
                # PC exceeded FTQ range — need next FTQ entry or BAC resteer
                # Issue BAC resteer request (Section 2.9)
                s._resp.pt_bac_resteer_req_valid = True
                s._resp.pt_bac_resteer_req_pc = s._pc
                s._resp.pt_bac_resteer_req_invalidate_ftq = True
                # Pop the consumed FTQ entry
                s._resp.pt_ftq_pop_req = True
                # Transition to FtqWait until BAC provides new target
                s._next_status = FetchStatus.FtqWait
                return

        # Check fetch buffer: if miss, initiate cache line fetch
        # Spec reference: Section 2.2 Cache Line Fetch
        if not s._fetch_buffer_valid or not s._buffer_hit(s._pc):
            s._fetch_cache_line(tick_req)
            return

        # Inner loop: extract up to fetch_width instructions
        # Spec reference: Section 2.4 Fetch Loop
        # Global fetchWidth budget (Section 2.8): numInst is a global
        # counter; fetchWidth is a total per-cycle budget, not per-thread
        remaining_budget = s._fetch_width - tick_req.pt_num_inst
        if remaining_budget <= 0:
            return  # No budget remaining for this thread
        insts_fetched = 0
        current_pc = s._pc
        fetch_offset = s._fetch_offset

        while insts_fetched < remaining_budget:
            # Check fetch queue capacity
            if len(s._fetch_queue) >= s._fetch_queue_size:
                break

            # Check decode stall (back-pressure)
            if tick_req.pt_stalls_decode:
                break

            # For RISC-V: fixed 4-byte instructions, no macro-ops
            # Spec reference: Section 9.1 RISC-V only
            next_pc = current_pc + s._inst_size

            # Check if we've exhausted the current fetch buffer
            buffer_offset = current_pc - s._fetch_buffer_pc
            if buffer_offset >= s._cache_blk_size or buffer_offset < 0:
                # Need a new cache line
                s._next_pc = current_pc
                s._next_fetch_offset = 0
                s._next_fetch_buffer_valid = False
                s._fetch_cache_line(tick_req)
                return

            # Create DynInst via build_inst()
            # Spec reference: Section 2.5 DynInst Creation
            inst = s.build_inst(pc=current_pc, next_pc=next_pc)

            # Quiesce detection (Section 2.8, Section 5.2)
            # In gem5, checkQuiesce() examines the static instruction.
            # For RISC-V simplified mode, quiesce is detected by the
            # instruction opcode. This is a placeholder for future
            # integration with the decoder.
            # if inst.is_quiesce:
            #     s._next_status = FetchStatus.QuiescePending
            #     break

            insts_fetched += 1
            s._resp.pt_activity = True

            # Check predicted branch — stop fetching after predicted taken
            # Spec reference: Section 2.4 Branch Prediction
            if s._predicted_branch:
                # Clear predicted branch flag for next cycle
                s._next_predicted_branch = False
                s._predicted_branch = False
                break

            # Advance PC
            current_pc = next_pc
            fetch_offset += s._inst_size

        # Update PC and offset for next cycle
        if insts_fetched > 0:
            s._next_pc = current_pc
            s._next_fetch_offset = fetch_offset

            # Check if we've crossed a buffer boundary — issue pipelined
            # prefetch for the next cache line
            # Spec reference: Section 2.12 Pipelined I-Cache Accesses
            next_buffer_pc = s._align_to_buffer(current_pc)
            if next_buffer_pc != s._fetch_buffer_pc:
                s._resp.pt_new_issue_pipelined_ifetch = True

            # Pop FTQ entry if we've consumed it (Section 2.1)
            if (
                tick_req.pt_ftq_head_valid
                and current_pc >= tick_req.pt_ftq_end_pc
            ):
                s._resp.pt_ftq_pop_req = True

        s._resp.pt_new_num_inst = insts_fetched

    # ==================================================================
    # _fetch_cache_line() — Section 2.2
    # ==================================================================

    def _fetch_cache_line(s, tick_req):
        """Initiate a cache line fetch.

        Spec reference: Section 2.2 Cache Line Fetch.
        Guard: _cache_blocked must be False, no pending interrupt
        (unless delayed_commit).

        Args:
            tick_req: PerThreadFetchTickReq with current per-thread state.
        """
        # Guard: cache blocked
        if s._cache_blocked:
            s._next_status = FetchStatus.IcacheWaitRetry
            return

        # Guard: pending interrupt (unless delayed_commit)
        # Spec reference: Section 2.11 Priority 3
        if s._interrupt_pending and not s._delayed_commit:
            s._next_status = FetchStatus.TrapPending
            return

        # Align PC to fetch buffer boundary
        aligned_pc = s._align_to_buffer(s._pc)

        # Check cache line buffer: if valid and same PC, serve from buffer
        # Spec reference: Section 2.2 Full-Line Buffering
        if s._cache_line_valid and s._cache_line_pc == aligned_pc:
            # Serve from cache line buffer
            s._fetch_buffer = bytearray(s._cache_blk_size)
            # Copy from cache line to fetch buffer
            # (In real hardware, data arrives from I-cache; here we
            # mark the buffer as valid with the aligned PC)
            s._fetch_buffer_valid = True
            s._fetch_buffer_pc = aligned_pc
            s._next_fetch_buffer_valid = True
            s._next_fetch_buffer_pc = aligned_pc
            s._fetch_offset = s._pc - aligned_pc
            s._next_fetch_offset = s._pc - aligned_pc
            s._next_status = FetchStatus.Running
            return

        # Issue ITLB request, transition to ItlbWait
        # Spec reference: Section 2.3 ITLB Translation
        s._mem_req_id += 1
        s._next_mem_req_id = s._mem_req_id
        s._next_status = FetchStatus.ItlbWait
        s._next_pc = s._pc
        s._next_fetch_buffer_valid = False
        # Set fetchBufferPC at translation completion time (Section 2.2 step 3)
        # fetchBufferValid is set to False; it will be set to True when
        # processCacheCompletion() fires
        s._next_fetch_buffer_pc = aligned_pc
        # Store PC at request time for stale check (Section 2.3)
        s._itlb_req_pc = aligned_pc
        s._next_itlb_req_pc = aligned_pc

        # Signal ITLB request in response
        s._resp.pt_itlb_req_valid = True
        s._resp.pt_itlb_req_vaddr = aligned_pc

    # ==================================================================
    # _finish_translation() — Section 2.3
    # ==================================================================

    def _finish_translation(s, itlb_resp):
        """Process ITLB translation response.

        Spec reference: Section 2.3 ITLB Translation.
        Two-way stale check: status == ItlbWait AND PC at request time
        matches current PC.  If a squash redirected the PC, the stored
        request PC will not match and the response is stale.

        Args:
            itlb_resp: ITLBToFetchResp with translation result.
        """
        # Two-way stale check (Section 2.3)
        # 1. Status must be ItlbWait
        # 2. PC must match the PC at the time of the ITLB request
        if s._status != FetchStatus.ItlbWait:
            return
        if s._pc != s._itlb_req_pc:
            # PC was redirected (e.g. by squash) — stale response
            return

        if itlb_resp.itlb_resp_fault.fault_valid:
            # Translation fault
            # Spec reference: Section 2.3 Fault Handling
            if s._delayed_commit:
                # Defer fault via fault_pending registers
                # Spec reference: Section 2.3 Fault Deferral
                s._fault_pending_valid = True
                s._fault_pending_data = itlb_resp.itlb_resp_fault.fault_code
                s._next_fault_pending_valid = True
                s._next_fault_pending_data = (
                    itlb_resp.itlb_resp_fault.fault_code
                )
                # Stay in ItlbWait while fault is deferred (Section 2.3)
                s._next_status = FetchStatus.ItlbWait
            else:
                # Create fault DynInst immediately
                # Spec reference: Section 2.5 DynInst Creation
                s.build_inst(
                    pc=s._pc,
                    next_pc=s._pc + s._inst_size,
                    fault=itlb_resp.itlb_resp_fault.fault_code,
                )
                # Fault detected: enter TrapPending (Section 2.3)
                s._next_status = FetchStatus.TrapPending
            return

        # Translation success: issue I-cache request
        # Spec reference: Section 2.2 I-Cache Request

        # Check if physical address is valid (Section 5.2 NoGoodAddr)
        if not s._is_valid_paddr(itlb_resp.itlb_resp_paddr):
            s._next_status = FetchStatus.NoGoodAddr
            return

        s._next_status = FetchStatus.IcacheWaitResponse

        # Signal I-cache request in response
        s._resp.pt_icache_req_valid = True
        s._resp.pt_icache_req_paddr = itlb_resp.itlb_resp_paddr

    # ==================================================================
    # _process_cache_completion() — Section 2.2
    # ==================================================================

    def _process_cache_completion(s, icache_resp):
        """Process I-cache response.

        Spec reference: Section 2.2 Cache Line Fetch.
        Stale check: status == IcacheWaitResponse AND mem_req_id match.

        Args:
            icache_resp: ICacheToFetchResp with cache line data.
        """
        # Stale check (Section 2.2 step 4)
        if s._status != FetchStatus.IcacheWaitResponse:
            return
        # mem_req_id match (Section 2.2): if the request was nullified
        # by squash (do_squash sets _mem_req_id=0), the response is stale.
        # This check is performed at the FetchCL level which routes
        # responses by matching the mem_req_id in the response packet
        # to the per-thread _mem_req_id.

        # Copy data to fetch_buffer
        # In this CL model, we mark the buffer as valid and set the PC
        s._fetch_buffer_valid = True
        s._fetch_buffer_pc = s._align_to_buffer(s._pc)
        s._fetch_offset = s._pc - s._fetch_buffer_pc
        s._next_fetch_buffer_valid = True
        s._next_fetch_buffer_pc = s._fetch_buffer_pc
        s._next_fetch_offset = s._fetch_offset

        # Populate cache line buffer (Section 2.2 Full-Line Buffering)
        s._next_cache_line_valid = True
        s._next_cache_line_pc = s._align_to_buffer(s._pc)

        # Transition to IcacheAccessComplete (transient, resolves to
        # Running next cycle — FETCH-N1)
        # Spec reference: Section 5.1 Single-Phase FSM Update
        s._next_status = FetchStatus.IcacheAccessComplete

        # If I-cache signals retry, set cache_blocked
        if icache_resp.icache_resp_retry:
            s._cache_blocked = True
            s._next_cache_blocked = True

    # ==================================================================
    # _pipeline_icache_accesses() — Section 2.12
    # ==================================================================

    def process_icache_retry(s):
        """Handle I-cache retry signal.

        Spec reference: Section 2.2 step 5.
        Called when the I-cache signals a retry (recvReqRetry).
        Re-sends the saved request and clears cacheBlocked.
        """
        if s._status != FetchStatus.IcacheWaitRetry:
            return
        # Clear cacheBlocked and transition to IcacheWaitResponse
        s._cache_blocked = False
        s._next_cache_blocked = False
        s._next_status = FetchStatus.IcacheWaitResponse

    def _pipeline_icache_accesses(s):
        """Issue next I-cache request if buffer boundary crossed.

        Spec reference: Section 2.12 Pipelined I-Cache Accesses.
        Suppressed if in wait states or resteering.
        """
        # Suppressed if in wait states or resteering
        if s._status in (
            FetchStatus.ItlbWait,
            FetchStatus.IcacheWaitResponse,
            FetchStatus.IcacheWaitRetry,
            FetchStatus.IcacheAccessComplete,
            FetchStatus.FtqWait,
            FetchStatus.QuiescePending,
        ):
            return
        if s._resteering:
            return

        # Guard: cache blocked (same as fetchCacheLine, Section 2.2)
        if s._cache_blocked:
            return

        # Issue next I-cache request if buffer boundary crossed
        # Spec reference: Section 2.12
        if s._fetch_buffer_valid:
            next_line_pc = s._fetch_buffer_pc + s._cache_blk_size
            if s._pc >= next_line_pc - s._inst_size:
                # Approaching end of current buffer; prefetch next line
                s._mem_req_id += 1
                s._next_mem_req_id = s._mem_req_id
                s._resp.pt_itlb_req_valid = True
                s._resp.pt_itlb_req_vaddr = next_line_pc

    # ==================================================================
    # build_inst() — Section 2.5
    # ==================================================================

    def build_inst(s, pc, next_pc, static_inst=None, fault=None):
        """Create a DynInst and push it to the fetch queue.

        Spec reference: Section 2.5 DynInst Creation.

        Args:
            pc: Current instruction PC.
            next_pc: Predicted next PC.
            static_inst: Static instruction (unused in RISC-V simplified path).
            fault: Fault code (0 if no fault).

        Returns:
            The created DynInstFetchDecode.
        """
        inst = DynInstFetchDecode(
            fd_inst_seqnum=0,  # Assigned later by FetchCL
            fd_inst_tid=s._tid,
            fd_inst_pc=pc,
            fd_inst_pred_pc=next_pc,
            fd_inst_is_macroop=False,  # RISC-V: no macro-ops
            fd_inst_static_opcode=0,  # Not decoded yet
            fd_inst_num_srcs=0,  # Not decoded yet
            fd_inst_num_dests=0,  # Not decoded yet
            fd_inst_is_nop=False,
            fd_inst_pred_taken=s._predicted_branch,
            fd_inst_is_branch=False,  # Not decoded yet
            fd_inst_is_call=False,
            fd_inst_is_return=False,
            fd_inst_is_uncond=False,
            fd_inst_branch_type=0,
            fd_inst_fault=fault if fault is not None else 0,
            fd_inst_fetch_tick=0,  # Set by FetchCL
            fd_inst_size=s._inst_size,
        )

        s._fetch_queue.append(inst)
        return inst

    # ==================================================================
    # Getter methods — called by FetchCL._build_per_thread_tick_req
    # ==================================================================

    def get_status(s):
        return s._status

    def get_pc(s):
        return s._pc

    def get_fetch_offset(s):
        return s._fetch_offset

    def get_fetch_buffer_valid(s):
        return s._fetch_buffer_valid

    def get_fetch_buffer_pc(s):
        return s._fetch_buffer_pc

    def get_cache_blocked(s):
        return s._cache_blocked

    def get_mem_req_id(s):
        return s._mem_req_id

    def get_delayed_commit(s):
        return s._delayed_commit

    def get_fault_pending_valid(s):
        return s._fault_pending_valid

    def get_fault_pending_data(s):
        return s._fault_pending_data

    def get_resteering(s):
        return s._resteering

    def get_cache_line_valid(s):
        return s._cache_line_valid

    def get_cache_line_pc(s):
        return s._cache_line_pc

    def get_predicted_branch(s):
        return s._predicted_branch

    def get_fetch_queue_size(s):
        return len(s._fetch_queue)

    # ==================================================================
    # Setter methods
    # ==================================================================

    def set_interrupt_pending(s, val):
        """Set the interrupt pending flag.

        Spec reference: Section 2.11 Priority 3.
        """
        s._interrupt_pending = val

    def set_trap_pending(s, val):
        """Set the trap pending flag.

        Spec reference: Section 2.11 Priority 3.
        """
        s._trap_pending = val

    def set_predicted_branch(s, val):
        """Set the predicted branch flag.

        Spec reference: Section 2.8 predictedBranch.
        Called by BAC when a predicted-taken branch is detected.
        """
        s._predicted_branch = val
        s._next_predicted_branch = val

    # ==================================================================
    # apply_tick_resp() — apply state changes from tick response
    # ==================================================================

    def apply_tick_resp(s, resp):
        """Apply state changes from tick response to internal state.

        Spec reference: Section 8.8 Per-Thread Tick Response.
        Called by FetchCL._process_per_thread_resp() after tick().

        Args:
            resp: PerThreadFetchTickResp with state updates.
        """
        s._status = FetchStatus(resp.pt_new_fetch_status)
        s._pc = resp.pt_new_pc
        s._fetch_offset = resp.pt_new_fetch_offset
        s._fetch_buffer_valid = resp.pt_new_fetch_buffer_valid
        s._fetch_buffer_pc = resp.pt_new_fetch_buffer_pc
        s._cache_blocked = resp.pt_new_cache_blocked
        s._mem_req_id = resp.pt_new_mem_req_id
        s._delayed_commit = resp.pt_new_delayed_commit
        s._interrupt_pending = resp.pt_new_interrupt_pending
        s._fault_pending_valid = resp.pt_new_fault_pending_valid
        s._fault_pending_data = resp.pt_new_fault_pending_data
        s._resteering = resp.pt_new_resteering
        s._cache_line_valid = resp.pt_new_cache_line_valid
        s._cache_line_pc = resp.pt_new_cache_line_pc
        s._predicted_branch = resp.pt_new_predicted_branch

    # ==================================================================
    # latch_state() — latch combinational state into registers
    # ==================================================================

    def latch_state(s):
        """Latch combinational state into registers (for @update_ff).

        Spec reference: Section 2.20 sequential state.
        Called by FetchCL._process_update_ff().
        """
        s._status = s._next_status
        s._pc = s._next_pc
        s._fetch_offset = s._next_fetch_offset
        s._fetch_buffer_valid = s._next_fetch_buffer_valid
        s._fetch_buffer_pc = s._next_fetch_buffer_pc
        s._cache_blocked = s._next_cache_blocked
        s._mem_req_id = s._next_mem_req_id
        s._delayed_commit = s._next_delayed_commit
        s._fault_pending_valid = s._next_fault_pending_valid
        s._fault_pending_data = s._next_fault_pending_data
        s._resteering = s._next_resteering
        s._cache_line_valid = s._next_cache_line_valid
        s._cache_line_pc = s._next_cache_line_pc
        s._predicted_branch = s._next_predicted_branch
        s._itlb_req_pc = s._next_itlb_req_pc

    # ==================================================================
    # drain_fetch_queue() — Section 2.7
    # ==================================================================

    def drain_fetch_queue(s, n):
        """Pop up to n instructions from the front of the fetch queue.

        Spec reference: Section 2.7 FetchQueue Drain.

        Args:
            n: Maximum number of instructions to drain.

        Returns:
            List of DynInstFetchDecode popped from the queue.
        """
        count = min(n, len(s._fetch_queue))
        result = s._fetch_queue[:count]
        s._fetch_queue = s._fetch_queue[count:]
        return result

    # ==================================================================
    # wake_from_quiesce() — Section 7.10
    # ==================================================================

    def wake_from_quiesce(s):
        """Wake thread from quiescent state.

        Spec reference: Section 7.10 Wake from Quiesce.
        Sets status to Running.
        """
        s._status = FetchStatus.Running
        s._next_status = FetchStatus.Running

    # ==================================================================
    # reset_stage() — Section 5.4
    # ==================================================================

    def reset_stage(s):
        """Reset all state to initial values.

        Spec reference: Section 5.4 State Reset.
        """
        s._status = FetchStatus.Idle
        s._pc = 0
        s._fetch_offset = 0
        s._fetch_buffer_valid = False
        s._fetch_buffer_pc = 0
        s._fetch_buffer = bytearray(s._cache_blk_size)
        s._cache_blocked = False
        s._mem_req_id = 0
        s._delayed_commit = False
        s._interrupt_pending = False
        s._trap_pending = False
        s._fault_pending_valid = False
        s._fault_pending_data = 0
        s._resteering = False
        s._cache_line_valid = False
        s._cache_line_pc = 0
        s._predicted_branch = False
        s._itlb_req_pc = 0
        s._fetch_queue.clear()

        # Reset next-cycle state
        s._next_status = FetchStatus.Idle
        s._next_pc = 0
        s._next_fetch_offset = 0
        s._next_fetch_buffer_valid = False
        s._next_fetch_buffer_pc = 0
        s._next_cache_blocked = False
        s._next_mem_req_id = 0
        s._next_delayed_commit = False
        s._next_fault_pending_valid = False
        s._next_fault_pending_data = 0
        s._next_resteering = False
        s._next_cache_line_valid = False
        s._next_cache_line_pc = 0
        s._next_predicted_branch = False
        s._next_itlb_req_pc = 0

    # ==================================================================
    # clear_states() — Section 5.4
    # ==================================================================

    def clear_states(s):
        """Reset per-thread state (partial reset).

        Spec reference: Section 5.4 Per-Thread State Reset.
        Resets fetchBufferPC, fetchBufferValid, fetchOffset, memReq,
        issuePipelinedIfetch.
        """
        s._fetch_buffer_pc = 0
        s._fetch_buffer_valid = False
        s._fetch_offset = 0
        s._mem_req_id = 0
        s._fetch_buffer = bytearray(s._cache_blk_size)
        s._cache_line_valid = False
        s._cache_line_pc = 0
        s._itlb_req_pc = 0

        # Also reset next-cycle state
        s._next_fetch_buffer_pc = 0
        s._next_fetch_buffer_valid = False
        s._next_fetch_offset = 0
        s._next_mem_req_id = 0
        s._next_cache_line_valid = False
        s._next_cache_line_pc = 0
        s._next_itlb_req_pc = 0

    # ==================================================================
    # is_drained() — Section 2.9
    # ==================================================================

    def is_drained(s):
        """Check if thread is drained.

        Spec reference: Section 2.9 Drain.
        Drained when: fetch_queue empty AND not fault_pending
        AND not cache_blocked AND mem_req_id == 0.

        Returns:
            True if the thread is fully drained.
        """
        return (
            len(s._fetch_queue) == 0
            and not s._fault_pending_valid
            and not s._cache_blocked
            and s._mem_req_id == 0
        )

    # ==================================================================
    # Internal helper methods
    # ==================================================================

    def _align_to_buffer(s, pc):
        """Align PC to fetch buffer boundary.

        Spec reference: Section 2.2 Cache Line Fetch.
        Aligns PC down to the cache block size boundary.
        """
        mask = s._cache_blk_size - 1
        return pc & ~mask

    def _buffer_hit(s, pc):
        """Check if the PC hits in the current fetch buffer.

        Spec reference: Section 2.2 Full-Line Buffering.
        Returns True if the PC falls within the valid fetch buffer range.
        """
        if not s._fetch_buffer_valid:
            return False
        aligned_pc = s._fetch_buffer_pc
        offset = pc - aligned_pc
        return 0 <= offset < s._cache_blk_size

    def _is_valid_paddr(s, paddr):
        """Check if physical address is within valid memory range.

        Spec reference: Section 5.2 NoGoodAddr.
        Returns True if the address is valid.
        Default implementation always returns True; override for
        architecture-specific checks.
        """
        return True
