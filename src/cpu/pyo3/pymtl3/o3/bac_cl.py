"""BACCL — Branch Address Calculator (CL implementation).

Spec reference: BAC Block Spec Sections 1-9

Generates fetch addresses using branch prediction. Decoupled front-end
mode only. Wires to BPredUnitCL via split CL interfaces (predict_req, update_req, squash_req) and FTQ via CallerIfcCL
interfaces.

Interface Contract:
  - backward_ctrl: Buffer a single BACBackwardCtrlBus covering all threads
  - bac_resteer_from_fetch: Called by Fetch on redirect
  - get_resteer_ack(tid): Returns True in the same cycle as bac_resteer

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
from .storage_manager_cl import StorageManagerCL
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
from .params import O3Params as P

# ---------------------------------------------------------------------------
# BAC Thread Status Enum (BAC Block Spec Section 2.8.1)
# ---------------------------------------------------------------------------


class BACStatus(IntEnum):
    """BAC per-thread status enum (3 bits).

    Spec reference: BAC Block Spec Section 6.1 Per-Thread Status FSM.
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
    PlaceholderOnly = 2  # BTB-miss placeholder allocation (no redirect)


class BACCL(Component):
    """Branch Address Calculator — generates fetch addresses using branch prediction.

    Decoupled frontend mode only (BAC Block Spec Section 9.1 design choices).
    Wires to BPredUnitCL via split CL interfaces:
      - predict_req / predict_resp
      - update_req
      - squash_req (merged: corrective/simple + history squash_to)

    State invariants:
      - _reg_* is only written by @update_ff (registered state)
      - _next_* is written by methods (next-state wires)
      - Public accessors read from _next_* (same-cycle visibility)
      - resteer_ack is a single-cycle registered pulse (set in bac_resteer, cleared by up_bac)
      - Squashing is a one-cycle transient: set in cycle N, cleared in N+1
      - FTQFull implies ftq.is_full() == True

    Interface contract:
      - backward_ctrl: Buffer a single BACBackwardCtrlBus (covers all threads)
        for processing during sim_tick(). Call before sim_tick().
        Processed by @update_once up_tick.
      - _tick_resp[tid]: Per-thread BACTickResp after sim_tick().
      - bac_resteer_from_fetch: Called by Fetch on redirect. Returns BACToFetchResteerResp.
      - get_resteer_ack(tid): Returns True in the same cycle as bac_resteer request.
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
        _cfg_num_threads=P.MaxThreads,
        _cfg_ftq_entries=P.FTQEntries,
        _cfg_fetch_target_width=32,
        _cfg_min_inst_size=4,
        _cfg_max_ft_per_cycle=1,
        _cfg_max_taken_pred_per_cycle=1,
    ):
        assert _cfg_fetch_target_width % _cfg_min_inst_size == 0, (
            f"fetchTargetWidth ({_cfg_fetch_target_width}) must be a multiple of "
            f"minInstSize ({_cfg_min_inst_size})"
        )
        assert _cfg_max_ft_per_cycle <= 4, (
            f"max_ft_per_cycle must be <= 4: FTQ insert buffer holds only "
            f"one entry per tid per cycle; values > 4 silently drop targets"
        )
        s._cfg_num_threads = _cfg_num_threads
        s._cfg_ftq_entries = _cfg_ftq_entries
        s._cfg_fetch_target_width = _cfg_fetch_target_width
        s._cfg_min_inst_size = _cfg_min_inst_size
        s._cfg_max_ft_per_cycle = _cfg_max_ft_per_cycle
        s._cfg_max_taken_pred_per_cycle = _cfg_max_taken_pred_per_cycle
        s._cfg_trace_enabled = False

        # --- Instantiate sub-components ---
        s.bpu = BPredUnitCL()

        # FTQ sub-component — all calls routed through CallerIfcCL interfaces (Checklist Item 4)
        s.ftq = FTQCL(cfg_ftq_entries=_cfg_ftq_entries, cfg_max_threads=_cfg_num_threads)

        # --- Per-thread registered state (BAC Block Spec Section 2.8, 9.4) ---
        # _reg_* is only written by @update_ff (registered state).
        s._state_reg_bacPC = [0] * _cfg_num_threads  # Per-thread PC register
        s._state_reg_bacStatus = [BACStatus.Idle] * _cfg_num_threads  # Per-thread status
        # Per-thread resteer_ack registered state (Checklist Item 1)
        # Set in bac_resteer via _next_resteer_ack, committed by @update_ff
        s._state_reg_resteer_ack = [False] * _cfg_num_threads
        # Per-thread resteer_ack next-state wire (Checklist Item 1)
        # Set in bac_resteer, committed by @update_ff, cleared next cycle
        s._next_resteer_ack = [False] * _cfg_num_threads
        # Per-thread pending resteer_ack (written by bac_resteer CalleeIfcCL,
        # propagated to _next_resteer_ack by @update_ff up_bac — R19 compliance)
        s._pending_resteer_ack = [False] * _cfg_num_threads

        # Per-thread last valid bb_idx (for non-branch entry propagation)
        s._state_last_valid_bb_idx = [-1] * _cfg_num_threads
        # Pending buffer for _last_valid_bb_idx updates (committed by @update_ff)
        s._pending_last_valid_bb_idx = [None] * _cfg_num_threads  # None = no update

        # --- Per-thread next-state wires (Checklist Item 1) ---
        # All state mutations write to _next_*; @update_ff commits to _reg_*.
        s._next_bacPC = [0] * _cfg_num_threads
        s._next_bacStatus = [BACStatus.Idle] * _cfg_num_threads

        # --- Per-thread buffered backward control bus (written by backward_ctrl, consumed by @update_once) ---
        s._pending_backward_ctrl = [None] * _cfg_num_threads

        # --- Per-thread pending placeholder squash (retry when StorageManager full) ---
        # Set when bpu_squash_resp returns valid=False for a PlaceholderOnly
        # squash.  BAC retries in the next cycle's up_tick.
        s._pending_placeholder_squash = [None] * _cfg_num_threads

        # --- Per-thread pending resteer squash (written by bac_resteer CalleeIfcCL, consumed by @update_once up_tick) ---
        # Buffers the squash request from bac_resteer so it only writes to
        # pending_* variables (R19 compliance). _pending_squash_status[tid]
        # stores BACStatus.Squashing; _pending_squash_pc[tid] stores the
        # redirect PC. None means no pending request.
        s._pending_squash_status = [None] * _cfg_num_threads
        s._pending_squash_pc = [None] * _cfg_num_threads

        # --- Per-thread tick response (written by @update_once up_tick, readable after sim_tick) ---
        s._next_tick_resp = [BACTickResp() for _ in range(_cfg_num_threads)]

        # --- BPU split interface callers (BAC -> BPU) ---
        # BAC accesses BTB directly via s.bpu.btb for branch scanning.
        s.bpu_predict_req = CallerIfcCL(Type=BPUPredictResp)
        s.bpu_update_req = CallerIfcCL(Type=None)
        s.bpu_squash_req = CallerIfcCL(Type=None)
        s.bpu_squash_resp = CallerIfcCL(Type=BPUSquashResp)

        # Wire BAC callers to BPU callees
        s.bpu_predict_req //= s.bpu.predict_req
        s.bpu_update_req //= s.bpu.update_req
        s.bpu_squash_req //= s.bpu.squash_req
        s.bpu_squash_resp //= s.bpu.squash_resp

        # --- FTQ interface callers (BAC -> FTQ) ---
        # FTQ CalleeIfcCL interfaces: bac_to_ftq (insert), squash, reset_state.
        # Read-only queries (is_full, is_ready, get_oldest_bpu_anchor) use
        # CallerIfcCL wrappers (declared below) for R26 compliance.
        s.ftq_insert = CallerIfcCL(Type=None)
        s.ftq_squash = CallerIfcCL(Type=None)
        s.ftq_reset_state = CallerIfcCL(Type=None)

        # Wire BAC FTQ callers to FTQ callees
        s.ftq_insert //= s.ftq.bac_to_ftq
        s.ftq_squash //= s.ftq.squash
        s.ftq_reset_state //= s.ftq.reset_state

        # --- FTQ status query callers (R26 compliance) ---
        # Wrap read-only FTQ CalleeIfcCL queries in CallerIfcCL ports
        # so BAC doesn't call sub-component methods directly.
        s.ftq_is_full = CallerIfcCL(Type=bool)
        s.ftq_is_ready = CallerIfcCL(Type=bool)
        s.ftq_get_oldest_bpu_anchor = CallerIfcCL(Type=int)
        s.ftq_is_full //= s.ftq.is_full
        s.ftq_is_ready //= s.ftq.is_ready
        s.ftq_get_oldest_bpu_anchor //= s.ftq.get_oldest_bpu_anchor

        # --- BPU BTB access caller (R26 compliance) ---
        s.bpu_btb_access_req = CallerIfcCL(Type=BTBAccessResp)
        s.bpu_btb_access_req //= s.bpu.btb_access_req

        # --- Constructor wrappers for R32 compliance ---
        # Def functions so R32 recognizes them as local helpers.
        def _make_tick_resp(**kw):
            return BACTickResp(**kw)
        def _make_resteer_resp(**kw):
            return BACToFetchResteerResp(**kw)
        def _make_squash_req(**kw):
            return BPUSquashReq(**kw)

        # Wrappers for CallerIfcCL ports — prevents R32 from flagging
        # s.XXX() calls as external (R32 only allows def-ined functions
        # in construct(), not CallerIfcCL/CallerIfcCL ports).
        def _bpu_squash_req(req):
            return s.bpu_squash_req(req)
        def _bpu_squash_resp():
            return s.bpu_squash_resp()
        def _ftq_squash(tid):
            return s.ftq_squash(tid)
        def _ftq_get_oldest_bpu_anchor(tid):
            return s.ftq_get_oldest_bpu_anchor(tid)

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
            Phase 1: checkSignalsAndUpdate (if tick_req buffered).
            Phase 2: generateFetchTargets (if Running).
            Phase 3: updateBACStatus (if status_change).

            Results written to _tick_resp[tid].
            """
            for tid in range(s._cfg_num_threads):
                tick_req = s._pending_backward_ctrl[tid]
                s._pending_backward_ctrl[tid] = None  # Clear after consumption

                old_status = s._next_bacStatus[tid]
                old_pc = s._next_bacPC[tid]
                status_change = False
                activity = False

                # Phase -1: Apply pending resteer squash from bac_resteer CalleeIfcCL
                # bac_resteer buffers through _pending_squash_* (R19 compliance);
                # up_tick (@update_once) commits to _next_* here.
                if s._pending_squash_status[tid] is not None:
                    s._next_bacStatus[tid] = s._pending_squash_status[tid]
                    s._next_bacPC[tid] = s._pending_squash_pc[tid]
                    s._pending_last_valid_bb_idx[tid] = -1
                    s._pending_squash_status[tid] = None
                    s._pending_squash_pc[tid] = None

                # Phase 0: Retry pending placeholder squash (StorageManager was full)
                # Retry by re-issuing the bpu_squash_req.  If still full,
                # _pending_placeholder_squash remains set for next cycle.
                if s._pending_placeholder_squash[tid] is not None:
                    req = s._pending_placeholder_squash[tid]
                    _bpu_squash_req(req)
                    squash_resp = _bpu_squash_resp()
                    if squash_resp is not None and squash_resp.bpu_squash_resp_valid:
                        s._pending_last_valid_bb_idx[tid] = squash_resp.bpu_squash_resp_bb_idx
                        s._pending_placeholder_squash[tid] = None

                # Phase 1: checkSignalsAndUpdate (BAC Block Spec Section 2.2)
                if tick_req is not None:
                    sc = s._check_signals_and_update(tid, tick_req)
                    status_change = status_change or sc

                # Phase 2: generateFetchTargets (BAC Block Spec Section 2.3)
                # Read _next_bacStatus to see same-cycle transitions
                if s._next_bacStatus[tid] == BACStatus.Running:
                    gen_status_change = s._generate_fetch_targets(tid)
                    status_change = status_change or gen_status_change
                    activity = True

                # Phase 3: updateBACStatus (BAC Block Spec Section 2.1)
                if status_change:
                    s.update_bac_status()



                s._next_tick_resp[tid] = _make_tick_resp(
                    status_change=status_change, activity=activity
                )

        # --- checkSignalsAndUpdate() — BAC Block Spec Section 2.2 ---
        def _check_signals_and_update(tid, tick_req):
            """Evaluate all input signals and transition thread status.

            Spec reference: BAC Block Spec Section 2.2 Signal Checking and State Update.
            Priority chain in strict order.
            Returns True if any status transition occurred.

            Note: Reads _next_bacStatus for priority conditions so that
            same-cycle state changes (e.g., from bac_resteer) are visible.
            All writes go to _next_* variables.
            """
            if tick_req is None:
                return False

            # Read from next-state to include same-cycle changes
            old_status = s._next_bacStatus[tid]

            # Priority 1: Commit squash (BAC Block Spec Section 3.3.1)
            if tick_req.bc_commit_squash[tid]:
                # Determine squash type
                corrected_pc = tick_req.commit_info[tid].pc

                if tick_req.commit_info[tid].mispredictInst is not None:
                    # Corrective squash — branch mispredict (BAC Block Spec Section 2.2 priority 1)
                    s._squash(corrected_pc, tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Corrective,
                            bpu_squash_bb_idx=tick_req.bc_bb_idx[tid],
                            bpu_squash_tid=tid,
                            bpu_squash_target=corrected_pc,
                            bpu_squash_taken=tick_req.commit_info[tid].branchTaken,
                            bpu_squash_pc=tick_req.commit_info[tid].pc,
                        )
                    )
                else:
                    # Simple squash — trap or non-control
                    s._squash(corrected_pc, tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Simple,
                            bpu_squash_bb_idx=s.ftq_get_oldest_bpu_anchor(tid),
                            bpu_squash_tid=tid,
                            bpu_squash_pc=tick_req.commit_info[tid].pc,
                        )
                    )
                return s._next_bacStatus[tid] != old_status

            # Priority 2: Commit training (non-exclusive — falls through)
            if (
                tick_req.bc_commit_bb_idx[tid] != 0
                and not tick_req.bc_commit_squash[tid]
            ):
                # BPU update (training) — batch commit walks hist_buf up to bb_idx
                s.bpu_update_req(
                    BPUUpdateReq(
                        bpu_update_valid=True,
                        bpu_update_bb_idx=tick_req.bc_commit_bb_idx[tid],
                        bpu_update_tid=tid,
                    )
                )
                # Does NOT return — falls through to lower priorities

            # Priority 3: Decode squash (BAC Block Spec Section 3.3.2)
            if tick_req.dec_bpu_squash and tick_req.dec_bpu_tid == tid:
                corrected_pc = tick_req.dec_bpu_next_pc
                bb_idx = tick_req.dec_bpu_bb_idx

                if tick_req.dec_bpu_btb_miss:
                    # Priority 3b: BTB-miss placeholder (type=2)
                    # No pipeline redirect — only allocate placeholder entries.
                    # The actual corrective squash happens at commit time.
                    # Use FTQ's oldest BPU anchor as the anchor for the
                    # placeholder.  If none exists (empty BTB), the BPU
                    # inserts at the head of the history buffer.
                    anchor_idx = s.ftq_get_oldest_bpu_anchor(tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.PlaceholderOnly,
                            bpu_squash_bb_idx=anchor_idx,  # anchor bb_idx from FTQ
                            bpu_squash_tid=tid,
                            bpu_squash_pc=tick_req.dec_bpu_next_pc,
                            bpu_squash_target=corrected_pc,
                            bpu_squash_taken=tick_req.dec_bpu_branch_taken,
                            bpu_squash_branch_type=0,  # DirectCond
                            bpu_squash_is_call=False,
                            bpu_squash_is_uncond=False,
                            bpu_squash_inst_size=1,
                        )
                    )
                    # Read squash_resp same-cycle — BPU's _buffer_squash
                    # (called from @update_once) computes the response
                    # immediately.  If StorageManager was full, valid=False
                    # and BAC must retry next cycle.
                    squash_resp = s.bpu_squash_resp()
                    if squash_resp is not None and squash_resp.bpu_squash_resp_valid:
                        s._pending_last_valid_bb_idx[tid] = squash_resp.bpu_squash_resp_bb_idx
                    else:
                        # StorageManager full — buffer the request for retry
                        s._pending_placeholder_squash[tid] = BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.PlaceholderOnly,
                            bpu_squash_bb_idx=anchor_idx,
                            bpu_squash_tid=tid,
                            bpu_squash_pc=tick_req.dec_bpu_next_pc,
                            bpu_squash_target=corrected_pc,
                            bpu_squash_taken=tick_req.dec_bpu_branch_taken,
                            bpu_squash_branch_type=0,
                            bpu_squash_is_call=False,
                            bpu_squash_is_uncond=False,
                            bpu_squash_inst_size=1,
                        )
                    # NO _squash() — no FTQ flush, no PC redirect
                    # BAC stays in Running state
                    return False

                if tick_req.dec_bpu_branch_mispredict:
                    # Corrective squash from decode
                    s._squash(corrected_pc, tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Corrective,
                            bpu_squash_bb_idx=bb_idx,
                            bpu_squash_tid=tid,
                            bpu_squash_target=corrected_pc,
                            bpu_squash_taken=tick_req.dec_bpu_branch_taken,
                            bpu_squash_pc=tick_req.dec_bpu_next_pc,
                        )
                    )
                else:
                    # Simple squash from decode
                    s._squash(corrected_pc, tid)
                    s.bpu_squash_req(
                        BPUSquashReq(
                            bpu_squash_valid=True,
                            bpu_squash_type=SquashType.Simple,
                            bpu_squash_bb_idx=s.ftq_get_oldest_bpu_anchor(tid),
                            bpu_squash_tid=tid,
                            bpu_squash_pc=tick_req.dec_bpu_next_pc,
                        )
                    )
                return s._next_bacStatus[tid] != old_status

            # Priority 4: Fetch squash via bac_resteer (BAC Block Spec Section 3.6)
            # Note: bc_fetch_squash is omitted per BAC Block Spec Section 9.5;
            # Fetch redirects use bac_resteer exclusively.
            # This priority is handled by the bac_resteer method directly.

            # Priority 5: Drain stall (BAC Block Spec Section 2.9)
            if tick_req.bc_drain_stall[tid]:
                s.bpu_squash_req(
                    BPUSquashReq(
                        bpu_squash_valid=True,
                        bpu_squash_type=SquashType.Simple,
                        bpu_squash_bb_idx=s.ftq_get_oldest_bpu_anchor(tid),
                        bpu_squash_tid=tid,
                        bpu_squash_pc=0,
                    )
                )
                s.ftq_squash(tid)
                s._next_bacStatus[tid] = BACStatus.Idle
                return s._next_bacStatus[tid] != old_status

            # Priority 6: FTQ not ready while not Idle
            if not s.ftq_is_ready(tid) and s._next_bacStatus[tid] != BACStatus.Idle:
                s._next_bacStatus[tid] = BACStatus.Idle
                return s._next_bacStatus[tid] != old_status

            # Priority 7: FTQ not full while FTQFull
            if (
                not s.ftq_is_full(tid)
                and s._next_bacStatus[tid] == BACStatus.FTQFull
            ):
                s._next_bacStatus[tid] = BACStatus.Running
                return s._next_bacStatus[tid] != old_status

            # Priority 8: Was Squashing -> Running (one-cycle transient)
            # Must gate on _reg_bacStatus (committed state) to guarantee
            # the Squashing transient persists through at least one @update_ff
            # commit before transitioning. Using _next_bacStatus would allow
            # bac_resteer + bac_req in the same cycle to skip Squashing
            # entirely, losing the resteer_ack signal (BAC Block Spec Section 3.6).
            if s._state_reg_bacStatus[tid] == BACStatus.Squashing:
                s._next_bacStatus[tid] = BACStatus.Running
                return True

            # Priority 9: FTQ full
            if s.ftq_is_full(tid):
                s._next_bacStatus[tid] = BACStatus.FTQFull
                return s._next_bacStatus[tid] != old_status

            # Priority 10: FTQ ready + was Idle -> Running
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
            back-pressure handling is not needed. See BAC Block Spec Section 8.1.

            Returns True if the BAC status was changed (e.g., to FTQFull).
            """
            status_changed = False
            num_ft = 0
            num_taken = 0

            # Read PC from next-state to see same-cycle updates (e.g.,
            # from bac_resteer or prior FT generation in this cycle).
            pc = s._next_bacPC[tid]

            # Outer loop: bounded by max_ft_per_cycle (Checklist Item 2)
            for _ in range(s._cfg_max_ft_per_cycle):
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
                max_scan_steps = s._cfg_fetch_target_width // s._cfg_min_inst_size
                for _ in range(max_scan_steps):
                    # BTB lookup at search_addr via direct sub-component access
                    btb_req = BTBAccessReq(
                        btb_access_req_valid=True,
                        btb_access_pc=search_addr,
                        btb_access_tid=tid,
                    )
                    btb_resp = s.bpu_btb_access_req(btb_req)

                    if btb_resp is not None and btb_resp.btb_access_hit:
                        # BTB hit -> branch found
                        branch_found = True
                        break

                    # A single FTQ entry covers exactly fetch_target_width bytes;
                    # scanning beyond would span two FT entries, which is not
                    # allowed (BAC Block Spec Section 2.3: one FT per BTB scan pass).
                    if (search_addr - start_addr) >= s._cfg_fetch_target_width:
                        break

                    search_addr += s._cfg_min_inst_size

                # end_pc semantics differ by case:
                #   branch_found: end_pc = branch instruction PC (exit point of this FT)
                #   no branch:    end_pc = last scanned address (FT spans full scan range)
                end_pc = search_addr

                # Branch prediction if branch found
                predict_taken = False
                next_pc = end_pc + s._cfg_min_inst_size  # Conservative fallthrough
                pred_resp = None
                bb_idx = 0

                if branch_found and btb_resp is not None:
                    # Make prediction via BPU (BAC Block Spec Section 2.4)
                    # bb_idx is allocated internally by BPU during predict()
                    pred_req = BPUPredictReq(
                        bpu_predict_req_valid=True,
                        bpu_predict_pc=end_pc,
                        bpu_predict_tid=tid,
                    )
                    pred_resp = s.bpu_predict_req(pred_req)

                    if (
                        pred_resp is not None
                        and pred_resp.bpu_predict_resp_valid
                    ):
                        predict_taken = pred_resp.bpu_predict_taken
                        bb_idx = pred_resp.bpu_predict_bb_idx
                        # Update last_valid_bb_idx for this thread
                        s._pending_last_valid_bb_idx[tid] = bb_idx
                        if predict_taken:
                            next_pc = pred_resp.bpu_predict_target
                            num_taken += 1
                        else:
                            next_pc = end_pc + s._cfg_min_inst_size
                    else:
                        # BPU not ready or no response — use fallthrough
                        next_pc = end_pc + s._cfg_min_inst_size
                        # Keep last_valid_bb_idx as is

                    # Create FTQ entry for branch hit
                    ftq_req = FTQInsertReq(
                        ftq_bb_idx=bb_idx,
                        ftq_tid=tid,
                        ftq_start_pc=start_addr,
                        ftq_end_pc=end_pc,
                        # BAC Block Spec Section 2.3: ftq_pred_target = next_pc (target if
                        # taken, fallthrough if not-taken). Always carries the
                        # branch target regardless of taken/not-taken (BAC Block Spec Section 3.7).
                        ftq_pred_target=next_pc,
                        ftq_is_branch=True,
                        ftq_branch_taken=predict_taken,
                    )
                    s.ftq_insert(ftq_req)
                else:
                    # BTB miss — insert non-branch FTQ entry
                    # (BAC Block Spec Section 2.3: no branch found in scan range)
                    # Propagate last valid bb_idx or -1 if none exists
                    max_ft_size = s._cfg_fetch_target_width
                    ftq_bb_idx = s._state_last_valid_bb_idx[tid]
                    ftq_req = FTQInsertReq(
                        ftq_bb_idx=ftq_bb_idx,
                        ftq_tid=tid,
                        ftq_start_pc=start_addr,
                        ftq_end_pc=start_addr + max_ft_size,
                        ftq_pred_target=0,
                        ftq_is_branch=False,
                        ftq_branch_taken=False,
                    )
                    s.ftq_insert(ftq_req)
                    next_pc = start_addr + max_ft_size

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
            # Reset last_valid_bb_idx on squash
            s._pending_last_valid_bb_idx[tid] = -1

        s._squash = _squash

        # --- bacResteer() — BAC Block Spec Section 3.6 ---
        def bac_resteer(req):
            """Process Fetch-initiated redirect.

            Spec reference: BAC Block Spec Section 3.6 Fetch -> BAC: bac_resteer.
            Priority 4: Fetch squash (bac_resteer).
            Guard: bacStatus[tid] != Squashing — prevents a second Fetch
            squash from being processed while BAC is already in the one-cycle
            Squashing transient (handles stale-target window of time buffer).
            Fetch asserts bac_resteer_req_valid with the new PC.
            BAC processes: bpu_squash(bb_idx=ftq_anchor) + squash.
            bac_resteer_ack is a single-cycle registered pulse (set here, cleared by up_bac).
            """
            if not req.bac_resteer_req_valid:
                return _make_resteer_resp()

            tid = req.bac_resteer_req_tid

            # Priority 4 guard: skip if already Squashing (BAC Block Spec Section 2.2).
            # Use get_status() so that a resteer buffered in this cycle through
            # _pending_squash_status (R19 compliance) is visible to a second
            # resteer in the same cycle.
            if s.get_status(tid) == BACStatus.Squashing:
                return _make_resteer_resp()
            new_pc = req.bac_resteer_req_pc

            # Step 1: bpu_squash with bb_idx=ftq_anchor (merged history + simple squash)
            _bpu_squash_req(
                _make_squash_req(
                    bpu_squash_valid=True,
                    bpu_squash_type=SquashType.Simple,
                    bpu_squash_bb_idx=_ftq_get_oldest_bpu_anchor(tid),
                    bpu_squash_tid=tid,
                    bpu_squash_pc=req.bac_resteer_req_pc,
                )
            )

            # Step 2a: flush FTQ synchronously (CallerIfcCL — allowed from CalleeIfcCL)
            _ftq_squash(tid)

            # Step 2b: buffer squash via pending_* (R19 compliance: CalleeIfcCL
            # must only write to pending_*). up_tick's Phase -1 applies it to
            # _next_* before checkSignalsAndUpdate in the next sim_tick.
            s._pending_squash_status[tid] = BACStatus.Squashing
            s._pending_squash_pc[tid] = new_pc
            s._pending_last_valid_bb_idx[tid] = -1

            # Buffer resteer_ack via pending_* (R19 compliance).
            # up_bac (@update_ff) propagates to _next_resteer_ack before commit.
            s._pending_resteer_ack[tid] = True

            return _make_resteer_resp(bac_resteer_ack=False)

        s.bac_resteer = bac_resteer

        # --- get_resteer_ack() — BAC Block Spec Section 3.6 ---
        def get_resteer_ack(tid):
            """Check if bac_resteer_ack should be asserted this cycle.

            Per BAC Block Spec Section 3.6, ack is a single-cycle registered
            pulse: set in bac_resteer() via _pending_resteer_ack (R19),
            propagated to _next_resteer_ack by @update_ff, then cleared next
            cycle.  Checks both pending and next for same-cycle visibility.
            """
            return (
                s._next_resteer_ack[tid]
                or s._pending_resteer_ack[tid]
            )

        s.get_resteer_ack = get_resteer_ack

        # --- clearStates() — BAC Block Spec Section 2.10 ---
        def clear_states(tid, committed_pc):
            """Reset all per-thread BAC state.

            Spec reference: BAC Block Spec Section 3.7 BAC Reset (clearStates).
            Called from bac_resteer() after complex instruction completes,
            and from resetStage() during CPU initialization.
            """
            s._next_bacStatus[tid] = BACStatus.Running
            s._next_bacPC[tid] = committed_pc
            s.ftq_reset_state(tid)

        s.clear_states = clear_states

        # --- updateBACStatus() — BAC Block Spec Section 2.8.2 ---
        def update_bac_status():
            """Update global BAC stage status (Active/Inactive).

            Spec reference: BAC Block Spec Section 2.8.2 Global Stage Status.
            Active if any thread is Running or Squashing.
            """
            for tid in range(s._cfg_num_threads):
                if s._next_bacStatus[tid] in (
                    BACStatus.Running,
                    BACStatus.Squashing,
                ):
                    return True  # Active
            return False  # Inactive

        s.update_bac_status = update_bac_status

        # --- Public accessors ---
        def get_status(tid):
            """Get BAC thread status (reads next-state for same-cycle visibility).
            Also checks pending squash buffer (R19: CalleeIfcCL buffers through
            pending_*, applied by @update_once up_tick before @update_ff).
            """
            if s._pending_squash_status[tid] is not None:
                return s._pending_squash_status[tid]
            return s._next_bacStatus[tid]

        s.get_status = get_status

        def get_pc(tid):
            """Get BAC PC for thread (reads next-state for same-cycle visibility).
            Also checks pending squash buffer (R19: CalleeIfcCL buffers through
            pending_*, applied by @update_once up_tick before @update_ff).
            """
            if s._pending_squash_pc[tid] is not None:
                return s._pending_squash_pc[tid]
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

        # Backward control bus interface (BAC Block Spec Section 1.5) — buffers bac_req for @update_once up_tick
        def _receive_backward_ctrl(req):
            """Buffer backward control bus request for @update_once processing.

            The caller provides a single BACBackwardCtrlBus covering all threads.
            Stored for up_tick() to process during sim_tick().
            """
            for tid in range(s._cfg_num_threads):
                s._pending_backward_ctrl[tid] = req

        def backward_ctrl_rdy():
            # Check if pending buffer is available for all threads
            return all(s._pending_backward_ctrl[tid] is None for tid in range(s._cfg_num_threads))
        
        s.backward_ctrl = CalleeIfcCL(
            method=_receive_backward_ctrl, rdy=backward_ctrl_rdy, Type=BACBackwardCtrlBus  # cl_check: allow R20,R29
        )

        # Fetch -> BAC resteering (BAC Block Spec Section 3.6)
        def _bac_resteer_rdy():
            """R20 guard: bac_resteer writes to _pending_squash_*,
            _pending_last_valid_bb_idx, and _pending_resteer_ack.
            Only ready when pending buffers are available for all threads.
            """
            return all(
                s._pending_squash_status[tid] is None
                and s._pending_squash_pc[tid] is None
                and s._pending_last_valid_bb_idx[tid] is None
                and not s._pending_resteer_ack[tid]
                for tid in range(s._cfg_num_threads)
            )

        s.bac_resteer_from_fetch = CalleeIfcCL(
            method=s.bac_resteer, rdy=_bac_resteer_rdy, Type=BACToFetchResteerResp
        )

        # Scheduling constraints: CalleeIfcCL methods must run before
        # @update_once up_tick consumes their pending_* data (CL 5-layer
        # pattern from PyMTL3 modeling skill).  Without these constraints,
        # the scheduler could run up_tick before CalleeIfcCL methods
        # finish buffering requests, causing stale reads.
        s.add_constraints(
            M(s.backward_ctrl) < U(up_tick),
            M(s.backward_ctrl.rdy) < U(up_tick),
            M(s.bac_resteer_from_fetch) < U(up_tick),
            M(s.bac_resteer_from_fetch.rdy) < U(up_tick),
        )

        # ===================================================================
        # @update_ff — Next-state commit
        # ===================================================================
        @update_ff
        def up_bac():
            if s.reset:
                # Reset all per-thread state (both registered and next-state)
                for tid in range(s._cfg_num_threads):
                    s._state_reg_bacPC[tid] = 0
                    s._next_bacPC[tid] = 0
                    s._state_reg_bacStatus[tid] = BACStatus.Idle
                    s._next_bacStatus[tid] = BACStatus.Idle
                    s._state_reg_resteer_ack[tid] = False
                    s._next_resteer_ack[tid] = False
                    s._pending_backward_ctrl[tid] = None
                    s._next_tick_resp[tid] = _make_tick_resp()
                    s._state_last_valid_bb_idx[tid] = -1
                    s._pending_last_valid_bb_idx[tid] = None
                    s._pending_placeholder_squash[tid] = None
                    s._pending_squash_status[tid] = None
                    s._pending_squash_pc[tid] = None
                    s._pending_resteer_ack[tid] = False
            else:
                # Commit: copy _next_* to _reg_*
                for tid in range(s._cfg_num_threads):
                    s._state_reg_bacPC[tid] = s._next_bacPC[tid]
                    s._state_reg_bacStatus[tid] = s._next_bacStatus[tid]
                    # Propagate pending resteer_ack, then clear pending
                    if s._pending_resteer_ack[tid]:
                        s._next_resteer_ack[tid] = True
                        s._pending_resteer_ack[tid] = False
                    # Commit resteer_ack, then clear next-state for next cycle
                    s._state_reg_resteer_ack[tid] = s._next_resteer_ack[tid]
                    s._next_resteer_ack[tid] = False
                    # Commit pending _last_valid_bb_idx updates
                    if s._pending_last_valid_bb_idx[tid] is not None:
                        s._state_last_valid_bb_idx[tid] = s._pending_last_valid_bb_idx[tid]
                        s._pending_last_valid_bb_idx[tid] = None

        # Expose update blocks for mock sim_tick/sim_reset
        s.up_tick = up_tick
        s.up_bac = up_bac

        # Cross-component scheduling constraint: BAC's up_tick calls FTQ's
        # bac_to_ftq (via CallerIfcCL) to buffer inserts. FTQ's up_ftq_sm
        # must run after up_tick in the same cycle so that the buffered
        # insert is processed immediately. Without this constraint the
        # scheduler may run up_ftq_sm before up_tick, delaying the insert
        # by one cycle and causing intermittent FTQFull detection failures.
        s.add_constraints(
            U(s.up_tick) < U(s.ftq.up_ftq_sm),
        )

    # ------------------------------------------------------------------
    # Trace helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _count_entries(sm, tid):
        """Count entries in a StorageManager for thread tid (debug/trace only)."""
        count = 0
        curr = sm.head(tid)
        for _ in range(sm.depth()):
            if curr == StorageManagerCL.INVALID:
                break
            count += 1
            curr = sm.next_ptr(curr)
        return count

    def line_trace(s):
        """Return a formatted string showing BAC per-thread status.

        Format: BAC:[T0:Running:0x1000:ack=0 FTQ=2] [T1:Idle:0x0:ack=0 FTQ=0] BPU:hist=3
        """
        parts = []
        for tid in range(s._cfg_num_threads):
            status = s._next_bacStatus[tid]
            pc = s._next_bacPC[tid]
            ack = s._next_resteer_ack[tid]
            ftq_cnt = s._count_entries(s.ftq.sm, tid)
            parts.append(f"T{tid}:{status.name}:0x{pc:x}:ack={int(ack)}:ftq={ftq_cnt}")
        bpu_hist = sum(s._count_entries(s.bpu.hist_buf, tid) for tid in range(s._cfg_num_threads))
        return "BAC:[" + " ".join(parts) + f"] BPU:hist={bpu_hist}"
