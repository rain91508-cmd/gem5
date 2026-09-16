"""BACCL — Branch Address Calculator (CL implementation).

Spec reference: BAC Block Spec Sections 1-9

Generates fetch addresses using branch prediction. Decoupled front-end
mode only. Wires to BPredUnitCL via split CL interfaces (predict_req, update_req, squash_req, squash_to_req) and FTQ via CallerIfcCL
interfaces.

Interface Contract:
  - tick_req_ifc: Buffer a single BACBackwardCtrlBus covering all threads
  - updatepc: Called by Fetch for each instruction
  - update_predecode: Called by updatepc for branches
  - bac_resteer_from_fetch: Called by Fetch on redirect
  - deactivate_thread_ifc: Called to deactivate a thread
  - get_resteer_ack(tid): Returns True one cycle after bac_resteer

State Invariants:
  - _reg_* is only written by @update_ff (registered state)
  - _next_* is written by methods (next-state wires)
  - Squashing is a one-cycle transient: set in cycle N, cleared in N+1
  - FTQFull implies ftq.is_full() == True
"""

from enum import IntEnum

from pymtl3 import *

from .bpred_unit_cl import BPredUnitCL
from .ftq_cl import FTQCL
from .interfaces.bac_ctrl_ifc import (
    BACBackwardCtrlBus,
    BACTickResp,
)
from .interfaces.bpu_btb_ifc import (
    BTBAccessReq,
    BTBAccessResp,
)
from .interfaces.bpu_predict_ifc import (
    BPUPredictReq,
    BPUPredictResp,
)
from .interfaces.bpu_squash_ifc import (
    BPUSquashReq,
    BPUSquashResp,
)
from .interfaces.bpu_update_ifc import BPUUpdateReq
from .interfaces.fetch_bac_ifc import (
    BACToFetchResteerResp,
    FetchToBACResteerReq,
)
from .interfaces.ftq_ctrl_ifc import (
    FTQInsertReq,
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
# BAC Thread Status Enum (BAC Block Spec Section 2.8.1)
# ---------------------------------------------------------------------------


class BACStatus(IntEnum):
    """BAC per-thread status enum (3 bits).

    Spec reference: BAC Block Spec Section 2.8.1 Thread Status Enum.
    ThreadStatusMax sentinel omitted per BAC Block Spec Section 9.3.
    """

    Idle = 0
    Running = 1
    Squashing = 2
    FTQFull = 3


# ---------------------------------------------------------------------------
# Branch type enum (matches BPredUnitCL)
# ---------------------------------------------------------------------------


class BranchType(IntEnum):
    """Branch type classification for BPU prediction and pre-decode (3 bits).

    Values match BPredUnitCL. Used in BTB lookup responses and
    pre-decode reconciliation (BAC Block Spec Section 2.5).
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
# Squash type enum (BAC Block Spec Section 3.4.3)
# ---------------------------------------------------------------------------


class SquashType(IntEnum):
    """Squash type enum (2 bits). Spec reference: BAC Block Spec Section 3.4.3."""

    Simple = 0  # History-only rollback (trap, interrupt, non-control)
    Corrective = 1  # Direction + target correction (branch mispredict)
    PlaceholderOnly = 2  # BTB miss placeholder allocation (no redirect/flush)


class BACCL(Component):
    """Branch Address Calculator — generates fetch addresses using branch prediction.

    Decoupled frontend mode only (BAC Block Spec Section 9.1 design choices).
    Wires to BPredUnitCL via split CL interfaces:
      - predict_req / predict_resp
      - update_req
      - squash_req
      - squash_to_req

    State invariants:
      - _reg_* is only written by @update_ff (registered state)
      - _next_* is written by methods (next-state wires)
      - Public accessors read from _next_* (same-cycle visibility)
      - resteer_ack_output reads from _reg_pending_resteer_ack (1-cycle delay)
      - Squashing is a one-cycle transient: set in cycle N, cleared in cycle N+1
      - FTQFull implies ftq.is_full() == True

    Interface contract:
      - tick_req_ifc: Buffer a single BACBackwardCtrlBus (covers all threads)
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
        cfg_num_threads=P.MaxThreads,
        cfg_ftq_entries=P.FTQEntries,
        cfg_fetch_target_width=32,
        cfg_min_inst_size=2,
        cfg_max_ft_per_cycle=1,
        cfg_max_taken_pred_per_cycle=1,
        cfg_initial_pc=0,
    ):
        assert cfg_fetch_target_width % cfg_min_inst_size == 0, (
            f"fetchTargetWidth ({cfg_fetch_target_width}) must be a multiple of "
            f"minInstSize ({cfg_min_inst_size})"
        )
        assert cfg_max_ft_per_cycle <= 1, (
            f"max_ft_per_cycle must be <= 1: FTQ insert buffer holds only "
            f"one entry per tid per cycle; values > 1 silently drop targets"
        )
        s._cfg_num_threads = cfg_num_threads
        s._cfg_ftq_entries = cfg_ftq_entries
        s._cfg_fetch_target_width = cfg_fetch_target_width
        s._cfg_min_inst_size = cfg_min_inst_size
        s._cfg_max_ft_per_cycle = cfg_max_ft_per_cycle
        s._cfg_max_taken_pred_per_cycle = cfg_max_taken_pred_per_cycle
        # fv-bac: mirror of the cpred checkpoint StorageManager's per-cycle
        # pending-write capacity — the constant bound for the PYO3_VAND_FTQC
        # diag scan of _pending_we_* below.  Source: gshare_cl.py
        # cfg_max_pending_updates = cfg_hist_depth + 4, cfg_hist_depth =
        # BPredUnitCL cfg_max_hist_depth = P.MaxBPUHistoryDepth (the SM's
        # cfg_max_write_entries_per_cycle; storage_manager_cl.py caps
        # _pending_we_count at it).  Trailing iterations of the scan are
        # exact no-ops; the occupancy guard below clamps to the real count.
        s._cfg_max_pending_updates = P.MaxBPUHistoryDepth + 4
        s._cfg_initial_pc = cfg_initial_pc

        # --- Local helper constructors (for R32 compliance) ---
        def _make_bac_tick_resp(status_change=False, activity=False):
            return BACTickResp(status_change=status_change, activity=activity)

        def _make_bac_to_fetch_resteer_resp(ack=False):
            return BACToFetchResteerResp(bac_resteer_ack=ack)

        def _make_update_pc_resp(
            pred_taken=False, next_pc=0, pred_target=0, ft_consumed=False
        ):
            return UpdatePCResp(
                updatepc_pred_taken=pred_taken,
                updatepc_next_pc=next_pc,
                updatepc_pred_target=pred_target,
                updatepc_ft_consumed=ft_consumed,
            )

        def _make_update_pre_decode_req(
            valid=True,
            tid=0,
            bb_idx=0,
            inst_pc=0,
            branch_type=0,
            is_call=False,
            is_return=False,
            is_uncond=False,
            is_microop=False,
            is_last_microop=False,
            inst_size=4,
        ):
            return UpdatePreDecodeReq(
                updatepd_req_valid=valid,
                updatepd_tid=tid,
                updatepd_bb_idx=bb_idx,
                updatepd_inst_pc=inst_pc,
                updatepd_branch_type=branch_type,
                updatepd_is_call=is_call,
                updatepd_is_return=is_return,
                updatepd_is_uncond=is_uncond,
                updatepd_is_microop=is_microop,
                updatepd_is_last_microop=is_last_microop,
                updatepd_inst_size=inst_size,
            )

        def _make_update_pre_decode_resp(
            taken=False, target=0, ft_locked=False, hist_assigned=False
        ):
            return UpdatePreDecodeResp(
                updatepd_taken=taken,
                updatepd_target=target,
                updatepd_ft_locked=ft_locked,
                updatepd_hist_assigned=hist_assigned,
            )

        # --- Instantiate sub-components ---
        s.bpu = BPredUnitCL(cfg_num_threads=cfg_num_threads)
# VAND-PAIR-BEGIN
        # cl_check: allow=R_VAR,R14 diag-only violation tally, written only by up_vand_pair_check (env-gated PYO3_VAND_PAIR, off by default)
        s._vand_pair_state = [0, 0]
# VAND-PAIR-END

        # FTQ sub-component — all calls routed through CallerIfcCL interfaces (Checklist Item 4)
        # cl_check: allow=R30
        s.ftq = FTQCL(
            cfg_ftq_entries=cfg_ftq_entries, cfg_max_threads=cfg_num_threads
        )

        # --- Per-thread registered state (BAC Block Spec Section 2.8, 9.4) ---
        # _reg_* is only written by @update_ff (registered state).
        # R17: construct init must match reset value in @update_ff.
        s._state_reg_bacPC = [
            s._cfg_initial_pc
        ] * cfg_num_threads  # Per-thread PC register
        s._state_reg_bacStatus = [0] * cfg_num_threads  # BACStatus.Idle
        # Per-thread pending bac_resteer_ack (BAC Block Spec Section 3.6)
        # ack is asserted one cycle after resteer, when Squashing -> Running
        s._state_reg_pending_resteer_ack = [False] * cfg_num_threads
        # Registered output for 1-cycle delayed ack (BAC Block Spec Section 3.6)
        # Latched from _reg_pending_resteer_ack at the start of tick()
        s._state_reg_resteer_ack_output = [False] * cfg_num_threads

        # --- Per-thread next-state wires (Checklist Item 1) ---
        # All state mutations write to _next_*; @update_ff commits to _reg_*.
        # R17: construct init must match reset value in @update_ff.
        s._next_bacPC = [s._cfg_initial_pc] * cfg_num_threads
        s._next_bacStatus = [0] * cfg_num_threads  # BACStatus.Idle
        s._next_pending_resteer_ack = [False] * cfg_num_threads
        s._next_resteer_ack_output = [False] * cfg_num_threads

        # --- Per-thread buffered tick requests (written by tick_req_ifc, consumed by @update_once) ---
        s._pending_tick_req = [None] * cfg_num_threads

        # --- Per-thread buffered bac_resteer requests (written by bac_resteer method, consumed by up_tick) ---
        s._pending_bac_resteer = [None] * cfg_num_threads

        # --- Per-thread buffered deactivate_thread requests (written by deactivate_thread method, consumed by up_tick) ---
        s._pending_deactivate_thread = [False] * cfg_num_threads

        # --- Per-thread tick response (written by @update_once up_tick, readable after sim_tick) ---
        s._next_tick_resp = [None] * cfg_num_threads

        # --- Per-thread last valid placeholder bb_idx (BAC Block Spec §2.1) ---
        # Updated from bpu_squash_resp on a type=2 placeholder squash; read by
        # Decode to patch the BTB-miss branch's dr-entry bb_idx so the ROB
        # carries the placeholder's new_bb_idx (Frontend Spec §3.3 Case 4).
        s._state_last_valid_bb_idx = [-1] * cfg_num_threads
        s._next_last_valid_bb_idx = [-1] * cfg_num_threads

        # --- Per-thread buffered placeholder squash retry (BAC Block Spec §3.8) ---
        # When StorageManager is full (bpu_squash_resp_valid=False), buffer
        # the request and retry in Phase 0 of the next up_tick.
        s._pending_placeholder_squash = [None] * cfg_num_threads

        # --- BPU split interface callers (BAC -> BPU) ---
        # BAC accesses BTB directly via s.bpu.btb for branch scanning.
        s.bpu_predict_req = CallerIfcCL(Type=BPUPredictResp)
        s.bpu_update_req = CallerIfcCL(Type=None)
        s.bpu_squash_req = CallerIfcCL(Type=BPUSquashResp)
        s.bpu_squash_to = CallerIfcCL(Type=BPUSquashResp)

        # Wire BAC callers to BPU callees
        s.bpu_predict_req //= s.bpu.predict_req
        s.bpu_update_req //= s.bpu.update_req
        s.bpu_squash_req //= s.bpu.squash_req
        s.bpu_squash_to //= s.bpu.squash_req

        # --- FTQ split interface callers (BAC -> FTQ) ---
        s.ftq_insert = CallerIfcCL(Type=None)
        s.ftq_read_head = CallerIfcCL(Type=None)  # Returns ReadHeadResp
        s.ftq_squash = CallerIfcCL(Type=None)
        s.ftq_invalidate = CallerIfcCL(Type=None)
        s.ftq_reset_state = CallerIfcCL(Type=None)
        s.ftq_is_full = CallerIfcCL(Type=None)  # Returns bool
        s.ftq_is_ready = CallerIfcCL(Type=None)  # Returns bool
        s.ftq_get_by_bb_idx = CallerIfcCL(Type=None)  # Returns entry dict
        s.ftq_get_oldest_bpu_anchor = CallerIfcCL(Type=None)
        # NOTE (round-21): _squash_bpu_histories / commit-origin Simple squash
        # no longer call get_oldest_bpu_anchor — the anchor is BAC's own
        # _next_last_valid_bb_idx (FTQ-empty no longer degenerates to -1 no-op).
        # The interface stays declared for block-test mocking; no caller left.
        s.ftq_clear_bpu_history = CallerIfcCL(Type=None)

        # Wire BAC FTQ callers to FTQ callees
        s.ftq_insert //= s.ftq.bac_to_ftq
        s.ftq_read_head //= s.ftq.read_head
        s.ftq_squash //= s.ftq.squash
        s.ftq_invalidate //= s.ftq.invalidate_ifc
        s.ftq_reset_state //= s.ftq.reset_state
        s.ftq_is_full //= s.ftq.is_full
        s.ftq_is_ready //= s.ftq.is_ready
        s.ftq_get_by_bb_idx //= s.ftq.get_by_bb_idx_ifc
        s.ftq_get_oldest_bpu_anchor //= s.ftq.get_oldest_bpu_anchor
        s.ftq_clear_bpu_history //= s.ftq.clear_head_history

        # BPU drain complete caller
        s.bpu_drain_complete = CallerIfcCL(Type=None)

        # Wire BPU drain complete
        s.bpu_drain_complete //= s.bpu.drain_complete_req

        # ===================================================================
        # Core BAC methods
        # ===================================================================

        # --- tick() — BAC Block Spec Section 2.1 ---
        # Call-order contract: bac_resteer() must be called BEFORE sim_tick() in the same cycle. bac_resteer sets Squashing status and redirects PC; up_tick's checkSignalsAndUpdate will then see the Squashing status (via _next_*) and transition to Running in the following cycle.
        @update_once
        def up_tick():
            """Per-cycle BAC tick logic (replaces tick() method).

            Spec reference: BAC Block Spec Section 2.1 Per-Cycle Tick Behavior.
            Decoupled mode only.

            Processes buffered tick requests for all threads:
            Phase 0: Latch resteer_ack output (1-cycle delay).
            Phase 1: checkSignalsAndUpdate (if tick_req buffered).
            Phase 2: generateFetchTargets (if Running).
            Phase 3: updateBACStatus (if status_change).

            Results written to _tick_resp[tid].
            """
            for tid in range(cfg_num_threads):
                tick_req = s._pending_tick_req[tid]
                s._pending_tick_req[tid] = None  # Clear after consumption

                status_change = False
                activity = False

                # Phase 0: Latch registered resteer_ack output from PREVIOUS cycle's pending.
                # This implements the 1-cycle delay: ack becomes visible the cycle AFTER
                # the resteer request (BAC Block Spec Section 3.6).
                # Read from _reg_* (committed state from previous clock edge), not _next_*
                # (working state of current cycle).
                s._next_resteer_ack_output[tid] = (
                    s._state_reg_pending_resteer_ack[tid]
                )

                # Phase 0: Retry pending placeholder squash (BAC Block Spec §3.8).
                # When StorageManager was full on the previous attempt
                # (bpu_squash_resp_valid=False), re-issue the type=2 squash.
                # On success, store the allocated bb_idx and clear the buffer.
                if s._pending_placeholder_squash[tid] is not None:
                    retry_req = s._pending_placeholder_squash[tid]
                    retry_resp = s.bpu_squash_req(retry_req)
                    if (
                        retry_resp is not None
                        and retry_resp.bpu_squash_resp_valid
                    ):
                        s._next_last_valid_bb_idx[tid] = (
                            retry_resp.bpu_squash_resp_bb_idx
                        )
                        s._pending_placeholder_squash[tid] = None
                    # else: remains pending, retry next cycle

                # Priority 11: Was Squashing -> Running (one-cycle transient)
                # Moved out of _check_signals_and_update so it fires even
                # without tick_req.  Must gate on _reg_bacStatus (committed
                # state) to guarantee the Squashing transient persists through
                # at least one @update_ff commit before transitioning.
                # bac_resteer now buffers; up_tick processes the buffer (sets
                # Squashing via _squash), so this transition is essential to
                # resume target generation in the following cycle.
                #
                # Spec §3.2: Priority 1 (commit squash) returns before
                # Priority 8 (Squashing->Running).  If a higher-priority
                # squash re-enters Squashing this cycle, the transition does
                # NOT occur and pending_resteer_ack must remain asserted.
                # The ack clear is therefore DEFERRED to after
                # _check_signals_and_update — only clear if the transition
                # actually stuck (i.e., _next_bacStatus is still Running).
                was_squashing = (
                    s._state_reg_bacStatus[tid] == BACStatus.Squashing
                )
                if was_squashing:
                    s._next_bacStatus[tid] = BACStatus.Running
                    status_change = True

                # Process pending bac_resteer (buffered by bac_resteer
                # CalleeIfcCL method, Priority 4 BAC Block Spec Section 3.6).
                # Runs after Priority 11 (Squashing -> Running) so a new
                # resteer can override the transition, and before Phase 1
                # (checkSignalsAndUpdate) so the Squashing status is visible
                # to the priority chain. M(bac_resteer_from_fetch) < U(up_tick)
                # guarantees the buffer is written before up_tick reads it.
                bac_resteer_req = s._pending_bac_resteer[tid]
                s._pending_bac_resteer[tid] = None  # Clear after consumption
                if bac_resteer_req is not None:
                    new_pc = bac_resteer_req.bac_resteer_req_pc
                    s._squash_bpu_histories(tid)
                    s._squash(new_pc, tid)
                    s._next_pending_resteer_ack[tid] = True

                # Phase 1: checkSignalsAndUpdate (BAC Block Spec Section 2.2)
                if tick_req is not None:
                    sc = s._check_signals_and_update(tid, tick_req)
                    status_change = status_change or sc

                # Deferred resteer_ack clear (Spec §3.2: Priority 1 returns
                # before Priority 8).  Only clear if the Squashing->Running
                # transition actually stuck — i.e., no higher-priority squash
                # (Priority 1/3/5) re-entered Squashing this cycle.  If a
                # commit/decode squash re-entered Squashing, the ack must
                # remain asserted for the next Squashing->Running transition.
                # Note: bac_resteer (Priority 4) sets pending_resteer_ack=True
                # AND _next_bacStatus=Squashing, so this guard also protects
                # a freshly-set ack from being cleared.
                if (
                    was_squashing
                    and s._next_bacStatus[tid] == BACStatus.Running
                ):
                    s._next_pending_resteer_ack[tid] = False

                # Process pending deactivate_thread (buffered by deactivate_thread method)
                if s._pending_deactivate_thread[tid]:
                    s._pending_deactivate_thread[tid] = False
                    s._next_bacStatus[tid] = BACStatus.Idle
                    s._next_bacPC[tid] = 0
                    s._next_pending_resteer_ack[tid] = False
                    s._next_resteer_ack_output[tid] = False
                    s.ftq_reset_state(tid)
                    status_change = True

                # Phase 2: generateFetchTargets (BAC Block Spec Section 2.3)
                # Read _next_bacStatus to see same-cycle transitions
                if s._next_bacStatus[tid] == BACStatus.Running:
                    gen_status_change = s._generate_fetch_targets(tid)
                    status_change = status_change or gen_status_change
                    activity = True

                # Phase 3: updateBACStatus (BAC Block Spec Section 2.1)
                if status_change:
                    s.update_bac_status()

                s._next_tick_resp[tid] = _make_bac_tick_resp(
                    status_change=status_change, activity=activity
                )

        # --- checkSignalsAndUpdate() — BAC Block Spec Section 2.2 ---
        def _check_signals_and_update(tid, tick_req):
            """Evaluate all input signals and transition thread status.

            Spec reference: BAC Block Spec Section 2.2 Signal Checking and State Update.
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
            ci = tick_req.commit_info[tid]

            # Priority 1: Commit squash (BAC Block Spec Section 3.3.1)
            if tick_req.bc_commit_squash[tid]:
                # Squash BPU histories in FTQ
                s._squash_bpu_histories(tid)
                # Determine squash type
                is_mispredict = ci.mispredictInst is not None
                corrected_pc = ci.pc

                if is_mispredict:
                    # Corrective squash (BAC Block Spec Section 2.2 priority 1)
                    s._squash(corrected_pc, tid)
                    # ADR-0015 (c): carry the committing/mispredicted branch's
                    # PC (ci.mispredictInst.bc_misp_inst_pc) so a TAKEN cond
                    # re-promotes bb=0 to its own pc via the same
                    # entry["pc"]=bpu_squash_pc write in _do_squash.
                    _mpc = 0
                    _mpc_branch_type = 0
                    _mpc_is_uncond = False
                    if ci.mispredictInst is not None:
                        _mpc = ci.mispredictInst.bc_misp_inst_pc
                        _mpc_branch_type = (
                            ci.mispredictInst.bc_misp_inst_branch_type
                        )
                        _mpc_is_uncond = (
                            ci.mispredictInst.bc_misp_inst_is_uncond
                        )
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Corrective,
                            bpu_squash_bb_idx=tick_req.bc_bb_idx[tid],
                            bpu_squash_tid=tid,
                            bpu_squash_pc=_mpc,
                            bpu_squash_target=corrected_pc,
                            bpu_squash_taken=ci.branchTaken,
                            bpu_squash_branch_type=_mpc_branch_type,
                            bpu_squash_is_uncond=_mpc_is_uncond,
                            # Plan-set 2026-08-31 R2 (Q3 training fix): carry
                            # the true committed inst_size so the corrective
                            # BTB update trains a compressed 2-byte branch as
                            # inst_size=0 (not the stale predict-time default).
                            bpu_squash_inst_size=(
                                ci.mispredictInst.bc_misp_inst_size
                            ),
                        )
                    )
                else:
                    # Simple squash (non-control or trap)
                    s._squash(corrected_pc, tid)
                    # round-21 (user-directed): the squash anchor comes from the
                    # commit side / BAC's own maintained current-BB hist row —
                    # NOT the FTQ.  bc_bb_idx is mispredict-only (set by rob_find
                    # in commit_cl.py; -1 for trap/squashAfter), so fall back to
                    # _next_last_valid_bb_idx (BAC's maintained current-BB row).
                    # When the FTQ is already empty, ftq_get_oldest_bpu_anchor()
                    # would return -1 and bpred's bb_idx<0 early-return would
                    # release nothing, pinning the hist/ck pool full; this source
                    # keeps the squash effective (release younger-than-current-BB
                    # rows) regardless of FTQ state.
                    sq_anchor = tick_req.bc_bb_idx[tid]
                    if sq_anchor < 0:
                        sq_anchor = s._next_last_valid_bb_idx[tid]
                    # ANALYZER-DIAG (env-gated, PYO3_SQUASHORIGIN=1): commit
                    # Simple (non-mispredict) squash anchor chain — the exact
                    # sq_anchor fed to bpred _bulk_squash_to, and its origin.
                    if __import__("os").environ.get("PYO3_SQUASHORIGIN"):
                        print(
                            f"[BAC_SIMPLE_SQ] tid={tid} ci.pc=0x{ci.pc:x} "
                            f"doneSeq={ci.doneSeqNum} "
                            f"bc_bb_idx={tick_req.bc_bb_idx[tid]} "
                            f"last_valid={s._next_last_valid_bb_idx[tid]} "
                            f"sq_anchor={sq_anchor}",
                            flush=True,
                        )
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Simple,
                            bpu_squash_bb_idx=sq_anchor,
                            bpu_squash_tid=tid,
                        )
                    )
                return s._next_bacStatus[tid] != old_status

            # Priority 2: Commit done_seqnum (non-exclusive, falls through)
            if ci.doneSeqNum != 0 and not tick_req.bc_commit_squash[tid]:
                # BPU update (training) — batch commit walks hist_buf up to
                # the commit bb_idx boundary.  bc_commit_bb_idx carries the
                # walk boundary when provided; otherwise fall back to
                # doneSeqNum for legacy unit-test compatibility.
                update_bb_idx = tick_req.bc_commit_bb_idx[tid]
                if update_bb_idx is None:
                    update_bb_idx = ci.doneSeqNum
                # Guard: a negative bb_idx (no valid placeholder / anchor yet)
                # must not fire the walk — the walk would spuriously train the
                # head entry.  bpred arc 2026-08-16.
                if update_bb_idx is not None and update_bb_idx >= 0:
                    s.bpu_update_req(
                        BPUUpdateReq(
                            bpu_update_valid=True,
                            bpu_update_bb_idx=update_bb_idx,
                            bpu_update_tid=tid,
                            bpu_update_tgt_end=(
                                tick_req.bc_commit_end_of_bb[tid]
                                if update_bb_idx is not None
                                else False
                            ),
                        )
                    )
                # actually_taken is no longer stored in FTQ (stored in hist_buf/ROB)
                # Does NOT return — falls through to lower priorities

            # Priority 3: Decode squash (BAC Block Spec Section 3.3.2)
            if tick_req.dec_bpu_squash and tick_req.dec_bpu_tid == tid:
                corrected_pc = tick_req.dec_bpu_next_pc
                bb_idx = tick_req.dec_bpu_bb_idx

                if tick_req.dec_bpu_btb_miss:
                    # PlaceholderOnly squash: BTB miss discovered by decode.
                    # No pipeline redirect, no FTQ flush — just allocate a
                    # placeholder entry in the BPU so the branch can be trained
                    # at commit time. Spec (BPredUnit §3.6 / BAC §3.2 P3b):
                    #   pc = dec_bpu_pc (branch PC), target = dec_bpu_next_pc
                    #   (actual branch target), taken = dec_bpu_branch_taken,
                    #   plus branch_type / is_call / is_uncond / inst_size.
                    squash_resp = s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.PlaceholderOnly,
                            bpu_squash_bb_idx=bb_idx,
                            bpu_squash_tid=tid,
                            bpu_squash_pc=tick_req.dec_bpu_pc,
                            bpu_squash_target=tick_req.dec_bpu_next_pc,
                            bpu_squash_taken=tick_req.dec_bpu_branch_taken,
                            bpu_squash_branch_type=(
                                tick_req.dec_bpu_branch_type
                            ),
                            bpu_squash_is_call=tick_req.dec_bpu_is_call,
                            bpu_squash_is_uncond=tick_req.dec_bpu_is_uncond,
                            bpu_squash_inst_size=tick_req.dec_bpu_inst_size,
                        )
                    )
                    # Read bpu_squash_resp same-cycle (BAC Spec §3.2 P3b).
                    # If StorageManager is full (valid=False), buffer the
                    # request for retry (§3.8) and keep the pipeline running.
                    if (
                        squash_resp is not None
                        and squash_resp.bpu_squash_resp_valid
                    ):
                        s._next_last_valid_bb_idx[tid] = (
                            squash_resp.bpu_squash_resp_bb_idx
                        )
                        s._pending_placeholder_squash[tid] = None
                    else:
                        s._pending_placeholder_squash[tid] = BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.PlaceholderOnly,
                            bpu_squash_bb_idx=bb_idx,
                            bpu_squash_tid=tid,
                            bpu_squash_pc=tick_req.dec_bpu_pc,
                            bpu_squash_target=tick_req.dec_bpu_next_pc,
                            bpu_squash_taken=tick_req.dec_bpu_branch_taken,
                            bpu_squash_branch_type=(
                                tick_req.dec_bpu_branch_type
                            ),
                            bpu_squash_is_call=tick_req.dec_bpu_is_call,
                            bpu_squash_is_uncond=(tick_req.dec_bpu_is_uncond),
                            bpu_squash_inst_size=(tick_req.dec_bpu_inst_size),
                        )
                    # BAC remains Running; no status change for this path
                    return False

                s._squash_bpu_histories(tid)

                if tick_req.dec_bpu_branch_mispredict:
                    # Corrective squash from decode
                    s._squash(corrected_pc, tid)
                    # ADR-0015 (b): carry the mispredicting branch's PC
                    # (dec_bpu_pc — the jal's pc for the Case-2 resteer) so
                    # the type-1 corrective can PROMOTE bb=0 to the branch's
                    # own pc (entry["pc"]=bpu_squash_pc in _do_squash),
                    # preventing the jal's squash from writing its target
                    # over a conditional branch's row.
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Corrective,
                            bpu_squash_bb_idx=bb_idx,
                            bpu_squash_tid=tid,
                            bpu_squash_pc=tick_req.dec_bpu_pc,
                            bpu_squash_target=corrected_pc,
                            bpu_squash_taken=tick_req.dec_bpu_branch_taken,
                            bpu_squash_branch_type=tick_req.dec_bpu_branch_type,
                            bpu_squash_is_uncond=tick_req.dec_bpu_is_uncond,
                            # Plan-set 2026-08-31 R2 (Q3 training fix): carry
                            # the true decode-known inst_size (0=2-byte RVC,
                            # 1=4-byte) so the corrective BTB update trains a
                            # compressed branch with its real width.
                            bpu_squash_inst_size=tick_req.dec_bpu_inst_size,
                        )
                    )
                else:
                    # Simple squash from decode
                    s._squash(corrected_pc, tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Simple,
                            bpu_squash_bb_idx=bb_idx,
                            bpu_squash_tid=tid,
                        )
                    )
                return s._next_bacStatus[tid] != old_status

            # Priority 4: Fetch squash via bac_resteer (BAC Block Spec Section 3.6)
            # Note: bc_fetch_squash is omitted per BAC Block Spec Section 9.5;
            # Fetch redirects use bac_resteer exclusively.
            # This priority is handled by the bac_resteer method directly.

            # Priority 5: Drain stall (BAC Block Spec Section 2.9)
            if tick_req.bc_drain_stall[tid]:
                s._squash_bpu_histories(tid)
                s.ftq_squash(tid)
                s._next_bacStatus[tid] = BACStatus.Idle
                return s._next_bacStatus[tid] != old_status

            # Priority 7: FTQ not ready (not Idle)
            if (
                not s.ftq_is_ready(tid)
                and s._next_bacStatus[tid] != BACStatus.Idle
            ):
                s._next_bacStatus[tid] = BACStatus.Idle
                return s._next_bacStatus[tid] != old_status

            # Priority 10: FTQ not full while FTQFull
            if (
                not s.ftq_is_full(tid)
                and s._next_bacStatus[tid] == BACStatus.FTQFull
            ):
                s._next_bacStatus[tid] = BACStatus.Running
                return s._next_bacStatus[tid] != old_status

            # Priority 11 (Squashing -> Running) has been moved to up_tick
            # so it fires even without tick_req.  See up_tick for rationale.

            # Priority 12: FTQ full
            if s.ftq_is_full(tid):
                s._next_bacStatus[tid] = BACStatus.FTQFull
                return s._next_bacStatus[tid] != old_status

            # Priority 13: FTQ ready + was Idle -> Running
            if (
                s.ftq_is_ready(tid)
                and s._next_bacStatus[tid] == BACStatus.Idle
            ):
                s._next_bacStatus[tid] = BACStatus.Running
                return True

            return s._next_bacStatus[tid] != old_status

        s._check_signals_and_update = _check_signals_and_update

        # --- generateFetchTargets() — BAC Block Spec Section 2.3 ---
        def _generate_fetch_targets(tid):
            """Core decoupled-mode function: scan BTB, predict, emit FTQ entries.

            Spec reference: BAC Block Spec Section 2.3 Fetch Target Generation.
            Inline BTB scan (no separate BTBScanCL component).

            Note on BPU back-pressure (bpu_predict_req_ready): The spec defines
            a valid/ready handshake for multi-cycle BPU implementations. In this
            CL model, the BPU is single-cycle combinational (blocking function
            call), so bpu_predict_req_ready is implicitly always 1 and
            # back-pressure handling is not needed. See BAC Block Spec Section 8.1.

            Returns True if the BAC status was changed (e.g., to FTQFull).
            """
            status_changed = False
            num_ft = 0
            num_taken = 0

            # Read PC from next-state to see same-cycle updates (e.g.,
            # from bac_resteer or prior FT generation in this cycle).
            pc = s._next_bacPC[tid]

            # Outer loop: bounded by max_ft_per_cycle (Checklist Item 2)
            for _ in range(cfg_max_ft_per_cycle):
                # Limit taken predictions per cycle: each taken prediction
                # consumes a redirect port; hardware has max_taken_pred_per_cycle
                # such ports (BAC Block Spec Section 2.3).
                if num_taken >= s._cfg_max_taken_pred_per_cycle:
                    break

                start_addr = pc
                search_addr = start_addr
                branch_found = False
                btb_resp = None

                # BTB scan loop (BAC Block Spec Section 2.3 inner loop)
                # Bounded by fetch_target_width / min_inst_size (Checklist Item 2)
                # BAC accesses BTB directly via s.bpu.btb
                for _ in range(
                    s._cfg_fetch_target_width // s._cfg_min_inst_size
                ):
                    # BTB lookup at search_addr via direct sub-component access
                    btb_req = BTBAccessReq(
                        btb_access_req_valid=True,
                        btb_access_pc=search_addr,
                        btb_access_tid=tid,
                    )
                    btb_resp = s.bpu.btb.access_req(btb_req)

                    # BUG 1 fix (2026-09-10, M1): the BTB is keyed on the
                    # branch's LAST-2-BYTE address, and `_access` probes BOTH
                    # `search_addr` and `search_addr + 2`.  The +2 probe can
                    # therefore return an entry for a branch that STARTS at
                    # `search_addr + 2` (a foreign branch the scan has not
                    # reached) — or, equivalently, terminate the FT at a pc
                    # the scan never stepped to.  The FT must terminate ONLY at
                    # the branch actually scanned to: require the hit's true
                    # branch start to equal `search_addr`.  Otherwise treat the
                    # probe as a miss for FT formation and keep scanning (the
                    # branch will be found when the scan reaches its own
                    # start, where its key matches at the `search_addr` probe).
                    if (
                        btb_resp is not None
                        and btb_resp.btb_access_hit
                        and (btb_resp.btb_access_pc or search_addr)
                        == search_addr
                    ):
                        # BTB hit at THIS scan position -> branch found
                        branch_found = True
                        break

                    # A single FTQ entry covers exactly fetch_target_width bytes;
                    # scanning beyond would span two FT entries, which is not
                    # allowed (BAC Block Spec Section 2.3: one FT per BTB scan pass).
                    if (search_addr - start_addr) >= s._cfg_fetch_target_width:
                        break

                    search_addr += s._cfg_min_inst_size

                # Last-2-byte FT end (2026-09-10, user directive): the BTB is
                # keyed on the branch's LAST-2-BYTE address and its entries
                # store the branch START.  When a branch is found, the FT must
                # span ALL of the branch's bytes, so:
                #   branch_pc = the branch's true START (recovered from the
                #               BTB entry) — what the BPU predicts;
                #   end_pc    = the branch's LAST-2-BYTE address
                #               (pc + size - 1) & ~1 — the FT exit, so the
                #               fetch covers every byte of the branch.
                # No branch found: end_pc = last scanned address (unchanged).
                # branch_pc = the branch's true START PC (recovered from the
                # BTB entry, whose key is the last-2-byte address).
                #
                # end_pc MUST equal the branch PC here: fetch derives
                # `is_exit = (pc == ftq_end_pc)` and attaches the FT's
                # prediction only to that instruction (per_thread_fetch_cl.py
                # :1852).  Setting end_pc to the branch's last-2-byte/key
                # address instead makes is_exit False for the branch, so it is
                # never treated as predicted-taken → decode Case-2 mispredict
                # on every iteration.
                branch_pc = search_addr
                # FT END = the branch's EXCLUSIVE end (frozen scheme,
                # 2026-09-10): end_pc = branch_pc + inst_size_bytes — the
                # first byte PAST the branch, so the FT covers every byte of
                # the branch ([start_addr, end_pc)).  Fetch's exit test is the
                # exact match `pc + inst_size == end_pc` (bijective over
                # contiguous, non-overlapping FTs) and its pop test is
                # `pc >= end_pc`.
                branch_pc = search_addr
                if branch_found and btb_resp is not None:
                    branch_pc = btb_resp.btb_access_pc or search_addr
                    # BTB inst_size convention: 0 = 16-bit (2 bytes),
                    # 1 = 32-bit (4 bytes).
                    _bsz = 2 if btb_resp.btb_access_inst_size == 0 else 4
                    end_pc = branch_pc + _bsz
                else:
                    # No-branch FT: search_addr has already walked to the
                    # exclusive end of the scanned window (start_addr +
                    # fetch_target_width, in min_inst_size steps), so it
                    # ALREADY has exclusive-end semantics — consistent with
                    # the branch case.  Kept unchanged.
                    end_pc = search_addr

                # Branch prediction if branch found
                # Default next_pc for no-branch case: next FTQ starts at end_pc
                # (exclusive upper bound, BAC Block Spec Section 3.3: pc = pc +
                # fetchTargetWidth, pred_target = pc).  Branch-found cases
                # overwrite next_pc below with fallthrough (end_pc + inst_size)
                # or predicted target.
                predict_taken = False
                next_pc = end_pc
                pred_resp = None

                if branch_found and btb_resp is not None:
                    # Make prediction via BPU (BAC Block Spec Section 2.4)
                    # bb_idx is allocated internally by BPU during predict()
                    pred_req = BPUPredictReq(
                        bpu_predict_req_valid=True,
                        bpu_predict_pc=branch_pc,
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
                            # Not-taken: fallthrough advances past the branch
                            # by its actual size (2B for a compressed RVC
                            # branch, 4B for a base branch).
                            next_pc = branch_pc + (
                                2 if btb_resp.btb_access_inst_size == 0 else 4
                            )
                    else:
                        # BPU could not predict: the hist buffer / checkpoint
                        # SMs are FULL (bpu_hist_full) or the BPU pipeline is
                        # occupied.  The prediction MUST STALL here — do NOT
                        # fabricate a not-taken fallthrough FT.  A BTB hit
                        # whose direction was not produced cannot be guessed:
                        # an unconditional branch would be mis-predicted
                        # not-taken, fetched down the wrong path, and re-
                        # squashed every occurrence (the stale-FTQ resteer
                        # storm).  Hold the BAC with NO FTQ insert and re-try
                        # this PC next cycle, once the hist buffer drains.
                        #
                        # Spec-exact stall (BAC Block Spec §3.3 Priority 5;
                        # BPredUnit §6.1 Stalled / §1.1 rejected-predict):
                        # emit no FT, leave bacPC at this FT's start, end
                        # generation for this cycle.  No status change — the
                        # BAC stays Running and retries the same PC next cycle
                        # once the hist buffer drains.  (Not FTQFull: that
                        # status means the FTQ is full, Priority 12.)
                        break

                # Create FTQ entry
                # Determine if BPU history is valid (when branch_found and
                # prediction was successful)
                bpu_hist_valid = (
                    branch_found
                    and pred_resp is not None
                    and pred_resp.bpu_predict_resp_valid
                )
                bb_idx = pred_resp.bpu_predict_bb_idx if bpu_hist_valid else 0
                ftq_req = FTQInsertReq(
                    ftq_bb_idx=bb_idx,
                    ftq_tid=tid,
                    ftq_start_pc=start_addr,
                    ftq_end_pc=end_pc,
                    # BAC Block Spec Section 2.3: ftq_pred_target = next_pc (target if
                    # taken, fallthrough if not-taken). Always carries the
                    # branch target regardless of taken/not-taken (BAC Block Spec Section 3.7).
                    ftq_pred_target=next_pc if branch_found else 0,
                    ftq_is_branch=branch_found,
                    ftq_branch_taken=predict_taken,
                )

                # Insert into FTQ (buffered — always returns True;
                # actual validation happens in @update_ff)
                # __VAND_FTQC_BEGIN__
                try:
                    import os as _ftqc_os

                    if _ftqc_os.environ.get("PYO3_VAND_FTQC") == "1":
                        _ftqc_ck = (
                            s.bpu.cpred.chkpt_ghr_at(tid, bb_idx)
                            if (bpu_hist_valid and bb_idx >= 0)
                            else None
                        )
                        _ftqc_live = s.bpu.cpred.curr_ghr(tid)
                        # Witness for the timing question: is the register still
                        # PRE-shift at this instant?  `_do_update_hist` writes the
                        # shift into `_next_ghr`; `_state_ghr` (= live) only takes
                        # it in the SM's @update_ff at end of cycle.  If the heal's
                        # value equals live while `_next_ghr` already holds the
                        # shifted value, the write carries the CURRENT BB's GHR
                        # and the shifted one is reserved for the NEXT BB.
                        _ftqc_nxt = None
                        try:
                            _ftqc_nxt = s.bpu.cpred._next_ghr[tid]
                        except Exception:
                            pass
                        # Reference value: the GHR THIS prediction indexed with,
                        # captured at the prediction point for this very row.
                        _ftqc_ref = None
                        try:
                            from .storage_manager_cl import (
                                _VFTQ_MAP as _vftq_map,
                            )

                            _ftqc_ref = _vftq_map.get((tid, bb_idx))
                        except Exception:
                            pass
                        _ftqc_eq = (
                            1
                            if (_ftqc_ck is not None and _ftqc_ck == _ftqc_live)
                            else 0
                        )
                        # Same-cycle heal visibility: a write buffered for this
                        # slot this cycle (the round-2 heal) has not been
                        # committed yet, so the committed read above still shows
                        # the stale value.  Compute the EFFECTIVE value (pending
                        # write if any) — that is the value the checkpoint will
                        # hold for the training that consumes it later.
                        _ftqc_pend = 0
                        _ftqc_eff = _ftqc_ck
                        try:
                            _ftqc_sm = s.bpu.cpred.chkpt
                            # R_FV02 fix: constant bound (mirror of the SM's own
                            # per-write cap, declared in construct) + occupancy
                            # guard so trailing iterations are exact no-ops.
                            _ftqc_we_n = _ftqc_sm._pending_we_count
                            if _ftqc_we_n > s._cfg_max_pending_updates:
                                _ftqc_we_n = s._cfg_max_pending_updates
                            for _ftqc_i in range(s._cfg_max_pending_updates):
                                if _ftqc_i >= _ftqc_we_n:
                                    break
                                if _ftqc_sm._pending_we_idx[_ftqc_i] == bb_idx:
                                    _ftqc_pe = _ftqc_sm._pending_we_data[_ftqc_i]
                                    _ftqc_pg = getattr(_ftqc_pe, "ghr", None)
                                    if _ftqc_pg is not None:
                                        _ftqc_eff = _ftqc_pg
                                        _ftqc_pend = 1
                        except Exception:
                            pass
                        _ftqc_eqeff = (
                            1
                            if (_ftqc_eff is not None and _ftqc_eff == _ftqc_live)
                            else 0
                        )
                        # The semantically precise form: the value the training
                        # will consume vs the value THIS prediction used.
                        _ftqc_eqref = (
                            1
                            if (
                                _ftqc_eff is not None
                                and _ftqc_ref is not None
                                and _ftqc_eff == _ftqc_ref
                            )
                            else 0
                        )
                        _ftqc_liveref = (
                            1
                            if (
                                _ftqc_ref is not None
                                and _ftqc_ref == _ftqc_live
                            )
                            else 0
                        )
                        _ftqc_nxtrel = "other"
                        if _ftqc_nxt is not None:
                            if _ftqc_nxt == _ftqc_live:
                                _ftqc_nxtrel = "eq"
                            else:
                                for _ftqc_nb in (0, 1):  # cl_check: allow=R23 diag-only, env-gated PYO3_VAND_FTQC, off by default
                                    if _ftqc_nxt == (
                                        (_ftqc_live << 1) | _ftqc_nb
                                    ) & 0xFFFFF:
                                        _ftqc_nxtrel = "adv"
                                        break
                        _ftqc_sig = "nock"
                        if _ftqc_ck is not None:
                            _ftqc_sig = "eq" if _ftqc_eq else "other"
                            if _ftqc_eq == 0:
                                for _ftqc_b in (0, 1):  # cl_check: allow=R23 diag-only, env-gated PYO3_VAND_FTQC, off by default
                                    if _ftqc_ck == (
                                        (_ftqc_live << 1) | _ftqc_b
                                    ) & 0xFFFFF:
                                        _ftqc_sig = "ck_behind_live"
                                        break
                                    if _ftqc_live == (
                                        (_ftqc_ck << 1) | _ftqc_b
                                    ) & 0xFFFFF:
                                        _ftqc_sig = "live_behind_ck"
                                        break
                        with open("/tmp/vand_ftqchk.txt", "a") as _ftqc_f:
                            _ftqc_f.write(
                                "FTQ pc=0x%x tid=%d hv=%d bb=%d taken=%d "
                                "ckghr=%s eff=%s pend=%d live=0x%x nxt=%s "
                                "nxtrel=%s eq=%d "
                                "eqeff=%d ref=%s eqref=%d liveref=%d sig=%s\n"
                                % (
                                    start_addr,
                                    tid,
                                    1 if bpu_hist_valid else 0,
                                    bb_idx,
                                    1 if predict_taken else 0,
                                    (
                                        "0x%x" % _ftqc_ck
                                        if _ftqc_ck is not None
                                        else "none"
                                    ),
                                    (
                                        "0x%x" % _ftqc_eff
                                        if _ftqc_eff is not None
                                        else "none"
                                    ),
                                    _ftqc_pend,
                                    _ftqc_live,
                                    (
                                        "0x%x" % _ftqc_nxt
                                        if _ftqc_nxt is not None
                                        else "none"
                                    ),
                                    _ftqc_nxtrel,
                                    _ftqc_eq,
                                    _ftqc_eqeff,
                                    (
                                        "0x%x" % _ftqc_ref
                                        if _ftqc_ref is not None
                                        else "none"
                                    ),
                                    _ftqc_eqref,
                                    _ftqc_liveref,
                                    _ftqc_sig,
                                )
                            )
                        # Strict uses the EFFECTIVE-vs-live form: it is exact
                        # for every insert whose prediction is same-cycle (and
                        # the 271 heal cases are verified equal to the value
                        # that prediction used, per the `eqref` diagnostic).
                        # `eqref` cannot be exact in general: the FT carries
                        # only bb_idx, so a delayed insert cannot be matched to
                        # its own prediction — 598 (pc,bb) keys, 313 repeating,
                        # 236 with differing values.  Exactness needs the GHR
                        # carried on the instruction (ADR-0043).
                        if (
                            bpu_hist_valid
                            and bb_idx >= 0
                            and _ftqc_eff is not None
                            and _ftqc_ref is not None
                            and _ftqc_eqref == 0
                            and _ftqc_os.environ.get("PYO3_VAND_FTQC_STRICT")
                            == "1"
                        ):
                            raise AssertionError(
                                "VANDFTQC-MISMATCH pc=0x%x bb=%d eff=%s "
                                "ref=0x%x live=0x%x"
                                % (start_addr, bb_idx, _ftqc_eff, _ftqc_ref,
                                   _ftqc_live)
                            )
                except AssertionError:
                    raise
                except Exception:
                    pass
                # __VAND_FTQC_END__
                s.ftq_insert(ftq_req)

                # BGE_DEBUG: trace FTQ entries around the problematic range
                import os as _os

                if _os.environ.get("BGE_DEBUG") and (
                    0x80000200 <= start_addr <= 0x80000300
                ):
                    print(
                        f"[BAC_FTQ] tid={tid} start=0x{start_addr:08x} "
                        f"end=0x{end_pc:08x} pred_target=0x{next_pc:08x} "
                        f"is_branch={branch_found} taken={predict_taken}",
                        flush=True,
                    )

                num_ft += 1

                # Update bacPC (write to next-state)
                pc = next_pc
                s._next_bacPC[tid] = next_pc

                # Check FTQ full (BAC Block Spec Section 2.3 mid-cycle handling)
                if s.ftq_is_full(tid):
                    s._next_bacStatus[tid] = BACStatus.FTQFull
                    status_changed = True
                    break

            return status_changed

        s._generate_fetch_targets = _generate_fetch_targets

        # --- squashBpuHistories() — BAC Block Spec Section 2.7.1 ---
        def _squash_bpu_histories(tid):
            """Bulk squash BPU histories to BAC's maintained current-BB row
            (anchor) — O(1) per sub-predictor.

            Spec reference: Frontend Block Spec Section 3.5.2.
            O(1) per sub-predictor bulk squash.

            round-21 (user-directed): the anchor is BAC's OWN maintained
            current-BB hist row (_next_last_valid_bb_idx), NOT the FTQ's
            oldest bpu anchor.  This keeps the bulk squash_to effective when
            the FTQ is empty (ftq_get_oldest_bpu_anchor would return -1 and
            the bpred bb_idx<0 early-return would release nothing).

            Algorithm:
              1. Read BAC's maintained current-BB anchor
                 (_next_last_valid_bb_idx[tid])
              2. Call BPU squash_to(anchor) which bulk-restores all 4
                 sub-predictor checkpoint SRAMs in O(1)
              3. FTQ cleanup is performed separately by the caller
                 (ftq.squash)

            No per-entry iteration or scanning required.
            """
            anchor = s._next_last_valid_bb_idx[tid]
            if anchor >= 0:
                s.bpu_squash_to(
                    BPUSquashReq(
                        bpu_squash_valid=True,
                        bpu_squash_tid=tid,
                        bpu_squash_bb_idx=anchor,
                    )
                )

        s._squash_bpu_histories = _squash_bpu_histories

        # --- squash() — BAC Block Spec Section 2.7.2 ---
        def _squash(new_pc, tid):
            """Flush FTQ and redirect BAC.

            Spec reference: BAC Block Spec Section 2.7.2 FTQ Squash.
            Sets Squashing status (one-cycle transient), redirects bacPC,
            flushes FTQ.
            """
            s._next_bacStatus[tid] = BACStatus.Squashing
            s._next_bacPC[tid] = new_pc
            s.ftq_squash(tid)

        s._squash = _squash

        # --- bacResteer() — BAC Block Spec Section 3.6 ---
        def bac_resteer(req):
            """Buffer Fetch-initiated redirect for up_tick processing.

            Spec reference: BAC Block Spec Section 3.6 Fetch -> BAC: bac_resteer.
            Priority 4: Fetch squash (bac_resteer).
            Guard: bacStatus[tid] != Squashing — prevents a second Fetch
            squash from being processed while BAC is already in the one-cycle
            Squashing transient (handles stale-target window of time buffer).

            CL pattern: CalleeIfcCL buffers to _pending_bac_resteer;
            up_tick (@update_once) processes it via _squash (writes _next_*).
            M(s.bac_resteer_from_fetch) < U(up_tick) ensures the buffer is
            written before up_tick reads it, so the Squashing status is
            visible before Phase 2 (generateFetchTargets) checks it.
            """
            if not req.bac_resteer_req_valid:
                return _make_bac_to_fetch_resteer_resp()

            tid = req.bac_resteer_req_tid

            # Buffer the request; up_tick processes it (writes _next_* via
            # _squash). The M<U constraint guarantees up_tick runs AFTER
            # this method, so the buffer is populated before consumption.
            #
            # Note: do NOT drop the request when BAC is Squashing. up_tick
            # transitions Squashing -> Running (Priority 11) BEFORE processing
            # the resteer buffer. The resteer then overrides the transition,
            # re-entering Squashing with the new PC. This is correct: a
            # stale FTQ resteer must redirect BAC even if BAC was squashing
            # in the previous cycle. Dropping causes FTQ drain deadlock.
            s._pending_bac_resteer[tid] = req
            return _make_bac_to_fetch_resteer_resp(ack=False)

        s.bac_resteer = bac_resteer

        # --- get_resteer_ack() — BAC Block Spec Section 3.6 ---
        def get_resteer_ack(tid):
            """Check if bac_resteer_ack should be asserted this cycle.

            Per BAC Block Spec Section 3.6, ack is "Registered (1 cycle)" — it becomes
            visible one cycle after the resteer request, when tick()
            latches _reg_pending_resteer_ack into _next_resteer_ack_output
            and @update_ff commits it to _reg_resteer_ack_output.
            """
            return s._next_resteer_ack_output[tid]

        s.get_resteer_ack = get_resteer_ack

        # --- clearStates() — BAC Block Spec Section 2.10 ---
        def clear_states(tid, committed_pc):
            """Reset all per-thread BAC state.

            Spec reference: BAC Block Spec Section 2.10 BAC Reset (clearStates).
            Called from bacResteer() after complex instruction completes,
            and from resetStage() during CPU initialization.
            """
            s._next_bacStatus[tid] = BACStatus.Running
            s._next_bacPC[tid] = committed_pc
            s._next_pending_resteer_ack[tid] = False
            s._next_resteer_ack_output[tid] = False
            s.ftq_reset_state(tid)

        s.clear_states = clear_states

        # --- deactivateThread() — BAC Block Spec Section 7.10 ---
        def deactivate_thread(tid):
            """Buffer deactivate_thread request for processing in up_tick.

            Spec reference: BAC Block Spec Section 7.10 deactivateThread().
            Buffers the request; actual state changes happen in up_tick
            per-thread processing to avoid R19/R_FV05 violations.
            """
            s._pending_deactivate_thread[tid] = True

        s.deactivate_thread = deactivate_thread

        # --- drainComplete() — BAC Block Spec Section 2.9 ---
        def drain_complete():
            """Check if all BAC operations have drained.

            Returns True when no pending operations remain.
            """
            # Check BPU drain status via CallerIfcCL interface
            resp = s.bpu_drain_complete(None)
            if resp is not None and not resp:
                return False
            # Check all threads are Idle
            for tid in range(cfg_num_threads):
                if s._next_bacStatus[tid] not in (BACStatus.Idle,):
                    return False
            return True

        s.drain_complete = drain_complete

        # --- updateBACStatus() — BAC Block Spec Section 2.8.2 ---
        def update_bac_status():
            """Update global BAC stage status (Active/Inactive).

            Spec reference: BAC Block Spec Section 2.8.2 Global Stage Status.
            Active if any thread is Running or Squashing.
            """
            for tid in range(cfg_num_threads):
                if s._next_bacStatus[tid] in (
                    BACStatus.Running,
                    BACStatus.Squashing,
                ):
                    return True  # Active
            return False  # Inactive

        s.update_bac_status = update_bac_status

        # --- updatePC() — BAC Block Spec Section 2.6, 3.7 ---
        def update_pc(req):
            """Combinational interface for Fetch to advance PC.

            Spec reference: BAC Block Spec Section 2.6 PC Update, BAC Block Spec Section 3.7 interface.
            Decoupled mode: calls updatePreDecode for branches.
            """
            if not req.updatepc_req_valid:
                return _make_update_pc_resp()

            tid = req.updatepc_tid
            next_pc = req.updatepc_fetch_pc
            pred_taken = False
            pred_target = 0
            ft_consumed = False

            if req.updatepc_inst_is_control:
                # Branch instruction — call updatePreDecode (BAC Block Spec Section 2.6)
                upd_req = _make_update_pre_decode_req(
                    valid=True,
                    tid=tid,
                    bb_idx=req.updatepc_inst_bb_idx,
                    inst_pc=req.updatepc_inst_pc,
                    branch_type=req.updatepc_inst_branch_type,
                    is_call=req.updatepc_is_call,
                    is_return=req.updatepc_is_return,
                    is_uncond=req.updatepc_is_uncond,
                    is_microop=req.updatepc_inst_is_microop,
                    is_last_microop=req.updatepc_inst_is_last_microop,
                    inst_size=req.updatepc_inst_size,
                )
                upd_resp = s._update_pre_decode(upd_req)
                pred_taken = upd_resp.updatepd_taken
                if pred_taken:
                    next_pc = upd_resp.updatepd_target
                    pred_target = upd_resp.updatepd_target
                else:
                    next_pc = req.updatepc_fetch_pc + req.updatepc_inst_size
                    # BAC Block Spec Section 3.7: pred_target always carries the branch
                    # target regardless of taken/not-taken.
                    pred_target = upd_resp.updatepd_target
            else:
                # Non-branch: advance PC
                next_pc = req.updatepc_fetch_pc + req.updatepc_inst_size

            # Check if FT is consumed (BAC Block Spec Section 2.6 decoupled mode)
            if req.updatepc_ft_ptr != 0:
                # Check if this instruction is the exit of the current FT
                # or if FTQ became invalid
                # read_head scans StorageManager linked list — OK for small FTQ (N<=64)
                ft_entry = s.ftq_read_head(tid).head_entry
                if ft_entry is not None:
                    is_exit = req.updatepc_inst_pc == ft_entry.end_pc and (
                        not req.updatepc_inst_is_microop
                        or req.updatepc_inst_is_last_microop
                    )
                    if is_exit or not s.ftq_is_ready(tid):
                        ft_consumed = True

            return _make_update_pc_resp(
                pred_taken=pred_taken,
                next_pc=next_pc,
                pred_target=pred_target,
                ft_consumed=ft_consumed,
            )

        s.update_pc = update_pc

        # --- updatePreDecode() — BAC Block Spec Section 2.5 ---
        def _update_pre_decode(req):
            """Reconcile pre-decoded branch with BPU prediction in FTQ.

            Spec reference: BAC Block Spec Section 2.5 Pre-Decode Reconciliation.
            All cases use predict_req for BTB-miss/non-exit branches.

            Cases (in spec order):
              1. Normal match: exit branch with valid history
              2. Type mismatch: exit branch but BTB type != pre-decoded type
              3. Multi-branch microcoded: non-last microop needs fresh prediction
              4. No history at exit: BTB miss, predict directly
              5. Non-exit branch: branch within FT but not the predicted exit
            """
            if not req.updatepd_req_valid:
                return _make_update_pre_decode_resp()

            tid = req.updatepd_tid
            taken = False
            target = 0
            ft_locked = False
            hist_assigned = False

            # Find the FTQ entry for this branch
            # Use bb_idx-based lookup (direct StorageManager access)
            if req.updatepd_bb_idx != 0:
                ft_entry = s.ftq_get_by_bb_idx(req.updatepd_bb_idx, tid)
            else:
                ft_entry = None
            if ft_entry is None:
                # Fall back to read_head
                head_resp = s.ftq_read_head(tid)
                if head_resp.head_valid and head_resp.head_entry is not None:
                    ft_entry = s.ftq_get_by_bb_idx(
                        head_resp.head_entry.ft_bb_idx, tid
                    )
            if ft_entry is None or not ft_entry.get("valid", False):
                # No FTQ entry — predict directly (BAC Block Spec Section 2.5 no history)
                taken, target = _do_predict_for_predecode(
                    tid, req.updatepd_inst_pc, req.updatepd_branch_type
                )
                hist_assigned = True
                return _make_update_pre_decode_resp(
                    taken=taken,
                    target=target,
                    ft_locked=ft_locked,
                    hist_assigned=hist_assigned,
                )

            # Check if this branch is the exit branch of the FT
            is_exit = req.updatepd_inst_pc == ft_entry.get("end_pc", 0)

            # --- Case 1: Normal match (BAC Block Spec Section 2.5 Case 1) ---
            # Exit branch with valid history AND BTB type matches pre-decoded type.
            # hist_buf entry already exists from predict() time. Just clear FTQ's bb_idx/bpu_history_valid.
            if (
                is_exit
                and ft_entry.get("bpu_history_valid", False)
                and ft_entry.get("branch_type", 0) == req.updatepd_branch_type
            ):
                taken = ft_entry.get("branch_taken", False)
                target = ft_entry.get("pred_target", 0)
                hist_assigned = True
                # Clear bpred_hist after consumption (prevent stale references)
                s.ftq_clear_bpu_history(tid)

            # --- Case 2: Type mismatch (BAC Block Spec Section 2.5 Case 2) ---
            # Exit branch with valid history BUT BTB type differs from
            # pre-decoded type. Must squash histories.
            elif (
                is_exit
                and ft_entry.get("bpu_history_valid", False)
                and ft_entry.get("branch_type", 0) != req.updatepd_branch_type
            ):
                # Type mismatch detected: squash histories
                s._squash_bpu_histories(tid)
                ft_locked = True
                hist_assigned = True
                # Fresh prediction for the branch
                taken, target = _do_predict_for_predecode(
                    tid, req.updatepd_inst_pc, req.updatepd_branch_type
                )

            # --- Case 3: Multi-branch microcoded (BAC Block Spec Section 2.5 Case 3) ---
            # Must be checked before Case 4 to prevent misrouting.
            # A non-last microop at the exit with no history needs
            # a fresh prediction.
            elif req.updatepd_is_microop and not req.updatepd_is_last_microop:
                # Step 1: squashBpuHistories
                s._squash_bpu_histories(tid)

                ft_locked = True
                hist_assigned = True

                # Step 3: Fresh prediction for multi-branch uOp
                taken, target = _do_predict_for_predecode(
                    tid, req.updatepd_inst_pc, req.updatepd_branch_type
                )

            # --- Case 4: No history at exit — BTB miss (BAC Block Spec Section 2.5 Case 4) ---
            elif is_exit and not ft_entry.get("bpu_history_valid", False):
                # Predict directly for BTB-miss branches
                taken, target = _do_predict_for_predecode(
                    tid, req.updatepd_inst_pc, req.updatepd_branch_type
                )
                hist_assigned = True

            # --- Case 5: Non-exit branch (BAC Block Spec Section 2.5 Case 5) ---
            elif not is_exit:
                # Branch within FT but not the predicted exit
                # Predict directly for non-exit branches
                taken, target = _do_predict_for_predecode(
                    tid, req.updatepd_inst_pc, req.updatepd_branch_type
                )
                hist_assigned = True

            return _make_update_pre_decode_resp(
                taken=taken,
                target=target,
                ft_locked=ft_locked,
                hist_assigned=hist_assigned,
            )

        def _do_predict_for_predecode(tid, pc, branch_type):
            """Helper: call predict_req for updatePreDecode cases.

            Returns (taken, target) tuple.
            """
            pred_req = BPUPredictReq(
                bpu_predict_req_valid=True,
                bpu_predict_pc=pc,
                bpu_predict_tid=tid,
            )
            pred_resp = s.bpu_predict_req(pred_req)
            if pred_resp is not None and pred_resp.bpu_predict_resp_valid:
                return (
                    pred_resp.bpu_predict_taken,
                    pred_resp.bpu_predict_target,
                )
            return False, 0

        s._update_pre_decode = _update_pre_decode
        s._do_predict_for_predecode = _do_predict_for_predecode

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

        # --- get_last_valid_bb_idx() — read the last valid placeholder bb_idx ---
        def _get_last_valid_bb_idx_method(tid):
            """Return the last valid bb_idx allocated by a type=2 placeholder squash.

            Spec reference: BAC Block Spec §2.1 (_last_valid_bb_idx[tid]).
            Read by Decode to patch the BTB-miss branch's dr-entry bb_idx.
            Reads the COMMITTED state (set by up_tick last cycle) so Decode
            sees the previous cycle's placeholder — which for a loop branch is
            the placeholder allocated for the SAME branch PC.
            """
            return s._state_last_valid_bb_idx[tid]

        s.get_last_valid_bb_idx = CalleeIfcCL(
            method=_get_last_valid_bb_idx_method, rdy=lambda: True
        )

        # ===================================================================
        # External CalleeIfcCL interfaces (Checklist Item 4)
        # Wired to actual methods AFTER method definitions.
        # ===================================================================

        # Tick request interface (BAC Block Spec Section 2.1) — buffers tick_req for @update_once up_tick
        def _receive_tick_req(req):
            """Buffer tick request for @update_once processing.

            The caller provides a single BACBackwardCtrlBus covering all threads.
            Stored for up_tick() to process during sim_tick().
            """
            for tid in range(s._cfg_num_threads):
                s._pending_tick_req[tid] = req

        s.tick_req_ifc = CalleeIfcCL(
            method=_receive_tick_req,
            rdy=lambda: all(
                s._pending_tick_req[tid] is None
                for tid in range(cfg_num_threads)
            ),
            Type=BACBackwardCtrlBus,
        )

        # updatePC combinational interface (BAC Block Spec Section 3.7)
        s.updatepc = CalleeIfcCL(
            method=s.update_pc, rdy=lambda: True, Type=UpdatePCResp
        )

        # updatePreDecode interface (BAC Block Spec Section 2.5)
        s.update_predecode = CalleeIfcCL(
            method=s._update_pre_decode,
            rdy=lambda: True,
            Type=UpdatePreDecodeResp,
        )

        # Fetch -> BAC resteering (BAC Block Spec Section 3.6)
        s.bac_resteer_from_fetch = CalleeIfcCL(
            method=s.bac_resteer,
            rdy=lambda: any(
                s._pending_bac_resteer[tid] is None
                for tid in range(cfg_num_threads)
            ),
            Type=BACToFetchResteerResp,
        )

        # deactivate_thread interface (BAC Block Spec Section 7.10)
        s.deactivate_thread_ifc = CalleeIfcCL(
            method=s.deactivate_thread,
            rdy=lambda: any(
                not s._pending_deactivate_thread[tid]
                for tid in range(cfg_num_threads)
            ),
        )

        # ===================================================================
        # @update_ff — Next-state commit
        # ===================================================================
# VAND-PAIR-BEGIN
        @update_once
        def up_vand_pair_check():
            if s.reset:
                return
            hb = getattr(s.bpu, "hist_buf", None)
            cp = getattr(getattr(s.bpu, "cpred", None), "chkpt", None)
            if hb is None or cp is None:
                return
            hout = getattr(hb, "_pair_out", None)
            cout = getattr(cp, "_pair_out", None)
            if hout is None or cout is None or hout[0] is None or cout[0] is None:
                return
            hcalls, hcyc = hout[0]
            ccalls, ccyc = cout[0]
            if hcyc != ccyc:
                print("VANDPAIR-MISMATCH cyc-skew h=%d c=%d" % (hcyc, ccyc), flush=True)
                return
            hd = {}
            for _pt, _pk, _ptid, _pa in hcalls:  # cl_check: allow=R23 diag-only, env-gated PYO3_VAND_PAIR, off by default
                hd.setdefault((_pk, _ptid), []).append(_pa)  # cl_check: allow=R24 diag-only, env-gated PYO3_VAND_PAIR, off by default
            cd = {}
            for _pt, _pk, _ptid, _pa in ccalls:  # cl_check: allow=R23 diag-only, env-gated PYO3_VAND_PAIR, off by default
                cd.setdefault((_pk, _ptid), []).append(_pa)  # cl_check: allow=R24 diag-only, env-gated PYO3_VAND_PAIR, off by default
            for _key in sorted(set(hd) | set(cd)):  # cl_check: allow=R23 diag-only, env-gated PYO3_VAND_PAIR, off by default
                kind = _key[0]
                tid = _key[1]
                ha = hd.get(_key, [])
                ca = cd.get(_key, [])
                if kind == "squash":
                    if len(ca) < len(ha) or len(ca) > len(ha) + 1:
                        print("VANDPAIR-MISMATCH cyc=%d kind=%s tid=%d hist=%d%s chk=%d%s" % (hcyc, kind, tid, len(ha), ha, len(ca), ca), flush=True)
                    elif len(ca) == len(ha) + 1 and s._vand_pair_state[1] < 8:
                        s._vand_pair_state[1] += 1
                        print("VANDPAIR-SOLO cyc=%d hist=%d%s chk=%d%s" % (hcyc, len(ha), ha, len(ca), ca), flush=True)
                elif len(ha) != len(ca):
                    print("VANDPAIR-MISMATCH cyc=%d kind=%s tid=%d hist=%d%s chk=%d%s" % (hcyc, kind, tid, len(ha), ha, len(ca), ca), flush=True)
            _sqm = 0
            for _key in sorted(set(hd) | set(cd)):  # cl_check: allow=R23 diag-only, env-gated PYO3_VAND_PAIR, off by default
                if _key[0] == "squash" and len(hd.get(_key, [])) != len(cd.get(_key, [])):
                    _sqm += 1
            if _sqm > 0 and s._vand_pair_state[0] < 12:
                s._vand_pair_state[0] += 1
                hseq = []
                cur = hb.head(0)
                for _ in range(64):
                    if cur == hb.INVALID or cur < 0:
                        break
                    he = hb.get_by_index(cur)
                    if he is None:
                        break
                    hseq.append(he.get("condBbIdx", -1))  # cl_check: allow=R24 diag-only, env-gated PYO3_VAND_PAIR, off by default
                    cur = hb.next_ptr(cur)
                cseq = []
                cur = cp.head(0)
                for _ in range(64):
                    if cur == cp.INVALID or cur < 0:
                        break
                    cseq.append(cur)  # cl_check: allow=R24 diag-only, env-gated PYO3_VAND_PAIR, off by default
                    cur = cp.next_ptr(cur)
                if hseq != cseq:
                    print("VANDPAIR-ALIGN-MISMATCH cyc=%d rows=%s cks=%s" % (hcyc, hseq, cseq), flush=True)
                else:
                    print("VANDPAIR-ALIGN-OK cyc=%d n=%d" % (hcyc, len(hseq)), flush=True)
# VAND-PAIR-END
        @update_ff
        def up_bac():
            if s.reset:
                # Reset all per-thread state (whole-array matching construct initial)
                s._state_reg_bacPC = [s._cfg_initial_pc] * cfg_num_threads
                s._next_bacPC = [s._cfg_initial_pc] * cfg_num_threads
                s._state_reg_bacStatus = [0] * cfg_num_threads
                s._next_bacStatus = [0] * cfg_num_threads
                s._state_reg_pending_resteer_ack = [False] * cfg_num_threads
                s._next_pending_resteer_ack = [False] * cfg_num_threads
                s._state_reg_resteer_ack_output = [False] * cfg_num_threads
                s._next_resteer_ack_output = [False] * cfg_num_threads
                s._pending_tick_req = [None] * cfg_num_threads
                s._pending_bac_resteer = [None] * cfg_num_threads
                s._pending_deactivate_thread = [False] * cfg_num_threads
                s._next_tick_resp = [None] * cfg_num_threads
                s._state_last_valid_bb_idx = [-1] * cfg_num_threads
                s._next_last_valid_bb_idx = [-1] * cfg_num_threads
                s._pending_placeholder_squash = [None] * cfg_num_threads
            else:
                # Commit: copy _next_* to _state_reg_*
                for tid in range(s._cfg_num_threads):
                    s._state_reg_bacPC[tid] = s._next_bacPC[tid]
                    s._state_reg_bacStatus[tid] = s._next_bacStatus[tid]
                    s._state_reg_pending_resteer_ack[tid] = (
                        s._next_pending_resteer_ack[tid]
                    )
                    s._state_reg_resteer_ack_output[tid] = (
                        s._next_resteer_ack_output[tid]
                    )
                    s._state_last_valid_bb_idx[tid] = (
                        s._next_last_valid_bb_idx[tid]
                    )

        # Expose update blocks for mock sim_tick/sim_reset
        s.up_tick = up_tick
        s.up_bac = up_bac

        # PendingVarCheckPass: missing constraint
        # CalleeIfcCL methods that buffer pending_ requests must run before
        # the up_tick @update_once block consumes them.
        s.add_constraints(
            M(s.tick_req_ifc) < U(up_tick),
            M(s.tick_req_ifc.rdy) < U(up_tick),
            M(s.deactivate_thread_ifc) < U(up_tick),
            M(s.deactivate_thread_ifc.rdy) < U(up_tick),
            M(s.bac_resteer_from_fetch) < U(up_tick),
            M(s.bac_resteer_from_fetch.rdy) < U(up_tick),
        )
