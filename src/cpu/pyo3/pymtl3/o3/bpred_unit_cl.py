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
    RASPushResp,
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


@dataclass
class DrainCompleteResp:
    """Drain complete response (replaces bare bool for CL interface type-safety)."""
    complete: bool = False


@dataclass
class PipeStage1Data:
    """2-cycle pipeline Stage 1 data (replaces dict for R33)."""
    pc: int = 0
    tid: int = 0
    btb_hit: bool = False
    btb_target: int = 0
    branch_type: int = 0
    is_call: bool = False
    is_return: bool = False
    is_indirect: bool = False
    is_uncond: bool = False
    cond_taken: bool = False
    cond_bb_idx: int = -1
    btb_inst_size: int = 1


class BPredUnitCL(Component):
    """Branch Predictor Unit — Cycle-Level orchestrator.

    Parameters
    ----------
    cfg_cpred_type : str
        Conditional predictor type: "gshare", "bimodal", or "tage".
    cfg_ipred_type : str or None
        Indirect predictor type: None or "simple".
    cfg_bpu_latency : int
        Pipeline depth: 1 or 2 cycles.
    cfg_btb_entries, cfg_btb_ways, cfg_btb_tag_bits : int
        BTB configuration.
    cfg_ras_depth : int
        RAS depth per thread.
    cfg_gshare_ghr_width, cfg_gshare_num_counters : int
        Gshare configuration.
    cfg_ipred_num_entries, cfg_ipred_assoc : int
        Indirect predictor configuration.
    cfg_max_hist_depth : int
        Depth of the predictor history StorageManager (linked-list SRAM).
    cfg_num_threads : int
        Number of hardware threads.
    cfg_requiresBTBHit : bool
        If True, RAS/iPred only activate on BTB hit.
    cfg_updateBTBAtSquash : bool
        If True, BTB is updated at squash time; otherwise at commit.
    cfg_speculativeHistUpdate : bool
        If True, conditional predictor history is updated speculatively.

    Interface Contract
    ------------------
    - predict_req: combinational; returns BPUPredictResp
    - update_req: buffers update for @update_ff; always rdy
    - squash_req: buffers squash for @update_ff; rdy when no pending squash
    - squash_resp: returns combinational response from _buffer_squash
    - drain_complete_req: returns DrainCompleteResp when all BPU queues are empty

    State Invariants
    ----------------
    - _reg_* is only written by @update_ff (registered state)
    - _next_* is written by _predict (next-state wires)
    - _pending_pu_req / _pending_ps_req (fixed-size arrays) are consumed by @update_ff
    - _pending_squash_resp is a combinational response wire (not persistent state)
    - _pending_placeholder_preallocated is set in _buffer_squash, consumed in _do_squash_placeholder
    """

    def construct(
        s,
        cfg_cpred_type="gshare",
        cfg_ipred_type=None,
        cfg_bpu_latency=1,
        cfg_btb_entries=64,
        cfg_btb_ways=4,
        cfg_btb_tag_bits=16,
        cfg_ras_depth=8,
        cfg_gshare_ghr_width=20,
        cfg_gshare_num_counters=4096,
        cfg_ipred_num_entries=64,
        cfg_ipred_assoc=4,
        cfg_max_hist_depth=64,
        cfg_num_threads=1,
        cfg_requiresBTBHit=True,
        cfg_updateBTBAtSquash=False,
        cfg_speculativeHistUpdate=True,
    ):
        s.cfg_cpred_type = cfg_cpred_type
        s.cfg_ipred_type = cfg_ipred_type
        s.cfg_bpu_latency = cfg_bpu_latency
        s.cfg_requiresBTBHit = cfg_requiresBTBHit
        s.cfg_updateBTBAtSquash = cfg_updateBTBAtSquash
        s.cfg_speculativeHistUpdate = cfg_speculativeHistUpdate
        s.cfg_num_threads = cfg_num_threads
        s.cfg_max_hist_depth = cfg_max_hist_depth
        s.inst_shift = 2  # RISC-V

        # Local helpers for fresh default responses and external type wrappers
        def _new_squash_resp():
            """Fresh default BPUSquashResp."""
            return BPUSquashResp()

        def _new_predict_resp():
            """Fresh default BPUPredictResp."""
            return BPUPredictResp()

        def _busy_predict_resp():
            """BPUPredictResp with hist_full=True."""
            return BPUPredictResp(bpu_predict_resp_valid=False, bpu_hist_full=True)

        def _nrdy_predict_resp():
            """BPUPredictResp with req_ready=False."""
            return BPUPredictResp(bpu_predict_resp_valid=False, bpu_predict_req_ready=False)

        def _empty_predict_resp():
            """BPUPredictResp with resp_valid=False."""
            return BPUPredictResp(bpu_predict_resp_valid=False)

        def _make_btb_access_req(pc, tid):
            """BTB access request with valid=True."""
            return BTBAccessReq(btb_access_req_valid=True, btb_access_pc=pc, btb_access_tid=tid)

        def _make_cpred_lookup_req(pc, tid):
            """CPred lookup request with valid=True."""
            return CPredLookupReq(cPred_lookup_req_valid=True, cPred_lookup_pc=pc, cPred_lookup_tid=tid)

        def _make_pipe_stage1(**kw):
            """PipeStage1Data with given keyword args."""
            return PipeStage1Data(**kw)

        def _make_squash_resp_valid(bb_idx):
            """BPUSquashResp with valid=True and given bb_idx."""
            return BPUSquashResp(bpu_squash_resp_valid=True, bpu_squash_resp_bb_idx=bb_idx)

        def _make_squash_resp_invalid():
            """BPUSquashResp with valid=False."""
            return BPUSquashResp(bpu_squash_resp_valid=False, bpu_squash_resp_bb_idx=-1)

        def _make_drain_resp(complete):
            """DrainCompleteResp with given complete flag."""
            return DrainCompleteResp(complete=complete)

        def _make_hist_entry():
            """Factory for a default PredictorHistory entry."""
            return PredictorHistoryEntry()

        def _make_new_hist_entry(**kw):
            """PredictorHistoryEntry with given keyword args."""
            return PredictorHistoryEntry(**kw)

        if cfg_max_hist_depth & (cfg_max_hist_depth - 1) != 0:
            raise ValueError(
                f"max_hist_depth must be power of 2 for modulo indexing, got {cfg_max_hist_depth}"
            )

        # --- Sub-components ---
        s.btb = BTBCL(
            cfg_num_entries=cfg_btb_entries,
            cfg_assoc=cfg_btb_ways,
            cfg_tag_bits=cfg_btb_tag_bits,
            cfg_inst_shift=s.inst_shift,
            cfg_num_threads=cfg_num_threads,
        )

        s.ras = RASCL(    # cl_check: allow R30
            cfg_depth=cfg_ras_depth,
            cfg_checkpoint_with_addr=True,
            cfg_num_threads=cfg_num_threads,
            cfg_hist_depth=cfg_max_hist_depth,
        ) 

        # BTB access delegation (for BAC's fetch-target scanning)
        # BAC calls this instead of reaching through to s.btb directly.
        def _btb_access_method(req):
            return s.btb_access(req)


        s.btb_access_req = CalleeIfcCL(
            method=_btb_access_method, rdy=lambda: True, Type=BTBAccessResp
        )

        if cfg_cpred_type == "gshare":
            s.cpred = GshareCL(
                cfg_ghr_width=cfg_gshare_ghr_width,
                cfg_num_counters=cfg_gshare_num_counters,
                cfg_inst_shift=s.inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_max_hist_depth,
            )
        elif cfg_cpred_type == "bimodal":
            s.cpred = BimodalCL(
                cfg_num_entries=cfg_gshare_num_counters,
                cfg_inst_shift=s.inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_max_hist_depth,
            )
        elif cfg_cpred_type == "tage":
            s.cpred = TAGECL(
                cfg_inst_shift=s.inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_max_hist_depth,
            )
        else:
            raise ValueError(f"Unknown cpred_type: {cfg_cpred_type}")

        if cfg_ipred_type == "simple":
            s.ipred = SimpleIndirectPredictorCL(
                cfg_num_entries=cfg_ipred_num_entries,
                cfg_assoc=cfg_ipred_assoc,
                cfg_inst_shift=s.inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_max_hist_depth,
            )
        else:
            s.ipred = None

        # --- PredictorHistory StorageManager (linked-list SRAM, per-thread head/tail) ---
        # Spec reference: Frontend Block Spec v2.0 Section 2.2
        s.hist_buf = StorageManager(  # cl_check: allow R30
            cfg_depth=cfg_max_hist_depth,
            cfg_num_threads=cfg_num_threads,
            cfg_entry_factory=_make_hist_entry,
            cfg_max_allocs_per_cycle=8,
            cfg_max_inserts_per_cycle=1,
        )

        # --- CallerIfcCL forwarding ports (satisfies R26: use ifc ports) ---
        # NOTE: non-private names required so PyMTL3 sets elaborate_top
        # (see __setattr_for_elaborate__: name[0] != '_' filter).
        s.btb_access = CallerIfcCL()
        s.btb_access //= s.btb.access_req

        s.hist_buf_is_full = CallerIfcCL()
        s.hist_buf_is_full //= s.hist_buf.is_full

        s.hist_buf_get_by_index = CallerIfcCL()
        s.hist_buf_get_by_index //= s.hist_buf.get_by_index

        s.hist_buf_insert_after = CallerIfcCL()
        s.hist_buf_insert_after //= s.hist_buf.insert_after

        s.hist_buf_head = CallerIfcCL()
        s.hist_buf_head //= s.hist_buf.head

        s.hist_buf_alloc = CallerIfcCL()
        s.hist_buf_alloc //= s.hist_buf.alloc

        s.hist_buf_is_empty = CallerIfcCL()
        s.hist_buf_is_empty //= s.hist_buf.is_empty

        s.hist_buf_release_head = CallerIfcCL()
        s.hist_buf_release_head //= s.hist_buf.release_head

        s.hist_buf_squash_to = CallerIfcCL()
        s.hist_buf_squash_to //= s.hist_buf.squash_to

        s.ras_push_req = CallerIfcCL()
        s.ras_push_req //= s.ras.push_req

        s.ras_pop_req = CallerIfcCL()
        s.ras_pop_req //= s.ras.pop_req

        s.ras_commit_req = CallerIfcCL()
        s.ras_commit_req //= s.ras.commit_req

        s.ras_squash_to_req = CallerIfcCL()
        s.ras_squash_to_req //= s.ras.squash_to_req

        s.btb_update_req = CallerIfcCL()
        s.btb_update_req //= s.btb.update_req

        # --- Buffered operations for @update_ff (fixed-size arrays) ---
        # One slot per thread: at most one update per thread per cycle.
        s._pending_pu_req = [None] * cfg_num_threads
        s._pending_pu_count = 0
        s._pending_ps_req = [None] * 2
        s._pending_ps_count = 0

        # --- Update FSM (multi-cycle commit walk) ---
        # Processes one history entry per cycle per thread.
        # Squashes cancel the active walk for the squashed thread.
        s._next_update_fsm_active = [False] * cfg_num_threads
        s._next_update_fsm_bb_idx = [0] * cfg_num_threads

        # --- Squash response (type=2 placeholder returns allocated bb_idx) ---
        s._pending_squash_resp = _new_squash_resp()
        # Flag: set by _buffer_squash when it pre-allocates a placeholder index
        # (type=2).  _do_squash_placeholder checks this flag to skip insert_after.
        s._pending_placeholder_preallocated = False

        # --- Performance counters ---
        s.perf_branches = 0
        s.perf_mispredicts = 0
        s._pending_perf_branches = 0  # buffered for @update_ff

        # --- 2-cycle pipeline registers ---
        # _reg_* is only written by @update_ff (registered state).
        # _next_* is written by _predict (next-state wires).
        s._state_reg_pipe_occupied = False
        s._state_reg_pipe_resp = _new_predict_resp()
        s._state_reg_pipe_stage1 = None
        s._pending_pipe_occupied = False
        s._pending_pipe_resp = _new_predict_resp()
        s._pending_pipe_stage1 = None
        s._pending_pipe_stage1_to_complete = None

        # ------------------------------------------------------------------
        # CalleeIfcCL methods (defined inside construct per CL discipline)
        # ------------------------------------------------------------------

        def _predict(req):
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
                return _new_predict_resp()

            pc = req.bpu_predict_pc
            tid = req.bpu_predict_tid

            # Spec Section 5.2.1: Check history buffer full BEFORE any sub-predictor ops
            if s.hist_buf_is_full():
                return _busy_predict_resp()

            # In 2-cycle mode, reject if pipeline is occupied
            if cfg_bpu_latency == 2 and s._pending_pipe_occupied:
                return _nrdy_predict_resp()

            # Spec Section 3.6: Buffer branch counter increment for @update_ff
            s._pending_perf_branches += 1

            # Step 1: BTB lookup
            btb_req = _make_btb_access_req(pc, tid)
            btb_resp = s.btb_access(btb_req)

            btb_hit = btb_resp.btb_access_hit
            btb_target = btb_resp.btb_access_target
            branch_type = btb_resp.btb_access_type
            is_call = btb_resp.btb_access_is_call
            is_return = btb_resp.btb_access_is_return
            is_indirect = btb_resp.btb_access_is_indirect
            is_uncond = btb_resp.btb_access_is_uncond

            # Step 2: Conditional predictor lookup (parallel)
            cpred_req = _make_cpred_lookup_req(pc, tid)
            cpred_resp = s.cpred.lookup_req(cpred_req)
            cond_taken = cpred_resp.cPred_lookup_taken
            cond_bb_idx = cpred_resp.cPred_lookup_bb_idx

            # In 2-cycle mode, latch Stage 1 results and defer Stage 2
            if cfg_bpu_latency == 2:
                s._pending_pipe_occupied = True
                s._pending_pipe_resp = _empty_predict_resp()
                s._pending_pipe_stage1 = _make_pipe_stage1(
                    pc=pc,
                    tid=tid,
                    btb_hit=btb_hit,
                    btb_target=btb_target,
                    branch_type=branch_type,
                    is_call=is_call,
                    is_return=is_return,
                    is_indirect=is_indirect,
                    is_uncond=is_uncond,
                    cond_taken=cond_taken,
                    cond_bb_idx=cond_bb_idx,
                    btb_inst_size=btb_resp.btb_access_inst_size,
                )
                return s._pending_pipe_resp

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

        def _buffer_update(req):
            """Buffer an update request for @update_ff processing."""
            assert s._pending_pu_count < len(s._pending_pu_req), (
                f"BPredUnitCL: pending update buffer full "
                f"(max={len(s._pending_pu_req)})"
            )
            s._pending_pu_req[s._pending_pu_count] = req
            s._pending_pu_count += 1

        def _buffer_squash(req):
            """Buffer a squash request for @update_ff processing.

            Same-cycle response:
              - type=0/1 (simple/corrective): O(1) — always succeeds.
                Sets _pending_squash_resp with valid=True immediately.
              - type=2 (placeholder): tries insert_after() immediately.
                If StorageManager has space, sets _pending_squash_resp with valid=True
                and the allocated bb_idx.  If full, sets _pending_squash_resp with
                valid=False — BAC must retry next cycle.

            Flow control: squash_req.rdy() returns False when _pending_ps_count > 0
            is non-empty (one outstanding squash at a time).
            """
            if not req.bpu_squash_valid:
                s._pending_squash_resp = _new_squash_resp()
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
                if bb_idx >= 0 and bb_idx < cfg_max_hist_depth:
                    entry = s.hist_buf_get_by_index(bb_idx)
                    if entry is not None and entry.valid:
                        anchor_entry = entry
                new_cond_idx = -1
                if anchor_entry is not None and anchor_entry.condBbIdx >= 0:
                    new_cond_idx = anchor_entry.condBbIdx + 1

                try:
                    new_bb_idx = s.hist_buf_insert_after(
                        tid,
                        bb_idx,  # anchor bb_idx from FTQ
                        data=_make_new_hist_entry(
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
                    s._pending_squash_resp = _make_squash_resp_valid(new_bb_idx)
                    s._pending_placeholder_preallocated = True
                except RuntimeError:
                    # StorageManager full — cannot allocate placeholder this cycle
                    s._pending_squash_resp = _make_squash_resp_invalid()
                    # Do NOT buffer the request — BAC will retry next cycle
                    return
            else:
                # Type=0/1: O(1) — always succeeds.
                # No SRAM validation here — the entry may still be in the
                # pending allocation buffer (not yet committed by @update_ff).
                # _do_squash validates and handles invalid entries gracefully.
                s._pending_squash_resp = _make_squash_resp_valid(bb_idx)

            # Buffer for @update_ff processing (actual state mutation)
            assert s._pending_ps_count < len(s._pending_ps_req), (
                f"BPredUnitCL: pending squash buffer full "
                f"(max={len(s._pending_ps_req)})"
            )
            s._pending_ps_req[s._pending_ps_count] = req
            s._pending_ps_count += 1

        def _drain_complete(_req):
            # _req unused: drain_complete is stateless
            """Spec Section 3.7: drain_complete.

            Returns DrainCompleteResp with complete=True when all BPU
            internal queues are empty:
            (1) hist_buf empty for all threads,
            (2) all sub-predictor checkpoint SRAMs empty,
            (3) no in-flight prediction requests.
            """
            # Check hist_buf
            if any(s.hist_buf_head(t) != StorageManager.INVALID for t in range(cfg_num_threads)):
                return _make_drain_resp(False)
            # Check cpred checkpoint SRAM (gshare/bimodal use _chkpt, tage uses _chkpt)
            if hasattr(s.cpred, "_chkpt"):
                if any(s.cpred.chkpt.head(t) != StorageManager.INVALID for t in range(cfg_num_threads)):
                    return _make_drain_resp(False)
            # Check ipred checkpoint SRAM
            if s.ipred is not None:
                if hasattr(s.ipred, "_ckpt_sram"):
                    if any(s.ipred.ckpt_sram.head(t) != StorageManager.INVALID for t in range(cfg_num_threads)):
                        return _make_drain_resp(False)
            # Check RAS checkpoint SRAM
            if any(s.ras.ckpt_sram.head(t) != StorageManager.INVALID for t in range(cfg_num_threads)):
                return _make_drain_resp(False)
            # No in-flight prediction
            if s._state_reg_pipe_occupied or s._pending_pipe_occupied:
                return _make_drain_resp(False)
            return _make_drain_resp(True)

        # --- Interface ports ---
        s.predict_req = CalleeIfcCL(
            method=_predict,
            rdy=lambda: s._pending_perf_branches < 1024
                       and (cfg_bpu_latency != 2 or not s._pending_pipe_occupied)
                       and (cfg_bpu_latency != 2 or s._pending_pipe_stage1 is None)
                       and (cfg_bpu_latency != 2 or not s._pending_pipe_resp.bpu_predict_resp_valid),
            Type=BPUPredictResp,
        )
        s.update_req = CalleeIfcCL(
            method=_buffer_update, rdy=lambda: s._pending_pu_count < len(s._pending_pu_req), Type=None
        )
        s.squash_req = CalleeIfcCL(
            method=_buffer_squash,
            rdy=lambda: s._pending_ps_count < len(s._pending_ps_req) and not s._pending_placeholder_preallocated and s._pending_squash_resp is not None,
            Type=None
        )
        s.squash_resp = CalleeIfcCL(
            method=lambda: s._pending_squash_resp, rdy=lambda: True, Type=BPUSquashResp
        )
        s.drain_complete_req = CalleeIfcCL(
            method=_drain_complete, rdy=lambda: True, Type=DrainCompleteResp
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
            for i in range(s._pending_ps_count):
                s._do_squash(s._pending_ps_req[i])
                # Cancel active FSM walk for squashed thread
                tid = s._pending_ps_req[i].bpu_squash_tid
                s._next_update_fsm_active[tid] = False
            s._pending_ps_count = 0

            # Start new FSM walks from pending updates
            for i in range(s._pending_pu_count):
                req = s._pending_pu_req[i]
                if req.bpu_update_valid:
                    tid = req.bpu_update_tid
                    if not s._next_update_fsm_active[tid]:
                        # Start new walk
                        s._next_update_fsm_active[tid] = True
                        s._next_update_fsm_bb_idx[tid] = req.bpu_update_bb_idx
                    else:
                        # Extend ongoing walk to new bb_idx boundary
                        s._next_update_fsm_bb_idx[tid] = req.bpu_update_bb_idx
            s._pending_pu_count = 0

            # Step each active FSM walk by one entry
            for tid in range(cfg_num_threads):
                if s._next_update_fsm_active[tid]:
                    done = s._do_update_step(tid)
                    if done:
                        s._next_update_fsm_active[tid] = False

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
                s._pending_pu_count = 0
                s._pending_ps_count = 0

                # Clear FSM state
                for tid in range(cfg_num_threads):
                    s._next_update_fsm_active[tid] = False
                    s._next_update_fsm_bb_idx[tid] = 0

                # Reset performance counters
                s.perf_branches = 0
                s.perf_mispredicts = 0
                s._pending_perf_branches = 0

                # Reset squash response and placeholder flag
                s._pending_squash_resp = _new_squash_resp()
                s._pending_placeholder_preallocated = False

                # Reset pipeline registers (both _reg_ and _next_)
                s._state_reg_pipe_occupied = False
                s._state_reg_pipe_resp = _new_predict_resp()
                s._state_reg_pipe_stage1 = None
                s._pending_pipe_occupied = False
                s._pending_pipe_resp = _new_predict_resp()
                s._pending_pipe_stage1 = None
                s._pending_pipe_stage1_to_complete = None
            else:
                # Commit next-state pipeline registers
                s._state_reg_pipe_occupied = s._pending_pipe_occupied
                s._state_reg_pipe_resp = s._pending_pipe_resp
                s._state_reg_pipe_stage1 = s._pending_pipe_stage1

                # Leave flag for @update_once to complete the 2-cycle pipeline
                if (
                    cfg_bpu_latency == 2
                    and s._state_reg_pipe_occupied
                    and s._state_reg_pipe_stage1 is not None
                ):
                    s._pending_pipe_stage1_to_complete = s._state_reg_pipe_stage1

                # Flush buffered performance counters to state
                s.perf_branches += s._pending_perf_branches
                s._pending_perf_branches = 0

        s.up_bpu = up_bpu

        # ------------------------------------------------------------------
        # @update_once — complete 2-cycle pipeline (runs AFTER @update_ff
        # so that _state_reg_pipe_stage1 is committed and readable).
        # Interface calls (_complete_prediction → ras_push_req, etc.) are
        # only allowed in @update_once, not in @update_ff.
        # ------------------------------------------------------------------

        @update_once
        def up_pipeline_complete():
            """Complete 2-cycle pipeline: read committed Stage 1 data and
            perform RAS, iPred, hist_buf operations.

            Only fires when cfg_bpu_latency == 2 and Stage 1 data is
            available (set by up_bpu @update_ff).
            """
            if s.reset:
                return
            if (
                cfg_bpu_latency == 2
                and s._pending_pipe_stage1_to_complete is not None
            ):
                stg1 = s._pending_pipe_stage1_to_complete
                s._pending_pipe_resp = s._complete_prediction(
                    stg1.pc,
                    stg1.tid,
                    stg1.btb_hit,
                    stg1.btb_target,
                    stg1.branch_type,
                    stg1.is_call,
                    stg1.is_return,
                    stg1.is_indirect,
                    stg1.is_uncond,
                    stg1.cond_taken,
                    stg1.cond_bb_idx,
                    btb_inst_size=stg1.btb_inst_size,
                )
                s._pending_pipe_stage1_to_complete = None

        s.up_pipeline_complete = up_pipeline_complete

        s.add_constraints(
            U(up_bpu) < U(up_pipeline_complete),
        )

        def _do_reset_hist_buf():
            s.hist_buf.reset_storage()

        s._do_reset_hist_buf = _do_reset_hist_buf

        # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # @update_ff prediction completion (class-level — not in all_construct_funcs)
    # ------------------------------------------------------------------

    def _complete_prediction(s, pc, tid, btb_hit, btb_target, branch_type,
                              is_call, is_return, is_indirect, is_uncond,
                              cond_taken, cond_bb_idx, btb_inst_size=1):
        """Complete the prediction pipeline (Stage 2 in 2-cycle mode,
        or the entire pipeline in 1-cycle mode).

        Performs: RAS push/pop, iPred lookup, target mux, speculative
        history update, and history allocation via StorageManager.
        """
        # Step 3: If BTB miss and requiresBTBHit, no branch detected
        branch_detected = True
        if not btb_hit and s.cfg_requiresBTBHit:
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
                push_resp = s.ras_push_req(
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
                pop_resp = s.ras_pop_req(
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
        if branch_detected and s.cfg_speculativeHistUpdate:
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
        bb_idx = s.hist_buf_alloc(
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

        Reads from _pending_pipe_* (same-cycle visibility after @update_ff
        commits and advances the pipeline).
        """
        resp = s._pending_pipe_resp
        if s._pending_pipe_occupied and resp.bpu_predict_resp_valid:
            s._pending_pipe_occupied = False
        return resp

    # ------------------------------------------------------------------
    # @update_ff implementations (class-level — not CalleeIfcCL methods)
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
        bb_idx = s._next_update_fsm_bb_idx[tid]

        # Check if walk is complete
        if s.hist_buf_is_empty(tid):
            return True
        curr = s.hist_buf_head(tid)
        if curr == StorageManager.INVALID:
            return True

        entry = s.hist_buf_get_by_index(curr)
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
            s.ras_commit_req(
                RASCommitReq(
                    ras_commit_valid=True,
                    ras_commit_tid=tid,
                    ras_commit_mispredict=entry.mispredict,
                    ras_commit_br_type=entry.type,
                    ras_commit_bb_idx=entry.rasBbIdx,
                )
            )

        # BTB update (if actually taken and not updateBTBAtSquash)
        if entry.actuallyTaken and not s.cfg_updateBTBAtSquash:
            skip_btb_update = False
            if not s.cfg_requiresBTBHit and entry.type == BranchType.Return:
                skip_btb_update = True
            if (
                not s.cfg_requiresBTBHit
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
                s.btb_update_req(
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
        s.hist_buf_release_head(tid)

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
        if bb_idx < 0 or bb_idx >= s.cfg_max_hist_depth:
            return

        entry = s.hist_buf_get_by_index(bb_idx)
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
            s.ras_squash_to_req(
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
        s.hist_buf_squash_to(tid, bb_idx)

        # Step 4: Corrective squash — correct the mispredicted branch
        if squash_type == 1:
            # Re-read entry (squash_to may have invalidated subsequent
            # entries but the anchor entry at bb_idx is preserved)
            entry = s.hist_buf_get_by_index(bb_idx)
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
            if req.bpu_squash_taken and s.cfg_updateBTBAtSquash:
                s.btb_update_req(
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
                s.ras_push_req(
                    RASPushReq(
                        ras_push_valid=True,
                        ras_push_tid=tid,
                        ras_push_return_addr=return_addr,
                    )
                )
            elif entry.type == BranchType.Return:
                s.ras_pop_req(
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
        if anchor_bb_idx >= 0 and anchor_bb_idx < s.cfg_max_hist_depth:
            entry = s.hist_buf_get_by_index(anchor_bb_idx)
            if entry is not None and entry.valid:
                anchor_entry = entry

        # If no valid anchor, use INVALID (-1) so insert_after inserts at head
        if anchor_entry is None:
            anchor_bb_idx = -1  # INVALID -> insert at head of linked list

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
        if not s._pending_placeholder_preallocated:
            s.hist_buf_insert_after(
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
        if req.bpu_squash_taken and s.cfg_updateBTBAtSquash:
            s.btb_update_req(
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
        s._pending_placeholder_preallocated = False
