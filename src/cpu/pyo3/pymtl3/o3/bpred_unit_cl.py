"""BPredUnitCL — Branch Predictor Unit orchestrator (CL implementation).

Spec reference: BPredUnit Block Spec Sections 2.3–2.5

Orchestrates BTB, RAS, conditional predictor, and indirect predictor
sub-components to provide a unified branch prediction interface.
"""

from enum import IntEnum
import os
import sys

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
from .interfaces.bpu_btb_lookup_ifc import (
    BPUBTBLookupReq,
    BPUBTBLookupResp,
)
from .interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredPlaceholderReq,
    CPredPlaceholderResp,
    CPredSquashReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)
from .interfaces.bpu_insert_ifc import BPUInsertReq
from .interfaces.bpu_ipred_ifc import (
    IPredCommitReq,
    IPredCorrectReq,
    IPredLookupReq,
    IPredLookupResp,
    IPredSpecUpdateReq,
    IPredSquashReq,
)
from .interfaces.bpu_placeholder_ifc import (
    BPUPlaceholderReq,
    BPUPlaceholderResp,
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
    RASSquashReq,
)
from .interfaces.bpu_squash_ifc import BPUSquashReq
from .interfaces.bpu_update_ifc import BPUUpdateReq
from .ras_cl import RASCL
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
    """Factory for a default PredictorHistory entry."""
    return {
        "valid": False,
        "seqnum": 0,
        "tid": 0,
        "pc": 0,
        "type": BranchType.NoBranch,
        "call": False,
        "uncond": False,
        "predTaken": False,
        "actuallyTaken": False,
        "condPred": False,
        "btbHit": False,
        "targetProvider": TargetProvider.NoTarget,
        "mispredict": False,
        "target": 0,
        "instSize": 4,
        "condHistIdx": -1,
        "indHistIdx": -1,
        "rasHistIdx": -1,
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
        Depth of the predictor history circular buffer.
    num_threads : int
        Number of hardware threads.
    requiresBTBHit : bool
        If True, RAS/iPred only activate on BTB hit.
    updateBTBAtSquash : bool
        If True, BTB is updated at squash time; otherwise at commit.
    speculativeHistUpdate : bool
        If True, conditional predictor history is updated speculatively.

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

        # --- PredictorHistory circular buffer (global, shared across threads) ---
        s.hist_buf = [_make_hist_entry() for _ in range(max_hist_depth)]
        s.hist_head = 0
        s.hist_tail = 0
        s.hist_count = 0

        # --- Buffered operations for @update_ff ---
        # RTL convertibility note: these use dynamic Python lists with
        # .append()/.clear(). For RTL conversion, replace with fixed-size
        # arrays + valid flags (max per-cycle ops bounded by
        # fetch_width * max_threads).
        s._pending_updates = []
        s._pending_squashes = []
        s._pending_inserts = []
        s._pending_squash_history = []

        # --- Performance counters ---
        # Performance counters: written but not yet exposed via interface. TODO: add read interface.
        s.perf_branches = 0
        s.perf_mispredicts = 0
        s._pending_perf_branches = 0  # buffered for @update_ff

        # --- 2-cycle pipeline registers ---
        s._pipe_occupied = False
        s._pipe_resp = BPUPredictResp()  # pipeline stage 2 register

        # --- Interface ports ---
        s.predict_req = CalleeIfcCL(method=s._predict, Type=BPUPredictResp)
        s.update_req = CalleeIfcCL(method=s._buffer_update, Type=None)
        s.squash_req = CalleeIfcCL(method=s._buffer_squash, Type=None)
        s.btb_lookup_req = CalleeIfcCL(
            method=s._btb_lookup, Type=BPUBTBLookupResp
        )
        s.placeholder_req = CalleeIfcCL(
            method=s._placeholder, Type=BPUPlaceholderResp
        )
        s.insert_req = CalleeIfcCL(method=s._buffer_insert, Type=None)
        s.drain_complete_req = CalleeIfcCL(
            method=s._buffer_drain_complete, Type=None
        )
        s.squash_history_req = CalleeIfcCL(
            method=s._buffer_squash_history, Type=None
        )

    # ------------------------------------------------------------------
    # History buffer management
    # ------------------------------------------------------------------

    def _hist_alloc(s, tid):
        """Allocate a history entry at global tail. Returns index or -1 if full."""
        # tid: reserved for per-thread history allocation (not yet implemented)
        if s.hist_count >= s.max_hist_depth:
            return -1
        idx = s.hist_tail
        s.hist_tail = (s.hist_tail + 1) % s.max_hist_depth
        s.hist_count += 1
        return idx

    def _hist_release_head(s, tid):
        """Release the oldest history entry (commit side)."""
        # tid: reserved for per-thread history (not yet implemented)
        if s.hist_count == 0:
            return
        s.hist_buf[s.hist_head] = _make_hist_entry()
        s.hist_head = (s.hist_head + 1) % s.max_hist_depth
        s.hist_count -= 1

    def _hist_release_tail(s, tid):
        """Release the newest history entry (squash side)."""
        # tid: reserved for per-thread history (not yet implemented)
        if s.hist_count == 0:
            return
        s.hist_tail = (s.hist_tail - 1) % s.max_hist_depth
        s.hist_buf[s.hist_tail] = _make_hist_entry()
        s.hist_count -= 1

    # ------------------------------------------------------------------
    # predict (combinational — @update_once semantics)
    # ------------------------------------------------------------------

    def _predict(s, req):
        """Spec Section 2.3: Predict flow.

        In 1-cycle mode (bpu_latency=1): full prediction pipeline runs
        and returns the result immediately.

        In 2-cycle mode (bpu_latency=2): Stage 1 (BTB + cPred lookup)
        runs immediately and latches into pipeline registers. Stage 2
        (RAS + iPred + target mux) runs in the next cycle via
        apply_update_ff(). The initial response has resp_valid=False.
        """
        if not req.bpu_predict_req_valid:
            return BPUPredictResp()

        pc = req.bpu_predict_pc
        seqnum = req.bpu_predict_seqnum
        tid = req.bpu_predict_tid

        # Spec Section 5.2.1: Check history buffer full BEFORE any sub-predictor ops
        if s.hist_count >= s.max_hist_depth:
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
        cond_hist_idx = cpred_resp.cPred_lookup_hist_idx

        # In 2-cycle mode, latch Stage 1 results and defer Stage 2
        if s.bpu_latency == 2:
            s._pipe_occupied = True
            s._pipe_resp = BPUPredictResp(bpu_predict_resp_valid=False)
            s._pipe_stage1 = {
                "pc": pc,
                "seqnum": seqnum,
                "tid": tid,
                "btb_hit": btb_hit,
                "btb_target": btb_target,
                "branch_type": branch_type,
                "is_call": is_call,
                "is_return": is_return,
                "is_indirect": is_indirect,
                "is_uncond": is_uncond,
                "cond_taken": cond_taken,
                "cond_hist_idx": cond_hist_idx,
            }
            return s._pipe_resp

        # --- 1-cycle mode: complete prediction immediately ---
        return s._complete_prediction(
            pc,
            seqnum,
            tid,
            btb_hit,
            btb_target,
            branch_type,
            is_call,
            is_return,
            is_indirect,
            is_uncond,
            cond_taken,
            cond_hist_idx,
        )

    def _complete_prediction(
        s,
        pc,
        seqnum,
        tid,
        btb_hit,
        btb_target,
        branch_type,
        is_call,
        is_return,
        is_indirect,
        is_uncond,
        cond_taken,
        cond_hist_idx,
    ):
        """Complete the prediction pipeline (Stage 2 in 2-cycle mode,
        or the entire pipeline in 1-cycle mode).

        Performs: RAS push/pop, iPred lookup, target mux, speculative
        history update, and history allocation.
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
                ras_hist_idx = push_resp.ras_push_hist_idx
                # Call target comes from BTB (already set)

            if pred_taken and is_return:
                # Pop RAS
                pop_resp = s.ras.pop_req(
                    RASPopReq(
                        ras_pop_valid=True,
                        ras_pop_tid=tid,
                    )
                )
                ras_hist_idx = pop_resp.ras_pop_hist_idx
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
                        iPred_lookup_seqnum=seqnum,
                    )
                )
                ind_hist_idx = ipred_resp.iPred_lookup_hist_idx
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
                    cPred_update_hist_idx=cond_hist_idx,
                )
            )
            if s.ipred is not None and ind_hist_idx >= 0:
                s.ipred.spec_update_req(
                    IPredSpecUpdateReq(
                        iPred_spec_update_valid=True,
                        iPred_spec_update_pc=pc,
                        iPred_spec_update_tid=tid,
                        iPred_spec_update_seqnum=seqnum,
                        iPred_spec_update_taken=pred_taken,
                        iPred_spec_update_target=target,
                        iPred_spec_update_br_type=branch_type,
                        iPred_spec_update_hist_idx=ind_hist_idx,
                    )
                )

        # Step 8: Allocate PredictorHistory entry
        hist_idx = s._hist_alloc(tid)
        if hist_idx >= 0:
            s.hist_buf[hist_idx] = {
                "valid": True,
                "seqnum": seqnum,
                "tid": tid,
                "pc": pc,
                "type": branch_type if branch_detected else BranchType.NoBranch,
                "call": is_call,
                "uncond": is_uncond,
                "predTaken": pred_taken,
                "actuallyTaken": pred_taken,
                "condPred": cond_taken,
                "btbHit": btb_hit,
                "targetProvider": target_provider,
                "mispredict": False,
                "target": target,
                "instSize": 4,
                "condHistIdx": cond_hist_idx,
                "indHistIdx": ind_hist_idx,
                "rasHistIdx": ras_hist_idx,
            }

        # Step 9: Return BPUPredictResp
        return BPUPredictResp(
            bpu_predict_resp_valid=True,
            bpu_predict_taken=pred_taken,
            bpu_predict_target=target,
            bpu_predict_hist_ptr=hist_idx if hist_idx >= 0 else 0,
            bpu_hist_full=(hist_idx < 0),
            bpu_predict_req_ready=True,
        )

    # ------------------------------------------------------------------
    # 2-cycle pipeline: get response after pipeline advances
    # ------------------------------------------------------------------

    def get_pipeline_response(s):
        """Get the prediction response from the pipeline register.

        In 2-cycle mode, call this after apply_update_ff() to retrieve
        the completed prediction. Clears the pipeline occupied flag.
        """
        resp = s._pipe_resp
        if s._pipe_occupied and resp.bpu_predict_resp_valid:
            s._pipe_occupied = False
        return resp

    # ------------------------------------------------------------------
    # btb_lookup (combinational — for BAC)
    # ------------------------------------------------------------------

    def _btb_lookup(s, req):
        """Standalone BTB lookup for BAC. Returns branch metadata."""
        if not req.bpu_btb_lookup_req_valid:
            return BPUBTBLookupResp()

        pc = req.bpu_btb_lookup_pc
        tid = req.bpu_btb_lookup_tid
        btb_req = BTBAccessReq(
            btb_access_req_valid=True,
            btb_access_pc=pc,
            btb_access_tid=tid,
        )
        btb_resp = s.btb.access_req(btb_req)

        if btb_resp.btb_access_hit:
            return BPUBTBLookupResp(
                bpu_btb_lookup_resp_valid=True,
                bpu_btb_lookup_inst_type=btb_resp.btb_access_type,
                bpu_btb_lookup_is_call=btb_resp.btb_access_is_call,
                bpu_btb_lookup_is_return=btb_resp.btb_access_is_return,
                bpu_btb_lookup_inst_size=btb_resp.btb_access_inst_size,
                bpu_btb_lookup_is_uncond=btb_resp.btb_access_is_uncond,
            )
        return BPUBTBLookupResp(bpu_btb_lookup_resp_valid=False)

    # ------------------------------------------------------------------
    # placeholder (combinational)
    # ------------------------------------------------------------------

    def _placeholder(s, req):
        """Spec Section 2.8: Allocate cPred checkpoint without prediction.

        branchPlaceholder() does NOT allocate a PredictorHistory — the
        history object is created separately and may be inserted via
        insertPredictorHistory() later. This function only delegates to
        the conditional predictor's placeholder method and returns the
        cPred checkpoint index.
        """
        if not req.bpu_placeholder_valid:
            return BPUPlaceholderResp()

        pc = req.bpu_placeholder_pc
        tid = req.bpu_placeholder_tid

        # Allocate conditional predictor checkpoint only
        cpred_resp = s.cpred.placeholder_req(
            CPredPlaceholderReq(
                cPred_placeholder_valid=True,
                cPred_placeholder_pc=pc,
                cPred_placeholder_tid=tid,
                cPred_placeholder_uncond=req.bpu_placeholder_is_uncond,
            )
        )

        # Return the cPred checkpoint index (NOT a BPU history index)
        return BPUPlaceholderResp(
            bpu_placeholder_resp_hist=cpred_resp.cPred_placeholder_hist_idx,
        )

    # ------------------------------------------------------------------
    # Buffered operations (for @update_ff processing)
    # ------------------------------------------------------------------

    def _buffer_update(s, req):
        """Buffer an update request for @update_ff processing."""
        s._pending_updates.append(req)

    def _buffer_squash(s, req):
        """Buffer a squash request for @update_ff processing."""
        s._pending_squashes.append(req)

    def _buffer_insert(s, req):
        """Buffer an insert request for @update_ff processing."""
        s._pending_inserts.append(req)

    def _buffer_squash_history(s, **kwargs):
        """Buffer a squash_history request for @update_ff processing."""
        s._pending_squash_history.append(kwargs)

    def _buffer_drain_complete(s, req):
        """Return True when all history buffers and checkpoint SRAMs are empty."""
        # req intentionally unused: drain_complete is a signal-only interface
        # Check BPU history buffer (global)
        if s.hist_count != 0:
            return False

        # Check cpred checkpoint SRAM
        if not s.cpred._chkpt.is_empty():
            return False

        # Check RAS checkpoint SRAM
        if not s.ras.ckpt_sram.is_empty():
            return False

        # Check ipred checkpoint SRAM (if exists)
        if s.ipred is not None and not s.ipred._ckpt_sram.is_empty():
            return False

        return True

    # ------------------------------------------------------------------
    # @update_ff simulation helper
    # ------------------------------------------------------------------

    def apply_update_ff(s):
        """Apply all buffered @update_ff operations.

        In the real PyMTL3 runtime, @update_ff is invoked automatically
        at the clock edge. In the mock environment, tests call this
        explicitly to flush pending operations.

        For 2-cycle pipeline mode, this also advances the pipeline
        registers (Stage 1 → Stage 2).
        """
        # Priority order for same-cycle operations:
        # 1. squash — bulk squash from tail (highest priority, removes speculative entries)
        # 2. update — commit from head
        # 3. insert — allocate new entry (lowest priority)
        # Rationale: squash must take effect before update to prevent committing squashed entries.
        # Advance 2-cycle pipeline if occupied
        if (
            s.bpu_latency == 2
            and s._pipe_occupied
            and hasattr(s, "_pipe_stage1")
        ):
            stg1 = s._pipe_stage1
            s._pipe_resp = s._complete_prediction(
                stg1["pc"],
                stg1["seqnum"],
                stg1["tid"],
                stg1["btb_hit"],
                stg1["btb_target"],
                stg1["branch_type"],
                stg1["is_call"],
                stg1["is_return"],
                stg1["is_indirect"],
                stg1["is_uncond"],
                stg1["cond_taken"],
                stg1["cond_hist_idx"],
            )
            del s._pipe_stage1

        # Process squashes first (they may remove entries that updates would commit)
        for req in s._pending_squashes:
            s._do_squash(req)
        s._pending_squashes.clear()

        # Process updates
        for req in s._pending_updates:
            s._do_update(req)
        s._pending_updates.clear()

        # Process inserts
        for req in s._pending_inserts:
            s._do_insert(req)
        s._pending_inserts.clear()

        # Process squash_history requests
        for kwargs in s._pending_squash_history:
            s._do_squash_history(kwargs)
        s._pending_squash_history.clear()

        # Flush buffered performance counters to state
        s.perf_branches += s._pending_perf_branches
        s._pending_perf_branches = 0

        # Process sub-component @update_ff
        s.btb.seq_process_pending()
        s.cpred.apply_update_ff()
        # Process RAS deferred squash/commit buffers
        for req in s.ras._squash_buf:
            s.ras._process_squash(req)
        s.ras._squash_buf.clear()
        for req in s.ras._commit_buf:
            s.ras._process_commit(req)
        s.ras._commit_buf.clear()
        if s.ipred is not None:
            s.ipred.apply_update_ff()

    # ------------------------------------------------------------------
    # @update_ff implementations
    # ------------------------------------------------------------------

    def _do_update(s, req):
        """Spec Section 2.4: Update (commit) flow.

        Walk history from head forward, commit entries with seqnum <= done_seqnum.
        For each: cPred train, iPred commit, RAS commit, BTB update.
        """
        if not req.bpu_update_valid:
            return

        tid = req.bpu_update_tid
        done_seqnum = req.bpu_update_done_seqnum

        # Walk head→tail (oldest→newest) because commit processes in-order
        # Parallel scan: OK for small N (max_hist_depth typically <= 64)
        for _ in range(s.max_hist_depth):
            if s.hist_count == 0:
                break
            entry = s.hist_buf[s.hist_head]
            if not entry["valid"] or entry["seqnum"] > done_seqnum:
                break

            # Train conditional predictor
            if entry["condHistIdx"] >= 0:
                s.cpred.train_req(
                    CPredTrainReq(
                        cPred_train_valid=True,
                        cPred_train_pc=entry["pc"],
                        cPred_train_tid=tid,
                        cPred_train_taken=entry["actuallyTaken"],
                        cPred_train_hist_idx=entry["condHistIdx"],
                        cPred_train_squashed=False,
                        cPred_train_target=entry["target"],
                    )
                )

            # Commit indirect predictor
            if s.ipred is not None and entry["indHistIdx"] >= 0:
                s.ipred.commit_req(
                    IPredCommitReq(
                        iPred_commit_valid=True,
                        iPred_commit_tid=tid,
                        iPred_commit_seqnum=entry["seqnum"],
                        iPred_commit_hist_idx=entry["indHistIdx"],
                    )
                )

            # Commit RAS
            if entry["rasHistIdx"] >= 0:
                s.ras.commit_req(
                    RASCommitReq(
                        ras_commit_valid=True,
                        ras_commit_tid=tid,
                        ras_commit_mispredict=entry["mispredict"],
                        ras_commit_br_type=entry["type"],
                        ras_commit_hist_idx=entry["rasHistIdx"],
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
                            btb_update_inst_size=entry["instSize"],
                        )
                    )

            # Spec Section 3.6: Increment mispredict counter on commit
            if entry["mispredict"]:
                s.perf_mispredicts += 1

            # Release history entry
            s._hist_release_head(tid)

    def _do_insert(s, req):
        """Spec Section 2.9: insertPredictorHistory.

        If bpu_insert_history_valid is True, the entry at
        bpu_insert_history_ptr already exists — just mark it valid.
        Otherwise, allocate a new entry at the tail.
        """
        tid = req.bpu_insert_history_tid
        if req.bpu_insert_history_valid:
            # Use the provided history pointer — entry already exists
            hist_ptr = req.bpu_insert_history_ptr
            if 0 <= hist_ptr < s.max_hist_depth:
                s.hist_buf[hist_ptr]["valid"] = True
        else:
            # Allocate a new entry at the tail
            hist_idx = s._hist_alloc(tid)
            if hist_idx >= 0:
                s.hist_buf[hist_idx] = {
                    "valid": True,
                    "seqnum": 0,
                    "tid": tid,
                    "pc": 0,
                    "type": BranchType.NoBranch,
                    "call": False,
                    "uncond": False,
                    "predTaken": False,
                    "actuallyTaken": False,
                    "condPred": False,
                    "btbHit": False,
                    "targetProvider": TargetProvider.NoTarget,
                    "mispredict": False,
                    "target": 0,
                    "instSize": 4,
                    "condHistIdx": -1,
                    "indHistIdx": -1,
                    "rasHistIdx": -1,
                }

    def _do_squash_history(s, kwargs):
        """Spec Section 3.3: Single-entry squash by anchor index.

        Squashes a single history entry identified by anchor (hist_ptr).
        Calls squash on RAS, iPred, and cPred for that entry, then
        releases it and updates hist_count/hist_tail.
        """
        valid = kwargs.get("squash_history_valid", False)
        anchor = kwargs.get("squash_history_anchor", -1)

        if not valid or anchor < 0 or anchor >= s.max_hist_depth:
            return

        entry = s.hist_buf[anchor]
        if not entry["valid"]:
            return

        tid = entry["tid"]

        # RAS squash
        if entry["rasHistIdx"] >= 0:
            s.ras.squash_req(
                RASSquashReq(
                    ras_squash_valid=True,
                    ras_squash_tid=tid,
                    ras_squash_hist_idx=entry["rasHistIdx"],
                )
            )

        # iPred squash
        if s.ipred is not None and entry["indHistIdx"] >= 0:
            s.ipred.squash_req(
                IPredSquashReq(
                    iPred_squash_valid=True,
                    iPred_squash_tid=tid,
                    iPred_squash_seqnum=entry["seqnum"],
                    iPred_squash_hist_idx=entry["indHistIdx"],
                )
            )

        # cPred squash
        if entry["condHistIdx"] >= 0:
            s.cpred.squash_req(
                CPredSquashReq(
                    cPred_squash_valid=True,
                    cPred_squash_tid=tid,
                    cPred_squash_hist_idx=entry["condHistIdx"],
                )
            )

        # Release the history entry
        s.hist_buf[anchor] = _make_hist_entry()
        s.hist_count -= 1

        # Adjust tail if this was the tail entry
        if anchor == (s.hist_tail - 1) % s.max_hist_depth:
            s.hist_tail = (s.hist_tail - 1) % s.max_hist_depth

    def _do_squash(s, req):
        """Spec Section 2.5: Squash flow.

        Simple squash (type=0): Walk history from tail backward, squash
        entries with seqnum > squash_seqnum.

        Corrective squash (type=1): Same as simple + correct the mispredicted
        branch.
        """
        if not req.bpu_squash_valid:
            return

        tid = req.bpu_squash_tid
        squash_seqnum = req.bpu_squash_seqnum
        squash_type = req.bpu_squash_type

        # Walk tail→head (youngest→oldest) because squash must remove the most recent speculative entries first
        # Parallel scan: OK for small N (max_hist_depth typically <= 64)
        for _ in range(s.max_hist_depth):
            if s.hist_count == 0:
                break
            tail_idx = (s.hist_tail - 1) % s.max_hist_depth
            entry = s.hist_buf[tail_idx]
            if not entry["valid"] or entry["seqnum"] <= squash_seqnum:
                break

            # RAS squash (if rasHistIdx valid)
            if entry["rasHistIdx"] >= 0:
                s.ras.squash_req(
                    RASSquashReq(
                        ras_squash_valid=True,
                        ras_squash_tid=tid,
                        ras_squash_hist_idx=entry["rasHistIdx"],
                    )
                )

            # iPred squash (if indHistIdx valid)
            if s.ipred is not None and entry["indHistIdx"] >= 0:
                s.ipred.squash_req(
                    IPredSquashReq(
                        iPred_squash_valid=True,
                        iPred_squash_tid=tid,
                        iPred_squash_seqnum=entry["seqnum"],
                        iPred_squash_hist_idx=entry["indHistIdx"],
                    )
                )

            # cPred squash
            if entry["condHistIdx"] >= 0:
                s.cpred.squash_req(
                    CPredSquashReq(
                        cPred_squash_valid=True,
                        cPred_squash_tid=tid,
                        cPred_squash_hist_idx=entry["condHistIdx"],
                    )
                )

            # Release history entry
            s._hist_release_tail(tid)

        # Corrective squash: correct the mispredicted branch
        if squash_type == 1:
            # Find the entry at squash_seqnum
            # Parallel scan: OK for small N (hist_count typically <= 64)
            idx = s.hist_head
            for _ in range(s.hist_count):
                entry = s.hist_buf[idx]
                if entry["valid"] and entry["seqnum"] == squash_seqnum:
                    # Mark as mispredict
                    entry["mispredict"] = True
                    entry["actuallyTaken"] = req.bpu_squash_taken
                    entry["target"] = req.bpu_squash_target

                    # cPred train with squash=True
                    if entry["condHistIdx"] >= 0:
                        s.cpred.train_req(
                            CPredTrainReq(
                                cPred_train_valid=True,
                                cPred_train_pc=entry["pc"],
                                cPred_train_tid=tid,
                                cPred_train_taken=req.bpu_squash_taken,
                                cPred_train_hist_idx=entry["condHistIdx"],
                                cPred_train_squashed=True,
                                cPred_train_target=req.bpu_squash_target,
                            )
                        )

                    # iPred correct
                    if s.ipred is not None and entry["indHistIdx"] >= 0:
                        s.ipred.correct_req(
                            IPredCorrectReq(
                                iPred_correct_valid=True,
                                iPred_correct_pc=entry["pc"],
                                iPred_correct_tid=tid,
                                iPred_correct_seqnum=squash_seqnum,
                                iPred_correct_taken=req.bpu_squash_taken,
                                iPred_correct_target=req.bpu_squash_target,
                                iPred_correct_br_type=entry["type"],
                                iPred_correct_hist_idx=entry["indHistIdx"],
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
                                btb_update_inst_size=entry["instSize"],
                            )
                        )

                    break
                idx = (idx + 1) % s.max_hist_depth

    def _ras_correct(s, entry, req, tid):
        """RAS correction logic (Spec Section 2.5 case table).

        Case 1: actuallyTaken=True, rasHistIdx=-1 → push (call) or pop (return)
        Case 2: actuallyTaken=True, rasHistIdx>=0 → no correction
        Case 3: actuallyTaken=False, rasHistIdx=-1 → no correction
        Case 4: actuallyTaken=False, rasHistIdx>=0 → squash (undo)
        """
        actually_taken = req.bpu_squash_taken
        ras_idx = entry["rasHistIdx"]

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
        elif actually_taken and ras_idx >= 0:
            # Case 2: no correction needed
            pass
        elif not actually_taken and ras_idx == -1:
            # Case 3: no correction needed
            pass
        elif not actually_taken and ras_idx >= 0:
            # Case 4: squash (undo the RAS operation)
            s.ras.squash_req(
                RASSquashReq(
                    ras_squash_valid=True,
                    ras_squash_tid=tid,
                    ras_squash_hist_idx=ras_idx,
                )
            )
