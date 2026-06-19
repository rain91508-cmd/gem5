"""BPredUnitCL — Branch Predictor Unit orchestrator (CL implementation).

Spec reference: BPredUnit Block Spec Sections 2.3–2.5

Orchestrates BTB, RAS, conditional predictor, and indirect predictor
sub-components to provide a unified branch prediction interface.
"""

from dataclasses import dataclass
from enum import IntEnum

from pymtl3 import *

from .bimodal_cl import BimodalCL
from .btb_cl import BTBCL
from .gshare_cl import GshareCL
from .indirect_pred_cl import SimpleIndirectPredictorCL
from .interfaces.bpu_btb_ifc import (
    BTBAccessReq,
    BTBAccessResp,
    BTBUpdateReq,
)
from .interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredSquashToReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)
from .interfaces.bpu_ipred_ifc import (
    IPredCommitReq,
    IPredCorrectReq,
    IPredLookupReq,
    IPredLookupResp,
    IPredSpecUpdateReq,
    IPredSquashToReq,
)
from .interfaces.bpu_predict_ifc import (
    BPUPredictReq,
    BPUPredictResp,
)
from .interfaces.bpu_ras_ifc import (
    RASCommitReq,
    RASPopReq,
    RASPopResp,
    RASPushReq,
    RASSquashToReq,
)
from .interfaces.bpu_squash_ifc import (
    BPUSquashReq,
    BPUSquashResp,
)
from .interfaces.bpu_update_ifc import BPUUpdateReq
from .ras_cl import RASCL
from .storage_manager_cl import StorageManager
from .tage_cl import TAGECL


# BranchType enum
class BranchType(IntEnum):
    NoBranch = 0
    Return = 1
    CallDirect = 2
    CallIndirect = 3
    DirectCond = 4
    DirectUncond = 5
    IndirectCond = 6
    IndirectUncond = 7


# TargetProvider enum
class TargetProvider(IntEnum):
    NoTarget = 0
    BTB = 1
    RAS = 2
    Indirect = 3


@dataclass
class PredictorHistoryEntry:
    """PredictorHistory entry (BPredUnit Block Spec Section 2.2).

    Bit widths:
      type:       3 bits (BranchType enum 0-7)
      call:       1 bit
      uncond:     1 bit
      mispredict: 1 bit
      condBbIdx:  log2(max_hist_depth) bits
      rasBbIdx:   log2(max_hist_depth) bits
      indBbIdx:   log2(max_hist_depth) bits
      pc:         64 bits (architectural)
      inst_size:  1 bit (0=16-bit, 1=32-bit)
      actuallyTaken: 1 bit
    """
    valid: bool = False
    type: int = 0
    call: bool = False
    uncond: bool = False
    mispredict: bool = False
    condBbIdx: int = -1
    rasBbIdx: int = -1
    indBbIdx: int = -1
    pc: int = 0
    inst_size: int = 1
    actuallyTaken: bool = False


def _make_hist_entry():
    """Factory for a default PredictorHistory entry."""
    return PredictorHistoryEntry()


class BPredUnitCL(Component):
    """Branch Predictor Unit — Cycle-Level orchestrator.

    Parameters
    ----------
    cpred_type : str
        Conditional predictor type: "gshare", "bimodal", or "tage".
    ipred_type : str or None
        Indirect predictor type: None or "simple".
    bpu_latency : int
        Pipeline depth: 1 or 2 cycles.
    btb_entries, btb_ways, btb_tag_bits : int
        BTB configuration.
    ras_depth : int
        RAS depth per thread.
    gshare_ghr_width, gshare_num_counters : int
        Gshare configuration.
    ipred_num_entries, ipred_assoc : int
        Indirect predictor configuration.
    max_hist_depth : int
        Depth of the predictor history StorageManager (linked-list SRAM).
    num_threads : int
        Number of hardware threads.
    requiresBTBHit : bool
        If True, RAS/iPred only activate on BTB hit.
    updateBTBAtSquash : bool
        If True, BTB is updated at squash time; otherwise at commit.
    speculativeHistUpdate : bool
        If True, conditional predictor history is updated speculatively.

    Interface Contract
    ------------------
    - predict_req: combinational; returns BPUPredictResp
    - update_req: buffers update for @update_ff; always rdy
    - squash_req: buffers squash for @update_ff; rdy when no pending squash
    - squash_resp: returns combinational response from _buffer_squash
    - drain_complete_req: returns True when all BPU queues are empty

    State Invariants
    ----------------
    - _reg_* is only written by @update_ff (registered state)
    - _next_* is written by _predict (next-state wires)
    - _pu_req / _ps_req (fixed-size arrays) are consumed by @update_ff
    - _squash_resp is a combinational response wire (not persistent state)
    - _placeholder_preallocated is set in _buffer_squash, consumed in _do_squash_placeholder
    """

    def construct(
        s,
        cpred_type="gshare",
        ipred_type=None,
        bpu_latency=1,
        btb_entries=64,
        btb_ways=4,
        btb_tag_bits=16,
        ras_depth=8,
        gshare_ghr_width=20,
        gshare_num_counters=4096,
        ipred_num_entries=64,
        ipred_assoc=4,
        max_hist_depth=64,
        num_threads=1,
        requiresBTBHit=True,
        updateBTBAtSquash=False,
        speculativeHistUpdate=True,
    ):
        s.cpred_type = cpred_type
        s.ipred_type = ipred_type
        s.bpu_latency = bpu_latency
        s.requiresBTBHit = requiresBTBHit
        s.updateBTBAtSquash = updateBTBAtSquash
        s.speculativeHistUpdate = speculativeHistUpdate
        s.num_threads = num_threads
        s.max_hist_depth = max_hist_depth
        s.inst_shift = 2  # RISC-V

        if max_hist_depth & (max_hist_depth - 1) != 0:
            raise ValueError(
                f"max_hist_depth must be power of 2 for modulo indexing, got {max_hist_depth}"
            )

        # --- Sub-components ---
        s.btb = BTBCL(
            num_entries=btb_entries,
            assoc=btb_ways,
            tag_bits=btb_tag_bits,
            inst_shift=s.inst_shift,
            num_threads=num_threads,
        )

        s.ras = RASCL(
            depth=ras_depth,
            checkpoint_with_addr=True,
            num_threads=num_threads,
            hist_depth=max_hist_depth,
        )

        if cpred_type == "gshare":
            s.cpred = GshareCL(
                ghr_width=gshare_ghr_width,
                num_counters=gshare_num_counters,
                inst_shift=s.inst_shift,
                num_threads=num_threads,
                hist_depth=max_hist_depth,
            )
        elif cpred_type == "bimodal":
            s.cpred = BimodalCL(
                num_entries=gshare_num_counters,
                inst_shift=s.inst_shift,
                num_threads=num_threads,
                hist_depth=max_hist_depth,
            )
        elif cpred_type == "tage":
            s.cpred = TAGECL(
                inst_shift=s.inst_shift,
                num_threads=num_threads,
                hist_depth=max_hist_depth,
            )
        else:
            raise ValueError(f"Unknown cpred_type: {cpred_type}")

        if ipred_type == "simple":
            s.ipred = SimpleIndirectPredictorCL(
                num_entries=ipred_num_entries,
                assoc=ipred_assoc,
                inst_shift=s.inst_shift,
                num_threads=num_threads,
                hist_depth=max_hist_depth,
            )
        else:
            s.ipred = None

        # --- PredictorHistory StorageManager (linked-list SRAM, per-thread head/tail) ---
        # Spec reference: Frontend Block Spec v2.0 Section 2.2
        s.hist_buf = StorageManager(
            depth=max_hist_depth,
            num_threads=num_threads,
            entry_factory=_make_hist_entry,
            max_allocs_per_cycle=8,
            max_inserts_per_cycle=1,
        )

        # --- Buffered operations for @update_ff (fixed-size arrays) ---
        # One slot per thread: at most one update per thread per cycle.
        s._pu_req = [None] * num_threads
        s._pu_count = 0
        s._ps_req = [None] * 2
        s._ps_count = 0

        # --- Update FSM (multi-cycle commit walk) ---
        # Processes one history entry per cycle per thread.
        # Squashes cancel the active walk for the squashed thread.
        s._update_fsm_active = [False] * num_threads
        s._update_fsm_bb_idx = [0] * num_threads

        # --- Squash response (type=2 placeholder returns allocated bb_idx) ---
        s._squash_resp = BPUSquashResp()
        # Flag: set by _buffer_squash when it pre-allocates a placeholder index
        # (type=2).  _do_squash_placeholder checks this flag to skip insert_after.
        s._placeholder_preallocated = False

        # --- Performance counters ---
        s.perf_branches = 0
        s.perf_mispredicts = 0
        s._pending_perf_branches = 0  # buffered for @update_ff

        # --- 2-cycle pipeline registers ---
        # _reg_* is only written by @update_ff (registered state).
        # _next_* is written by _predict (next-state wires).
        s._reg_pipe_occupied = False
        s._reg_pipe_resp = BPUPredictResp()
        s._reg_pipe_stage1 = None
        s._next_pipe_occupied = False
        s._next_pipe_resp = BPUPredictResp()
        s._next_pipe_stage1 = None

        # --- Interface ports ---
        s.predict_req = CalleeIfcCL(
            method=s._predict, rdy=lambda: True, Type=BPUPredictResp
        )
        s.update_req = CalleeIfcCL(
            method=s._buffer_update, rdy=lambda: True, Type=None
        )
        s.squash_req = CalleeIfcCL(
            method=s._buffer_squash, rdy=lambda: s._ps_count < len(s._ps_req), Type=None
        )
        s.squash_resp = CalleeIfcCL(
            method=lambda: s._squash_resp, rdy=lambda: True, Type=BPUSquashResp
        )
        s.drain_complete_req = CalleeIfcCL(
            method=s._drain_complete, rdy=lambda: True, Type=bool
        )

        # BTB access delegation (for BAC's fetch-target scanning)
        # BAC calls this instead of reaching through to s.btb directly.
        def _btb_access_method(req):
            return s.btb.access_req(req)

        s.btb_access_req = CalleeIfcCL(
            method=_btb_access_method, rdy=lambda: True, Type=BTBAccessResp
        )

        # ------------------------------------------------------------------
        # @update_once — commit FSM (runs before @update_ff so StorageManager
        # operations queued here are committed by up_storage_manager in the
        # same cycle).  Fires AFTER combinational methods (predict, squash,
        # update) have buffered their operations, due to the constraints
        # below.
        # ------------------------------------------------------------------

        @update_once
        def up_commit_fsm():
            """Process squashes and commit FSM steps (runs before @update_ff).

            On reset: no-op — reset is handled by up_bpu (@update_ff).
            On normal cycle: process squashes, start FSM walks from pending
            updates, then step each active FSM walk by one entry.

            StorageManager CalleeIfcCL calls made here (release_head,
            squash_to, train_req, etc.) buffer their operations in the
            StorageManager's pending arrays.  The StorageManager's own
            @update_ff (up_storage_manager) fires after this block and
            commits them in the same cycle.
            """
            if s.reset:
                return
            # Process squashes (they may remove entries that updates would commit)
            for i in range(s._ps_count):
                s._do_squash(s._ps_req[i])
                # Cancel active FSM walk for squashed thread
                tid = s._ps_req[i].bpu_squash_tid
                s._update_fsm_active[tid] = False
            s._ps_count = 0

            # Start new FSM walks from pending updates
            for i in range(s._pu_count):
                req = s._pu_req[i]
                if req.bpu_update_valid:
                    tid = req.bpu_update_tid
                    if not s._update_fsm_active[tid]:
                        # Start new walk
                        s._update_fsm_active[tid] = True
                        s._update_fsm_bb_idx[tid] = req.bpu_update_bb_idx
                    else:
                        # Extend ongoing walk to new bb_idx boundary
                        s._update_fsm_bb_idx[tid] = req.bpu_update_bb_idx
            s._pu_count = 0

            # Step each active FSM walk by one entry
            for tid in range(s.num_threads):
                if s._update_fsm_active[tid]:
                    done = s._do_update_step(tid)
                    if done:
                        s._update_fsm_active[tid] = False

        s.up_commit_fsm = up_commit_fsm

        # Constraint: caller @update_once runs after its dependency callee
        # methods complete (squash_req/update_req buffer pending_ requests,
        # hist_buf.alloc stores pending_ alloc data from predict).
        s.add_constraints(
            M(s.squash_req) < U(up_commit_fsm),
            M(s.update_req) < U(up_commit_fsm),
            M(s.hist_buf.alloc) < U(up_commit_fsm),
            M(s.cpred.chkpt.alloc) < U(up_commit_fsm),
        )

        # ------------------------------------------------------------------
        # @update_ff — sequential state updates driven by sim_tick()
        # ------------------------------------------------------------------

        @update_ff
        def up_bpu():
            """Process all buffered @update_ff operations.

            Handles reset, pipeline register commit, and performance counter
            flush.  Squash/update/FSM processing is handled by up_commit_fsm
            (@update_once) which runs before this block.
            """
            if s.reset:
                # hist_buf StorageManager reset is handled by its own
                # @update_ff (up_storage_manager) when s.reset=True.
                # Do NOT call s._do_reset_hist_buf() here — it would
                # buffer a redundant reset that gets processed AFTER
                # pending allocs in _process_pending(), undoing them.

                # Clear all pending buffers
                s._pu_count = 0
                s._ps_count = 0

                # Clear FSM state
                for tid in range(s.num_threads):
                    s._update_fsm_active[tid] = False
                    s._update_fsm_bb_idx[tid] = 0

                # Reset performance counters
                s.perf_branches = 0
                s.perf_mispredicts = 0
                s._pending_perf_branches = 0

                # Reset squash response and placeholder flag
                s._squash_resp = BPUSquashResp()
                s._placeholder_preallocated = False

                # Reset pipeline registers (both _reg_ and _next_)
                s._reg_pipe_occupied = False
                s._reg_pipe_resp = BPUPredictResp()
                s._reg_pipe_stage1 = None
                s._next_pipe_occupied = False
                s._next_pipe_resp = BPUPredictResp()
                s._next_pipe_stage1 = None
            else:
                # Commit next-state pipeline registers
                s._reg_pipe_occupied = s._next_pipe_occupied
                s._reg_pipe_resp = s._next_pipe_resp
                s._reg_pipe_stage1 = s._next_pipe_stage1

                # Advance 2-cycle pipeline if occupied
                if (
                    s.bpu_latency == 2
                    and s._reg_pipe_occupied
                    and s._reg_pipe_stage1 is not None
                ):
                    stg1 = s._reg_pipe_stage1
                    s._next_pipe_resp = s._complete_prediction(
                        stg1["pc"],
                        stg1["tid"],
                        stg1["btb_hit"],
                        stg1["btb_target"],
                        stg1["branch_type"],
                        stg1["is_call"],
                        stg1["is_return"],
                        stg1["is_indirect"],
                        stg1["is_uncond"],
                        stg1["cond_taken"],
                        stg1["cond_bb_idx"],
                        btb_inst_size=stg1["btb_inst_size"],
                    )
                    s._next_pipe_stage1 = None

                # Flush buffered performance counters to state
                s.perf_branches += s._pending_perf_branches
                s._pending_perf_branches = 0

        def _do_reset_hist_buf():
            s.hist_buf.reset_storage()

        s._do_reset_hist_buf = _do_reset_hist_buf

        # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # predict (combinational — @update_once semantics)
    # ------------------------------------------------------------------

    def _predict(s, req):
        """Spec Section 2.3: Predict flow.

        In 1-cycle mode (bpu_latency=1): full prediction pipeline runs
        and returns the result immediately.

        In 2-cycle mode (bpu_latency=2): Stage 1 (BTB + cPred lookup)
        runs immediately and latches into pipeline registers. Stage 2
        (RAS + iPred + target mux) runs in the next cycle via the
        @update_ff block (up_bpu). The initial response has
        resp_valid=False.

        bb_idx is used for BPU-internal tracking (squash, checkpoint access).
        """
        if not req.bpu_predict_req_valid:
            return BPUPredictResp()

        pc = req.bpu_predict_pc
        tid = req.bpu_predict_tid

        # Spec Section 5.2.1: Check history buffer full BEFORE any sub-predictor ops
        if s.hist_buf.is_full():
            return BPUPredictResp(
                bpu_predict_resp_valid=False,
                bpu_hist_full=True,
            )

        # In 2-cycle mode, reject if pipeline is occupied
        if s.bpu_latency == 2 and s._next_pipe_occupied:
            return BPUPredictResp(
                bpu_predict_resp_valid=False,
                bpu_predict_req_ready=False,
            )

        # Spec Section 3.6: Buffer branch counter increment for @update_ff
        s._pending_perf_branches += 1

        # Step 1: BTB lookup
        btb_req = BTBAccessReq(
            btb_access_req_valid=True,
            btb_access_pc=pc,
            btb_access_tid=tid,
        )
        btb_resp = s.btb.access_req(btb_req)

        btb_hit = btb_resp.btb_access_hit
        btb_target = btb_resp.btb_access_target
        branch_type = btb_resp.btb_access_type
        is_call = btb_resp.btb_access_is_call
        is_return = btb_resp.btb_access_is_return
        is_indirect = btb_resp.btb_access_is_indirect
        is_uncond = btb_resp.btb_access_is_uncond

        # Step 2: Conditional predictor lookup (parallel)
        cpred_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=pc,
            cPred_lookup_tid=tid,
        )
        cpred_resp = s.cpred.lookup_req(cpred_req)
        cond_taken = cpred_resp.cPred_lookup_taken
        cond_bb_idx = cpred_resp.cPred_lookup_bb_idx

        # In 2-cycle mode, latch Stage 1 results and defer Stage 2
        if s.bpu_latency == 2:
            s._next_pipe_occupied = True
            s._next_pipe_resp = BPUPredictResp(bpu_predict_resp_valid=False)
            s._next_pipe_stage1 = {
                "pc": pc,
                "tid": tid,
                "btb_hit": btb_hit,
                "btb_target": btb_target,
                "branch_type": branch_type,
                "is_call": is_call,
                "is_return": is_return,
                "is_indirect": is_indirect,
                "is_uncond": is_uncond,
                "cond_taken": cond_taken,
                "cond_bb_idx": cond_bb_idx,
                "btb_inst_size": btb_resp.btb_access_inst_size,
            }
            return s._next_pipe_resp

        # --- 1-cycle mode: complete prediction immediately ---
        return s._complete_prediction(
            pc,
            tid,
            btb_hit,
            btb_target,
            branch_type,
            is_call,
            is_return,
            is_indirect,
            is_uncond,
            cond_taken,
            cond_bb_idx,
            btb_inst_size=btb_resp.btb_access_inst_size,
        )

    def _complete_prediction(
        s,
        pc,
        tid,
        btb_hit,
        btb_target,
        branch_type,
        is_call,
        is_return,
        is_indirect,
        is_uncond,
        cond_taken,
        cond_bb_idx,
        btb_inst_size=1,
    ):
        """Complete the prediction pipeline (Stage 2 in 2-cycle mode,
        or the entire pipeline in 1-cycle mode).

        Performs: RAS push/pop, iPred lookup, target mux, speculative
        history update, and history allocation via StorageManager.
        """

        # Step 3: If BTB miss and requiresBTBHit, no branch detected
        branch_detected = True
        if not btb_hit and s.requiresBTBHit:
            branch_detected = False

        # Determine prediction
        pred_taken = False
        target = pc + 4  # fallthrough (default 32-bit)
        target_provider = TargetProvider.NoTarget
        ras_hist_idx = -1
        ind_hist_idx = -1

        if branch_detected:
            # Determine if branch is predicted taken
            if is_uncond:
                pred_taken = True
            else:
                pred_taken = cond_taken

            # Default target from BTB
            if btb_hit:
                target = btb_target
                target_provider = TargetProvider.BTB

            # Step 4: RAS operations
            if pred_taken and is_call:
                # Push return address: pc + (inst_size ? 4 : 2)
                return_addr = pc + (4 if btb_inst_size else 2)
                push_resp = s.ras.push_req(
                    RASPushReq(
                        ras_push_valid=True,
                        ras_push_tid=tid,
                        ras_push_return_addr=return_addr,
                    )
                )
                ras_hist_idx = push_resp.ras_push_bb_idx
                # Call target comes from BTB (already set)

            if pred_taken and is_return:
                # Pop RAS
                pop_resp = s.ras.pop_req(
                    RASPopReq(
                        ras_pop_valid=True,
                        ras_pop_tid=tid,
                    )
                )
                ras_hist_idx = pop_resp.ras_pop_bb_idx
                if not pop_resp.ras_pop_empty:
                    target = pop_resp.ras_pop_target
                    target_provider = TargetProvider.RAS

            # Step 4c: Indirect predictor lookup
            if (
                pred_taken
                and is_indirect
                and not is_return
                and s.ipred is not None
            ):
                ipred_resp = s.ipred.lookup_req(
                    IPredLookupReq(
                        iPred_lookup_req_valid=True,
                        iPred_lookup_pc=pc,
                        iPred_lookup_tid=tid,
                    )
                )
                ind_hist_idx = ipred_resp.iPred_lookup_bb_idx
                if ipred_resp.iPred_lookup_hit:
                    target = ipred_resp.iPred_lookup_target
                    target_provider = TargetProvider.Indirect

            # Step 6: No target forces not-taken
            if target_provider == TargetProvider.NoTarget:
                pred_taken = False
                target = pc + 4

        # Step 7: Speculative history update
        if branch_detected and s.speculativeHistUpdate:
            s.cpred.update_hist_req(
                CPredUpdateHistReq(
                    cPred_update_hist_valid=True,
                    cPred_update_hist_pc=pc,
                    cPred_update_hist_tid=tid,
                    cPred_update_hist_uncond=is_uncond,
                    cPred_update_hist_taken=pred_taken,
                    cPred_update_hist_target=target,
                    cPred_update_hist_bb_idx=cond_bb_idx,
                )
            )
            if s.ipred is not None and ind_hist_idx >= 0:
                s.ipred.spec_update_req(
                    IPredSpecUpdateReq(
                        iPred_spec_update_valid=True,
                        iPred_spec_update_pc=pc,
                        iPred_spec_update_tid=tid,
                        iPred_spec_update_taken=pred_taken,
                        iPred_spec_update_target=target,
                        iPred_spec_update_br_type=branch_type,
                        iPred_spec_update_bb_idx=ind_hist_idx,
                    )
                )

        # Step 8: Allocate PredictorHistory entry via StorageManager
        bb_idx = s.hist_buf.alloc(
            tid,
            data=PredictorHistoryEntry(
                valid=True,
                type=(
                    branch_type if branch_detected else BranchType.NoBranch
                ),
                call=is_call,
                uncond=is_uncond,
                mispredict=False,
                condBbIdx=cond_bb_idx,
                rasBbIdx=ras_hist_idx,
                indBbIdx=ind_hist_idx,
                pc=pc,
                inst_size=btb_inst_size,
                actuallyTaken=pred_taken,
            ),
        )

        # Step 9: Return BPUPredictResp
        return BPUPredictResp(
            bpu_predict_resp_valid=True,
            bpu_predict_taken=pred_taken,
            bpu_predict_target=target,
            bpu_predict_bb_idx=bb_idx,
            bpu_hist_full=False,
            bpu_predict_req_ready=True,
        )

    # ------------------------------------------------------------------
    # 2-cycle pipeline: get response after pipeline advances
    # ------------------------------------------------------------------

    def get_pipeline_response(s):
        """Get the prediction response from the pipeline register.

        In 2-cycle mode, call this after sim_tick() to retrieve
        the completed prediction. Clears the pipeline occupied flag.

        Reads from _next_pipe_* (same-cycle visibility after @update_ff
        commits and advances the pipeline).
        """
        resp = s._next_pipe_resp
        if s._next_pipe_occupied and resp.bpu_predict_resp_valid:
            s._next_pipe_occupied = False
        return resp

    # ------------------------------------------------------------------
    # Buffered operations (for @update_ff processing)
    # ------------------------------------------------------------------

    def _buffer_update(s, req):
        """Buffer an update request for @update_ff processing."""
        assert s._pu_count < len(s._pu_req), (
            f"BPredUnitCL: pending update buffer full "
            f"(max={len(s._pu_req)})"
        )
        s._pu_req[s._pu_count] = req
        s._pu_count += 1

    def _buffer_squash(s, req):
        """Buffer a squash request for @update_ff processing.

        Same-cycle response:
          - type=0/1 (simple/corrective): O(1) — always succeeds.
            Sets _squash_resp with valid=True immediately.
          - type=2 (placeholder): tries insert_after() immediately.
            If StorageManager has space, sets _squash_resp with valid=True
            and the allocated bb_idx.  If full, sets _squash_resp with
            valid=False — BAC must retry next cycle.

        Flow control: squash_req.rdy() returns False when _ps_count > 0
        is non-empty (one outstanding squash at a time).
        """
        if not req.bpu_squash_valid:
            s._squash_resp = BPUSquashResp()
            return

        tid = req.bpu_squash_tid
        bb_idx = req.bpu_squash_bb_idx
        squash_type = req.bpu_squash_type

        if squash_type == 2:
            # Type=2: PlaceholderOnly — try insert_after immediately.
            # insert_after() reserves an index and buffers the SRAM write;
            # commit_pending_allocs() writes to SRAM in @update_ff.
            # Must compute condBbIdx from anchor entry (same logic as
            # _do_squash_placeholder) so the pre-allocated entry has
            # the correct condBbIdx when commit_pending_allocs writes it.
            anchor_entry = None
            if bb_idx >= 0 and bb_idx < s.max_hist_depth:
                entry = s.hist_buf.get_by_index(bb_idx)
                if entry is not None and entry.valid:
                    anchor_entry = entry
            new_cond_idx = -1
            if anchor_entry is not None and anchor_entry.condBbIdx >= 0:
                new_cond_idx = anchor_entry.condBbIdx + 1

            try:
                new_bb_idx = s.hist_buf.insert_after(
                    tid,
                    bb_idx,  # anchor bb_idx from FTQ
                    data=PredictorHistoryEntry(
                        valid=True,
                        type=req.bpu_squash_branch_type,
                        call=req.bpu_squash_is_call,
                        uncond=req.bpu_squash_is_uncond,
                        mispredict=True,
                        condBbIdx=new_cond_idx,
                        rasBbIdx=-1,
                        indBbIdx=-1,
                        pc=req.bpu_squash_pc,
                        inst_size=req.bpu_squash_inst_size,
                        actuallyTaken=req.bpu_squash_taken,
                    ),
                )
                s._squash_resp = BPUSquashResp(
                    bpu_squash_resp_valid=True,
                    bpu_squash_resp_bb_idx=new_bb_idx,
                )
                s._placeholder_preallocated = True
            except RuntimeError:
                # StorageManager full — cannot allocate placeholder this cycle
                s._squash_resp = BPUSquashResp(
                    bpu_squash_resp_valid=False,
                    bpu_squash_resp_bb_idx=-1,
                )
                # Do NOT buffer the request — BAC will retry next cycle
                return
        else:
            # Type=0/1: O(1) — always succeeds.
            # No SRAM validation here — the entry may still be in the
            # pending allocation buffer (not yet committed by @update_ff).
            # _do_squash validates and handles invalid entries gracefully.
            s._squash_resp = BPUSquashResp(
                bpu_squash_resp_valid=True,
                bpu_squash_resp_bb_idx=bb_idx,
            )

        # Buffer for @update_ff processing (actual state mutation)
        assert s._ps_count < len(s._ps_req), (
            f"BPredUnitCL: pending squash buffer full "
            f"(max={len(s._ps_req)})"
        )
        s._ps_req[s._ps_count] = req
        s._ps_count += 1

    def _drain_complete(s, _req):
        # _req unused: drain_complete is stateless
        """Spec Section 3.7: drain_complete.

        Returns True when all BPU internal queues are empty:
        (1) hist_buf empty for all threads,
        (2) all sub-predictor checkpoint SRAMs empty,
        (3) no in-flight prediction requests.
        """
        # Check hist_buf
        if any(s.hist_buf.head(t) != StorageManager.INVALID for t in range(s.num_threads)):
            return False
        # Check cpred checkpoint SRAM (gshare/bimodal use _chkpt, tage uses _chkpt)
        if hasattr(s.cpred, "_chkpt"):
            if any(s.cpred.chkpt.head(t) != StorageManager.INVALID for t in range(s.num_threads)):
                return False
        # Check ipred checkpoint SRAM
        if s.ipred is not None:
            if hasattr(s.ipred, "_ckpt_sram"):
                if any(s.ipred.ckpt_sram.head(t) != StorageManager.INVALID for t in range(s.num_threads)):
                    return False
        # Check RAS checkpoint SRAM
        if any(s.ras.ckpt_sram.head(t) != StorageManager.INVALID for t in range(s.num_threads)):
            return False
        # No in-flight prediction
        if s._reg_pipe_occupied or s._next_pipe_occupied:
            return False
        return True

    # ------------------------------------------------------------------
    # @update_ff — sequential state updates driven by sim_tick/sim_reset
    # (defined inside construct() above)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # @update_ff implementations
    # ------------------------------------------------------------------

    def _do_update_step(s, tid):
        """BPredUnit Block Spec Section 2.4: Update (commit) — one entry.

        Processes one history entry at the head of the commit walk
        for thread tid.  Returns True when the walk is complete
        (head is empty or the bb_idx boundary is reached).

        The FSM is driven by the hist_buf linked list: each call
        processes the head entry and releases it, naturally advancing
        to the next entry.  Multiple threads can have active walks
        simultaneously.
        """
        bb_idx = s._update_fsm_bb_idx[tid]

        # Check if walk is complete
        if s.hist_buf.is_empty(tid):
            return True
        curr = s.hist_buf.head(tid)
        if curr == StorageManager.INVALID:
            return True

        entry = s.hist_buf.get_by_index(curr)
        if not entry.valid:
            return True

        # Train conditional predictor
        if entry.condBbIdx >= 0:
            s.cpred.train_req(
                CPredTrainReq(
                    cPred_train_valid=True,
                    cPred_train_pc=entry.pc,
                    cPred_train_tid=tid,
                    cPred_train_taken=entry.actuallyTaken,
                    cPred_train_bb_idx=entry.condBbIdx,
                    cPred_train_squashed=False,
                    cPred_train_target=0,
                )
            )

        # Commit indirect predictor
        if s.ipred is not None and entry.indBbIdx >= 0:
            s.ipred.commit_req(
                IPredCommitReq(
                    iPred_commit_valid=True,
                    iPred_commit_tid=tid,
                    iPred_commit_bb_idx=entry.indBbIdx,
                )
            )

        # Commit RAS
        if entry.rasBbIdx >= 0:
            s.ras.commit_req(
                RASCommitReq(
                    ras_commit_valid=True,
                    ras_commit_tid=tid,
                    ras_commit_mispredict=entry.mispredict,
                    ras_commit_br_type=entry.type,
                    ras_commit_bb_idx=entry.rasBbIdx,
                )
            )

        # BTB update (if actually taken and not updateBTBAtSquash)
        if entry.actuallyTaken and not s.updateBTBAtSquash:
            skip_btb_update = False
            if not s.requiresBTBHit and entry.type == BranchType.Return:
                skip_btb_update = True
            if (
                not s.requiresBTBHit
                and s.ipred is not None
                and entry.type
                in (
                    BranchType.IndirectCond,
                    BranchType.IndirectUncond,
                    BranchType.CallIndirect,
                )
            ):
                skip_btb_update = True

            if not skip_btb_update:
                s.btb.update_req(
                    BTBUpdateReq(
                        btb_update_valid=True,
                        btb_update_pc=entry.pc,
                        btb_update_tid=tid,
                        btb_update_target=0,
                        btb_update_type=entry.type,
                        btb_update_is_call=entry.call,
                        btb_update_is_return=(
                            entry.type == BranchType.Return
                        ),
                        btb_update_is_indirect=(
                            entry.type
                            in (
                                BranchType.IndirectCond,
                                BranchType.IndirectUncond,
                                BranchType.CallIndirect,
                            )
                        ),
                        btb_update_is_uncond=entry.uncond,
                        btb_update_inst_size=(
                            4 if entry.inst_size else 2
                        ),
                    )
                )

        # Increment mispredict counter on commit
        if entry.mispredict:
            s.perf_mispredicts += 1

        # Release history entry (advances head to next entry)
        s.hist_buf.release_head(tid)

        # Return True if we've reached the bb_idx boundary
        return curr == bb_idx

    def _do_squash(s, req):
        """Frontend Block Spec Section 3.5.3: Squash flow (unified interface).

        Unified squash_req:
          - type=0 (simple): squash_to(bb_idx) on all sub-predictors + hist_buf.
            bb_idx carries the oldest FTQ anchor index.
          - type=1 (corrective): squash_to(bb_idx) on all sub-predictors + hist_buf,
            then correct the mispredicted branch entry at bb_idx.
            A single squash_to(bb_idx) subsumes the bulk history squash.
          - type=2 (placeholder): allocate placeholder entries after anchor bb_idx.
            No squash_to — only insert_after + BTB update.

        bpu_squash_pc is informational (mispredicted branch PC or
        redirect PC) — used for logging/debugging only.
        """
        if not req.bpu_squash_valid:
            return

        tid = req.bpu_squash_tid
        bb_idx = req.bpu_squash_bb_idx
        squash_type = req.bpu_squash_type

        # Type=2: PlaceholderOnly — allocate placeholder, no squash_to
        if squash_type == 2:
            s._do_squash_placeholder(req)
            return

        # Type=0 or 1: validate bb_idx
        if bb_idx < 0 or bb_idx >= s.max_hist_depth:
            return

        entry = s.hist_buf.get_by_index(bb_idx)
        if not entry.valid:
            return

        # Step 2: squash_to on all sub-predictor checkpoint SRAMs
        # This restores sub-predictor state to the checkpoint at bb_idx
        if entry.condBbIdx >= 0:
            s.cpred.squash_to_req(
                CPredSquashToReq(
                    cPred_squash_to_valid=True,
                    cPred_squash_to_tid=tid,
                    cPred_squash_to_bb_idx=entry.condBbIdx,
                )
            )

        if entry.rasBbIdx >= 0:
            s.ras.squash_to_req(
                RASSquashToReq(
                    ras_squash_to_valid=True,
                    ras_squash_to_tid=tid,
                    ras_squash_to_bb_idx=entry.rasBbIdx,
                )
            )

        if s.ipred is not None and entry.indBbIdx >= 0:
            s.ipred.squash_to_req(
                IPredSquashToReq(
                    iPred_squash_to_valid=True,
                    iPred_squash_to_tid=tid,
                    iPred_squash_to_bb_idx=entry.indBbIdx,
                )
            )

        # Step 3: Release all history buffer entries after bb_idx
        s.hist_buf.squash_to(tid, bb_idx)

        # Step 4: Corrective squash — correct the mispredicted branch
        if squash_type == 1:
            # Re-read entry (squash_to may have invalidated subsequent
            # entries but the anchor entry at bb_idx is preserved)
            entry = s.hist_buf.get_by_index(bb_idx)
            if not entry.valid:
                return

            # Mark as mispredict
            entry.mispredict = True
            entry.actuallyTaken = req.bpu_squash_taken

            # pc from interface
            pc = req.bpu_squash_pc

            # cPred train with squash=True
            if entry.condBbIdx >= 0:
                s.cpred.train_req(
                    CPredTrainReq(
                        cPred_train_valid=True,
                        cPred_train_pc=pc,
                        cPred_train_tid=tid,
                        cPred_train_taken=req.bpu_squash_taken,
                        cPred_train_bb_idx=entry.condBbIdx,
                        cPred_train_squashed=True,
                        cPred_train_target=req.bpu_squash_target,
                    )
                )

            # iPred correct
            if s.ipred is not None and entry.indBbIdx >= 0:
                s.ipred.correct_req(
                    IPredCorrectReq(
                        iPred_correct_valid=True,
                        iPred_correct_pc=pc,
                        iPred_correct_tid=tid,
                        iPred_correct_taken=req.bpu_squash_taken,
                        iPred_correct_target=req.bpu_squash_target,
                        iPred_correct_br_type=entry.type,
                        iPred_correct_bb_idx=entry.indBbIdx,
                    )
                )

            # RAS correction
            s._ras_correct(entry, req, tid)

            # BTB update at corrective squash (Spec 2.5.2 step 7)
            if req.bpu_squash_taken and s.updateBTBAtSquash:
                s.btb.update_req(
                    BTBUpdateReq(
                        btb_update_valid=True,
                        btb_update_pc=pc,
                        btb_update_tid=tid,
                        btb_update_target=req.bpu_squash_target,
                        btb_update_type=entry.type,
                        btb_update_is_call=entry.call,
                        btb_update_is_return=(
                            entry.type == BranchType.Return
                        ),
                        btb_update_is_indirect=(
                            entry.type
                            in (
                                BranchType.IndirectCond,
                                BranchType.IndirectUncond,
                                BranchType.CallIndirect,
                            )
                        ),
                        btb_update_is_uncond=entry.uncond,
                        btb_update_inst_size=(
                            4 if entry.inst_size else 2
                        ),
                    )
                )

    def _ras_correct(s, entry, req, tid):
        """RAS correction logic (BPredUnit Block Spec Section 2.5.2).

        After squash_to restores RAS state to the checkpoint at bb_idx,
        if actuallyTaken=True, the correct RAS operation must be re-applied:
          - Call: push return address (pc + inst_size offset)
          - Return: pop

        If actuallyTaken=False, no correction needed — squash_to already
        restored RAS to the pre-prediction state.
        """
        actually_taken = req.bpu_squash_taken

        if actually_taken:
            if entry.call:
                # Push return address: pc + (inst_size ? 4 : 2)
                pc = req.bpu_squash_pc
                return_addr = pc + (4 if entry.inst_size else 2)
                s.ras.push_req(
                    RASPushReq(
                        ras_push_valid=True,
                        ras_push_tid=tid,
                        ras_push_return_addr=return_addr,
                    )
                )
            elif entry.type == BranchType.Return:
                s.ras.pop_req(
                    RASPopReq(
                        ras_pop_valid=True,
                        ras_pop_tid=tid,
                    )
                )

    def _do_squash_placeholder(s, req):
        """BPredUnit Block Spec Section 3.6: Placeholder allocation (type=2).

        Called from _do_squash when squash_type == 2. Allocates a placeholder
        hist_buf entry after the anchor bb_idx, clones the cpred checkpoint,
        and updates the BTB. No pipeline redirect — the actual corrective
        squash happens at commit time.

        When _buffer_squash pre-allocated the placeholder index (same-cycle),
        insert_after is skipped — only cpred clone and BTB update are needed.

        Flow:
          1. Read anchor entry from hist_buf to get condBbIdx
          2. Clone cpred checkpoint via insert_after
          3. Allocate hist_buf placeholder via insert_after (skipped if pre-allocated)
          4. Update BTB with correct target
          5. Return new_bb_idx via squash_resp (skipped if pre-allocated)
        """
        tid = req.bpu_squash_tid
        anchor_bb_idx = req.bpu_squash_bb_idx

        # Step 1: Read anchor entry
        # When anchor_bb_idx is 0 or INVALID, or the entry is not valid,
        # there is no valid anchor.  Fall through to insert at head without
        # cloning the cpred checkpoint.
        anchor_entry = None
        if anchor_bb_idx >= 0 and anchor_bb_idx < s.max_hist_depth:
            entry = s.hist_buf.get_by_index(anchor_bb_idx)
            if entry is not None and entry.valid:
                anchor_entry = entry

        # If no valid anchor, use INVALID (-1) so insert_after inserts at head
        if anchor_entry is None:
            anchor_bb_idx = -1  # INVALID → insert at head of linked list

        # Step 2: Clone cpred checkpoint (only if we have a valid anchor)
        new_cond_idx = -1
        if anchor_entry is not None and anchor_entry.condBbIdx >= 0:
            s.cpred.squash_to_req(
                CPredSquashToReq(
                    cPred_squash_to_valid=True,
                    cPred_squash_to_tid=tid,
                    cPred_squash_to_bb_idx=anchor_entry.condBbIdx,
                    cPred_squash_to_clone=True,
                )
            )
            new_cond_idx = anchor_entry.condBbIdx + 1  # Placeholder: next sequential index

        # Step 3: Allocate hist_buf placeholder via insert_after
        # Skip if _buffer_squash already pre-allocated (same-cycle response).
        if not s._placeholder_preallocated:
            s.hist_buf.insert_after(
                tid,
                anchor_bb_idx,
                data=PredictorHistoryEntry(
                    valid=True,
                    type=req.bpu_squash_branch_type,
                    call=req.bpu_squash_is_call,
                    uncond=req.bpu_squash_is_uncond,
                    mispredict=True,
                    condBbIdx=new_cond_idx,
                    rasBbIdx=-1,
                    indBbIdx=-1,
                    pc=req.bpu_squash_pc,
                    inst_size=req.bpu_squash_inst_size,
                    actuallyTaken=req.bpu_squash_taken,
                ),
            )

        # Step 4: Update BTB with correct target
        if req.bpu_squash_taken and s.updateBTBAtSquash:
            s.btb.update_req(
                BTBUpdateReq(
                    btb_update_valid=True,
                    btb_update_pc=req.bpu_squash_pc,
                    btb_update_tid=tid,
                    btb_update_target=req.bpu_squash_target,
                    btb_update_type=req.bpu_squash_branch_type,
                    btb_update_is_call=req.bpu_squash_is_call,
                    btb_update_is_return=(
                        req.bpu_squash_branch_type == BranchType.Return
                    ),
                    btb_update_is_indirect=(
                        req.bpu_squash_branch_type
                        in (
                            BranchType.IndirectCond,
                            BranchType.IndirectUncond,
                            BranchType.CallIndirect,
                        )
                    ),
                    btb_update_is_uncond=req.bpu_squash_is_uncond,
                    btb_update_inst_size=(
                        4 if req.bpu_squash_inst_size else 2
                    ),
                )
            )

        # Clear pre-allocation flag for next cycle
        s._placeholder_preallocated = False
