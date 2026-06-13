"""BPredUnitCL — Branch Predictor Unit orchestrator (CL implementation).

Spec reference: Frontend Block Spec v2.0, BPredUnit Sections 2.3–2.5

Orchestrates BTB, RAS, conditional predictor, and indirect predictor
sub-components to provide a unified branch prediction interface.
"""

import os
import sys
from enum import IntEnum

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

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
    BPUSquashToReq,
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


def _make_hist_entry():
    """Factory for a default PredictorHistory entry.

    Spec reference: Frontend Block Spec v2.0 — slimmed from 16 fields to 12.
    Core 7 fields: type, call, uncond, mispredict, condBbIdx, rasBbIdx, indBbIdx.
    Pragmatic additions for training: pc, target, actuallyTaken, seqnum.
    """
    return {
        "valid": False,
        "type": BranchType.NoBranch,
        "call": False,
        "uncond": False,
        "mispredict": False,
        "condBbIdx": -1,
        "rasBbIdx": -1,
        "indBbIdx": -1,
        # Training data (needed by _do_update)
        "pc": 0,
        "target": 0,
        "actuallyTaken": False,
        "seqnum": 0,
    }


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

    Eliminated legacy interfaces (Spec Section 6.6)
    ------------------------------------------------
    The following interfaces from earlier spec versions have been
    removed and their functionality merged into predict_req:
      - placeholder_req: replaced by predict_req for BTB-miss branches
      - insert_req: hist_buf entry now allocated at predict() time
      - standalone btb_lookup_req: BAC accesses BTB directly via
        s.bpu.btb for branch scanning; unified predict_req handles
        BTB lookup internally during prediction

    Architectural note — direct sub-component calls
    ------------------------------------------------
    This component directly calls sub-component methods (e.g.,
    ``s.btb.access_req()``, ``s.cpred.lookup_req()``) instead of
    going through CallerIfcCL/CalleeIfcCL interfaces. This is an
    accepted pattern for CL simulation where the parent has full
    ownership of sub-components. For RTL conversion, these direct
    calls must be replaced with proper CallerIfcCL/CalleeIfcCL
    connections to enable signal-level inter-component communication.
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
        # Replaces circular buffer with StorageManager for O(1) bulk squash
        # and linked-list traversal.
        s.hist_buf = StorageManager(
            depth=max_hist_depth,
            num_threads=num_threads,
            entry_factory=_make_hist_entry,
        )

        # --- Buffered operations for @update_ff ---
        # RTL convertibility note: these use dynamic Python lists with
        # .append()/.clear(). For RTL conversion, replace with fixed-size
        # arrays + valid flags (max per-cycle ops bounded by
        # fetch_width * max_threads).
        s._pending_updates = []
        s._pending_squashes = []
        s._pending_squash_to = []

        # --- Performance counters ---
        # Performance counters: written but not yet exposed via interface. TODO: add read interface.
        s.perf_branches = 0
        s.perf_mispredicts = 0
        s._pending_perf_branches = 0  # buffered for @update_ff

        # --- 2-cycle pipeline registers ---
        s._pipe_occupied = False
        s._pipe_resp = BPUPredictResp()  # pipeline stage 2 register
        s._pipe_stage1 = None            # pipeline stage 1 register (2-cycle mode)

        # --- Interface ports ---
        # Spec Section 6.6: placeholder_req, insert_req, and standalone
        # btb_lookup_req are eliminated — merged into predict_req.
        s.predict_req = CalleeIfcCL(method=s._predict, rdy=lambda: True, Type=BPUPredictResp)
        s.update_req = CalleeIfcCL(method=s._buffer_update, rdy=lambda: True, Type=None)
        s.squash_req = CalleeIfcCL(method=s._buffer_squash, rdy=lambda: True, Type=None)
        s.drain_complete_req = CalleeIfcCL(
            method=s._buffer_drain_complete, rdy=lambda: True, Type=None
        )
        s.squash_to_req = CalleeIfcCL(
            method=s._buffer_squash_to, rdy=lambda: True, Type=None
        )

        # ------------------------------------------------------------------
        # @update_ff — sequential state updates driven by sim_tick()
        # ------------------------------------------------------------------

        @update_ff
        def up_bpu():
            """Process all buffered @update_ff operations.

            Invoked automatically by sim_tick(). On reset, clears all
            BPU-internal state. Sub-component @update_ff blocks (s.btb.up_btb,
            s.cpred.up_*, s.ras.up_ras, s.ipred.up_ipred) are invoked
            automatically by the framework — do NOT call them manually.
            """
            if s.reset:
                # Reset history buffer (StorageManager)
                s.hist_buf.reset()

                # Clear all pending buffers
                s._pending_updates.clear()
                s._pending_squashes.clear()
                s._pending_squash_to.clear()

                # Reset performance counters
                s.perf_branches = 0
                s.perf_mispredicts = 0
                s._pending_perf_branches = 0

                # Reset pipeline registers
                s._pipe_occupied = False
                s._pipe_resp = BPUPredictResp()
            else:
                # Advance 2-cycle pipeline if occupied
                if (
                    s.bpu_latency == 2
                    and s._pipe_occupied
                    and s._pipe_stage1 is not None
                ):
                    stg1 = s._pipe_stage1
                    s._pipe_resp = s._complete_prediction(
                        stg1["pc"],
                        stg1["tid"],
                        stg1["seqnum"],
                        stg1["btb_hit"],
                        stg1["btb_target"],
                        stg1["branch_type"],
                        stg1["is_call"],
                        stg1["is_return"],
                        stg1["is_indirect"],
                        stg1["is_uncond"],
                        stg1["cond_taken"],
                        stg1["cond_bb_idx"],
                    )
                    s._pipe_stage1 = None

                # Process squash_to requests (highest priority — bulk O(1) squash)
                for req in s._pending_squash_to:
                    s._do_squash_to(req)
                s._pending_squash_to.clear()

                # Process squashes (they may remove entries that updates would commit)
                for req in s._pending_squashes:
                    s._do_squash(req)
                s._pending_squashes.clear()

                # Process updates
                for req in s._pending_updates:
                    s._do_update(req)
                s._pending_updates.clear()

                # Flush buffered performance counters to state
                s.perf_branches += s._pending_perf_branches
                s._pending_perf_branches = 0

        s.up_bpu = up_bpu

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
        """
        if not req.bpu_predict_req_valid:
            return BPUPredictResp()

        pc = req.bpu_predict_pc
        tid = req.bpu_predict_tid
        seqnum = req.bpu_predict_seqnum

        # Spec Section 5.2.1: Check history buffer full BEFORE any sub-predictor ops
        if s.hist_buf.is_full():
            return BPUPredictResp(
                bpu_predict_resp_valid=False,
                bpu_hist_full=True,
            )

        # In 2-cycle mode, reject if pipeline is occupied
        if s.bpu_latency == 2 and s._pipe_occupied:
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
            s._pipe_occupied = True
            s._pipe_resp = BPUPredictResp(bpu_predict_resp_valid=False)
            s._pipe_stage1 = {
                "pc": pc,
                "tid": tid,
                "seqnum": seqnum,
                "btb_hit": btb_hit,
                "btb_target": btb_target,
                "branch_type": branch_type,
                "is_call": is_call,
                "is_return": is_return,
                "is_indirect": is_indirect,
                "is_uncond": is_uncond,
                "cond_taken": cond_taken,
                "cond_bb_idx": cond_bb_idx,
            }
            return s._pipe_resp

        # --- 1-cycle mode: complete prediction immediately ---
        return s._complete_prediction(
            pc,
            tid,
            seqnum,
            btb_hit,
            btb_target,
            branch_type,
            is_call,
            is_return,
            is_indirect,
            is_uncond,
            cond_taken,
            cond_bb_idx,
        )

    def _complete_prediction(
        s,
        pc,
        tid,
        seqnum,
        btb_hit,
        btb_target,
        branch_type,
        is_call,
        is_return,
        is_indirect,
        is_uncond,
        cond_taken,
        cond_bb_idx,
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
        target = pc + 4  # fallthrough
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
                # Push return address
                push_resp = s.ras.push_req(
                    RASPushReq(
                        ras_push_valid=True,
                        ras_push_tid=tid,
                        ras_push_return_addr=pc + 4,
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
        bb_idx = s.hist_buf.alloc(tid, data={
            "valid": True,
            "type": branch_type if branch_detected else BranchType.NoBranch,
            "call": is_call,
            "uncond": is_uncond,
            "mispredict": False,
            "condBbIdx": cond_bb_idx,
            "rasBbIdx": ras_hist_idx,
            "indBbIdx": ind_hist_idx,
            "pc": pc,
            "target": target,
            "actuallyTaken": pred_taken,
            "seqnum": seqnum,
        })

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
        """
        resp = s._pipe_resp
        if s._pipe_occupied and resp.bpu_predict_resp_valid:
            s._pipe_occupied = False
        return resp

    # ------------------------------------------------------------------
    # btb_lookup (combinational — for BAC BTB scan, via direct sub-component access)
    # ------------------------------------------------------------------
    # Spec Section 6.6: standalone btb_lookup_req is eliminated.
    # BAC accesses BTB directly via s.bpu.btb for branch scanning.
    # The unified predict_req handles BTB lookup internally during prediction.

    # ------------------------------------------------------------------
    # Buffered operations (for @update_ff processing)
    # ------------------------------------------------------------------

    def _buffer_update(s, req):
        """Buffer an update request for @update_ff processing."""
        s._pending_updates.append(req)

    def _buffer_squash(s, req):
        """Buffer a squash request for @update_ff processing."""
        s._pending_squashes.append(req)

    def _buffer_squash_to(s, req):
        """Buffer a squash_to request for @update_ff processing.

        Spec reference: Frontend Block Spec v2.0 Section 3.5.2.
        Bulk O(1) squash — replaces per-entry squashHistory().
        """
        s._pending_squash_to.append(req)

    def _buffer_drain_complete(s, req):
        """Return True when all history buffers and checkpoint SRAMs are empty."""
        # req intentionally unused: drain_complete is a signal-only interface
        # Check BPU history buffer (per-thread via StorageManager)
        for tid in range(s.num_threads):
            if not s.hist_buf.is_empty(tid):
                return False

        # Check cpred checkpoint SRAM (per-thread)
        for tid in range(s.num_threads):
            if s.cpred.checkpoint_count(tid) > 0:
                return False

        # Check RAS checkpoint SRAM (per-thread)
        for tid in range(s.num_threads):
            if s.ras.checkpoint_count(tid) > 0:
                return False

        # Check ipred checkpoint SRAM (if exists, per-thread)
        if s.ipred is not None:
            for tid in range(s.num_threads):
                if s.ipred.checkpoint_count(tid) > 0:
                    return False

        return True

    # ------------------------------------------------------------------
    # @update_ff — sequential state updates driven by sim_tick/sim_reset
    # (defined inside construct() above)
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # @update_ff implementations
    # ------------------------------------------------------------------

    def _do_update(s, req):
        """Spec Section 2.4: Update (commit) flow.

        Walk history from head forward using StorageManager linked list,
        commit entries until we reach the entry with seqnum <= done_seqnum.
        For each: cPred train, iPred commit, RAS commit, BTB update.
        """
        if not req.bpu_update_valid:
            return

        tid = req.bpu_update_tid
        done_seqnum = req.bpu_update_done_seqnum

        # Walk head→tail (oldest→newest) using linked list
        # Commit entries with seqnum <= done_seqnum
        for _ in range(s.max_hist_depth):
            if s.hist_buf.is_empty(tid):
                break
            curr = s.hist_buf.head[tid]
            if curr == StorageManager.INVALID:
                break
            entry = s.hist_buf.get_by_index(curr)
            if not entry["valid"]:
                break

            # Stop if we've passed the done_seqnum boundary
            if entry["seqnum"] > done_seqnum:
                break

            # Train conditional predictor
            if entry["condBbIdx"] >= 0:
                s.cpred.train_req(
                    CPredTrainReq(
                        cPred_train_valid=True,
                        cPred_train_pc=entry["pc"],
                        cPred_train_tid=tid,
                        cPred_train_taken=entry["actuallyTaken"],
                        cPred_train_bb_idx=entry["condBbIdx"],
                        cPred_train_squashed=False,
                        cPred_train_target=entry["target"],
                    )
                )

            # Commit indirect predictor
            if s.ipred is not None and entry["indBbIdx"] >= 0:
                s.ipred.commit_req(
                    IPredCommitReq(
                        iPred_commit_valid=True,
                        iPred_commit_tid=tid,
                        iPred_commit_bb_idx=entry["indBbIdx"],
                    )
                )

            # Commit RAS
            if entry["rasBbIdx"] >= 0:
                s.ras.commit_req(
                    RASCommitReq(
                        ras_commit_valid=True,
                        ras_commit_tid=tid,
                        ras_commit_mispredict=entry["mispredict"],
                        ras_commit_br_type=entry["type"],
                        ras_commit_bb_idx=entry["rasBbIdx"],
                    )
                )

            # BTB update (if actually taken and not updateBTBAtSquash)
            # Spec Section 2.11: Skip BTB update for returns when
            # !requiresBTBHit, and for indirects when ipred is available
            if entry["actuallyTaken"] and not s.updateBTBAtSquash:
                skip_btb_update = False
                if not s.requiresBTBHit and entry["type"] == BranchType.Return:
                    skip_btb_update = True
                if (
                    not s.requiresBTBHit
                    and s.ipred is not None
                    and entry["type"]
                    in (BranchType.IndirectCond, BranchType.IndirectUncond, BranchType.CallIndirect)
                ):
                    skip_btb_update = True

                if not skip_btb_update:
                    s.btb.update_req(
                        BTBUpdateReq(
                            btb_update_valid=True,
                            btb_update_pc=entry["pc"],
                            btb_update_tid=tid,
                            btb_update_target=entry["target"],
                            btb_update_type=entry["type"],
                            btb_update_is_call=entry["call"],
                            btb_update_is_return=(entry["type"] == BranchType.Return),
                            btb_update_is_indirect=(
                                entry["type"]
                                in (BranchType.IndirectCond, BranchType.IndirectUncond, BranchType.CallIndirect)
                            ),
                            btb_update_is_uncond=entry["uncond"],
                            btb_update_inst_size=4,
                        )
                    )

            # Spec Section 3.6: Increment mispredict counter on commit
            if entry["mispredict"]:
                s.perf_mispredicts += 1

            # Release history entry
            s.hist_buf.release_head(tid)

    def _do_squash_to(s, req):
        """Spec Section 3.5.2: Bulk squash_to — O(1) BPU state restore.

        Reads the history buffer entry at the bb_idx to find
        sub-predictor checkpoint indices, then calls squash_to on
        each sub-predictor's checkpoint SRAM. Also releases all
        history buffer entries after bb_idx via StorageManager.squash_to.

        Spec reference: Frontend Block Spec v2.0 Section 3.5.2.
        Replaces per-entry squashHistory() (Section 2.6, eliminated).
        """
        if not req.bpu_squash_to_valid:
            return

        bb_idx = req.bpu_squash_to_bb_idx
        tid = req.bpu_squash_to_tid

        if bb_idx < 0 or bb_idx >= s.max_hist_depth:
            return

        entry = s.hist_buf.get_by_index(bb_idx)
        if not entry["valid"]:
            return

        # Step 1: Bulk squash all sub-predictor checkpoint SRAMs
        # cPred squash_to: restore GHR from checkpoint, invalidate from bb_idx to tail
        if entry["condBbIdx"] >= 0:
            s.cpred.squash_to_req(
                CPredSquashToReq(
                    cPred_squash_to_valid=True,
                    cPred_squash_to_tid=tid,
                    cPred_squash_to_bb_idx=entry["condBbIdx"],
                )
            )

        # RAS squash_to: restore tos/used from checkpoint, invalidate from bb_idx to tail
        if entry["rasBbIdx"] >= 0:
            s.ras.squash_to_req(
                RASSquashToReq(
                    ras_squash_to_valid=True,
                    ras_squash_to_tid=tid,
                    ras_squash_to_bb_idx=entry["rasBbIdx"],
                )
            )

        # iPred squash_to: restore GHR+path_hist from checkpoint, invalidate from bb_idx to tail
        if s.ipred is not None and entry["indBbIdx"] >= 0:
            s.ipred.squash_to_req(
                IPredSquashToReq(
                    iPred_squash_to_valid=True,
                    iPred_squash_to_tid=tid,
                    iPred_squash_to_bb_idx=entry["indBbIdx"],
                )
            )

        # Step 2: Release all history buffer entries after bb_idx
        s.hist_buf.squash_to(tid, bb_idx)

    def _do_squash(s, req):
        """Spec Section 3.5.3: Squash flow.

        Spec reference: Frontend Block Spec v2.0 Section 3.5.3.

        Simple squash (type=0): Use O(1) bulk squash_to to discard all
        entries after bb_idx and restore sub-predictor state.

        Corrective squash (type=1): Same as simple + correct the
        mispredicted branch entry at bb_idx.
        """
        if not req.bpu_squash_valid:
            return

        tid = req.bpu_squash_tid
        bb_idx = req.bpu_squash_bb_idx
        squash_type = req.bpu_squash_type

        if bb_idx < 0 or bb_idx >= s.max_hist_depth:
            return

        entry = s.hist_buf.get_by_index(bb_idx)
        if not entry["valid"]:
            return

        # Step 1: Bulk squash all sub-predictor checkpoint SRAMs
        # This restores sub-predictor state to the checkpoint at bb_idx
        # cPred squash_to
        if entry["condBbIdx"] >= 0:
            s.cpred.squash_to_req(
                CPredSquashToReq(
                    cPred_squash_to_valid=True,
                    cPred_squash_to_tid=tid,
                    cPred_squash_to_bb_idx=entry["condBbIdx"],
                )
            )

        # RAS squash_to
        if entry["rasBbIdx"] >= 0:
            s.ras.squash_to_req(
                RASSquashToReq(
                    ras_squash_to_valid=True,
                    ras_squash_to_tid=tid,
                    ras_squash_to_bb_idx=entry["rasBbIdx"],
                )
            )

        # iPred squash_to
        if s.ipred is not None and entry["indBbIdx"] >= 0:
            s.ipred.squash_to_req(
                IPredSquashToReq(
                    iPred_squash_to_valid=True,
                    iPred_squash_to_tid=tid,
                    iPred_squash_to_bb_idx=entry["indBbIdx"],
                )
            )

        # Step 2: Release all history buffer entries after bb_idx
        s.hist_buf.squash_to(tid, bb_idx)

        # Step 3: Corrective squash — correct the mispredicted branch
        if squash_type == 1:
            # Re-read entry (squash_to may have invalidated subsequent
            # entries but the anchor entry at bb_idx is preserved)
            entry = s.hist_buf.get_by_index(bb_idx)
            if not entry["valid"]:
                return

            # Mark as mispredict
            entry["mispredict"] = True
            entry["actuallyTaken"] = req.bpu_squash_taken
            entry["target"] = req.bpu_squash_target

            # cPred train with squash=True
            if entry["condBbIdx"] >= 0:
                s.cpred.train_req(
                    CPredTrainReq(
                        cPred_train_valid=True,
                        cPred_train_pc=entry["pc"],
                        cPred_train_tid=tid,
                        cPred_train_taken=req.bpu_squash_taken,
                        cPred_train_bb_idx=entry["condBbIdx"],
                        cPred_train_squashed=True,
                        cPred_train_target=req.bpu_squash_target,
                    )
                )

            # iPred correct
            if s.ipred is not None and entry["indBbIdx"] >= 0:
                s.ipred.correct_req(
                    IPredCorrectReq(
                        iPred_correct_valid=True,
                        iPred_correct_pc=entry["pc"],
                        iPred_correct_tid=tid,
                        iPred_correct_taken=req.bpu_squash_taken,
                        iPred_correct_target=req.bpu_squash_target,
                        iPred_correct_br_type=entry["type"],
                        iPred_correct_bb_idx=entry["indBbIdx"],
                    )
                )

            # RAS correction
            s._ras_correct(entry, req, tid)

            # BTB update at corrective squash (Spec 2.5.2 step 7)
            if req.bpu_squash_taken and s.updateBTBAtSquash:
                s.btb.update_req(
                    BTBUpdateReq(
                        btb_update_valid=True,
                        btb_update_pc=entry["pc"],
                        btb_update_tid=tid,
                        btb_update_target=req.bpu_squash_target,
                        btb_update_type=entry["type"],
                        btb_update_is_call=entry["call"],
                        btb_update_is_return=(entry["type"] == BranchType.Return),
                        btb_update_is_indirect=(
                            entry["type"]
                            in (
                                BranchType.IndirectCond,
                                BranchType.IndirectUncond,
                                BranchType.CallIndirect,
                            )
                        ),
                        btb_update_is_uncond=entry["uncond"],
                        btb_update_inst_size=4,
                    )
                )

    def _ras_correct(s, entry, req, tid):
        """RAS correction logic (Spec Section 2.5 case table).

        After bulk squash_to restores RAS state to the checkpoint at
        bb_idx, only actuallyTaken=True cases need correction:

        Case 1: actuallyTaken=True, rasBbIdx=-1 → push (call) or pop (return)
        Case 2: actuallyTaken=True, rasBbIdx>=0 → no correction
        Case 3: actuallyTaken=False, rasBbIdx=-1 → no correction

        Case 4 (actuallyTaken=False, rasBbIdx>=0) is now handled by
        the bulk squash_to — the RAS state is already restored to the
        pre-prediction checkpoint, so no additional correction is needed.
        """
        actually_taken = req.bpu_squash_taken
        ras_idx = entry["rasBbIdx"]

        if actually_taken and ras_idx == -1:
            # Case 1: push (call) or pop (return)
            if entry["call"]:
                s.ras.push_req(
                    RASPushReq(
                        ras_push_valid=True,
                        ras_push_tid=tid,
                        ras_push_return_addr=entry["pc"] + 4,
                    )
                )
            elif entry["type"] == BranchType.Return:
                s.ras.pop_req(
                    RASPopReq(
                        ras_pop_valid=True,
                        ras_pop_tid=tid,
                    )
                )
        # Cases 2 and 3: no correction needed
        # Case 4: handled by bulk squash_to (no additional correction)
