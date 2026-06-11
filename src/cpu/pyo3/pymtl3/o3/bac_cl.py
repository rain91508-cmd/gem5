import os
import sys
from dataclasses import dataclass
from enum import IntEnum

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .bpred_unit_cl import BPredUnitCL
from .ftq_cl import FTQCL
from .interfaces.bac_ctrl_ifc import (
    BACTickReq,
    BACTickResp,
)
from .interfaces.bpu_btb_lookup_ifc import (
    BPUBTBLookupReq,
    BPUBTBLookupResp,
)
from .interfaces.bpu_insert_ifc import BPUInsertReq
from .interfaces.bpu_placeholder_ifc import (
    BPUPlaceholderReq,
    BPUPlaceholderResp,
)
from .interfaces.bpu_predict_ifc import (
    BPUPredictReq,
    BPUPredictResp,
)
from .interfaces.bpu_squash_ifc import BPUSquashHistoryReq, BPUSquashReq
from .interfaces.bpu_update_ifc import BPUUpdateReq
from .interfaces.fetch_bac_ifc import (
    BACToFetchResteerResp,
    FetchToBACResteerReq,
)
from .interfaces.ftq_ctrl_ifc import (
    FTQInsertReq,
    FTQStatusResp,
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

# ---------------------------------------------------------------------------
# BAC Thread Status Enum (Section 2.8.1)
# ---------------------------------------------------------------------------


class BACStatus(IntEnum):
    """BAC per-thread status enum (3 bits).

    Spec reference: Section 2.8.1 Thread Status Enum.
    ThreadStatusMax sentinel omitted per Section 9.3.
    """

    Idle = 0
    Running = 1
    Squashing = 2
    Blocked = 3  # Unreachable in current C++ (Section 7.8); retained for HW
    FTQFull = 4
    FTQLocked = 5


# ---------------------------------------------------------------------------
# Branch type enum (matches BPredUnitCL)
# ---------------------------------------------------------------------------


class BranchType(IntEnum):
    """Branch type classification for BPU prediction and pre-decode (3 bits).

    Values match BPredUnitCL. Used in BTB lookup responses and
    pre-decode reconciliation (Section 2.5).
    """

    NoBranch = 0
    Return = 1
    CallDirect = 2
    CallIndirect = 3
    DirectCond = 4
    DirectUncond = 5
    IndirectCond = 6
    IndirectUncond = 7


# ---------------------------------------------------------------------------
# Squash type enum (Section 3.4.3)
# ---------------------------------------------------------------------------


class SquashType(IntEnum):
    """Squash type enum (1 bit). Spec reference: Section 3.4.3."""

    Simple = 0  # History-only rollback (trap, interrupt, non-control)
    Corrective = 1  # Direction + target correction (branch mispredict)


# ---------------------------------------------------------------------------
# Stall flags per thread (Section 2.9)
# ---------------------------------------------------------------------------


@dataclass
class StallFlags:
    """Per-thread stall flags. Spec reference: Section 2.9 Stall Sources.

    fetch and bpu are dead code in C++ (Section 7.8) but retained
    for hardware back-pressure scenarios.
    """

    fetch: bool = False
    bpu: bool = False
    drain: bool = False
    # StallFlags: Reserved for future HW back-pressure. Not yet driven by any interface. OK to remain as constant False in CL.


class BACCL(Component):
    """Branch Address Calculator — generates fetch addresses using branch prediction.

    Decoupled frontend mode only (Section 9.1 design choices).
    Wires to BPredUnitCL via split CL interfaces:
      - predict_req / predict_resp
      - update_req
      - squash_req
      - squash_history_req
      - btb_lookup
      - placeholder_req
      - insert_req

    State invariants:
      - _reg_* is only written by @update_ff (registered state)
      - _next_* is written by methods (next-state wires)
      - Public accessors read from _next_* (same-cycle visibility)
      - resteer_ack_output reads from _reg_pending_resteer_ack (1-cycle delay)
      - Squashing is a one-cycle transient: set in cycle N, cleared in cycle N+1
      - FTQFull implies ftq.is_full() == True
      - FTQLocked implies ftq.is_locked(tid) == True

    Interface contract:
      - tick_req_ifc: Buffer a single BACTickReq (covers all threads)
        for processing during sim_tick(). Call before sim_tick().
        Processed by @update_once up_tick.
      - _tick_resp[tid]: Per-thread BACTickResp after sim_tick().
      - updatepc: Called by Fetch for each instruction. Returns UpdatePCResp.
      - update_predecode: Called by updatepc for branches. Returns UpdatePreDecodeResp.
      - bac_resteer_from_fetch: Called by Fetch on redirect. Returns BACToFetchResteerResp.
      - deactivate_thread_ifc: Called to deactivate a thread. No return value.
      - get_resteer_ack(tid): Returns True one cycle after bac_resteer request.
      - sim_tick(): Drive one cycle via framework (up_tick then up_bac).
      - sim_reset(): Reset state for one cycle via framework.

    All CalleeIfcCL interfaces have rdy()=True (always ready).
    BAC processes all requests combinationally within a cycle.

    Sub-component interfaces
    -----------------------
    BAC communicates with FTQ and BPU through CallerIfcCL/CalleeIfcCL
    interfaces. All FTQ and BPU method calls are routed through these
    interfaces for RTL convertibility (Checklist Item 4).

    Spec reference: BAC Block Spec Section 1-9.
    """

    def construct(
        s,
        num_threads=P.MaxThreads,
        ftq_entries=P.FTQEntries,
        fetch_target_width=32,
        min_inst_size=4,
        max_ft_per_cycle=1,
        max_taken_pred_per_cycle=1,
    ):
        assert fetch_target_width % min_inst_size == 0, (
            f"fetchTargetWidth ({fetch_target_width}) must be a multiple of "
            f"minInstSize ({min_inst_size})"
        )
        assert max_ft_per_cycle <= 1, (
            f"max_ft_per_cycle must be <= 1: FTQ insert buffer holds only "
            f"one entry per tid per cycle; values > 1 silently drop targets"
        )
        s._num_threads = num_threads
        s._ftq_entries = ftq_entries
        s._fetch_target_width = fetch_target_width
        s._min_inst_size = min_inst_size
        s._max_ft_per_cycle = max_ft_per_cycle
        s._max_taken_pred_per_cycle = max_taken_pred_per_cycle

        # --- Instantiate sub-components ---
        s.bpu = BPredUnitCL()

        # FTQ sub-component — all calls routed through CallerIfcCL interfaces (Checklist Item 4)
        s.ftq = FTQCL(ftq_entries=ftq_entries, max_threads=num_threads)

        # --- Per-thread registered state (Section 2.8, 9.4) ---
        # _reg_* is only written by @update_ff (registered state).
        s._reg_bacPC = [0] * num_threads  # Per-thread PC register
        s._reg_bacStatus = [BACStatus.Idle] * num_threads  # Per-thread status
        s._reg_stalls = [StallFlags() for _ in range(num_threads)]
        # NOTE: _reg_stalls/_next_stalls are never modified from default
        # StallFlags() in the current CL model. All three sub-fields (fetch,
        # bpu, drain) remain False permanently. Retained as state for future
        # HW back-pressure implementation (Section 2.9). If back-pressure is
        # not needed, these can be replaced with constants.
        s._reg_target_set = [False] * num_threads  # Multi-branch uOp target flag
        # NOTE: target_set is written to True in updatePreDecode Case 3
        # (multi-branch uOp) but never consumed by any logic.
        # In RISC-V (no microcoded branches), this flag has no effect.
        # Retained for ISA-agnostic HW compatibility — future ISAs or
        # HW implementations may consume it in updatePC(). If no consumer
        # is planned, this can be removed.
        s._reg_ft_seq_counter = 0  # Global FT sequence number
        # Per-thread pending bac_resteer_ack (Section 3.6)
        # ack is asserted one cycle after resteer, when Squashing -> Running
        s._reg_pending_resteer_ack = [False] * num_threads
        # Registered output for 1-cycle delayed ack (Section 3.6)
        # Latched from _reg_pending_resteer_ack at the start of tick()
        s._reg_resteer_ack_output = [False] * num_threads

        # --- Per-thread next-state wires (Checklist Item 1) ---
        # All state mutations write to _next_*; @update_ff commits to _reg_*.
        s._next_bacPC = [0] * num_threads
        s._next_bacStatus = [BACStatus.Idle] * num_threads
        s._next_stalls = [StallFlags() for _ in range(num_threads)]
        s._next_target_set = [False] * num_threads
        s._next_ft_seq_counter = 0
        s._next_pending_resteer_ack = [False] * num_threads
        s._next_resteer_ack_output = [False] * num_threads

        # --- Per-thread buffered tick requests (written by tick_req_ifc, consumed by @update_once) ---
        s._pending_tick_req = [None] * num_threads

        # --- Per-thread tick response (written by @update_once up_tick, readable after sim_tick) ---
        s._tick_resp = [BACTickResp() for _ in range(num_threads)]

        # --- BPU split interface callers (BAC -> BPU) ---
        # Checklist Item 4c: Type annotation for interfaces that return data.
        s.bpu_predict_req = CallerIfcCL(Type=BPUPredictResp)
        s.bpu_update_req = CallerIfcCL(Type=None)
        s.bpu_squash_req = CallerIfcCL(Type=None)
        s.bpu_squash_history = CallerIfcCL(Type=None)
        s.bpu_btb_lookup = CallerIfcCL(Type=BPUBTBLookupResp)
        s.bpu_placeholder_req = CallerIfcCL(Type=BPUPlaceholderResp)
        s.bpu_insert_req = CallerIfcCL(Type=None)

        # Wire BAC callers to BPU callees
        s.bpu_predict_req //= s.bpu.predict_req
        s.bpu_update_req //= s.bpu.update_req
        s.bpu_squash_req //= s.bpu.squash_req
        s.bpu_squash_history //= s.bpu.squash_history_req
        s.bpu_btb_lookup //= s.bpu.btb_lookup_req
        s.bpu_placeholder_req //= s.bpu.placeholder_req
        s.bpu_insert_req //= s.bpu.insert_req

        # --- FTQ split interface callers (BAC -> FTQ) ---
        s.ftq_insert = CallerIfcCL(Type=None)
        s.ftq_read_head = CallerIfcCL(Type=None)  # Returns ReadHeadResp
        s.ftq_squash = CallerIfcCL(Type=None)
        s.ftq_invalidate = CallerIfcCL(Type=None)
        s.ftq_lock = CallerIfcCL(Type=None)
        s.ftq_reset_state = CallerIfcCL(Type=None)
        s.ftq_is_full = CallerIfcCL(Type=None)   # Returns bool
        s.ftq_is_ready = CallerIfcCL(Type=None)   # Returns bool
        s.ftq_is_locked = CallerIfcCL(Type=None)  # Returns bool
        s.ftq_find_entry_by_seqnum = CallerIfcCL(Type=None)  # Returns (idx, entry)
        s.ftq_update_actually_taken = CallerIfcCL(Type=None)
        s.ftq_clear_bpu_history = CallerIfcCL(Type=None)
        s.ftq_set_placeholder_hist = CallerIfcCL(Type=None)
        # NOTE: _squash_bpu_histories uses for_all_backward callback pattern,
        # which is valid in CL per Checklist Item 4.2. RTL conversion will
        # inline per-caller or add an iterator interface.

        # Wire BAC FTQ callers to FTQ callees
        s.ftq_insert //= s.ftq.bac_to_ftq
        s.ftq_read_head //= s.ftq.read_head_ifc
        s.ftq_squash //= s.ftq.squash_ifc
        s.ftq_invalidate //= s.ftq.invalidate_ifc
        s.ftq_lock //= s.ftq.lock_ifc
        s.ftq_reset_state //= s.ftq.reset_state_ifc
        s.ftq_is_full //= s.ftq.is_full_ifc
        s.ftq_is_ready //= s.ftq.is_ready_ifc
        s.ftq_is_locked //= s.ftq.is_locked_ifc
        s.ftq_find_entry_by_seqnum //= s.ftq.find_entry_by_seqnum_ifc
        s.ftq_update_actually_taken //= s.ftq.update_actually_taken_ifc
        s.ftq_clear_bpu_history //= s.ftq.clear_bpu_history_ifc
        s.ftq_set_placeholder_hist //= s.ftq.set_placeholder_hist_ifc

        # BPU drain complete caller
        s.bpu_drain_complete = CallerIfcCL(Type=None)

        # Wire BPU drain complete
        s.bpu_drain_complete //= s.bpu.drain_complete_req

        # ===================================================================
        # @update_once — Initialize next-state from registered state
        # (Runs during sim_reset to re-initialize _next_* from _reg_*)
        # ===================================================================
        @update_once
        def up_init_next_state():
            """Copy registered state to next-state wires.

            Called by sim_reset() to re-initialize _next_* from _reg_*
            after reset clears _reg_*.

            NOTE: sim_tick() does NOT call this because bac_resteer
            writes to _next_* before sim_tick(), and up_init_next_state
            would overwrite those writes.
            """
            for tid in range(s._num_threads):
                s._next_bacPC[tid] = s._reg_bacPC[tid]
                s._next_bacStatus[tid] = s._reg_bacStatus[tid]
                s._next_stalls[tid] = StallFlags(
                    fetch=s._reg_stalls[tid].fetch,
                    bpu=s._reg_stalls[tid].bpu,
                    drain=s._reg_stalls[tid].drain,
                )
                s._next_target_set[tid] = s._reg_target_set[tid]
                s._next_pending_resteer_ack[tid] = s._reg_pending_resteer_ack[tid]
                s._next_resteer_ack_output[tid] = s._reg_resteer_ack_output[tid]
            s._next_ft_seq_counter = s._reg_ft_seq_counter

        # ===================================================================
        # Core BAC methods
        # ===================================================================

        # --- tick() — Section 2.1 ---
        # Call-order contract: bac_resteer() must be called BEFORE sim_tick() in the same cycle. bac_resteer sets Squashing status and redirects PC; up_tick's checkSignalsAndUpdate will then see the Squashing status (via _next_*) and transition to Running in the following cycle.
        @update_once
        def up_tick():
            """Per-cycle BAC tick logic (replaces tick() method).

            Spec reference: Section 2.1 Per-Cycle Tick Behavior.
            Decoupled mode only.

            Processes buffered tick requests for all threads:
            Phase 0: Latch resteer_ack output (1-cycle delay).
            Phase 1: checkSignalsAndUpdate (if tick_req buffered).
            Phase 2: generateFetchTargets (if Running).
            Phase 3: updateBACStatus (if status_change).

            Results written to _tick_resp[tid].
            """
            for tid in range(s._num_threads):
                tick_req = s._pending_tick_req[tid]
                s._pending_tick_req[tid] = None  # Clear after consumption

                status_change = False
                activity = False

                # Phase 0: Latch registered resteer_ack output from PREVIOUS cycle's pending.
                # This implements the 1-cycle delay: ack becomes visible the cycle AFTER
                # the resteer request (Section 3.6).
                # Read from _reg_* (committed state from previous clock edge), not _next_*
                # (working state of current cycle).
                s._next_resteer_ack_output[tid] = s._reg_pending_resteer_ack[tid]

                # Phase 1: checkSignalsAndUpdate (Section 2.2)
                if tick_req is not None:
                    sc = s._check_signals_and_update(tid, tick_req)
                    status_change = status_change or sc

                # Phase 2: generateFetchTargets (Section 2.3)
                # Read _next_bacStatus to see same-cycle transitions
                if s._next_bacStatus[tid] == BACStatus.Running:
                    gen_status_change = s._generate_fetch_targets(tid)
                    status_change = status_change or gen_status_change
                    activity = True

                # Phase 3: updateBACStatus (Section 2.1)
                if status_change:
                    s.update_bac_status()

                s._tick_resp[tid] = BACTickResp(status_change=status_change, activity=activity)

        # --- checkSignalsAndUpdate() — Section 2.2 ---
        def _check_signals_and_update(tid, tick_req):
            """Evaluate all input signals and transition thread status.

            Spec reference: Section 2.2 Signal Checking and State Update.
            13-priority chain in strict order.
            Returns True if any status transition occurred.

            Note: Reads _next_bacStatus for priority conditions so that
            same-cycle state changes (e.g., from bac_resteer) are visible.
            All writes go to _next_* variables.
            """
            if tick_req is None:
                return False

            # Read from next-state to include same-cycle changes
            old_status = s._next_bacStatus[tid]

            # Priority 1: Commit squash (Section 3.3.1)
            if tick_req.bc_commit_squash[tid]:
                # Squash BPU histories in FTQ
                s._squash_bpu_histories(tid)
                # Determine squash type
                is_mispredict = tick_req.bc_mispredict_inst_valid[tid]
                is_control = tick_req.bc_mispredict_inst_is_control[tid]
                corrected_pc = tick_req.bc_commit_pc[tid]
                done_seqnum = tick_req.bc_done_seqnum[tid]

                if is_mispredict and is_control:
                    # Corrective squash (Section 2.2 priority 1)
                    s._squash(corrected_pc, tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Corrective,
                            bpu_squash_seqnum=done_seqnum,
                            bpu_squash_tid=tid,
                            bpu_squash_target=corrected_pc,
                            bpu_squash_taken=tick_req.bc_branch_taken[tid],
                        )
                    )
                else:
                    # Simple squash (non-control or trap)
                    s._squash(corrected_pc, tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Simple,
                            bpu_squash_seqnum=done_seqnum,
                            bpu_squash_tid=tid,
                        )
                    )
                return s._next_bacStatus[tid] != old_status

            # Priority 2: Commit doneSeqNum (non-exclusive, falls through)
            if (
                tick_req.bc_done_seqnum[tid] != 0
                and not tick_req.bc_commit_squash[tid]
            ):
                # BPU update (training) — Section 2.2 priority 2
                s.bpu_update_req(
                    BPUUpdateReq(
                        bpu_update_valid=True,
                        bpu_update_done_seqnum=tick_req.bc_done_seqnum[tid],
                        bpu_update_tid=tid,
                    )
                )
                # Write actuallyTaken to FTQ entry (Section 3.4.2.1)
                done_seq = tick_req.bc_done_seqnum[tid]
                # O(N) seqnum scan — Parallel scan: OK for small FTQ (N<=64)
                _, ft_entry = s.ftq_find_entry_by_seqnum(done_seq, tid)
                if ft_entry is not None:
                    s.ftq_update_actually_taken(done_seq, tid, tick_req.bc_branch_taken[tid])
                # Does NOT return — falls through to lower priorities

            # Priority 3: Decode squash (Section 3.3.2)
            if tick_req.bc_decode_squash[tid]:
                s._squash_bpu_histories(tid)
                corrected_pc = tick_req.bc_decode_next_pc[tid]
                done_seqnum = tick_req.bc_decode_done_seqnum[tid]

                if tick_req.bc_decode_branch_mispredict[tid]:
                    # Corrective squash from decode
                    s._squash(corrected_pc, tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Corrective,
                            bpu_squash_seqnum=done_seqnum,
                            bpu_squash_tid=tid,
                            bpu_squash_target=corrected_pc,
                            bpu_squash_taken=tick_req.bc_decode_branch_taken[
                                tid
                            ],
                        )
                    )
                else:
                    # Simple squash from decode
                    s._squash(corrected_pc, tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Simple,
                            bpu_squash_seqnum=done_seqnum,
                            bpu_squash_tid=tid,
                        )
                    )
                return s._next_bacStatus[tid] != old_status

            # Priority 4: Fetch squash via bac_resteer (Section 3.6)
            # Note: bc_fetch_squash is omitted per Section 9.5;
            # Fetch redirects use bac_resteer exclusively.
            # This priority is handled by the bac_resteer method directly.

            # Priority 5: Drain stall (Section 2.9)
            if tick_req.bc_drain_stall[tid]:
                s._squash_bpu_histories(tid)
                s.ftq_squash(tid)
                s._next_bacStatus[tid] = BACStatus.Idle
                return s._next_bacStatus[tid] != old_status

            # Priority 6: Fetch/BPU stall (dead code, Section 7.8)
            # checkStall(tid) — retained for HW back-pressure
            if s._check_stall(tid):
                s._next_bacStatus[tid] = BACStatus.Blocked
                return s._next_bacStatus[tid] != old_status

            # Priority 7: FTQ not ready (not Idle)
            if not s.ftq_is_ready(tid) and s._next_bacStatus[tid] != BACStatus.Idle:
                s._next_bacStatus[tid] = BACStatus.Idle
                return s._next_bacStatus[tid] != old_status

            # Priority 8: FTQ locked while Running
            if s.ftq_is_locked(tid) and s._next_bacStatus[tid] == BACStatus.Running:
                s._next_bacStatus[tid] = BACStatus.FTQLocked
                return s._next_bacStatus[tid] != old_status

            # Priority 9: FTQ unlocked while FTQLocked
            if (
                not s.ftq_is_locked(tid)
                and s._next_bacStatus[tid] == BACStatus.FTQLocked
            ):
                s._next_bacStatus[tid] = BACStatus.Running
                return s._next_bacStatus[tid] != old_status

            # Priority 10: FTQ not full while FTQFull
            if (
                not s.ftq_is_full()
                and s._next_bacStatus[tid] == BACStatus.FTQFull
            ):
                s._next_bacStatus[tid] = BACStatus.Running
                return s._next_bacStatus[tid] != old_status

            # Priority 11: Was Squashing -> Running (one-cycle transient)
            # Must gate on _reg_bacStatus (committed state) to guarantee
            # the Squashing transient persists through at least one @update_ff
            # commit before transitioning. Using _next_bacStatus would allow
            # bac_resteer + tick_req in the same cycle to skip Squashing
            # entirely, losing the resteer_ack signal (Section 3.6).
            if s._reg_bacStatus[tid] == BACStatus.Squashing:
                s._next_bacStatus[tid] = BACStatus.Running
                # Clear pending_resteer_ack only when this transition fires
                s._next_pending_resteer_ack[tid] = False
                return True

            # Priority 12: FTQ full
            if s.ftq_is_full():
                s._next_bacStatus[tid] = BACStatus.FTQFull
                return s._next_bacStatus[tid] != old_status

            # Priority 13: FTQ ready + was Idle or Blocked -> Running
            if s.ftq_is_ready(tid) and s._next_bacStatus[tid] in (
                BACStatus.Idle,
                BACStatus.Blocked,
            ):
                s._next_bacStatus[tid] = BACStatus.Running
                return True

            return s._next_bacStatus[tid] != old_status

        s._check_signals_and_update = _check_signals_and_update

        # --- generateFetchTargets() — Section 2.3 ---
        def _generate_fetch_targets(tid):
            """Core decoupled-mode function: scan BTB, predict, emit FTQ entries.

            Spec reference: Section 2.3 Fetch Target Generation.
            Inline BTB scan (no separate BTBScanCL component).

            Note on BPU back-pressure (bpu_predict_req_ready): The spec defines
            a valid/ready handshake for multi-cycle BPU implementations. In this
            CL model, the BPU is single-cycle combinational (blocking function
            call), so bpu_predict_req_ready is implicitly always 1 and
            back-pressure handling is not needed. See spec Section 8.1.

            Returns True if the BAC status was changed (e.g., to FTQFull).
            """
            status_changed = False
            num_ft = 0
            num_taken = 0

            # Read PC from next-state to see same-cycle updates (e.g.,
            # from bac_resteer or prior FT generation in this cycle).
            pc = s._next_bacPC[tid]
            # Read seq counter from next-state to accumulate increments
            # within this cycle correctly.
            seq = s._next_ft_seq_counter

            # Outer loop: bounded by max_ft_per_cycle (Checklist Item 2)
            for _ in range(s._max_ft_per_cycle):
                # Limit taken predictions per cycle: each taken prediction
                # consumes a redirect port; hardware has max_taken_pred_per_cycle
                # such ports (Section 2.3).
                if num_taken >= s._max_taken_pred_per_cycle:
                    break

                start_addr = pc
                search_addr = start_addr
                branch_found = False
                btb_resp = None

                # BTB scan loop (Section 2.3 inner loop)
                # Bounded by fetch_target_width / min_inst_size (Checklist Item 2)
                max_scan_steps = s._fetch_target_width // s._min_inst_size
                for _ in range(max_scan_steps):
                    # BTB lookup at search_addr
                    btb_req = BPUBTBLookupReq(
                        bpu_btb_lookup_req_valid=True,
                        bpu_btb_lookup_pc=search_addr,
                        bpu_btb_lookup_tid=tid,
                    )
                    btb_resp = s.bpu_btb_lookup(btb_req)

                    if (
                        btb_resp is not None
                        and btb_resp.bpu_btb_lookup_resp_valid
                    ):
                        # BTB hit -> branch found
                        branch_found = True
                        break

                    # A single FTQ entry covers exactly fetch_target_width bytes;
                    # scanning beyond would span two FT entries, which is not
                    # allowed (Section 2.3: one FT per BTB scan pass).
                    if (search_addr - start_addr) >= s._fetch_target_width:
                        break

                    search_addr += s._min_inst_size

                # end_pc semantics differ by case:
                #   branch_found: end_pc = branch instruction PC (exit point of this FT)
                #   no branch:    end_pc = last scanned address (FT spans full scan range)
                end_pc = search_addr

                # Every fetch target gets a unique sequence number
                # (Section 3.1: ftq_seqnum is global per-CPU monotonically
                # increasing counter, assigned to every FT)
                seq += 1
                s._next_ft_seq_counter = seq
                seq_num = seq

                # Branch prediction if branch found
                predict_taken = False
                next_pc = end_pc + s._min_inst_size  # Conservative fallthrough
                pred_resp = None

                if branch_found and btb_resp is not None:
                    # Make prediction via BPU (Section 2.4)
                    pred_req = BPUPredictReq(
                        bpu_predict_req_valid=True,
                        bpu_predict_pc=end_pc,
                        bpu_predict_seqnum=seq_num,
                        bpu_predict_tid=tid,
                    )
                    pred_resp = s.bpu_predict_req(pred_req)

                    if (
                        pred_resp is not None
                        and pred_resp.bpu_predict_resp_valid
                    ):
                        predict_taken = pred_resp.bpu_predict_taken
                        if predict_taken:
                            next_pc = pred_resp.bpu_predict_target
                            num_taken += 1
                        else:
                            next_pc = end_pc + s._min_inst_size
                    else:
                        # BPU not ready or no response — use fallthrough
                        next_pc = end_pc + s._min_inst_size

                # Create FTQ entry
                # Determine if BPU history is valid (when branch_found and
                # prediction was successful)
                bpu_hist_valid = (
                    branch_found
                    and pred_resp is not None
                    and pred_resp.bpu_predict_resp_valid
                )
                ftq_req = FTQInsertReq(
                    ftq_entry_valid=True,
                    ftq_seqnum=seq_num,
                    ftq_tid=tid,
                    ftq_start_pc=start_addr,
                    ftq_end_pc=end_pc,
                    # Spec Section 2.3: ftq_pred_target = next_pc (target if
                    # taken, fallthrough if not-taken). Always carries the
                    # branch target regardless of taken/not-taken (Section 3.7).
                    ftq_pred_target=next_pc if branch_found else 0,
                    ftq_is_branch=branch_found,
                    ftq_branch_taken=predict_taken,
                    ftq_bpred_hist=(
                        pred_resp.bpu_predict_hist_ptr if bpu_hist_valid else 0
                    ),
                    ftq_branch_type=(
                        btb_resp.bpu_btb_lookup_inst_type
                        if branch_found and btb_resp is not None
                        else 0
                    ),
                    ftq_bpu_history_valid=bpu_hist_valid,
                )

                # Insert into FTQ (buffered — always returns True;
                # actual validation happens in @update_ff)
                s.ftq_insert(ftq_req)

                num_ft += 1

                # Update bacPC (write to next-state)
                pc = next_pc
                s._next_bacPC[tid] = next_pc

                # Check FTQ full (Section 2.3 mid-cycle handling)
                if s.ftq_is_full():
                    s._next_bacStatus[tid] = BACStatus.FTQFull
                    status_changed = True
                    break

            return status_changed

        s._generate_fetch_targets = _generate_fetch_targets

        # --- squashBpuHistories() — Section 2.7.1 ---
        def _squash_bpu_histories(tid):
            """Revert all FTQ-anchored BPU histories (tail-to-head).

            Spec reference: Section 2.7.1 BPU History Squash.
            Iterates FTQ entries in reverse order, calling
            bpu_squash_history for each entry with valid bpred_hist.
            Per Section 9.2, bulk squash (O(1)) is the target
            implementation, but this CL model uses per-entry iteration.
            # Per-entry iteration: OK for small FTQ (N<=64), target O(1) bulk squash for RTL

            Uses for_all_backward callback pattern, which is valid in CL
            per Checklist Item 4.2. RTL conversion will inline per-caller
            or add an iterator interface.
            """

            def revert_entry(entry):
                if entry.bpu_history_valid:
                    # Call BPU squash_history for this entry
                    # (Section 3.4.5: bpu_squash_history_valid/anchor)
                    s.bpu_squash_history(
                        BPUSquashHistoryReq(
                            squash_history_valid=True,
                            squash_history_anchor=entry.bpred_hist,
                            squash_history_tid=tid,
                        )
                    )
                    entry.bpred_hist = 0
                    entry.bpu_history_valid = False

            # Reverse (tail-to-head) order is required because younger FTQ entries may reference history anchors that are supersets of older entries; reverting youngest-first prevents corrupting anchors that older entries still depend on.
            s.ftq.for_all_backward(tid, revert_entry)

        s._squash_bpu_histories = _squash_bpu_histories

        # --- squash() — Section 2.7.2 ---
        def _squash(new_pc, tid):
            """Flush FTQ and redirect BAC.

            Spec reference: Section 2.7.2 FTQ Squash.
            Sets Squashing status (one-cycle transient), redirects bacPC,
            flushes FTQ.
            """
            s._next_bacStatus[tid] = BACStatus.Squashing
            s._next_bacPC[tid] = new_pc
            s.ftq_squash(tid)

        s._squash = _squash

        # --- bacResteer() — Section 3.6 ---
        def bac_resteer(req):
            """Process Fetch-initiated redirect.

            Spec reference: Section 3.6 Fetch -> BAC: bac_resteer.
            Priority 4: Fetch squash (bac_resteer).
            Guard: bacStatus[tid] != Squashing — prevents a second Fetch
            squash from being processed while BAC is already in the one-cycle
            Squashing transient (handles stale-target window of time buffer).
            Fetch asserts bac_resteer_req_valid with the new PC.
            BAC processes: squashBpuHistories + optional invalidate + squash.
            bac_resteer_ack is deferred to the next cycle when
            Squashing -> Running transition occurs.
            """
            if not req.bac_resteer_req_valid:
                return BACToFetchResteerResp()

            tid = req.bac_resteer_req_tid

            # Priority 4 guard: skip if already Squashing (Section 2.2)
            # Read from next-state to see same-cycle changes
            if s._next_bacStatus[tid] == BACStatus.Squashing:
                return BACToFetchResteerResp()
            new_pc = req.bac_resteer_req_pc

            # Step 1: squashBpuHistories (Section 2.7.3)
            s._squash_bpu_histories(tid)

            # Step 2: squash (flush FTQ, redirect PC)
            # Note: squash() calls ftq.squash() which clears entries
            # and sets ftq_status to Valid, so invalidate() must be
            # called AFTER squash if we want the Invalid state to stick.
            s._squash(new_pc, tid)

            # Step 3: Invalidate FTQ if requested (Section 3.6)
            # After squash clears entries, invalidate prevents Fetch
            # from consuming until clearStates() is called.
            if req.bac_resteer_req_invalidate_ftq:
                s.ftq_invalidate(tid)

            # Defer ack to next cycle (Section 3.6 protocol)
            # ack is asserted when Squashing -> Running transition occurs
            s._next_pending_resteer_ack[tid] = True

            return BACToFetchResteerResp(bac_resteer_ack=False)

        s.bac_resteer = bac_resteer

        # --- get_resteer_ack() — Section 3.6 ---
        def get_resteer_ack(tid):
            """Check if bac_resteer_ack should be asserted this cycle.

            Per Section 3.6, ack is "Registered (1 cycle)" — it becomes
            visible one cycle after the resteer request, when tick()
            latches _reg_pending_resteer_ack into _next_resteer_ack_output
            and @update_ff commits it to _reg_resteer_ack_output.
            """
            return s._next_resteer_ack_output[tid]

        s.get_resteer_ack = get_resteer_ack

        # --- clearStates() — Section 2.10 ---
        def clear_states(tid, committed_pc):
            """Reset all per-thread BAC state.

            Spec reference: Section 2.10 BAC Reset (clearStates).
            Called from bacResteer() after complex instruction completes,
            and from resetStage() during CPU initialization.
            """
            s._next_bacStatus[tid] = BACStatus.Running
            s._next_bacPC[tid] = committed_pc
            s._next_stalls[tid] = StallFlags()
            s._next_target_set[tid] = False
            s._next_pending_resteer_ack[tid] = False
            s._next_resteer_ack_output[tid] = False
            s.ftq_reset_state(tid)

        s.clear_states = clear_states

        # --- deactivateThread() — Section 7.10 ---
        def deactivate_thread(tid):
            """Deactivate thread: clear state, set Idle, flush FTQ.

            Spec reference: Section 7.10 deactivateThread().
            """
            s._next_bacStatus[tid] = BACStatus.Idle
            s._next_bacPC[tid] = 0
            s._next_stalls[tid] = StallFlags()
            s._next_target_set[tid] = False
            s._next_pending_resteer_ack[tid] = False
            s._next_resteer_ack_output[tid] = False
            s.ftq_reset_state(tid)

        s.deactivate_thread = deactivate_thread

        # --- checkStall() — Section 2.9 ---
        def _check_stall(tid):
            """Check if BAC should stall due to Fetch or BPU back-pressure.

            Spec reference: Section 2.9 Stall Sources.
            Dead code in C++ (Section 7.8) — retained for HW.
            """
            return s._next_stalls[tid].fetch or s._next_stalls[tid].bpu

        s._check_stall = _check_stall

        # --- drainComplete() — Section 2.9 ---
        def drain_complete():
            """Check if all BAC operations have drained.

            Returns True when no pending operations remain.
            """
            # Check BPU drain status via CallerIfcCL interface
            resp = s.bpu_drain_complete(None)
            if resp is not None and not resp:
                return False
            # Check all threads are Idle
            for tid in range(s._num_threads):
                if s._next_bacStatus[tid] not in (BACStatus.Idle,):
                    return False
            return True

        s.drain_complete = drain_complete

        # --- updateBACStatus() — Section 2.8.2 ---
        def update_bac_status():
            """Update global BAC stage status (Active/Inactive).

            Spec reference: Section 2.8.2 Global Stage Status.
            Active if any thread is Running or Squashing.
            """
            for tid in range(s._num_threads):
                if s._next_bacStatus[tid] in (
                    BACStatus.Running,
                    BACStatus.Squashing,
                ):
                    return True  # Active
            return False  # Inactive

        s.update_bac_status = update_bac_status

        # --- updatePC() — Section 2.6, 3.7 ---
        def update_pc(req):
            """Combinational interface for Fetch to advance PC.

            Spec reference: Section 2.6 PC Update, Section 3.7 interface.
            Decoupled mode: calls updatePreDecode for branches.
            """
            if not req.updatepc_req_valid:
                return UpdatePCResp()

            tid = req.updatepc_tid
            next_pc = req.updatepc_fetch_pc
            pred_taken = False
            pred_target = 0
            ft_consumed = False

            if req.updatepc_inst_is_control:
                # Branch instruction — call updatePreDecode (Section 2.6)
                upd_req = UpdatePreDecodeReq(
                    updatepd_req_valid=True,
                    updatepd_tid=tid,
                    updatepd_seqnum=req.updatepc_inst_seqnum,
                    updatepd_inst_pc=req.updatepc_inst_pc,
                    updatepd_branch_type=req.updatepc_inst_branch_type,
                    updatepd_is_call=req.updatepc_is_call,
                    updatepd_is_return=req.updatepc_is_return,
                    updatepd_is_uncond=req.updatepc_is_uncond,
                    updatepd_is_microop=req.updatepc_inst_is_microop,
                    updatepd_is_last_microop=req.updatepc_inst_is_last_microop,
                    updatepd_inst_size=req.updatepc_inst_size,
                )
                upd_resp = s._update_pre_decode(upd_req)
                pred_taken = upd_resp.updatepd_taken
                if pred_taken:
                    next_pc = upd_resp.updatepd_target
                    pred_target = upd_resp.updatepd_target
                else:
                    next_pc = req.updatepc_fetch_pc + req.updatepc_inst_size
                    # Spec Section 3.7: pred_target always carries the branch
                    # target regardless of taken/not-taken.
                    pred_target = upd_resp.updatepd_target
            else:
                # Non-branch: advance PC
                next_pc = req.updatepc_fetch_pc + req.updatepc_inst_size

            # Check if FT is consumed (Section 2.6 decoupled mode)
            if req.updatepc_ft_ptr != 0:
                # Check if this instruction is the exit of the current FT
                # or if FTQ became invalid
                # O(N) _count_for_tid scan inside read_head — Parallel scan: OK for small FTQ (N<=64)
                ft_entry = s.ftq_read_head(tid).head_entry
                if ft_entry is not None:
                    is_exit = req.updatepc_inst_pc == ft_entry.end_pc and (
                        not req.updatepc_inst_is_microop
                        or req.updatepc_inst_is_last_microop
                    )
                    if is_exit or not s.ftq_is_ready(tid):
                        ft_consumed = True

            return UpdatePCResp(
                updatepc_pred_taken=pred_taken,
                updatepc_next_pc=next_pc,
                updatepc_pred_target=pred_target,
                updatepc_ft_consumed=ft_consumed,
            )

        s.update_pc = update_pc

        # --- updatePreDecode() — Section 2.5 ---
        def _update_pre_decode(req):
            """Reconcile pre-decoded branch with BPU prediction in FTQ.

            Spec reference: Section 2.5 Pre-Decode Reconciliation.
            Cases (in spec order):
              1. Normal match: exit branch with valid history
              2. Type mismatch: exit branch but BTB type != pre-decoded type
              3. Multi-branch microcoded: non-last microop needs fresh prediction
              4. No history at exit: BTB miss, create placeholder
              5. Non-exit branch: branch within FT but not the predicted exit
            """
            if not req.updatepd_req_valid:
                return UpdatePreDecodeResp()

            tid = req.updatepd_tid
            taken = False
            target = 0
            ft_locked = False
            hist_assigned = False

            # Find the FTQ entry for this branch
            # Use seqnum-based lookup (Section 3.4.2.1), fall back to read_head
            # O(N) seqnum scan — Parallel scan: OK for small FTQ (N<=64)
            if req.updatepd_seqnum != 0:
                _, ft_entry = s.ftq_find_entry_by_seqnum(
                    req.updatepd_seqnum, tid
                )
            else:
                ft_entry = None
            if ft_entry is None:
                # O(N) _count_for_tid scan inside read_head — Parallel scan: OK for small FTQ (N<=64)
                head_resp = s.ftq_read_head(tid)
                if head_resp.head_valid and head_resp.head_entry is not None:
                    # O(N) seqnum scan — Parallel scan: OK for small FTQ (N<=64)
                    _, ft_entry = s.ftq_find_entry_by_seqnum(
                        head_resp.head_entry.ft_seqnum, tid
                    )
            if ft_entry is None or not ft_entry.valid:
                # No FTQ entry — create placeholder (Section 2.5 no history)
                placeholder_req = BPUPlaceholderReq(
                    bpu_placeholder_valid=True,
                    bpu_placeholder_pc=req.updatepd_inst_pc,
                    bpu_placeholder_is_uncond=(
                        req.updatepd_branch_type == BranchType.DirectUncond
                        or req.updatepd_branch_type
                        == BranchType.IndirectUncond
                    ),
                    bpu_placeholder_tid=tid,
                )
                placeholder_resp = s.bpu_placeholder_req(placeholder_req)
                # Store placeholder history in FTQ entry if available
                if placeholder_resp is not None:
                    _store_placeholder_hist(ft_entry, placeholder_resp, tid)
                taken = False  # Placeholder assumes not-taken
                hist_assigned = True
                return UpdatePreDecodeResp(
                    updatepd_taken=taken,
                    updatepd_target=target,
                    updatepd_ft_locked=ft_locked,
                    updatepd_hist_assigned=hist_assigned,
                )

            # Check if this branch is the exit branch of the FT
            is_exit = req.updatepd_inst_pc == ft_entry.end_pc

            # --- Case 1: Normal match (Section 2.5 Case 1) ---
            # Exit branch with valid history AND BTB type matches pre-decoded type
            if (
                is_exit
                and ft_entry.bpu_history_valid
                and ft_entry.branch_type == req.updatepd_branch_type
            ):
                # Pop history from FTQ, insert into BPU main history
                insert_req = BPUInsertReq(
                    bpu_insert_history_valid=True,
                    bpu_insert_history_ptr=ft_entry.bpred_hist,
                    bpu_insert_history_tid=tid,
                )
                s.bpu_insert_req(insert_req)
                taken = ft_entry.branch_taken
                target = ft_entry.pred_target
                hist_assigned = True
                # Clear bpred_hist after pop (prevent stale references)
                s.ftq_clear_bpu_history(ft_entry.seqnum, tid)

            # --- Case 2: Type mismatch (Section 2.5 Case 2) ---
            # Exit branch with valid history BUT BTB type differs from
            # pre-decoded type. Must squash histories and lock the FTQ.
            elif (
                is_exit
                and ft_entry.bpu_history_valid
                and ft_entry.branch_type != req.updatepd_branch_type
            ):
                # Type mismatch detected: squash histories and lock FTQ
                s._squash_bpu_histories(tid)
                s.ftq_lock(tid)
                ft_locked = True
                hist_assigned = True
                # Create placeholder for the branch
                placeholder_req = BPUPlaceholderReq(
                    bpu_placeholder_valid=True,
                    bpu_placeholder_pc=req.updatepd_inst_pc,
                    bpu_placeholder_is_uncond=(
                        req.updatepd_branch_type == BranchType.DirectUncond
                        or req.updatepd_branch_type
                        == BranchType.IndirectUncond
                    ),
                    bpu_placeholder_tid=tid,
                )
                placeholder_resp = s.bpu_placeholder_req(placeholder_req)
                _store_placeholder_hist(ft_entry, placeholder_resp, tid)

            # --- Case 3: Multi-branch microcoded (Section 2.5 Case 3) ---
            # Must be checked before Case 4 to prevent misrouting.
            # A non-last microop at the exit with no history needs
            # a fresh prediction and FTQ lock.
            # Spec order: squashBpuHistories, lock FTQ, then fresh prediction.
            elif req.updatepd_is_microop and not req.updatepd_is_last_microop:
                # Step 1: squashBpuHistories
                s._squash_bpu_histories(tid)

                # Step 2: Lock FTQ
                s.ftq_lock(tid)
                ft_locked = True
                hist_assigned = True

                # Step 3: Fresh prediction for multi-branch uOp
                # Read/increment from next-state to accumulate correctly
                s._next_ft_seq_counter += 1
                pred_req = BPUPredictReq(
                    bpu_predict_req_valid=True,
                    bpu_predict_pc=req.updatepd_inst_pc,
                    bpu_predict_seqnum=s._next_ft_seq_counter,
                    bpu_predict_tid=tid,
                )
                pred_resp = s.bpu_predict_req(pred_req)
                if pred_resp is not None and pred_resp.bpu_predict_resp_valid:
                    taken = pred_resp.bpu_predict_taken
                    target = pred_resp.bpu_predict_target
                    s._next_target_set[tid] = True

            # --- Case 4: No history at exit — BTB miss (Section 2.5 Case 4) ---
            elif is_exit and not ft_entry.bpu_history_valid:
                placeholder_req = BPUPlaceholderReq(
                    bpu_placeholder_valid=True,
                    bpu_placeholder_pc=req.updatepd_inst_pc,
                    bpu_placeholder_is_uncond=(
                        req.updatepd_branch_type == BranchType.DirectUncond
                        or req.updatepd_branch_type
                        == BranchType.IndirectUncond
                    ),
                    bpu_placeholder_tid=tid,
                )
                placeholder_resp = s.bpu_placeholder_req(placeholder_req)
                _store_placeholder_hist(ft_entry, placeholder_resp, tid)
                taken = False
                hist_assigned = True

            # --- Case 5: Non-exit branch (Section 2.5 Case 5) ---
            elif not is_exit:
                # Branch within FT but not the predicted exit
                placeholder_req = BPUPlaceholderReq(
                    bpu_placeholder_valid=True,
                    bpu_placeholder_pc=req.updatepd_inst_pc,
                    bpu_placeholder_is_uncond=(
                        req.updatepd_branch_type
                        in (BranchType.DirectUncond, BranchType.IndirectUncond)
                    ),
                    bpu_placeholder_tid=tid,
                )
                placeholder_resp = s.bpu_placeholder_req(placeholder_req)
                _store_placeholder_hist(ft_entry, placeholder_resp, tid)
                taken = False
                hist_assigned = True

            return UpdatePreDecodeResp(
                updatepd_taken=taken,
                updatepd_target=target,
                updatepd_ft_locked=ft_locked,
                updatepd_hist_assigned=hist_assigned,
            )

        def _store_placeholder_hist(ft_entry, placeholder_resp, tid):
            """Store placeholder response history index in FTQ entry.

            Spec reference: Section 2.5 — placeholder allocates a BPU
            history entry that must be anchored to the FTQ for later
            squash/update operations.
            """
            if ft_entry is not None and placeholder_resp is not None:
                s.ftq_set_placeholder_hist(
                    ft_entry.seqnum, tid,
                    placeholder_resp.bpu_placeholder_resp_hist,
                )

        s._update_pre_decode = _update_pre_decode
        s._store_placeholder_hist = _store_placeholder_hist

        # --- getAndIncrementFTSeq() — Section 3.1 ---
        def get_and_increment_ft_seq():
            """Get current FT sequence number and increment.

            Spec reference: Section 3.1 ftq_seqnum.
            Global per-CPU monotonically increasing counter.
            Reads/writes _next_ft_seq_counter to accumulate correctly
            within a cycle.
            """
            seq = s._next_ft_seq_counter
            s._next_ft_seq_counter += 1
            return seq

        s.get_and_increment_ft_seq = get_and_increment_ft_seq

        # --- Public accessors ---
        def get_status(tid):
            """Get BAC thread status (reads next-state for same-cycle visibility)."""
            return s._next_bacStatus[tid]

        s.get_status = get_status

        def get_pc(tid):
            """Get BAC PC for thread (reads next-state for same-cycle visibility)."""
            return s._next_bacPC[tid]

        s.get_pc = get_pc

        def set_pc(tid, pc):
            """Set BAC PC for thread (writes next-state; commit to see)."""
            s._next_bacPC[tid] = pc

        s.set_pc = set_pc

        def set_status(tid, status):
            """Set BAC thread status (writes next-state; commit to see)."""
            s._next_bacStatus[tid] = status

        s.set_status = set_status

        # ===================================================================
        # External CalleeIfcCL interfaces (Checklist Item 4)
        # Wired to actual methods AFTER method definitions.
        # ===================================================================

        # Tick request interface (Section 2.1) — buffers tick_req for @update_once up_tick
        def _receive_tick_req(req):
            """Buffer tick request for @update_once processing.

            The caller provides a single BACTickReq covering all threads.
            Stored for up_tick() to process during sim_tick().
            """
            for tid in range(s._num_threads):
                s._pending_tick_req[tid] = req

        s.tick_req_ifc = CalleeIfcCL(method=_receive_tick_req, rdy=lambda: True, Type=BACTickReq)

        # updatePC combinational interface (Section 3.7)
        s.updatepc = CalleeIfcCL(method=s.update_pc, rdy=lambda: True, Type=UpdatePCResp)

        # updatePreDecode interface (Section 2.5)
        s.update_predecode = CalleeIfcCL(
            method=s._update_pre_decode, rdy=lambda: True, Type=UpdatePreDecodeResp
        )

        # Fetch -> BAC resteering (Section 3.6)
        s.bac_resteer_from_fetch = CalleeIfcCL(
            method=s.bac_resteer, rdy=lambda: True, Type=BACToFetchResteerResp
        )

        # deactivate_thread interface (Section 7.10)
        s.deactivate_thread_ifc = CalleeIfcCL(
            method=s.deactivate_thread, rdy=lambda: True
        )

        # NOTE: s.backward_ctrl CalleeIfcCL removed — backward bus signals
        # come through tick_req, not a separate interface.

        # ===================================================================
        # @update_ff — Next-state commit (Checklist Item 1)
        # ===================================================================
        @update_ff
        def up_bac():
            if s.reset:
                # Reset all per-thread state (both registered and next-state)
                for tid in range(s._num_threads):
                    s._reg_bacPC[tid] = 0
                    s._next_bacPC[tid] = 0
                    s._reg_bacStatus[tid] = BACStatus.Idle
                    s._next_bacStatus[tid] = BACStatus.Idle
                    s._reg_stalls[tid] = StallFlags()
                    s._next_stalls[tid] = StallFlags()
                    s._reg_target_set[tid] = False
                    s._next_target_set[tid] = False
                    s._reg_pending_resteer_ack[tid] = False
                    s._next_pending_resteer_ack[tid] = False
                    s._reg_resteer_ack_output[tid] = False
                    s._next_resteer_ack_output[tid] = False
                    s._pending_tick_req[tid] = None
                    s._tick_resp[tid] = BACTickResp()
                s._reg_ft_seq_counter = 0
                s._next_ft_seq_counter = 0
            else:
                # Commit: copy _next_* to _reg_*
                for tid in range(s._num_threads):
                    s._reg_bacPC[tid] = s._next_bacPC[tid]
                    s._reg_bacStatus[tid] = s._next_bacStatus[tid]
                    s._reg_stalls[tid] = StallFlags(
                        fetch=s._next_stalls[tid].fetch,
                        bpu=s._next_stalls[tid].bpu,
                        drain=s._next_stalls[tid].drain,
                    )
                    s._reg_target_set[tid] = s._next_target_set[tid]
                    s._reg_pending_resteer_ack[tid] = s._next_pending_resteer_ack[tid]
                    s._reg_resteer_ack_output[tid] = s._next_resteer_ack_output[tid]
                s._reg_ft_seq_counter = s._next_ft_seq_counter

        # Expose update blocks for mock sim_tick/sim_reset
        s.up_init_next_state = up_init_next_state
        s.up_tick = up_tick
        s.up_bac = up_bac


