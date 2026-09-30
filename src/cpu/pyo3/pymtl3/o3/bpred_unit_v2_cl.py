"""BPredUnit_v2 — branch predictor unit orchestrator (v2 frontend, CL level).

Spec reference: BPredUnit_CL_v2_Block_Spec.md (primary; §-cites below are that
document unless prefixed "plan §").  Implements ADR-0047 (+ V2 amendment).

Layers 3-5 of docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §6, one file,
three serial sub-layers:
  L3 `predict_ft` (§3.1)   — ANB entry alloc, batch lookup, terminal select,
                             row bitmap write, k ordered pushes, ANB re-arm.
  L4 `update()`   (§3.3)   — commit-time release (+ the DEFERRED commit train).
  L5 `squash(type=1)` (§3.4) — corrective: train Z at `R.ckpt.ghr`, derive
                             `k_cnt` from the row bitmap, `g'` via
                             `set_ghr_req`, ANB re-arm, truncation, RAS/iPred
                             re-apply, reachability assert.

Design decisions taken here, each with its reason
-------------------------------------------------
1. **`cur_bb_idx` is exposed as a scalar attribute.**  BAC reads
   `s.bpu.cur_bb_idx` as a plain attribute, so the frozen-surface shape is a
   scalar.  The backend state is the per-tid pair
   `_state_cur_bb_idx`/`_next_cur_bb_idx` (spec §2.3 lists `cur_bb_idx[tid]`);
   `numThreads` defaults to 1 (§7) and the composed model is 1-thread, so the
   accessor and the per-tid state cannot disagree.  It reads the LIVE shadow.
   **It is NOT a squash anchor** (corrected 2026-09-25): `cur_bb_idx` names the
   row allocated MOST RECENTLY, while `hist_squash_to` frees rows strictly
   YOUNGER than its anchor, so anchoring here frees the empty set and strands
   every already-allocated row.  Each squash/resteer carries the row of its own
   causing instruction instead, validated in BAC (`_anchor_or_fail`).  The
   former claim that this was "correct by construction" (BAC v2 §1.3/R14) is
   withdrawn — it was the `rv64ua-p-lrsc` row-leak mechanism.
2. **Entry allocation returns synchronously, commits at the pass (§4.1).**
   `predict_ft` is a CalleeIfcCL: it reserves the SM indices and writes only
   `pending_*`; the register effects (`cur_bb_idx`, ANB) are applied by
   `up_process` and committed by `up_commit`.  The RESPONSE carries the row idx
   computed in the callee, so BAC stamps the freshly allocated row on this FT's
   FTQ entry (§1.1 `bb_idx` "post entry-allocation").
3. **`up_process` runs AFTER the callee calls, not before** — the
   `M(<callee>) < U(up_process)` constraints.  A request buffered this tick is
   therefore drained this tick, which is what makes §4.2's "committed at N's
   update pass and visible at N+1" hold for the `_ghr` advance.  **Composition
   note for L6/L9:** the same ordering must be added at the parent as
   `U(bac.up_tick) < U(bpu.up_process)` (BAC issues the calls from its own
   `up_tick`); the symmetric edge §4.6 already names,
   `U(<SM>.up_process) < U(bac.up_tick)`, is unaffected.
4. **One `hist_write_entry` per predict, fully merged.**  The StorageManager's
   `write_entry` REPLACES the whole entry, so the §3.1 step-6 bitmap write
   re-issues the row with `ckpt_idx`/`rasCkIdx`/`indCkIdx` merged in.  (Measured:
   the alloc's pending data IS visible to `get_by_index` in the same cycle, so
   the merge reads the row back rather than reconstructing it.)
5. **`cfg_cpred_type` gate (§7/D8).**  `gshare`/`bimodal` build; anything else
   raises at construct (the bimodal lesson, plan R7).
6. **`cfg_cpred_train_mode` other than `squash` raises at construct** (plan
   D11): commit mode is DEFERRED.  §3.3's commit arm is specified and the
   routing in `_do_update` carries the mode gate so the arm is a total
   decision, but the landing is squash-mode-only and an unsupported config
   fails loudly rather than shipping an untested arm.
7. **`batch_lookup_req`/`update_hist_req` are gated on cond class, not on
   `_ghr`.**  §0's GHR policy: only BTB-hit conditionals push bits.  The batch
   lookup is still issued with ALL keys (§3.1 step 2 is one batch for the whole
   FT) — the returned mask is only CONSULTED for cond classes, because an
   always-taken class is forced 1 regardless of what its counter says (§2.4).

CL 5-layer pattern: callee methods write `pending_*` only; `up_process`
(`@update_once`) reads `state_*` and writes `next_*`; `up_commit` (`@update_ff`)
is the only `state_*` writer.
"""

import os

from pymtl3 import *

from .bimodal_v2_cl import BimodalV2CL
from .btb_v2_cl import BTBv2CL
from .gshare_v2_cl import GshareV2CL
from .indirect_pred_cl import SimpleIndirectPredictorCL
from .interfaces.bpu_btb_ifc_v2 import (
    BTBUpdateReqV2,
    BTBWindowReq,
)
from .interfaces.bpu_cpred_ifc_v2 import (
    CPredBatchLookupReq,
    CPredChkptAllocReq,
    CPredSetGhrReq,
    CPredSquashToReqV2,
    CPredTrainReqV2,
    CPredUpdateHistReqV2,
)
from .interfaces.bpu_ipred_ifc import (
    IPredCommitReq,
    IPredCorrectReq,
    IPredLookupReq,
    IPredSpecUpdateReq,
    IPredSquashToReq,
)
from .interfaces.bpu_predict_ifc_v2 import (
    NO_BB_IDX,
    BPUPredictFTReq,
    BPUPredictFTResp,
    BPUFinalizedRecord,
    BPUProvisionalResp,
)
from .interfaces.bpu_ras_ifc import (
    RASCommitReq,
    RASPopReq,
    RASPushReq,
    RASSquashToReq,
)
from .interfaces.bpu_squash_ifc import (
    BPUSquashReq,
    BPUSquashResp,
)
from .interfaces.bpu_update_ifc import BPUUpdateReq
from .interfaces.types import BranchType
from .ras_cl import RASCL
from .storage_manager_cl import StorageManager

#: §7: one aligned FT window, asserted equal to BAC/BTB (single source).
FT_SIZE = 32
#: §7: RVC granularity -> 16 slots per window.
MIN_INST_SIZE = 2
#: §7: the slice cap; at this default over-cap splitting is unreachable.
FT_MAX_BRANCHES = 16
#: §7: the derived `k_cnt` local is `ceil(log2(cap+1))` = 5 bits.
K_CNT_WIDTH = 5
#: §1.1/A-3: `pred_target = 0` sentinel for a terminal-less FT.
NO_PRED_TARGET = 0
#: §1.4: squash type is 1 bit — 0 bulk, 1 corrective.
SQUASH_TYPE_BULK = 0
SQUASH_TYPE_CORRECTIVE = 1

#: The supported cPred_v2 implementations (plan D8/§7).  No TAGE (§9).
SUPPORTED_CPRED_TYPES = ("gshare", "bimodal")

#: §2.4: the row's sentinel for "no allocation since" (RAS/iPred `-1`).
NO_CKPT = -1

#: 2A.4' T1 (§1.8/§3.9, ruling A): the two stages that may spend the entry
#: allocation pair.  With `cfg_l2_enable` ONLY `_STAGE_FINALIZE may`; any other
#: caller raises `_pending_provisional_alloc` (see `_alloc_pair`).  With L2 off
#: the census is inert and the accept stage spends the pair, as today.
_STAGE_ACCEPT = "accept"
_STAGE_FINALIZE = "finalize"

#: Ruling 6 of plan-set 2026-09-24 §"RESOLVED (2026-09-25 grill) — P2 lrsc
#: row-strand": the CYCLE BUDGET of the forward-progress detector.  The detector
#: counts CONSECUTIVE cycles in which all four conjuncts hold (arena saturated,
#: this cycle's `predict_ft` refused, the ROB empty, no squash outstanding) and
#: fails the run when the count reaches this budget.
#:
#: WHY A BUDGET AND WHY THIS SIZE.  The state is only a defect when it is
#: PERMANENT: the same conjunction is a legal transient while the last in-flight
#: instructions drain, because every commit both re-arms the latch and (through
#: the catch-up walk) retires rows.  The measured worst case over the passing
#: workloads in the validation set is `MAX_OBSERVED_STALL_CYCLES` (see the
#: `stall_cycles` term of `get_perf()`); the budget below is that measurement
#: with a wide margin, so a real strand still fails in a bounded number of
#: cycles while no healthy run is ever asked to survive it.  The `rv64ua-p-lrsc`
#: strand this exists to catch is permanent: the arena sat at 32/32 with
#: `rob_count=0` across tens of thousands of cycles.
FORWARD_PROGRESS_STALL_LIMIT = 512


class BPredUnitV2CL(Component):
    """Branch predictor unit (v2) — window BTB, BB-row history, combined-FT
    prediction."""

    def construct(
        s,
        cfg_cpred_type="gshare",
        cfg_hist_depth=32,
        cfg_ghr_width=20,
        cfg_num_counters=4096,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_ras_depth=32,
        cfg_ipred_enabled=False,
        cfg_ipred_num_entries=64,
        cfg_ipred_assoc=4,
        cfg_btb_num_sets=16,
        cfg_btb_ways=4,
        cfg_btb_tag_bits=16,
        cfg_ft_size=FT_SIZE,
        cfg_l2_enable=False,
        cfg_predict_latency=1,
        cfg_l2_sets_multiplier=16,
        cfg_l2_ways=8,
    ):
        if cfg_cpred_type not in SUPPORTED_CPRED_TYPES:
            raise ValueError(
                f"BPredUnitV2CL: unsupported cfg_cpred_type="
                f"{cfg_cpred_type!r}; must be one of {SUPPORTED_CPRED_TYPES}"
            )
        s.cfg_cpred_type = cfg_cpred_type
        s._cfg_hist_depth = cfg_hist_depth
        s._cfg_ghr_width = cfg_ghr_width
        s._cfg_num_counters = cfg_num_counters
        s._cfg_inst_shift = cfg_inst_shift
        s._cfg_ras_depth = cfg_ras_depth
        s._cfg_ipred_enabled = cfg_ipred_enabled
        s._cfg_ft_size = cfg_ft_size
        s._cfg_slot_count = cfg_ft_size // MIN_INST_SIZE
        s._cfg_ft_max_branches = FT_MAX_BRANCHES
        s._cfg_ghr_mask = (1 << cfg_ghr_width) - 1
        s._cfg_k_cnt_mask = (1 << K_CNT_WIDTH) - 1
        s._cfg_requires_btb_hit = True  # §7: unchanged
        s._cfg_update_btb_at_resolve = True  # §7 composed default
        s._cfg_bpu_latency = 1  # §7: L1 stage is 1 cycle, not a knob (S9)
        # ADR-0049 §12. `predict_latency` is the L2 latency AND, with
        # maxFTPerCycle = 1 (S18), the in-flight bound and the skid depth.
        if cfg_l2_enable and cfg_predict_latency < 1:
            raise ValueError(
                "BPredUnitV2CL §7.1: cfg_predict_latency must be >= 1 when "
                f"cfg_l2_enable is set (got {cfg_predict_latency})"
            )
        # 2A.4' T2b: the accept skid is ONE record deep per tid (T1/T2a), so a
        # latency above 1 asks for an in-flight bound of `latency x 1` that the
        # storage cannot hold. Refusing it is honest; silently accepting would
        # turn every second window into a bound refusal and look like a
        # throughput bug in a run whose configuration was never supported. The
        # widen-to-the-bound leg is §6.1/2A.6 ("the bound and the skid").
        if cfg_l2_enable and cfg_predict_latency > 1:
            raise ValueError(
                "BPredUnitV2CL §7.1: cfg_predict_latency > 1 needs the full "
                f"in-flight skid (bound = latency x maxFTPerCycle = "
                f"{cfg_predict_latency}); only 1 is implemented, and that is "
                "package 2A.6, not a knob to set today"
            )
        s._cfg_l2_enable = cfg_l2_enable
        s._cfg_predict_latency = cfg_predict_latency
        s._cfg_l2_sets_multiplier = cfg_l2_sets_multiplier
        s._cfg_l2_ways = cfg_l2_ways
        s._cfg_INVALID = StorageManager.INVALID
        # R_FV02 house style (v1 `s.cfg_num_threads`): a `range()` bound must
        # name a cfg_ variable, not a bare construct local.
        s.cfg_num_threads = cfg_num_threads

        # --- Construct-local pure helpers (R32: no module-level calls from a
        #     block or a callee method) ----------------------------------
        def _mk_bits_shift():
            """`log2` by explicit halving (no `/` in the model's style)."""
            z = 0
            t = FT_SIZE
            for _i in range(32):
                if t > 1:
                    z = z + 1
                    t = t // 2
            return z

        # cl_check: const_func
        def _last2byte_key(pc, inst_size):
            """ADR-0018 last-2-byte key: `(pc + sz - 1) & ~1` (§1.6.2, F-23).

            `inst_size` is the 0/1 enum ONLY: 0 = 2 bytes, 1 = 4 bytes (§1.2).
            There is no raw-byte-size alternative — `_size_bytes` is the one
            place bytes are produced, and only for address arithmetic.
            """
            sz = 4 if inst_size else 2
            return (pc + sz - 1) & ~1

        # cl_check: const_func
        def _size_bytes(inst_size):
            """BTB `inst_size` -> bytes (§1.2, normative): 0 = 2B, 1 = 4B.

            The ONLY place `inst_size` becomes bytes.  It exists for the two
            address-arithmetic uses that genuinely need a byte count
            (`pc + size`); every KEY/hash/index path uses the 0/1 enum
            directly.
            """
            return 4 if inst_size else 2

        # cl_check: const_func
        def _is_indirect_class(bt):
            """The three indirect classes (§1.6.2) — the set whose targets ride
            record metadata / the iPred rather than a BTB target slot."""
            if bt == int(BranchType.IndirectCond):
                return True
            if bt == int(BranchType.IndirectUncond):
                return True
            if bt == int(BranchType.CallIndirect):
                return True
            return False

        def _btb_install_allowed(
            tid, pc, inst_size, br_type, is_call, is_uncond, ckpt_idx
        ):
            """§3.5 install admission — CLASS ONLY, no counter gate.

            The caller applies the outer "actually resolved taken" conjunct and,
            for `DirectCond` only, the §3.5 condition-5b residency filter
            (`_btb_resident`), so this answers only: "should the BTB remember a
            branch of this class?"

            * an unconditional branch or a call -> always (taken by definition);
            * `Return` / `CallIndirect` / `IndirectCond` / `IndirectUncond` /
              `DirectUncond` -> always (same reason);
            * a direct CONDITIONAL -> always, on its first actually-taken
              resolve.

            **There is deliberately NO direction-counter gate.**  A
            predominantly-not-taken conditional is kept out of the BTB by the
            predictor's own behaviour, not by admission: once a branch is
            admitted it is trained on every subsequent resolve (a mispredict
            re-enters this corrective; a correct resolve trains through the
            normal path), so admission is a ONE-TIME decision that needs no
            counter image.  v1's `counter_at(...) >= 2` / `condBbIdx` snapshot
            read and the `PYO3_INSTALL_ON_FIRST_TAKEN` knob are therefore
            REMOVED: the knob only ever disabled the first-taken shortcut.
            """
            bt = int(br_type)
            if is_uncond or is_call:
                return True
            if bt in (
                int(BranchType.Return),
                int(BranchType.CallIndirect),
                int(BranchType.IndirectCond),
                int(BranchType.IndirectUncond),
                int(BranchType.DirectUncond),
            ):
                return True
            # A direct conditional installs on its first actually-taken
            # resolve.  There is NO counter gate and no counter image here:
            # once installed, the branch is trained on every subsequent
            # resolve (each mispredict re-enters this corrective, and a
            # non-mispredict resolves through the normal path), so it never
            # needs re-admitting.  A mostly-not-taken conditional is filtered
            # by the predictor, not by BTB admission.
            del pc, inst_size, ckpt_idx  # unused: admission needs only class
            return True

        # cl_check: const_func
        def _make_btb_update_req(
            tid, pc, target, br_type, inst_size, is_call, is_uncond
        ):
            """§1.6.1 `btb_update_req` for one observed-taken branch.

            The `is_return` / `is_indirect` flags are DERIVED from the branch
            class exactly as v1's three install sites derive them: a `Return`
            is a return, and the three indirect classes are indirects.  Nothing
            is passed in that could disagree with `br_type` (§1.6.2 F-26r: the
            enum is authoritative and there is no private numbering).
            """
            bt = int(br_type)
            return BTBUpdateReqV2(
                valid=True,
                pc=pc,
                target=target,
                tid=tid,
                br_type=bt,
                is_call=bool(is_call),
                is_return=bt == int(BranchType.Return),
                is_indirect=_is_indirect_class(bt),
                is_uncond=bool(is_uncond),
                inst_size=inst_size,  # already the 0/1 enum (§1.2)
            )

        def _do_btb_install(
            tid,
            pc,
            target,
            inst_size,
            br_type,
            is_call,
            is_uncond,
            ckpt_idx,
            taken=True,
        ):
            """§3.5/§3.4-7: install one observed-taken branch into the BTB.

            Called ONLY from the corrective path: `updateBTBAtResolve=true` (the
            composed default, §7) means the resolve-time corrective installs
            and the commit/walk path does NOT (v1's gate kept — a second
            install path would double-train and re-claim a pool slot on every
            commit).

            The install goes through the port, and the port is POLLED: the
            BTB's `update_req` silently drops a request issued while its
            pending buffer is full (§1.6.1 "<=8/cycle pending"), so an
            unchecked call loses THIS attempt.

            A dropped attempt is NOT a permanent loss -- it RETRIES.  An
            unadmitted taken conditional is predicted not-taken, so it
            mispredicts on EVERY execution; each mispredict re-enters this
            corrective and re-attempts the install (§3.5 condition 1 is the
            outer conjunct).  The port need only be free on ONE of those
            attempts.  Measured on `rv64ui-p-add`: `0x80000000` is written
            TWICE, i.e. the retry path observed working; port occupancy peaks
            at 1 of 8, so no attempt was dropped there.  Port-busy therefore
            costs LATENCY, never a permanent gap -- no retry buffer needed.

            "Written twice" is NOT "allocated twice" (corrected 2026-09-24,
            plan-set GRILL CONSENSUS item 5 / ADR-0047 §6/§8): the second
            same-address install is an IN-PLACE update of the window cell's
            existing target slot (`btb_v2_cl._write_cell`), so a re-attempt
            neither claims a second per-set pool slot nor grows occupancy.
            A resolved NOT-taken corrective never reaches the port at all
            (`z_taken` is the outer conjunct at the single call site below,
            and the guard is restated here so no other caller can bypass it).
            """
            if not taken:
                return
            if not _btb_install_allowed(
                tid, pc, inst_size, br_type, is_call, is_uncond, ckpt_idx
            ):
                return
            if not s.btb_update_req.rdy():
                return
            s.btb_update_req(
                _make_btb_update_req(
                    tid, pc, target, br_type, inst_size, is_call, is_uncond
                )
            )

        # cl_check: const_func
        def _slot_type(rec):
            """The record's branch class; `br_type` is authoritative (§1.6.2
            F-26r).  The boolean flag tuple cannot separate all eight classes
            (`IndirectCond` vs `CallIndirect` collide), so the flags are only a
            fallback for a record that carries no type.
            """
            bt = int(rec.br_type)
            if bt != int(BranchType.NoBranch):
                return bt
            if rec.is_return:
                return int(BranchType.Return)
            if rec.is_call and rec.is_indirect:
                return int(BranchType.CallIndirect)
            if rec.is_call:
                return int(BranchType.CallDirect)
            if rec.is_indirect and rec.is_uncond:
                return int(BranchType.IndirectUncond)
            if rec.is_indirect:
                return int(BranchType.IndirectCond)
            if rec.is_uncond:
                return int(BranchType.DirectUncond)
            return int(BranchType.DirectCond)

        # cl_check: const_func
        def _is_cond_class(bt):
            """Only conditionals push a GHR bit (§0 GHR policy, ADR-0042)."""
            if bt == int(BranchType.DirectCond):
                return True
            if bt == int(BranchType.IndirectCond):
                return True
            return False

        # cl_check: const_func
        def _is_always_taken_class(bt):
            """§2.4: every non-cond class is forced taken in `taken_mask`."""
            return not _is_cond_class(bt)

        # cl_check: const_func
        def _is_call_class(bt):
            if bt == int(BranchType.CallDirect):
                return True
            if bt == int(BranchType.CallIndirect):
                return True
            return False

        # --- Child blocks (spec §1.6, §2.2, §7) --------------------------
        s.btb = BTBv2CL(  # cl_check: allow=R30
            cfg_num_sets=cfg_btb_num_sets,
            cfg_ways=cfg_btb_ways,
            cfg_tag_bits=cfg_btb_tag_bits,
            cfg_ft_size=cfg_ft_size,
            cfg_num_threads=cfg_num_threads,
        )
        # L2 (ADR-0049 §2): the SAME window structure with more capacity —
        # 16 x L1 sets, 8 ways.  Constructed ONLY when enabled, so the default
        # tree is bit-identical to the one-cycle configuration; a probe-less
        # 131k-record array would slow every block test for nothing.
        # 2A.1 stops here: nothing reads or writes `l2` until 2A.5 opens the
        # latency, and 2A.5's exit is the first place a cycle value may move.
        if cfg_l2_enable:
            s.l2 = BTBv2CL(  # cl_check: allow=R30
                cfg_num_sets=cfg_btb_num_sets * cfg_l2_sets_multiplier,
                cfg_ways=cfg_l2_ways,
                cfg_tag_bits=cfg_btb_tag_bits,
                cfg_ft_size=cfg_ft_size,
                cfg_num_threads=cfg_num_threads,
            )
        if cfg_cpred_type == "gshare":
            s.cpred = GshareV2CL(
                cfg_ghr_width=cfg_ghr_width,
                cfg_num_counters=cfg_num_counters,
                cfg_inst_shift=cfg_inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_hist_depth,
            )
        else:
            s.cpred = BimodalV2CL(
                cfg_num_entries=cfg_num_counters,
                cfg_inst_shift=cfg_inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_hist_depth,
            )
        s.ras = RASCL(
            cfg_depth=cfg_ras_depth,
            cfg_checkpoint_with_addr=True,
            cfg_num_threads=cfg_num_threads,
            cfg_hist_depth=cfg_hist_depth,
        )
        # ipred is ALWAYS instantiated (v1 rule kept: its CallerIfcCL
        # pass-throughs are wired unconditionally, R30); only its USE is gated
        # by `cfg_ipred_enabled`.
        s.ipred = SimpleIndirectPredictorCL(
            cfg_num_entries=cfg_ipred_num_entries,
            cfg_assoc=cfg_ipred_assoc,
            cfg_inst_shift=cfg_inst_shift,
            cfg_num_threads=cfg_num_threads,
            cfg_hist_depth=cfg_hist_depth,
        )
        s.hist_buf = StorageManager(  # cl_check: allow=R30
            cfg_depth=cfg_hist_depth,
            cfg_num_threads=cfg_num_threads,
            cfg_entry_factory=lambda: None,
            # I2: <= 1 allocation (row + ckpt) per cycle.
            cfg_max_allocs_per_cycle=1,
            # L3 step 6 issues one merged row write; L5's RAS re-apply writes a
            # second row in the same cycle.
            cfg_max_write_entries_per_cycle=2,
            cfg_max_releases_per_cycle=1,
            cfg_max_squashes_per_cycle=1,
        )

        # --- BPU-side registers (§2.3) -----------------------------------
        # R17: every initializer here is mirrored exactly in `up_commit`'s
        # `if s.reset:` arm.
        s.cur_bb_idx = s._cfg_INVALID
        s._state_ANB = [1] * cfg_num_threads
        s._state_cur_bb_idx = [s._cfg_INVALID] * cfg_num_threads
        s._next_ANB = [1] * cfg_num_threads
        s._next_cur_bb_idx = [s._cfg_INVALID] * cfg_num_threads
        # Perf accumulators (§1.5).  `alloc_total == rel_commit + rel_squash`
        # is the I4 leak assert's accounting (§6).
        s._state_alloc_total = 0
        s._state_rel_commit = 0
        s._state_rel_squash = 0
        s._state_predicted_ft = 0
        s._state_multimember_ft = 0
        s._state_k_cnt_nonzero = 0
        s._state_i1_violation = 0
        # §1.5 pulses (plan-set I1 §P3 "sec1.5-pulses").  Both are plain
        # liveness pulses, NOT should-never-fire values:
        #   mispred_squash   -- one per ACCEPTED type-1 corrective squash,
        #                       counted at the BPU's DRAIN (`_do_squash`,
        #                       inside `up_process`), never at BAC's signal
        #                       time: BAC v2 §3.2 merges/retries a squash, so
        #                       only the issue the BPU actually accepts is
        #                       unique (analyzer anchor: 153 on rv64ui-v-beq).
        #   btb_window_hit   -- one per `btb_window_req` whose response carries
        #                       `count > 0` (the window read found members).
        s._state_mispred_squash = 0
        s._state_btb_window_hit = 0
        # §6 I4: RETAINED as the carried report of the last evaluation.  The
        # value is NOT maintained by the pass; `get_perf()` and
        # `assert_release_accounting()` both recompute it from settled state
        # (`release_accounting_residual`), so this register can never silently
        # disagree with them -- it exists so the §1.5 surface has a home.
        s._state_release_accounting_mismatch = 0
        # §3.3 assertion A (ENFORCED, plan Fix 4; RE-SPECIFIED 2026-09-22 by
        # review §11 F-57): the ONE should-never-fire counter.
        #   assertion_a_violation -- a commit named a row that is NOT
        #     reachable from the hist head, i.e. a row no longer live.  This
        #     is the form that makes the `!=` release rule safe.
        #
        # The two former companions are DELETED, not merely unwired:
        #   assertion_a_overrelease (F-59) -- measured `freed & NOT
        #     re-allocated = 0/2605`: every hit was index-reuse recency, i.e.
        #     pure noise with no signal class.
        #   assertion_a_unmarked (F-58) -- its mark register
        #     `_state_a_mark_bb_idx` was NEVER assigned (self-assign only), so
        #     its third conjunct was always true and it degenerated into a
        #     plain up-transition count on the same broken index proxy.
        # Re-adding either instruments nothing; the review §11 numbers that
        # rested on them are withdrawn.
        s._state_assertion_a_violation = 0
        s._next_assertion_a_violation = 0
        s._next_alloc_total = 0
        s._next_rel_commit = 0
        s._next_rel_squash = 0
        s._next_predicted_ft = 0
        s._next_multimember_ft = 0
        s._next_k_cnt_nonzero = 0
        s._next_i1_violation = 0
        s._next_mispred_squash = 0
        # ADR-0048 §3.8 census.  Training is invisible to every correctness
        # suite (it never redirects control flow), so the resolve event's own
        # counters are its only observable: the acceptance test severs the arm
        # and requires `_resolve_train` to fall to 0 with everything else green.
        # There is deliberately NO `resolve_stale` counter: §6 makes a stale
        # anchor a RAISE (ruling R10), so a count on that path can never be
        # observed -- it would be dead surface of the `dec_bpu_btb_miss` kind.
        s._next_resolve_train = 0
        s._next_resolve_install = 0
        s._state_resolve_train = 0
        s._state_resolve_install = 0
        s._next_btb_window_hit = 0
        s._next_release_accounting_mismatch = 0

        # --- §3.3 commit-release latch `L` (plan-set 2026-09-24 §P2, grill
        # 2026-09-25, ruling 2) ---------------------------------------------
        # `L` is the LAST COMMIT's `bb_idx`, per tid.  It is INVALID (`None`)
        # out of reset and the whole commit release path is INERT until the
        # first commit arms it.  From then on the release is not "one head row
        # per releasing event" -- that is the SUPERSEDED §3.3 rate, and it is
        # what fell behind (`alloc_total` 113 against `rel_commit` 67 +
        # `rel_squash` 14, frozen at `live_rows` 32 with `rob_count` 0 on
        # `rv64ua-p-lrsc`) and deadlocked -- but a CATCH-UP WALK that frees head
        # rows WHILE `head != L`, stops at `L` because that row is still under
        # commit ("continue until commit and head agree"), terminates early if
        # the arena empties, is bounded by the StorageManager's
        # `cfg_max_releases_per_cycle` per cycle, and RESUMES from this register
        # on later cycles.  The retained value is what makes the walk
        # re-entrant, and it is what keeps the walk RTL-translatable: ruling 4
        # rejects an unbounded one-cycle drain.
        #
        # `L` belongs to the COMMIT path ALONE (ruling 2): a new commit always
        # overrides it, and `_do_squash` neither reads nor writes it.
        s._state_last_commit_bb_idx = [None] * cfg_num_threads
        s._next_last_commit_bb_idx = [None] * cfg_num_threads
        # --- ruling 6's two instruments ------------------------------------
        # `predict_refused` is the per-cycle pulse of a `predict_ft` call that
        # came back `valid=0` on `hist_full`.  The callee buffers it into
        # `_pending_predict_refused` (a callee may not write `_next_*`,
        # R19/R_FV05) and `up_process` is its only consumer and therefore its
        # clearer.  `stall_cycles` counts CONSECUTIVE cycles of the
        # four-conjunct stall and is asserted against
        # `FORWARD_PROGRESS_STALL_LIMIT` in `_check_forward_progress`.
        s._state_predict_refused = [0] * cfg_num_threads
        s._next_predict_refused = [0] * cfg_num_threads
        s._pending_predict_refused = [False] * cfg_num_threads

        # --- 2A.2 step 1: the accept record + censuses, no reordering ------
        # Nothing moves yet: the allocation statements stay exactly where they
        # are.  This step only adds the window record and the counters, so a
        # failure here implicates the addition itself and not the split.
        # R19/R_FV05: a CalleeIfcCL may write `_pending_*` but never `_next_*`,
        # so both stages mark pending buffers and `up_process` pays them.
        # `in_flight_id` is the tid slot index, never a seqnum (ADR-0049 §4 D1).
        s._cfg_inflight_bound = cfg_predict_latency if cfg_l2_enable else 1
        s._pending_inflight = [None] * cfg_num_threads
        # 2A.4' T2 §3.9's kill set: BAC's squash/resteer leg asks this block to
        # void the window it accepted but has not finalized. Like every other
        # inbound request the callee only MARKS the pending slot and
        # `up_process` (the pending buffer's last consumer) applies it — a
        # CalleeIfcCL may write `_pending_*`, never `_next_*` (R19/R_FV05).
        s._pending_void_inflight = [False] * cfg_num_threads
        s._state_accept_count = 0
        s._state_finalize_count = 0
        s._state_provisional_alloc = 0
        s._next_accept_count = 0
        s._next_finalize_count = 0
        s._next_provisional_alloc = 0
        s._pending_accept = [0] * cfg_num_threads
        s._pending_finalize = [0] * cfg_num_threads
        s._pending_provisional_alloc = [0] * cfg_num_threads
        # --- 2A.4' T1: the one-deep per-tid finalize skid ----------------
        # §3.9's EMIT line lands here and stays here until T2 gives BAC the
        # consume leg: `l2` OFF never writes it (the finalize block is gated on
        # `cfg_l2_enable`), so the control path sees no new register at all.
        # R17: mirrored exactly in `up_commit`'s reset arm.
        s._state_finalized = [None] * cfg_num_threads
        s._next_finalized = [None] * cfg_num_threads
        s._state_stall_cycles = [0] * cfg_num_threads
        s._next_stall_cycles = [0] * cfg_num_threads
        # The detector needs two facts this block does not own: the ROB is
        # empty and no squash is outstanding.  Same construct-time READ-HANDLE
        # idiom as `attach_sq_pair_ftq` -- the F-72.1 evaluator reads the FTQ's
        # settled `_state_*` exactly this way, one tick late, and stays silent
        # when nothing is attached.  The pair is `(rob, bac)`; it is READ only,
        # never written through.
        s._fp_views = None  # cl_check: allow=R_VAR,R14 attached sub-block

        # --- F-72.1 squash-orphan detector (the squash-triggered leak check)
        #
        # A squash has two halves issued together by BAC's `_squash`: the
        # thread-wide FTQ flush (discards EVERY entry of the thread) and the
        # hist `squash_to(anchor)` (frees rows STRICTLY YOUNGER than the
        # anchor only).  Because `anchor = cur_bb_idx` is the newest row, the
        # truncation frees ~nothing while the flush discards instructions for
        # rows OLDER than the anchor — rows whose instructions can then never
        # commit, so no commit-driven release can ever free them (measured:
        # `rv64ui-p-sw` deadlocks with all commit/event-driven assertions
        # silent).  Each half records its set into settled `_state_*`
        # (committed by `@update_ff` only); the pairing is evaluated in
        # `up_process` ONE TICK LATER — the first pass at which BOTH records
        # are settled (PyMTL3 fixes no order between two components'
        # `@update_ff`, but all `@update_ff` precede the update phase).
        #
        # `attach_sq_pair_ftq` hands the BPU a READ handle to the FTQ's
        # record (set by BAC's construct, which holds both children).
        # Pairing rule (per tid): consume when BOTH seq cursors advanced —
        # BAC issues the two halves in one tick, so their records commit in
        # the same edge; the retry path's flush-before-issue skew still pairs
        # because the flush waits unconsumed until its squash lands.
        # cl_check: allow=R_VAR,R14 attached sub-block read handle, set once
        # at construct (BAC's attach), never per-tick state (BAC's `s.bpu`
        # takes the same exemption for the mirror-image reference).
        s._sq_pair_ftq = None  # cl_check: allow=R_VAR,R14 attached sub-block
        # The BPU half of the pair: `_do_squash`'s strictly-younger mask +
        # anchor, one record per squash event (seq).
        s._state_sq_pair_bits = [0] * cfg_num_threads
        s._state_sq_pair_anchor = [-1] * cfg_num_threads
        s._state_sq_pair_seq = [0] * cfg_num_threads
        # Consumption cursors (BPU-owned; the FTQ's seq is read, never written)
        s._state_sq_pair_checked = [0] * cfg_num_threads
        s._state_sq_flush_checked = [0] * cfg_num_threads
        # PERMANENCE (measured — the strict one-shot set over-fires on the
        # CLEAN ELF `rv64ui-p-add`): a row flushed but not freed by its own
        # squash is tracked as PENDING, cleared the moment ANY release frees
        # it (the `!=` commit rule keeps working after the flush — only the
        # entries still in the FTQ die; instructions already past the FTQ
        # keep committing and release those rows anyway).  The strand that
        # deadlocks `rv64ui-p-sw` is the PERMANENT case: the commit source
        # dries up, the rows stay live, the pending bits stay set — the gate
        # fails on rows STILL pending at settle.  Exported through
        # `get_perf()["assertion_squash_orphan"]` as `squash_orphan_residual`
        # so the report and the gate are the SAME expression (I4 rule).
        s._state_sq_orphan_pending = [0] * cfg_num_threads
        s._next_sq_pair_bits = [0] * cfg_num_threads
        s._next_sq_pair_anchor = [-1] * cfg_num_threads
        s._next_sq_pair_seq = [0] * cfg_num_threads
        s._next_sq_pair_checked = [0] * cfg_num_threads
        s._next_sq_flush_checked = [0] * cfg_num_threads
        s._next_sq_orphan_pending = [0] * cfg_num_threads

        # --- Layer 1 buffers (written ONLY by the callee methods) ---------
        # The `predict` record is `(row_idx, arm_anb, allocated, count,
        # i1_violation)`; the last slot carries THIS predict's §0 I1 verdict so
        # the accumulator increment can live in `up_process` (a callee may not
        # write `_next_*`, R19/R_FV05) without adding a second pending buffer
        # the `_predict_rdy` guard would then have to account for (R20).
        s._pending_predict = [None] * cfg_num_threads
        s._pending_update = [None] * cfg_num_threads
        s._pending_squash = [None] * cfg_num_threads
        # ADR-0048 §1.7: the resolve event, buffered SEPARATELY from
        # `_pending_squash`.  That slot is depth-1 and shared with resteers;
        # resolves arrive at branch rate, so sharing it would make resteer and
        # squash arbitration compete with ordinary training traffic — which is
        # why the resolve is its own event and not a no-squash mode on squash.
        s._pending_resolve = [None] * cfg_num_threads
        # §1.5 `btb_window_hit`: the hit VERDICT of this cycle's window reads,
        # counted by the `btb_window_req` callee (which may not touch `_next_*`,
        # R19/R_FV05) and folded into the accumulator by `up_process`, which is
        # its last consumer and therefore its clearer.  A COUNT, not a flag:
        # with >1 thread the callee can legitimately fire more than once per
        # pass and a flag would silently drop all but the last (ADR-0019's
        # defect shape).
        s._pending_btb_window_hit = 0

        # --- Assertion A has NO per-thread observation window --------------
        # The corrected predicate is a pure function of the event and the pool
        # (`is_reachable(tid, ev.bb_idx)`), so it needs no `state_*` carry at
        # all.  The four former per-thread registers (`_state_a_last_bb_idx`,
        # `_state_a_mark_bb_idx`, `_state_a_last_head`, `_state_a_head_hi`) and
        # their `_next_*` shadows are DELETED with the two counters that read
        # them (F-58/F-59) -- an unused `state_*` is dead state.

        # --- Outbound CallerIfcCL forwarding ports ------------------------
        s.btb_window_req_caller = CallerIfcCL(Type=None)
        s.btb_window_req_caller //= s.btb.window_req
        s.btb_update_req = CallerIfcCL(Type=None)
        s.btb_update_req //= s.btb.update_req
        s.btb_flush_req = CallerIfcCL(Type=None)
        s.btb_flush_req //= s.btb.flush_req

        s.hist_alloc = CallerIfcCL(Type=None)
        s.hist_alloc //= s.hist_buf.alloc
        s.hist_release_head = CallerIfcCL(Type=None)
        s.hist_release_head //= s.hist_buf.release_head
        s.hist_squash_to = CallerIfcCL(Type=None)
        s.hist_squash_to //= s.hist_buf.squash_to
        s.hist_write_entry = CallerIfcCL(Type=None)
        s.hist_write_entry //= s.hist_buf.write_entry
        s.hist_get_by_index = CallerIfcCL(Type=None)
        s.hist_get_by_index //= s.hist_buf.get_by_index
        s.hist_is_reachable = CallerIfcCL(Type=None)
        s.hist_is_reachable //= s.hist_buf.is_reachable
        s.hist_head = CallerIfcCL(Type=None)
        s.hist_head //= s.hist_buf.head
        s.hist_tail = CallerIfcCL(Type=None)
        s.hist_tail //= s.hist_buf.tail
        s.hist_next_ptr = CallerIfcCL(Type=None)
        s.hist_next_ptr //= s.hist_buf.next_ptr
        s.hist_is_full = CallerIfcCL(Type=None)
        s.hist_is_full //= s.hist_buf.is_full
        s.hist_is_empty = CallerIfcCL(Type=None)
        s.hist_is_empty //= s.hist_buf.is_empty
        s.hist_count_entries = CallerIfcCL(Type=None)
        s.hist_count_entries //= s.hist_buf.count_entries
        s.hist_free_head = CallerIfcCL(Type=None)
        s.hist_free_head //= s.hist_buf.free_head

        s.cpred_batch_lookup_req = CallerIfcCL(Type=None)
        s.cpred_batch_lookup_req //= s.cpred.batch_lookup_req
        s.cpred_update_hist_req = CallerIfcCL(Type=None)
        s.cpred_update_hist_req //= s.cpred.update_hist_req
        s.cpred_train_req = CallerIfcCL(Type=None)
        s.cpred_train_req //= s.cpred.train_req
        s.cpred_set_ghr_req = CallerIfcCL(Type=None)
        s.cpred_set_ghr_req //= s.cpred.set_ghr_req
        s.cpred_squash_to_req = CallerIfcCL(Type=None)
        s.cpred_squash_to_req //= s.cpred.squash_to_req
        s.cpred_chkpt_alloc = CallerIfcCL(Type=None)
        s.cpred_chkpt_alloc //= s.cpred.chkpt_alloc
        s.cpred_train_release_head = CallerIfcCL(Type=None)
        s.cpred_train_release_head //= s.cpred.chkpt_release_head
        s.cpred_curr_ghr = CallerIfcCL(Type=None)
        s.cpred_curr_ghr //= s.cpred.curr_ghr
        s.cpred_chkpt_ghr = CallerIfcCL(Type=None)
        s.cpred_chkpt_ghr //= s.cpred.chkpt_ghr_at
        s.cpred_counter_at = CallerIfcCL(Type=None)
        s.cpred_counter_at //= s.cpred.counter_at
        s.cpred_checkpoint_empty_req = CallerIfcCL(Type=None)
        s.cpred_checkpoint_empty_req //= s.cpred.checkpoint_empty_req
        s.cpred_checkpoint_head_req = CallerIfcCL(Type=None)
        s.cpred_checkpoint_head_req //= s.cpred.checkpoint_head_req

        s.ras_push_req = CallerIfcCL(Type=None)
        s.ras_push_req //= s.ras.push_req
        s.ras_pop_req = CallerIfcCL(Type=None)
        s.ras_pop_req //= s.ras.pop_req
        s.ras_commit_req = CallerIfcCL(Type=None)
        s.ras_commit_req //= s.ras.commit_req
        s.ras_squash_to_req = CallerIfcCL(Type=None)
        s.ras_squash_to_req //= s.ras.squash_to_req
        s.ras_checkpoint_empty_req = CallerIfcCL(Type=None)
        s.ras_checkpoint_empty_req //= s.ras.checkpoint_empty_req
        s.ras_checkpoint_head_req = CallerIfcCL(Type=None)
        s.ras_checkpoint_head_req //= s.ras.checkpoint_head_req

        s.ipred_lookup_req = CallerIfcCL(Type=None)
        s.ipred_lookup_req //= s.ipred.lookup_req
        s.ipred_spec_update_req = CallerIfcCL(Type=None)
        s.ipred_spec_update_req //= s.ipred.spec_update_req
        s.ipred_correct_req = CallerIfcCL(Type=None)
        s.ipred_correct_req //= s.ipred.correct_req
        s.ipred_squash_to_req = CallerIfcCL(Type=None)
        s.ipred_squash_to_req //= s.ipred.squash_to_req
        s.ipred_commit_req = CallerIfcCL(Type=None)
        s.ipred_commit_req //= s.ipred.commit_req
        s.ipred_checkpoint_empty_req = CallerIfcCL(Type=None)
        s.ipred_checkpoint_empty_req //= s.ipred.checkpoint_empty_req

        # --- Local factories (R32: no external calls from a block/callee) --
        # cl_check: const_func
        def _make_predict_resp(
            valid, hist_full, bb_idx, taken_mask, terminal_idx, pred_target
        ):
            return BPUPredictFTResp(
                valid=valid,
                hist_full=hist_full,
                bb_idx=bb_idx,
                taken_mask=taken_mask,
                terminal_idx=terminal_idx,
                pred_target=pred_target,
            )

        # cl_check: const_func
        def _make_squash_resp(valid, bb_idx):
            return BPUSquashResp(
                bpu_squash_resp_valid=valid,
                bpu_squash_resp_bb_idx=bb_idx,
            )

        # cl_check: const_func
        def _make_row(tid):
            """§2.1 BB row — fixed record; pointer-only payload.

            `rasCkIdx`/`indCkIdx` carry the `-1` sentinel until an allocation
            happens for this BB (§2.4 "no allocation since"); `ft_wbase`/
            `ft_bitmap` are written by the BB's ENDING FT (§3.1 step 6).
            """
            return {
                "valid": True,
                "tid": tid,
                "ckpt_idx": NO_CKPT,
                "rasCkIdx": NO_CKPT,
                "indCkIdx": NO_CKPT,
                "seqnum": 0,
                "ft_wbase": 0,
                "ft_bitmap": 0,
            }

        # cl_check: const_func
        def _make_ckpt_req(ghr):
            return CPredChkptAllocReq(ghr=ghr)

        # cl_check: const_func
        def _make_batch_req(keys, count):
            return CPredBatchLookupReq(keys=keys, count=count)

        # cl_check: const_func
        def _make_hist_req(taken_bit):
            return CPredUpdateHistReqV2(taken_bit=taken_bit)

        # cl_check: const_func
        def _make_push_req(tid, ret_addr):
            return RASPushReq(
                ras_push_valid=True,
                ras_push_tid=tid,
                ras_push_return_addr=ret_addr,
            )

        # cl_check: const_func
        def _make_pop_req(tid):
            return RASPopReq(ras_pop_valid=True, ras_pop_tid=tid)

        # cl_check: const_func
        def _make_ras_commit_req(tid, mispredict, br_type, bb_idx):
            return RASCommitReq(
                ras_commit_valid=True,
                ras_commit_tid=tid,
                ras_commit_mispredict=mispredict,
                ras_commit_br_type=br_type,
                ras_commit_bb_idx=bb_idx,
            )

        # cl_check: const_func
        def _make_ipred_commit_req(tid, bb_idx):
            return IPredCommitReq(
                iPred_commit_valid=True,
                iPred_commit_tid=tid,
                iPred_commit_bb_idx=bb_idx,
            )

        # cl_check: const_func
        def _make_ipred_req(pc, tid):
            return IPredLookupReq(
                iPred_lookup_req_valid=True,
                iPred_lookup_pc=pc,
                iPred_lookup_tid=tid,
            )

        def _row_at(idx):
            """The row dict at `idx`, or None (§2.1).  Reads committed plus
            same-cycle-pending data through the SM's own visibility rule."""
            return s.hist_get_by_index(idx)

        def _member_ft_off(row, pc):
            """§3.4-2 / I-D: `ft_off = (pc - row.ft_wbase) >> 1`, guarded to 0
            when `align_down(pc, FT_SIZE) != row.ft_wbase`.

            The guard is the I-D invariant: the branch's BB has no members in
            its window, so its bits live in another row (k_cnt = 0).
            """
            if (pc - (pc % s._cfg_ft_size)) != row["ft_wbase"]:
                return 0
            return (pc - row["ft_wbase"]) >> 1

        def _is_member(row, ft_off):
            """`row.ft_bitmap[ft_off]` — membership DERIVED, never signalled
            (§1.3 F-3, plan D5)."""
            if ft_off < 0 or ft_off >= s._cfg_ft_max_branches:
                return False
            return ((row["ft_bitmap"] >> ft_off) & 1) == 1

        def _btb_resident(row, pc):
            """§3.5 condition 5b: was `pc`'s branch a BTB-RESIDENT member of the
            ending FT described by `row`?

            The window test comes FIRST and is not optional: `_member_ft_off`
            clamps an out-of-window PC to offset 0, which would read a DIFFERENT
            branch's bit 0 as a false "resident".  Derived, never signalled
            (§1.3 F-3).
            """
            if (pc - (pc % s._cfg_ft_size)) != row["ft_wbase"]:
                return False
            return _is_member(row, (pc - row["ft_wbase"]) >> 1)

        # cl_check: const_func
        def _make_train_req(key, taken, ckpt_idx):
            return CPredTrainReqV2(
                key=key,
                taken=taken,
                ckpt_idx=ckpt_idx,
            )

        # cl_check: const_func
        def _kcnt_of(row, pc):
            """§0/§3.4-2: `k_cnt`, DERIVED — no `k_cnt` field exists anywhere.

            ```
            ft_off = (pc - row.ft_wbase) >> 1      # I-D guard: 0 when the
            k_cnt  = popcount(row.ft_bitmap[0:ft_off])   windows differ
            ```
            """
            ft_off = _member_ft_off(row, pc)
            k = 0
            for i in range(s._cfg_ft_max_branches):
                if i < ft_off and ((row["ft_bitmap"] >> i) & 1):
                    k = k + 1
            return k

        # cl_check: const_func
        def _gprime_of(row, h0, k_cnt, taken):
            """§3.4-2 (literal): `g' = (R.ckpt.ghr << (k_cnt + 1)) | taken`.

            `k_cnt` is the number of leading members OLDER than Z; I-B says all
            of them pushed 0, so the shift folds them exactly — I3 with no
            per-member state and no carried field.
            """
            if taken:
                return ((h0 << (k_cnt + 1)) | 1) & s._cfg_ghr_mask
            return (h0 << (k_cnt + 1)) & s._cfg_ghr_mask

        # cl_check: const_func
        def _make_set_ghr_req(g):
            return CPredSetGhrReq(g=g)

        # cl_check: const_func
        def _make_squash_to_req(ckpt_idx):
            return CPredSquashToReqV2(ckpt_idx=ckpt_idx)

        # cl_check: const_func
        def _make_ras_squash_req(tid, bb_idx):
            return RASSquashToReq(
                ras_squash_to_valid=True,
                ras_squash_to_tid=tid,
                ras_squash_to_bb_idx=bb_idx,
            )

        # cl_check: const_func
        def _make_ipred_squash_req(tid, bb_idx):
            return IPredSquashToReq(
                iPred_squash_to_valid=True,
                iPred_squash_to_tid=tid,
                iPred_squash_to_bb_idx=bb_idx,
            )

        # cl_check: const_func
        def _make_ipred_correct_req(tid, pc, taken, target, br_type, bb_idx):
            return IPredCorrectReq(
                iPred_correct_valid=True,
                iPred_correct_tid=tid,
                iPred_correct_pc=pc,
                iPred_correct_taken=taken,
                iPred_correct_target=target,
                iPred_correct_br_type=br_type,
                iPred_correct_bb_idx=bb_idx,
            )

        # cl_check: const_func
        def _make_ipred_spec_update_req(
            tid, pc, taken, target, br_type, bb_idx
        ):
            return IPredSpecUpdateReq(
                iPred_spec_update_valid=True,
                iPred_spec_update_tid=tid,
                iPred_spec_update_pc=pc,
                iPred_spec_update_taken=taken,
                iPred_spec_update_target=target,
                iPred_spec_update_br_type=br_type,
                iPred_spec_update_bb_idx=bb_idx,
            )

        # cl_check: const_func
        def _check_ib(classes, taken_mask, terminal_idx, count):
            """I-B FORMATION CHECK (§2.1 I-B, plan D7).

            "every member below a branch's `ft_off` pushed 0" — the LEADING
            members are predicted-NT conds by construction, so the sequence
            pushed for an FT is `0^j [1]`.  Two structural consequences are
            asserted here, because with a valid-only bitmap a violation is
            SILENT (it surfaces as a wrong counter index, not a crash):

              (a) no member BELOW the terminal pushed 1 — `k_cnt` is the
                  prefix popcount of the bitmap, so a 1 below the terminal
                  would make the popcount disagree with the pushed prefix;
              (b) no member below the terminal is a NON-PUSHING class (an
                  always-taken uncond/call/return/indirect) — the bitmap counts
                  it as a member but the GHR never advanced for it, so the
                  prefix popcount would overcount by one and `g'` would be
                  shifted one bit too far.

            Both are unreachable through §3.1's own step 2/3 (an always-taken
            class is FORCED taken, so it is the terminal itself, never a
            leading member), which is exactly why §6 lists this as a
            should-never-fire assert rather than a tolerant path.
            """
            if terminal_idx < 0:
                return
            for i in range(s._cfg_ft_max_branches):
                if i < terminal_idx and i < count:
                    assert not ((taken_mask >> i) & 1), (
                        "BPredUnitV2CL I-B violation (a): the member at "
                        f"record index {i} is below the terminal "
                        f"(index {terminal_idx}) and pushed 1; leading members "
                        "are predicted-NT by construction, and k_cnt's prefix "
                        "popcount assumes it (BPU v2 §2.1 I-B)"
                    )
                    assert _is_cond_class(classes[i]), (
                        "BPredUnitV2CL I-B violation (b): the member at "
                        f"record index {i} is below the terminal (index "
                        f"{terminal_idx}) but is a NON-PUSHING class (class "
                        f"{classes[i]}); the row bitmap counts it while the "
                        "GHR never advanced for it, so the prefix popcount "
                        "would overcount (BPU v2 §2.1 I-B)"
                    )

        # cl_check: const_func
        def _ev_train_member(ev):
            """The §1.3 `train_member` field — ABSENT from the frozen
            `BPUUpdateReq` (see the PLAN GAP note in `_do_update`).  Always
            False at this landing, so the commit arm cannot fire."""
            return bool(getattr(ev, "bpu_update_train_member", False))

        # cl_check: const_func
        def _ev_pc(ev):
            return int(getattr(ev, "bpu_pc", 0))

        # cl_check: const_func
        def _ev_inst_size(ev):
            return int(getattr(ev, "bpu_inst_size", 1))

        # cl_check: const_func
        def _ev_train_taken(ev):
            return bool(getattr(ev, "bpu_update_train_taken", False))

        def _row_target_of(rec, wbase):
            """The record's own BTB target (pc = wbase + 2*offset, derived)."""
            return int(rec.target)

        # ==================================================================
        # Layer 1 — CalleeIfcCL methods.  They write `pending_*` ONLY.
        # ==================================================================

        def _btb_window(req):
            """§1.2: forward the window read to BTB_v2.

            `rdy()` is the BTB's (its depth-1 MRU slot), and the response is
            the BTB's — the BPU adds no behaviour and no state on this path.

            §1.5 `btb_window_hit`: this forwarding method is the ONE choke
            point every window read passes through exactly once (BAC issues
            one read per FT through it; the BTB's MRU buffering defers only
            the LRU PROMOTION inside `_window_req`, never the response, so a
            second call is a second read).  The verdict is buffered into the
            pending COUNT here and paid into the accumulator by `up_process`
            — a callee may not write `_next_*` (R19/R_FV05), the same split
            `predict_ft` uses for its I1 verdict.
            """
            resp = s.btb_window_req_caller(req)
            if resp is not None and resp.count > 0:
                s._pending_btb_window_hit = s._pending_btb_window_hit + 1
            return resp

        def _can_cover_entry():
            """§3.1 entry: the coverage check is 1 hist row + 1 cPred ckpt.

            Evaluated on each SM's fresh same-cycle pending view — the SM's
            `is_full`/`chkpt_alloc.rdy` both account for pending allocs, which
            is what the `U(<SM>.up_process) < U(bac.up_tick)` composition edge
            buys (§4.6).

            2A.4' T1: this check STAYS at accept even when the transport is
            armed.  It is a READ of the SM's pending view, and between accept
            and finalize nothing else can spend the per-cycle budget
            (`maxFTPerCycle = 1`, S18), so answering it at accept is exactly
            what tells the finalize stage that its one allocation will fit.
            """
            return (not s.hist_is_full()) and s.cpred_chkpt_alloc.rdy()

        def _inflight_at_bound(tid):
            """2A.4' T1 §8: is the in-flight bound reached for this tid?

            ADR-0049 §8: `in_flight <= predict_latency x maxFTPerCycle`, and
            with `maxFTPerCycle = 1` (S18) "latency, bound and skid depth are
            ONE configuration".  T1's accept-side in-flight storage is the
            single `_pending_inflight[tid]` slot that 2A.2 part A landed — one
            record per tid, which is AT the bound for the smallest legal
            latency (§7.1 rejects `cfg_predict_latency < 1` when L2 is on, so
            `_cfg_inflight_bound >= 1`) and can never hold more.  An occupied
            slot therefore refuses: the bound is never exceeded AND the
            outstanding record is never overwritten.

            This is the future `ready` (§1.8/§6.1) and T1 deliberately does
            NOT add a ready port: the refusal is the callee's own return, and
            the widen-to-the-full-bound leg belongs to the stage that gives
            the record somewhere to go (T2's consume, 2A.6's stall).
            """
            return s._pending_inflight[tid] is not None

        def _alloc_pair(tid, tag_image, stage):
            """§3.1 entry: the ONE site that spends `hist_alloc`+`chkpt_alloc`.

            2A.4' T1 (ruling A).  With `cfg_l2_enable` the pair belongs to the
            FINALIZE stage and to nothing else — an allocation spent anywhere
            else is the `_pending_provisional_alloc` census, which `up_process`
            pays into `_state_provisional_alloc` and
            `assert_should_never_fire` fails on.  With the transport dark
            (`cfg_l2_enable=False`, every composed run today) the census is
            inert by construction, because the one-cycle configuration has no
            finalize stage to move the pair to: `stage` is `_STAGE_ACCEPT`
            there and the guard never looks at it.

            `tag_image` is the H0 the checkpoint is allocated WITH.  Under the
            transport it is the ACCEPT-time capture carried in the in-flight
            record (§3.9 "allocate ... FROM `w.tag_image`"; S3: the image is
            snapshotted at stage 1 precisely so finalize can spend it without
            re-reading the live register).
            """
            if s._cfg_l2_enable and stage != _STAGE_FINALIZE:
                s._pending_provisional_alloc[tid] = (
                    s._pending_provisional_alloc[tid] + 1
                )
            row_idx = s.hist_alloc(tid, _make_row(tid))
            ckpt_idx = s.cpred_chkpt_alloc(_make_ckpt_req(tag_image))
            return row_idx, ckpt_idx

        # cl_check: const_func
        def _end_pc_of(req, terminal_idx):
            """§1.8: the FT's exclusive end PC, the second element of the
            provisional triple.

            BAC's rule (BAC v2 §3.3) restated here because the triple is
            formed at stage 1 and finalize may not re-derive it: a taken
            terminal ends the FT at its OWN end, any other FT ends at the
            window edge.
            """
            if terminal_idx >= 0:
                rec = req.records[terminal_idx]
                return (
                    req.window_base
                    + MIN_INST_SIZE * rec.offset
                    + _size_bytes(rec.inst_size)
                )
            return req.window_base + FT_SIZE

        # cl_check: const_func
        def _slot_sizes_of(req, count):
            """§1.1 `slot_size`: 2 bits x 16, field i = 0 (2B) / 1 (4B).

            The BPU's own copy of BAC's `_slot_sizes` (BAC v2 A-1: copied
            verbatim, no derivation, absolute slot indexing) — needed because
            the finalized record is `FTQInsertReq`-shaped and BAC inserts it
            unchanged.
            """
            out = 0
            for j in range(s._cfg_ft_max_branches):
                if j < count and req.records[j].inst_size:
                    out = out | (1 << (2 * req.records[j].offset))
            return out

        def _make_provisional_resp(
            req, valid, accepted, terminal_idx, end_pc, pred_target
        ):
            """§1.8: the stage-1 answer.  NO `bb_idx` (the dataclass default is
            the `NO_BB_IDX` sentinel), no slot fields, and `hist_full` never
            set on this leg.
            """
            return BPUProvisionalResp(
                valid=valid,
                accepted=accepted,
                hist_full=False,
                in_flight_id=req.tid,
                window_base=req.window_base,
                terminal_idx=terminal_idx,
                end_pc=end_pc,
                pred_target=pred_target,
            )

        def _make_predict_resp(
            valid, hist_full, bb_idx, taken_mask, terminal_idx, pred_target
        ):
            return BPUPredictFTResp(
                valid=valid,
                hist_full=hist_full,
                bb_idx=bb_idx,
                taken_mask=taken_mask,
                terminal_idx=terminal_idx,
                pred_target=pred_target,
            )

        def _predict_ft(req):
            """§3.1 `predict_ft` — one call per FT, INCLUDING `count == 0`.

            Returns the response SYNCHRONOUSLY; the register effects
            (`cur_bb_idx`, ANB) are applied by `up_process` this same tick
            (§4.1 "state applied at this pass's update").

            2A.4' T1 (ruling A) splits this method into the two stages ONLY
            when `cfg_l2_enable`.  With the transport DARK the body below is
            the one-cycle path, byte-for-byte unchanged: it still allocates at
            the entry and returns `bb_idx` synchronously.  With it ARMED this
            method is the ACCEPT leg: every derivation stage 1 owns stays here
            and it allocates NOTHING — it answers with `BPUProvisionalResp`
            (no `bb_idx`, no slot fields, `hist_full` never set) and hands the
            window to `_do_finalize` through `_pending_inflight[tid]`.
            """
            # **The ANB / `cur_bb_idx` registers are read through their LIVE
            # shadows, not their `_state_*` copies.**  Composition puts BAC's
            # `up_tick` (which issues this call) AFTER our `up_commit` and
            # BEFORE our `up_process` for the same cycle — the ordering this
            # file documents and that L6 adds as
            # `U(bac.up_tick) < U(bpu.up_process)`.  At that point the shadow
            # holds exactly the value the previous cycle's `up_process`
            # produced, i.e. what §4.2 requires: "entry sees ANB=1 ...
            # `ckpt.ghr = live _ghr` — exactly the value N's `@update_ff`
            # committed above".  Reading `_state_*` instead would lag one
            # further cycle and let a second BB allocate on a stale ANB.
            tid = req.tid
            l2 = s._cfg_l2_enable
            row_idx = s._next_cur_bb_idx[tid]
            ckpt_idx = NO_CKPT
            arm_anb = False
            allocated = 0
            i1_violation = 0
            # 2A.4' T1 (the accept leg): what the finalize stage owes this
            # window, decided HERE and carried in the record.  `needs_alloc`
            # is §3.1's entry verdict; `h0_image` is the tag image stage 1
            # snapshots so finalize can spend the checkpoint WITHOUT re-reading
            # the live register (S3, §3.9 "allocate ... FROM w.tag_image").
            needs_alloc = False
            h0_image = None
            # This call is the cycle's predict: an ACCEPTED one clears the
            # refusal pulse (the pulse means "the predict of THIS cycle was
            # refused", which is what ruling 6's conjunct says).
            s._pending_predict_refused[tid] = False

            if l2 and _inflight_at_bound(tid):
                # ---- 2A.4' T1: the in-flight bound at accept ----------------
                # `_cfg_inflight_bound` is `predict_latency x maxFTPerCycle`
                # (ADR-0049 §8, S18) and `_pending_inflight[tid]` is that
                # bound's accept-side face: ONE window may sit accepted-but-
                # not-yet-finalized.  A second call while the record is
                # outstanding therefore REFUSES, side-effect free — no lookup,
                # no push, no RAS/iPred touch, no allocation.  This is §1.8's
                # `ready` deassertion expressed inside the callee; T1 adds no
                # ready port (that leg, and the finalize stall, are T2/2A.6).
                s._pending_predict_refused[tid] = True
                return _make_provisional_resp(
                    req, False, False, -1, _end_pc_of(req, -1), NO_PRED_TARGET
                )

            if s._next_ANB[tid]:
                # --- entry (ANB) -----------------------------------------
                if not _can_cover_entry():
                    # §1.1: TRUE backpressure, side-effect-free — nothing
                    # allocated, no lookup, no push, no BTB/RAS touch.  BAC
                    # emits no FT, holds bacPC and retries unchanged.
                    #
                    # Ruling 6's `predict refused` conjunct: this is the ONE
                    # place a predict is refused on `hist_full`, so the refusal
                    # is buffered here (a callee may not write `_next_*`) and
                    # paid into the per-cycle pulse by `up_process`.  BAC gates
                    # generation on `bacStatus`, not on `predict_ft.rdy()`, so
                    # this return — not the rdy guard — is what a stalled
                    # frontend actually sees (measured on `rv64ua-p-lrsc`:
                    # 18082 of 18855 calls came back refused).
                    #
                    # 2A.4' T1: unchanged in the one-cycle configuration.  Under
                    # `cfg_l2_enable` §3.9 retires the `hist_full` reject (the
                    # finalize stall replaces it, 2A.6) — until that lands the
                    # transport leg keeps the SAME side-effect-free refusal, so
                    # no window can be accepted that finalize cannot cover.
                    s._pending_predict_refused[tid] = True
                    if l2:
                        return _make_provisional_resp(
                            req,
                            False,
                            False,
                            -1,
                            _end_pc_of(req, -1),
                            NO_PRED_TARGET,
                        )
                    return _make_predict_resp(
                        False,
                        True,
                        s._next_cur_bb_idx[tid],
                        0,
                        -1,
                        NO_PRED_TARGET,
                    )
                h0_image = s.cpred_curr_ghr(tid)
                if l2:
                    # T1: NOTHING allocated at accept.  The pair is spent by
                    # `_do_finalize` from the record's own `tag_image`.
                    needs_alloc = True
                    row_idx = NO_BB_IDX
                else:
                    row_idx, ckpt_idx = _alloc_pair(
                        tid, h0_image, _STAGE_ACCEPT
                    )
                    # The row's own H0 image (I1): the row records WHICH
                    # checkpoint holds its H0, so a later commit/squash trains
                    # at exactly the image this BB looked up with — never the
                    # live register (the H0 reader rule, §0).  The SM keeps the
                    # dict reference it was handed, so this mutation IS the
                    # row write.
                    alloc_row = _row_at(row_idx)
                    alloc_row["ckpt_idx"] = ckpt_idx
                    allocated = 1
                    # 2A.2 step 1: mark the window that was accepted and
                    # finalized in this call, and the censuses that prove the
                    # two stages stay 1:1 once the transport separates them.
                    s._pending_inflight[tid] = {
                        'in_flight_id': tid,
                        'window_base': req.window_base,
                        'tag_image': h0_image,
                    }
                    s._pending_accept[tid] = 1
                    s._pending_finalize[tid] = 1

            # --- §0 I1, evaluated AT THIS PREDICT (§1.5, 2026-09-24) --------
            # `row.ckpt.ghr != live _ghr` on the SAME two settled views this
            # predict's own lookup used: the row through the hist list read
            # (`_row_at`), the image through cPred's `chkpt_ghr_at` query and
            # the live register through `curr_ghr` — which is `_state_ghr`,
            # exactly the value `batch_lookup` indexes with
            # (`gshare_v2_cl.py:202`).  Reading `_next_ghr` instead would
            # compare the predictor against its own speculative shadow and
            # could not see the §4.6 stale-drain class at all.
            #
            # An ABSENT image (`None`: dangling / never allocated) is by
            # construction != the live register, so the old existence-only
            # case stays covered here — now as a SUBSET of the value check,
            # never as a replacement for it (§0: "existence-only checks are
            # explicitly NOT an implementation of it").
            #
            # Cost: one comparison plus two O(1) reads per predict; no new
            # persistent state.  The verdict rides in the EXISTING
            # `_pending_predict` record (the only Layer-1 buffer this callee
            # writes, and the one `_predict_rdy` already guards, R20) because a
            # CalleeIfcCL may not write `_next_*` (R19/R_FV05); `up_process`,
            # which the `M(predict_ft) < U(up_process)` edge already orders
            # after this call, does the increment.
            if row_idx >= 0:
                i1_row = _row_at(row_idx)
                if i1_row is not None and i1_row["valid"]:
                    i1_h0 = s.cpred_chkpt_ghr(tid, i1_row["ckpt_idx"])
                    if i1_h0 != s.cpred_curr_ghr(tid):
                        i1_violation = 1

            count = req.count

            if count == 0:
                # §3.1 note: a branch-less FT returns `cur_bb_idx`, writes no
                # bitmap and arms no ANB (the BB continues).
                if l2:
                    # 2A.4' T1: a branch-less window is still a WINDOW — it is
                    # accepted, and what it owes finalize is the entry
                    # allocation and nothing else (no row write: a branch-less
                    # FT is never an ending FT, §3.1).  The provisional triple
                    # is the no-terminal one: `terminal_idx = -1`, the window
                    # edge, the A-3 sentinel target.
                    s._pending_inflight[tid] = {
                        'in_flight_id': tid,
                        'window_base': req.window_base,
                        'tag_image': h0_image,
                        'terminal_idx': -1,
                        'end_pc': req.window_base + FT_SIZE,
                        'pred_target': NO_PRED_TARGET,
                        'count': 0,
                        'needs_alloc': needs_alloc,
                        'row_idx': row_idx,
                        'arm_anb': False,
                        'bmap': 0,
                        'ras_ck': NO_CKPT,
                        'ind_ck': NO_CKPT,
                        'i1_violation': i1_violation,
                        'start_pc': req.start_pc,
                        'slot_size': 0,
                        'is_branch': False,
                        'branch_taken': False,
                    }
                    s._pending_accept[tid] = 1
                    return _make_provisional_resp(
                        req,
                        True,
                        True,
                        -1,
                        req.window_base + FT_SIZE,
                        NO_PRED_TARGET,
                    )
                s._pending_predict[tid] = (
                    row_idx,
                    arm_anb,
                    allocated,
                    0,
                    i1_violation,
                )
                return _make_predict_resp(
                    True, False, row_idx, 0, -1, NO_PRED_TARGET
                )

            # --- step 1: derived keys (ADR-0018) -------------------------
            # `pc` is DERIVED, not a record field (§1.2/§3.6).
            keys = [0] * s._cfg_ft_max_branches
            classes = [0] * s._cfg_ft_max_branches
            for i in range(s._cfg_ft_max_branches):
                if i < count:
                    rec = req.records[i]
                    keys[i] = _last2byte_key(
                        req.window_base + MIN_INST_SIZE * rec.offset,
                        rec.inst_size,
                    )
                    classes[i] = _slot_type(rec)

            # --- step 2: ONE batch lookup at H0 (I1) ---------------------
            taken_mask = 0
            lk = s.cpred_batch_lookup_req(_make_batch_req(keys, count))
            if lk is not None:
                taken_mask = int(lk.taken_mask) & 0xFFFF
            # Always-taken classes are forced 1 (§2.4), whatever their counter
            # says — they are never consulted (no GHR bit is pushed for them).
            for i in range(s._cfg_ft_max_branches):
                if i < count and _is_always_taken_class(classes[i]):
                    taken_mask = taken_mask | (1 << i)

            # --- step 3: terminal = lowest taken -------------------------
            terminal_idx = -1
            for i in range(s._cfg_ft_max_branches):
                if i < count and ((taken_mask >> i) & 1):
                    terminal_idx = i
                    break

            # --- I-B FORMATION CHECK (D7, §2.1 I-B) ----------------------
            _check_ib(classes, taken_mask, terminal_idx, count)

            # --- step 4: terminal target mux (RAS > iPred > BTB) ---------
            pred_target = NO_PRED_TARGET
            ras_ck = NO_CKPT
            ind_ck = NO_CKPT
            if terminal_idx >= 0:
                rec = req.records[terminal_idx]
                bt = classes[terminal_idx]
                tpc = req.window_base + MIN_INST_SIZE * rec.offset
                if _is_call_class(bt):
                    # A call terminal PUSHES its return address and takes the
                    # BTB target (the call's own slot-resolved target).
                    push = s.ras_push_req(
                        _make_push_req(tid, tpc + _size_bytes(rec.inst_size))
                    )
                    if push is not None:
                        ras_ck = int(push.ras_push_bb_idx)
                    pred_target = _row_target_of(rec, req.window_base)
                elif bt == int(BranchType.Return):
                    pop = s.ras_pop_req(_make_pop_req(tid))
                    if pop is not None and not pop.ras_pop_empty:
                        ras_ck = int(pop.ras_pop_bb_idx)
                        pred_target = int(pop.ras_pop_target)
                    else:
                        # §2.4: an empty-RAS pop allocates NOTHING, so the row
                        # stores the `-1` sentinel (v1 `bpred_unit_cl.py:1522`)
                        # and the target falls back to the BTB record.
                        ras_ck = NO_CKPT
                        pred_target = _row_target_of(rec, req.window_base)
                elif rec.is_indirect and not rec.is_return:
                    if s._cfg_ipred_enabled:
                        lk2 = s.ipred_lookup_req(_make_ipred_req(tpc, tid))
                        if lk2 is not None and lk2.iPred_lookup_hit:
                            ind_ck = int(lk2.iPred_lookup_bb_idx)
                            pred_target = int(lk2.iPred_lookup_target)
                        else:
                            ind_ck = NO_CKPT
                            pred_target = _row_target_of(rec, req.window_base)
                    else:
                        # "When iPred is absent, indirect branches ARE installed
                        # in BTB as fallback" (v1 rule kept).
                        pred_target = _row_target_of(rec, req.window_base)
                else:
                    pred_target = _row_target_of(rec, req.window_base)

            # --- step 4b: PREDICTION-RECORD LAW — demote a target-less taken --
            # terminal to NOT-TAKEN at the producer (plan-set 2026-09-24
            # §"RESOLVED (2026-09-25 grill) — P4 v-mode ghost record", ruling 3).
            #
            # `{terminal_idx >= 0, pred_target = NO_PRED_TARGET}` is not a
            # prediction: it says "this FT leaves its window" and gives no
            # address to leave to.  Emitting it is what made the BTB ghost
            # destructive — BAC set `branch_taken=True` with `pred_target=0`,
            # `build_inst` then substituted `pc+size` while keeping
            # `pred_taken=True`, and Decode Case 2 turned that contradiction
            # into an architectural resteer to the statically-decoded target
            # (the test's `fail:` label), which `_initiate_decode_squash` then
            # TRAINED as `branch_taken=1` — a phantom that re-installs itself.
            #
            # Demoting here instead means such an FT is reported exactly as a
            # not-taken FT: no terminal, sequential `next_pc`, and the §1.1/A-3
            # sentinel legitimately paired with `terminal_idx < 0`.  Step 5
            # below reads the demoted value, so the GHR pushes of a demoted FT
            # are the not-taken FT's pushes; the I-B formation check ran at
            # step 3 against the pre-demote terminal and is unaffected (it
            # pins member/terminal ordering, not the direction).
            if terminal_idx >= 0 and pred_target == NO_PRED_TARGET:
                terminal_idx = -1

            # --- step 5: k ordered pushes (I3) --------------------------
            # Only conds push (§0 GHR policy); the FT is truncated at its
            # terminal, so records after it are dead.
            for i in range(s._cfg_ft_max_branches):
                if i < count and (terminal_idx < 0 or i <= terminal_idx):
                    if _is_cond_class(classes[i]):
                        s.cpred_update_hist_req(
                            _make_hist_req(bool((taken_mask >> i) & 1))
                        )

            # --- step 6: the BB member bitmap (R7/R11) ------------------
            # FULL-VECTOR OVERWRITE, never an OR-merge: `bit_i = 1` iff some
            # record r has `r.offset == i`.  The row was allocated at this BB's
            # first FT (a previous cycle) and is a DISTINCT entry from
            # BB_{n+1}'s, so overwriting cannot disturb a prior BB (I-E).
            bmap = 0
            for i in range(s._cfg_ft_max_branches):
                if i < count:
                    bmap = bmap | (1 << req.records[i].offset)
            arm_anb = True  # this FT ends the BB (§3.1 step 6)

            if l2:
                # ---- 2A.4' T1: the accept leg's hand-off --------------------
                # Everything the row write and the allocation need travels in
                # the record; `_do_finalize` spends it and NOTHING is
                # re-derived here.  `_pending_predict` is deliberately NOT
                # written by this leg: `cur_bb_idx`/ANB are the allocation's
                # register effects and the row does not exist yet, so
                # `_do_finalize` writes them (it runs later in this same
                # `up_process`, before the census payment loop that drains
                # `_pending_inflight`).
                s._pending_inflight[tid] = {
                    'in_flight_id': tid,
                    'window_base': req.window_base,
                    'tag_image': h0_image,
                    # ---- the provisional triple (§1.8) + count ----
                    'terminal_idx': terminal_idx,
                    'end_pc': _end_pc_of(req, terminal_idx),
                    'pred_target': pred_target,
                    'count': count,
                    # ---- the deferred allocation + row write ----
                    'needs_alloc': needs_alloc,
                    'row_idx': row_idx,
                    'arm_anb': arm_anb,
                    'bmap': bmap,
                    'ras_ck': ras_ck,
                    'ind_ck': ind_ck,
                    'i1_violation': i1_violation,
                    # ---- the FTQInsertReq-shaped emit payload ----
                    'start_pc': req.start_pc,
                    'slot_size': _slot_sizes_of(req, count),
                    'is_branch': True,
                    'branch_taken': terminal_idx >= 0,
                }
                s._pending_accept[tid] = 1
                return _make_provisional_resp(
                    req,
                    True,
                    True,
                    terminal_idx,
                    _end_pc_of(req, terminal_idx),
                    pred_target,
                )

            wrow = _row_at(row_idx)
            wrow["ft_wbase"] = req.window_base
            wrow["ft_bitmap"] = bmap
            if ras_ck != NO_CKPT:
                wrow["rasCkIdx"] = ras_ck
            if ind_ck != NO_CKPT:
                wrow["indCkIdx"] = ind_ck
            s.hist_write_entry(row_idx, wrow)

            s._pending_predict[tid] = (
                row_idx,
                arm_anb,
                allocated,
                count,
                i1_violation,
            )
            return _make_predict_resp(
                True, False, row_idx, taken_mask, terminal_idx, pred_target
            )

        def _do_finalize(tid):
            """2A.4' T1 §3.9: the FINALIZE stage — allocate, emit, drop.

            ONE window per cycle, strictly in order: the accept latch
            `_pending_inflight[tid]` is one record deep per tid and this is its
            only consumer, so the hist/checkpoint pair is spent AT MOST once
            per cycle — which is what keeps the StorageManager's
            `cfg_max_allocs_per_cycle=1` budget honest (the coverage check that
            authorised the window was evaluated at accept on the SAME pending
            view this spends: nothing else can have taken the credit in
            between, because the latch refuses a second accept).

            It re-derives NOTHING.  The triple on the emitted record is the
            triple the record carries, the bitmap/`rasCkIdx`/`indCkIdx` are the
            ones the accept stage computed, and the checkpoint is allocated
            FROM the record's `tag_image` (§3.9's allocate line; S3 is why the
            image was snapshotted at stage 1).  The `advance` line is already
            spent: the GHR pushes stayed at accept, so with one view per
            predictor accept and finalize advance the same register — the debt
            the plan states and T3 repays.

            The `i1_violation` instrument moves HERE from the predict
            (ADR-0049 §5: "left at the old point it fires on every provisional
            lookup, because no row exists at stage 1"), and so does §3.1's
            merged row write, which cannot run before the row does.
            """
            w = s._pending_inflight[tid]
            if w is None:
                return
            row_idx = w['row_idx']
            allocated = 0
            if w['needs_alloc']:
                row_idx, ckpt_idx = _alloc_pair(
                    tid, w['tag_image'], _STAGE_FINALIZE
                )
                # The row's own H0 image (I1): the row records WHICH checkpoint
                # holds its H0, so a later commit/squash trains at exactly the
                # image this BB looked up with — never the live register (§0's
                # H0 reader rule).  The SM keeps the dict reference it was
                # handed, so this mutation IS the row write that the merged
                # step-6 write below then carries.
                alloc_row = _row_at(row_idx)
                alloc_row["ckpt_idx"] = ckpt_idx
                allocated = 1
                if s.cpred_chkpt_ghr(tid, ckpt_idx) != s.cpred_curr_ghr(tid):
                    s._next_i1_violation = s._next_i1_violation + 1
            if w["count"] > 0:
                wrow = _row_at(row_idx)
                wrow["ft_wbase"] = w["window_base"]
                wrow["ft_bitmap"] = w["bmap"]
                if w["ras_ck"] != NO_CKPT:
                    wrow["rasCkIdx"] = w["ras_ck"]
                if w["ind_ck"] != NO_CKPT:
                    wrow["indCkIdx"] = w["ind_ck"]
                s.hist_write_entry(row_idx, wrow)
            # --- EMIT (§3.9 / §1.8): the FTQInsertReq-shaped record ----------
            # The one-deep per-tid skid.  `_next_*` because `up_process` is
            # Layer 2-4 and `up_commit` is the ONLY `state_*` writer; nobody
            # reads it before T2's consume leg, so with L2 off this register is
            # never written and never non-None.
            s._next_finalized[tid] = BPUFinalizedRecord(
                valid=True,
                tid=tid,
                in_flight_id=w["in_flight_id"],
                bb_idx=row_idx,
                start_pc=w["start_pc"],
                end_pc=w["end_pc"],
                pred_target=w["pred_target"],
                terminal_idx=w["terminal_idx"],
                is_branch=w["is_branch"],
                branch_taken=w["branch_taken"],
                window_base=w["window_base"],
                slots_valid=w["bmap"],
                slot_size=w["slot_size"],
            )
            # The row effects ride the ONE channel `up_process` already drains
            # for `predict_ft` (this block runs just before it), so the
            # one-cycle configuration and this one publish `cur_bb_idx`/ANB from
            # the same code.
            s._pending_predict[tid] = (
                row_idx,
                w["arm_anb"],
                allocated,
                w["count"],
                w["i1_violation"],
            )
            s._pending_finalize[tid] = 1
            # --- DROP (§3.9): the window leaves the in-flight set ------------
            s._pending_inflight[tid] = None

        def _buffer_update(req):
            """§1.3: buffer one commit event for this pass.

            The event carries the row idx, the BB-end mark and (commit mode
            only) the member identification fields.  Membership is DERIVED
            from the row's bitmap, never signalled (plan D5).
            """
            s._pending_update[req.bpu_update_tid] = req

        def _buffer_squash(req):
            """§1.4: buffer a squash, and compute the response same-tick.

            Response `{valid, bb_idx}`: for a corrective the anchor echoes
            (§1.4); for a bulk squash the live `cur_bb_idx` (R14).  The state
            effects wait for `up_process` (§4.4), so a bulk squash that arrives
            while a corrective is already buffered is superseded by the older
            corrective — which is the intended one-winner-per-cycle merge
            (BAC's rule, §3.2: the older squash frees a superset).
            """
            tid = req.bpu_squash_tid
            if s._pending_squash[tid] is None:
                s._pending_squash[tid] = req
            if req.bpu_squash_type == SQUASH_TYPE_CORRECTIVE:
                # I6 / Fix 3 (merged 2026-09-22): `bpu_squash_bb_idx` may be
                # ABSENT (`None`) -- BAC forwards `bc_commit_bb_idx`, which the
                # `None` validity guard made nullable ("no valid BB row for
                # this commit"), rather than re-defaulting it to a row number.
                # An absent anchor is §1.4's documented "no row is live
                # anywhere" case: report the response INVALID instead of
                # coercing `None` through `int()`.  The state effects are
                # unchanged (`_pending_squash` is already buffered above), and
                # `_do_squash` handles an out-of-range/absent anchor by
                # re-arming ANB without truncating (see its anchor guard).
                if req.bpu_squash_bb_idx is None:
                    return _make_squash_resp(False, s._next_cur_bb_idx[tid])
                return _make_squash_resp(True, int(req.bpu_squash_bb_idx))
            return _make_squash_resp(True, s._next_cur_bb_idx[tid])

        def _drain_complete(tid):
            """§1.5/§6: drained = hist empty AND every ckpt list empty.

            An ANB still 1 has allocated nothing yet, so it holds no unreleased
            row (§6 quiescence).
            """
            if not s.hist_is_empty(tid):
                return False
            if not s.cpred_checkpoint_empty_req(tid):
                return False
            if not s.ras_checkpoint_empty_req(tid):
                return False
            if s._cfg_ipred_enabled:
                if not s.ipred_checkpoint_empty_req(tid):
                    return False
            return True

        def _void_inflight(tid):
            """2A.4' T2 §3.9 kill set / ADR-0049 §8: BAC voids this tid's
            outstanding window and the record latched in the skid.

            A squash flushes the FTQ, so a window that finalizes AFTER the
            redirect would re-insert a dead path.  BAC owns the redirect
            (BAC §3.2 P1/P0), so it is the caller that names the tid whose
            in-flight record dies.  Like every other inbound request this only
            MARKS the pending slot; `up_process` — the last consumer of both
            buffers — applies it BEFORE `_do_finalize`, so the killed window
            emits nothing and the carried-over skid entry is cleared.

            No allocation is rolled back (§3.9: "no allocation rollback
            exists"), because a killed window never allocated: the pair is
            spent by finalize and finalize is what this void pre-empts.
            """
            s._pending_void_inflight[tid] = True

        # --- rdy() guards -------------------------------------------------
        def _predict_rdy():
            # §1.1: `rdy()` is True for the one call per FT per cycle; TRUE
            # backpressure is the `hist_full` flag on the response.  The guard
            # rejects a SECOND call in the same tick (a protocol violation)
            # rather than silently overwriting the buffered request.
            #
            # 2A.4' T1: with the transport armed the accept leg does NOT write
            # `_pending_predict` (the row it names does not exist yet), so the
            # buffered request this guard protects is `_pending_inflight[tid]`:
            # a window is outstanding from its accept until `_do_finalize`
            # drops it, and the bound is that one slot.  R20 — `rdy()` checks
            # the pending buffer the callee actually writes.
            for tid in range(s.cfg_num_threads):
                if s._pending_predict[tid] is not None:
                    return False
                # 2A.4' T1 / R20: with the transport armed the request the
                # callee buffers is `_pending_inflight[tid]` (one record per
                # tid, which IS `_cfg_inflight_bound`'s accept-side face), so
                # the guard has to look at it — the second call is refused
                # through the port's own `rdy()` as well as through the
                # callee's bound check.  Gated on the configuration, so the
                # one-cycle answer cannot change.
                if s._cfg_l2_enable and _inflight_at_bound(tid):
                    return False
            return True

        def _update_rdy():
            for tid in range(s.cfg_num_threads):
                if s._pending_update[tid] is not None:
                    return False
            return True

        def _squash_rdy():
            """§1.4 one-outstanding rule: False while a squash is unprocessed.

            R9: the caller RETRIES, never drops (§1.4's rationale — the
            corrective writes the register from its own H0, so a discarded
            corrective cannot be reconstructed later).
            """
            for tid in range(s.cfg_num_threads):
                if s._pending_squash[tid] is not None:
                    return False
            return True

        # --- The frozen §1.1-§1.5 port surface ----------------------------
        # The rdy() guard is the BTB's depth-1 MRU slot, which is what bounds
        # the READ.  `_pending_btb_window_hit` (§1.5 pulse) is not a slot with
        # availability — it is an accumulator the consumer (`up_process`)
        # zeroes every pass, so it is always writable and the guard cannot
        # cover it.  Same shape as `BTBv2CL.window_req`'s own R20 waiver.
        # cl_check: allow=R20
        s.btb_window_req = CalleeIfcCL(
            method=_btb_window,
            rdy=lambda: s.btb_window_req_caller.rdy(),
            Type=BTBWindowReq,
        )
        s.predict_ft = CalleeIfcCL(
            method=_predict_ft, rdy=_predict_rdy, Type=BPUPredictFTReq
        )
        # 2A.4' T2: the §3.9 kill-set port BAC drives on a squash/resteer.
        # Always ready — it is a one-bit mark, not a slot with an occupancy
        # protocol, so a second void for the same tid is idempotent.
        # cl_check: allow=R20  (same shape as `btb_window_req`'s waiver above:
        # `_pending_void_inflight` is an accumulator-style mark that the
        # consumers zero every pass, not a buffer that can be overwritten; there
        # is no occupancy for a guard to screen, and the void is idempotent.)
        s.void_inflight = CalleeIfcCL(
            method=_void_inflight, rdy=lambda: True, Type=None
        )

        s.update_req = CalleeIfcCL(
            method=_buffer_update, rdy=_update_rdy, Type=BPUUpdateReq
        )
        s.squash_req = CalleeIfcCL(
            method=_buffer_squash, rdy=_squash_rdy, Type=BPUSquashReq
        )

        # ADR-0048 §1.7 -- the resolve event: the model's only training input.
        # `Type=None` like the cPred/RAS sub-ports: the payload is the backend's
        # `BranchResolve` record, and re-declaring its 13 fields as a BPU-side
        # type would give one event two definitions.
        def _buffer_resolve(ev):
            """Layer-1: buffer the resolve. Writes no `_next_*`, no state."""
            tid = ev.bc_resolve_tid
            assert (
                s._pending_resolve[tid] is None
            ), "BPredUnitV2CL §1.7: resolve slot already full"
            s._pending_resolve[tid] = ev

        s.resolve_req = CalleeIfcCL(
            method=_buffer_resolve,
            rdy=lambda: all(
                s._pending_resolve[t] is None
                for t in range(s.cfg_num_threads)
            ),
            Type=None,
        )
        s.drain_complete_req = CalleeIfcCL(
            method=_drain_complete, rdy=lambda: True, Type=None
        )

        def _do_resolve(tid, ev):
            """ADR-0048 §3.8: the ONLY predictor-training site in v2.

            Writes counters and may install a BTB entry.  Mutates NO history
            (A4): the FT's speculative GHR advance happened at predict and the
            corrective at §3.4 repairs it.  Runs BEFORE the corrective in the
            same pass (§4.6), so the anchor row and its H0 image are at their
            most valid here.

            The predicate (R5/R7/A2), one law for the three cases:

                resident = pc's branch was a BTB-resident member of this row's FT
                arms     = resolved taken                  # §3.5 condition 1;
                          5b's agreement test moved to BTBv2CL._write_cell (S6)
                trains   = conditional class and (resident or arms)

            `arms` doubles as "this resolve creates the entry", which is why a
            taken-after-miss trains: the install it issues asserts a taken
            direction, and an untrained counter would contradict it.  For a branch
            that is ALREADY resident the same request is a no-op write or a repair,
            decided by the array — the resolve does not and cannot know which.
            """
            anchor = ev.bc_resolve_bb_idx
            # Range/None guards BEFORE the row read. `_row_at` indexes the hist
            # StorageManager's data array directly, so an out-of-range or None
            # anchor died there as IndexError/TypeError -- which defeats the
            # point of §6: the failure must NAME the producing stage, and
            # `robhi_bb_idx` is Optional[int] on the way out of the ROB, so a
            # `None` reaching here is exactly the coercion-to-0 hazard the
            # anchor law removed elsewhere.
            if (
                anchor is None
                or anchor < 0
                or anchor >= s._cfg_hist_depth
                or not s.hist_is_reachable(tid, anchor)
            ):
                raise AssertionError(
                    "BPredUnitV2CL §3.8/§6: a resolve named a row that is not "
                    f"live or not reachable (tid={tid} bb_idx={anchor} "
                    f"pc=0x{int(ev.bc_resolve_pc):x}, depth="
                    f"{s._cfg_hist_depth}). Every legitimate way for that row "
                    "to die is filtered upstream -- WriteBack's pre-scan and "
                    "squash-boundary drop wrong-path completions, and Commit "
                    "drops a resolve only behind a squash for a DIFFERENT "
                    "(older) instruction or a trap, never behind its own "
                    "corrective -- so this is a bug, not a race."
                )
            row = _row_at(anchor)
            if row is None or not row["valid"]:
                raise AssertionError(
                    "BPredUnitV2CL §3.8/§6: a resolve named an in-range but "
                    f"INVALID row (tid={tid} bb_idx={anchor} "
                    f"pc=0x{int(ev.bc_resolve_pc):x}). See the reachability "
                    "raise above for why this cannot be a race."
                )
            pc = int(ev.bc_resolve_pc)
            size = int(ev.bc_resolve_inst_size)
            taken = bool(ev.bc_resolve_taken)
            bt = int(ev.bc_resolve_branch_type)
            resident = _btb_resident(row, pc)
            # ADR-0049 §9 / ruling S6 as implemented: condition 5b's agreement test
            # is evaluated by `BTBv2CL._write_cell`, which is the only holder of the
            # record, so every taken resolve EMITS an install and the array keeps or
            # repairs.  The residency term survives only where it belongs -- the
            # training predicate below, which decides whether a counter exists to
            # train at all.
            arms = taken
            if _is_cond_class(bt) and (resident or arms):
                import os as _os_res

                if _os_res.environ.get("BGE_DEBUG"):
                    print(
                        f"[BPU_TRAIN] bb={anchor} pc=0x{pc:x} taken={taken} "
                        f"resident={resident} arms={arms} "
                        f"trains={s._next_resolve_train + 1}",
                        flush=True,
                    )
                s.cpred_train_req(
                    _make_train_req(
                        _last2byte_key(pc, size),
                        taken,
                        row["ckpt_idx"],
                    )
                )
                s._next_resolve_train = s._next_resolve_train + 1
            if arms and s._cfg_update_btb_at_resolve:
                # §3.5's payload is the REQUEST's decode-known classification,
                # never the anchor row's predict-time BTB fields (F-26r): on a
                # BTB miss those default a compressed branch to the wrong class
                # and size, and a wrong `inst_size` puts the record in the
                # wrong window slot.
                _do_btb_install(
                    tid,
                    pc,
                    int(ev.bc_resolve_target),
                    size,
                    bt,
                    bool(ev.bc_resolve_is_call),
                    bool(ev.bc_resolve_is_uncond),
                    row["ckpt_idx"],
                    taken,
                )
                s._next_resolve_install = s._next_resolve_install + 1

        def _do_update(tid, ev):
            """§3.3 `update()` — commit-time release, and nothing else.

            ```
            row = hist_get(ev.bb_idx)
            if row.valid and ev.bb_idx != hist.head(tid):
                release the head row + its ckpts             # I4, once
            ```

            **ADR-0048 deleted this arm's train step.**  It once carried a
            per-member counter write gated by `cfg_cpred_train_mode`; that knob,
            `SUPPORTED_TRAIN_MODES` and the request's `train_member`/`squashed`
            payload are all gone, because §3.8's resolve is the model's only
            counter writer — a commit that wrote counters would double-write the
            ones a correct prediction produced, which is exactly the event the
            old mispredict-only arm could not see.  Release stays here: it belongs
            to the retire, not to the direction.

            **Release rule (§3.3 REVISED 2026-09-22, plan Fix 1).**  A commit
            whose `bb_idx` DISAGREES with the hist head releases the head row:
            a commit naming a newer row proves every older row -- the head
            included -- is complete.  No end-of-BB discriminator
            participates.

            **Fix 6 LANDED 2026-09-22 (plan-set remove-v1 step 3).**  The
            former PLAN GAP is closed: the whole end-of-BB discriminator
            chain is removed end-to-end -- the BPU update request
            (`interfaces/bpu_update_ifc.py`) no longer carries a target-end
            flag, BAC v2 (`bac_v2_cl.py`) no longer produces one, and the
            ROB carriers (the buffered end-of-BB write, the head-inst
            end-of-BB field, the backward-bus end-of-BB column, and the
            `fd_`/`dr_`/`ri_inst` propagation of it) are deleted.  v1's
            update-walk trigger disappears with v1 itself (plan step 5);
            v2's release needs no event-side mark at all.  ADR-0016 is
            SUPERSEDED.
            """
            # PRECONDITION, LOAD-BEARING (ruling 5 of the 2026-09-25 grill;
            # BAC v2 §0.1 req 4 and the strong form of §3.3): EVERY commit
            # carries a valid `bb_idx`.  The former `is None -> return`
            # tolerance is therefore a should-never-fire: an unnamed commit
            # cannot arm the latch, the walk cannot make progress past it, and
            # the whole catch-up law silently degrades into the old one-step
            # rate.  It must fail loudly, not skip quietly.
            assert ev.bpu_update_bb_idx is not None, (
                "BPredUnitV2CL §3.3 precondition (should-never-fire, ruling 5): "
                f"a commit reached the release path with NO `bb_idx` "
                f"(tid={tid}). BAC v2 §0.1 req 4 makes 'every commit carries a "
                "valid bb_idx' load-bearing: the latch is armed from it, so an "
                "unnamed commit strands the arena. The producer is "
                "commit_cl.py's `bc_commit_bb_idx`; the former `None` tolerance "
                "here is now an assert."
            )
            row = _row_at(ev.bpu_update_bb_idx)
            row_valid = row is not None and row["valid"]

            # --- §3.3 assertion A (ENFORCED, plan Fix 4, should-never-fire) --
            # THE ONE NORMATIVE PREDICATE (RE-SPECIFIED 2026-09-22, review
            # §11 F-57; SUPERSEDES the three-counter index form):
            #
            #     violation  <=>  the commit names a row NOT reachable from
            #                     the hist head
            #                <=>  not hist_is_reachable(tid, ev.bb_idx)
            #
            # **Why list position and not slot index.**  `bb_idx` is a
            # `StorageManager` free-list SLOT and the pool REUSES slots
            # (measured on `rv64ui-p-add`: 82 allocations onto 3 live indices
            # -- 0 x17, 1 x25, 2 x17), so `ev.bb_idx < hist.head(tid)` compares
            # slot NUMBERS, not row AGES.  All 27 hits the index form reported
            # on that ELF were index artifacts; in allocation-epoch space the
            # commit stream is monotone (up 37/307, down 0).  Under this
            # predicate it reads 0, and `TestAssertionA::
            # test_assertion_a_is_not_an_index_comparison` binds the
            # difference: a commit naming a RE-USED slot names a LIVE row.
            #
            # **Why this is the right form for the release rule.**  The `hist`
            # list is in AGE ORDER (head = oldest) and `is_reachable` walks it
            # (`_is_reachable_next`, on the same `_next_*` convention as the
            # release gate, so no timing change is introduced).  Every commit
            # event names a row ON the live list, and the head is the list's
            # first element -- therefore `bb != head` provably means "a
            # YOUNGER row", which is exactly the proof §3.3's `!=` release
            # rule below relies on.
            #
            # Evaluated BEFORE the release takes effect (the release mutates
            # `_next_head` through the SM's pending buffer, and this read is a
            # pure function of `_next_*`).  Counted, never asserted mid-run:
            # the model must survive to the end so the run can report, and a
            # non-zero count FAILS the run (§1.5's should-never-fire rule).
            #
            # THE SAME PREDICATE IS THE LATCH's validity gate below (ruling 3):
            # `reachable` is computed once and used for both, so a commit that
            # would be counted as an assertion-A violation can NEVER arm the
            # latch, and the walk's own reachability assert can only fire on a
            # state the commit stream did not create (a squash that stranded
            # the retained row).
            reachable = s.hist_is_reachable(tid, ev.bpu_update_bb_idx)
            if not reachable:
                s._next_assertion_a_violation = (
                    s._next_assertion_a_violation + 1
                )

            # --- commit-mode member train: [ADR-0048 DELETED] --------------
            # This arm was already structurally unreachable: it required
            # `cfg_cpred_train_mode == "commit"`, which raises at construct
            # (`SUPPORTED_TRAIN_MODES`), and it read `train_member`/`pc`/
            # `inst_size`/`train_taken` off the frozen `BPUUpdateReq`, which
            # carries only `{valid, tid, bb_idx}`.  ADR-0048 does not enable it:
            # the commit event trains NOTHING, because training belongs to the
            # resolve event (§3.8) — at branch resolution, which is strictly
            # before retirement.  The commit event's remaining job is release.
            # The `_ev_train_*` / `_ev_pc` / `_ev_inst_size` getattr readers are
            # deleted with it.

            # --- release (SUPERSEDED here; now the catch-up walk) ----------
            # §3.3's "one head row per commit" released the head ONCE per
            # releasing event.  That site is GONE: the release is now the
            # bounded, resumable walk in `_catchup_release`, driven by the
            # latch armed immediately below.  (2026-09-25 grill, ruling 2; the
            # one-step rate is what fell behind and deadlocked lrsc.)
            #
            # The latch takes THIS commit's row and nothing else.  It is armed
            # only when the named row is live, i.e. exactly when assertion A
            # below stays quiet -- "every commit carries a valid `bb_idx`" is a
            # precondition (ruling 5), so arming on a name that is not on the
            # list would manufacture the stale-slot aliasing ruling 3 forbids.
            # A new commit ALWAYS overrides the retained value.
            if reachable:
                s._next_last_commit_bb_idx[tid] = int(ev.bpu_update_bb_idx)

            # §6 accounting: the I4 leak term is NOT maintained here.  It is
            # a pure function of settled state (`release_accounting_residual`)
            # because no point INSIDE a pass is schedule-independent -- see
            # the I4 block on `release_accounting_residual` below.  Nothing is
            # written here.
            pass

        def _do_squash(tid, sq):
            """§3.4 `squash(type=1)` — the corrective; §1.4 type 0 — bulk.

            ```
            1  train Z:  train_req{key_Z, taken=Z.taken, squashed=1,
                                   ckpt_idx=R.ckpt_idx}
            2  derive:   ft_off = (Z.pc - R.ft_wbase) >> 1   (I-D guard)
                         k_cnt  = popcount(R.ft_bitmap[0:ft_off])
                         g'     = (R.ckpt.ghr << (k_cnt + 1)) | Z.taken
            3  set_ghr_req(g')
            4  ANB[tid] = 1
            5  ASSERT hist.is_reachable(R); hist.squash_to(R) +
               cpred_squash_to_req(R.ckpt) + RAS/iPred squash_to
               # ONE owner, BOTH pools, SAME anchor (BAC v2 §0.1 req 1,
               # user ruling 2026-09-23): this method issues BOTH pool
               # truncations on EVERY path (mispredict AND bulk/resteer) —
               # no path gate.  gshare's `_train_req_method` no longer does
               # squash-time truncation (counter write only), so no path can
               # issue two squashes of one chkpt index in one tick
               # (`cfg_max_squashes_per_cycle=1` -> "squash buffer full").
            6  RAS correction after restore (actually taken => push/pop)
            7  iPred correct if indirect
            ```

            **`R` is NOT released here**: it frees at Z's marked retire commit
            (§3.3 ②, R2's mark ②) — the branch was promoted to be its BB's end.

            **`squash` mode writes the counter HERE** (§3.3 mode routing / D4);
            `commit` mode would write it at Z's own commit event instead.  The
            mode is the single routing decision, so every occurrence gets
            exactly one counter update and no `trained[]` state exists.
            """
            if not sq.bpu_squash_valid:
                # Never issued by BAC (every payload carries valid=True);
                # returns the empty pair so the caller's seq bookkeeping
                # stays one-record-per-drained-squash.
                return 0, -1
            # I6 / Fix 3 (merged 2026-09-22): the anchor may be ABSENT (`None`)
            # -- BAC forwards `bc_commit_bb_idx` for a corrective, and the
            # `None` validity guard made that nullable ("this commit carries no
            # valid BB row") rather than re-defaulting it to a row number.
            # Absent maps to the ESTABLISHED "nothing live to anchor at" path
            # below (`anchor_idx < 0`), which re-arms ANB without truncating --
            # §1.4's documented `valid=0` condition.  It must NOT be coerced
            # through `int()`.  The caller-side response is marked invalid for
            # the same case (`_buffer_squash`).
            anchor_idx = (
                -1
                if sq.bpu_squash_bb_idx is None
                else int(sq.bpu_squash_bb_idx)
            )
            # F-72.1: the strictly-younger mask collected by step 5's walk
            # (0 when no truncation runs — the record still pairs so the
            # FTQ's flush for this event is consumed against an empty set).
            pair_bits = 0
            is_corrective = int(sq.bpu_squash_type) == SQUASH_TYPE_CORRECTIVE

            # §1.5 pulse `mispred_squash`: ONE per accepted type-1 corrective.
            # Counted HERE, at the BPU's drain of this cycle's buffered squash
            # (`_do_squash` is called once per non-None `_pending_squash[tid]`
            # by `up_process`, which clears the slot) — never at BAC's signal
            # time: BAC v2 §3.2 MERGES a younger corrective into an outstanding
            # one and RETRIES on `rdy()==False`, so the BAC-side event is not
            # unique while the accepted issue is.  An anchorless/absent-row
            # corrective still counts (§1.4 type 1 accepted; its `valid=0`
            # sibling returned above and did not).
            if is_corrective:
                s._next_mispred_squash = s._next_mispred_squash + 1

            # --- step 5's assert, BEFORE any truncation (R15, §2.2) ------
            # An in-range-but-unreleased anchor FAILS the simulation rather
            # than reaching the StorageManager's tolerant no-op.  (A negative
            # anchor should now be impossible: BAC's `_anchor_or_fail` rejects
            # None/negative/unreachable before issuing, per the 2026-09-25
            # anchor law.)
            if anchor_idx >= 0:
                assert s.hist_is_reachable(tid, anchor_idx), (
                    f"BPU v2 squash anchor bb_idx={anchor_idx} is in range but "
                    f"not reachable from head[tid]={s.hist_head(tid)}; R15: "
                    "there is no silent fallback — a squash must anchor at the "
                    "live row — the row of the instruction that caused the "
                    "squash, never the arena's newest"
                )

            row = _row_at(anchor_idx)
            if anchor_idx < 0 or row is None or not row["valid"]:
                # Nothing live to anchor at: still re-arm ANB so the next
                # predict allocates the redirected BB's row (§3.4-4 is
                # unconditional — a corrective whose anchor is already gone
                # must not leave the register pinned).
                s._next_ANB[tid] = 1
                # F-72.1: still return the (empty) pair — BAC flushed the
                # FTQ for this event, so the record must exist or the two
                # halves' seq cursors desynchronize.  The evaluator will
                # check the flush against EMPTY younger∪anchor sets, which
                # is the honest reading of "this squash freed nothing".
                return 0, anchor_idx

            if is_corrective:
                # --- step 1: train Z at R.ckpt.ghr (I1 / H0 reader rule) --
                z_pc = int(sq.bpu_squash_pc)
                z_taken = bool(sq.bpu_squash_taken)
                z_size = int(sq.bpu_squash_inst_size)
                h0 = s.cpred_chkpt_ghr(tid, row["ckpt_idx"])
                if h0 is None:
                    # The row's checkpoint is gone (released out from under a
                    # stale anchor).  Fall back to the live register as gshare
                    # does (`gshare_v2_cl.py:_do_train`), and record the I1
                    # violation for the §6 assert instead of hiding it.
                    #
                    # ADDITIVE, never the normative site: this is the TRAIN-time
                    # dangling case (§3.4-1's fallback), a different event from
                    # the per-predict comparison `predict_ft` now performs
                    # against the live register (§0 I1, §1.5's 2026-09-24
                    # "observable, not aspirational" clause).  The per-predict
                    # check already subsumes a missing image (None != the live
                    # GHR) for every row it can see live; this arm keeps the
                    # count for a ckpt that vanishes between the last predict
                    # and the corrective, where no predict happens.
                    h0 = s.cpred_curr_ghr(tid)
                    s._next_i1_violation = s._next_i1_violation + 1
                # [ADR-0048 §3.4-1 DELETED] The counter write moved to
                # `_do_resolve` (§3.8), which fires for every resolved branch,
                # correct included.  `h0` above is still needed: step 2's `g'`
                # is history repair, not training.

                # --- step 2: derive k_cnt and g' -------------------------
                k_cnt = _kcnt_of(row, z_pc)
                if k_cnt > 0:
                    s._next_k_cnt_nonzero = s._next_k_cnt_nonzero + 1
                g_new = _gprime_of(row, int(h0), k_cnt, z_taken)

                # --- step 3: set_ghr (visible at the edge; survives step 5's
                #     truncation because `squash_to` writes no register) ----
                s.cpred_set_ghr_req(_make_set_ghr_req(g_new))

            # --- step 4: re-arm ANB (both types) ------------------------
            s._next_ANB[tid] = 1

            # --- step 5: truncate strictly-younger rows/ckpts -----------
            # The BPU issues NO per-row checkpoint RELEASE here — releases
            # belong to the marked commit (§3.3/I4); `hist.release_head`
            # would free the list HEAD, which after a truncation IS the
            # anchor R itself.  What it DOES issue is the §1.6.2 squash
            # TRUNCATION below, keyed to the same anchor as `hist_squash_to`
            # (BAC v2 §0.1 req 1: neither pool may outlive the other).
            # Count the rows strictly YOUNGER than the anchor before the
            # truncation: I4's accounting counts RELEASES (per row), not
            # squash calls, so `alloc_total == rel_commit + rel_squash` stays
            # a real leak check (§6).
            truncated = 0
            walk = s.hist_next_ptr(anchor_idx)
            for _i in range(s._cfg_hist_depth):
                if walk == s._cfg_INVALID:
                    break
                truncated = truncated + 1
                pair_bits = pair_bits | (1 << int(walk))
                walk = s.hist_next_ptr(walk)
            s.hist_squash_to(tid, anchor_idx)
            s._next_rel_squash = s._next_rel_squash + truncated
            # F-72.1: rows this truncation just freed cannot be orphans —
            # clear their pending bits in the same pass (the evaluator ran
            # before the drains, so any bit it added this pass is visible).
            s._next_sq_orphan_pending[tid] = (
                s._next_sq_orphan_pending[tid] & ~pair_bits
            )
            if row["rasCkIdx"] != NO_CKPT:
                s.ras_squash_to_req(_make_ras_squash_req(tid, row["rasCkIdx"]))
            if s._cfg_ipred_enabled and row["indCkIdx"] != NO_CKPT:
                s.ipred_squash_to_req(
                    _make_ipred_squash_req(tid, row["indCkIdx"])
                )

            # --- step 5, the cPred leg (§3.4 step 5 / §1.6.2 /
            #     BAC v2 §0.1 req 1) — BOTH types, SAME anchor -------------
            # Spec step 5 truncates hist + cPred ckpt + RAS/iPred TOGETHER
            # (`hist.squash_to(R) + cPred.chkpt.squash_to(R.ckpt)`), keyed
            # to the same anchor so neither pool outlives the other (req 1).
            # User ruling 2026-09-23: the squash part is SHARED by every
            # path (mispredict AND resteer/bulk) and belongs to `_do_squash`
            # alone — the `if not is_corrective` gate is GONE, and gshare's
            # `_train_req_method` no longer truncates at squash time
            # (counter write only).  Exactly ONE `chkpt_squash_to` op per
            # tick can result (`cfg_max_squashes_per_cycle=1` would otherwise
            # die with "StorageManager: squash buffer full").
            if row["ckpt_idx"] != NO_CKPT:
                s.cpred_squash_to_req(_make_squash_to_req(row["ckpt_idx"]))

            if not is_corrective:
                # §1.4 type 0: truncate + redirect only — no training, no
                # register write, no sub-predictor correction.
                return pair_bits, anchor_idx

            # --- step 6: RAS correction AFTER the restore (v1 §3.4 table) --
            # actually taken => re-apply the anchor's own event: a call pushes
            # (pc + size), a return pops.  THIS ALLOCATES a fresh RAS
            # checkpoint when it fires (§2.4/R12) — after the truncation of
            # step 5, which places it immediately after the anchor.
            z_bt = int(sq.bpu_squash_branch_type)
            if z_taken:
                if z_bt == int(BranchType.CallDirect) or z_bt == int(
                    BranchType.CallIndirect
                ):
                    push = s.ras_push_req(
                        _make_push_req(tid, z_pc + _size_bytes(z_size))
                    )
                    if push is not None:
                        # The fresh checkpoint's index lands immediately after
                        # the anchor; record it on the row so the row remains
                        # the single description of what it owns (§2.1).
                        rrow = _row_at(anchor_idx)
                        rrow["rasCkIdx"] = int(push.ras_push_bb_idx)
                        s.hist_write_entry(anchor_idx, rrow)
                elif z_bt == int(BranchType.Return):
                    pop = s.ras_pop_req(_make_pop_req(tid))
                    if pop is not None and not pop.ras_pop_empty:
                        rrow = _row_at(anchor_idx)
                        rrow["rasCkIdx"] = int(pop.ras_pop_bb_idx)
                        s.hist_write_entry(anchor_idx, rrow)

            # --- step 7: iPred correct (installed target) if indirect -----
            if s._cfg_ipred_enabled and int(sq.bpu_squash_branch_type) in (
                int(BranchType.IndirectCond),
                int(BranchType.IndirectUncond),
                int(BranchType.CallIndirect),
            ):
                s.ipred_correct_req(
                    _make_ipred_correct_req(
                        tid,
                        z_pc,
                        z_taken,
                        int(sq.bpu_squash_target),
                        z_bt,
                        row["indCkIdx"],
                    )
                )

            # --- step 7: [ADR-0048 R6/R7 MOVED] the §3.5 BTB install now
            # issues from `_do_resolve`, which is the model's only predictor
            # TRAINING site.  What remains in the corrective is re-application:
            # step 6's RAS push/pop above and iPred `correct` below both re-apply
            # a known outcome to state the squash destroyed, and they must run
            # AFTER step 5's truncation so their new checkpoint lands
            # immediately after the anchor (§2.4/R12).  The install has no such
            # dependency — its row and image are most valid before a truncation.
            # The install SET is provably unchanged by the move (§3.5's
            # allocation arms are all mispredicts); the census pin in the plan
            # enforces that against regression.

            return pair_bits, anchor_idx

        def _evaluate_squash_pairs():
            """F-72.1 — the leak check, evaluated after EVERY squash event.

            Called from `up_process` (update phase) — the first pass at
            which BOTH halves of a squash are settled `_state_*`: the BPU's
            pair record (`_do_squash`, committed by `up_commit`) and the
            FTQ's flush record (Phase 2 of `up_ftq_sm`, committed by
            `up_ftq`) were both written the same tick the squash was issued
            and both committed at the same edge.  Consumes each record at
            most once (per-tid seq cursors):

                orphans = flush_bits − strictly_younger − {anchor}

            Younger rows ARE freed by `hist_squash_to`; the anchor survives
            BY DESIGN (§3.4: R is Z's stamped row).  Any other flushed row
            is one whose instructions were discarded but whose row was NOT —
            a leak — counted into `assertion_squash_orphan`, which
            `assert_should_never_fire` rejects (no-fallback rule).

            Reading the FTQ's committed record cross-component is settled:
            every `@update_ff` precedes this update phase, so both records
            are end-of-last-edge and cannot move until the next tick.
            """
            ftq = s._sq_pair_ftq
            if ftq is None:
                # No FTQ attached (standalone block tests): nothing to pair
                # against; the counter stays silent.
                return
            for tid in range(s.cfg_num_threads):
                pseq = s._state_sq_pair_seq[tid]
                fseq = ftq._state_sq_flush_seq[tid]
                if (
                    pseq == s._state_sq_pair_checked[tid]
                    or fseq == s._state_sq_flush_checked[tid]
                ):
                    # This tid has no NEW pair, no NEW flush, or one half is
                    # still waiting for its partner (retry path) — wait.
                    continue
                flush_bits = ftq._state_sq_flush_bits[tid]
                excluded = s._state_sq_pair_bits[tid]
                anchor = s._state_sq_pair_anchor[tid]
                if anchor >= 0:
                    excluded = excluded | (1 << int(anchor))
                # Live mask at add: a row released between the flush and
                # this (next-tick) evaluation was never stranded — do not
                # track it.  `_state_*` walk = settled, same convention as
                # `release_accounting_residual`.
                live = 0
                _lc = s.hist_buf._state_head[tid]
                for _li in range(s._cfg_hist_depth):
                    if _lc == s._cfg_INVALID:
                        break
                    live = live | (1 << int(_lc))
                    _lc = s.hist_buf._state_nxt_ptr[_lc]
                orphans = flush_bits & ~excluded & live
                s._next_sq_orphan_pending[tid] = (
                    s._state_sq_orphan_pending[tid] | orphans
                )
                s._next_sq_pair_checked[tid] = pseq
                s._next_sq_flush_checked[tid] = fseq

        # ==================================================================
        # §3.3 REVISED (2026-09-25 grill, rulings 2-4) — the commit CATCH-UP
        # RELEASE WALK, and ruling 6's forward-progress detector
        # ==================================================================

        # cl_check: const_func
        def _live_row_count(tid):
            """The live-chain length, read off the SM's `_next_*` links.

            The walk uses the `_next_` side because that is the side every
            OTHER read in this pass uses (`hist_head`, `is_reachable`,
            `next_ptr` all read `_next_*`); `i4_live_rows()` walks the
            `_state_*` side and exists for the end-of-run accounting point,
            which is a different observation.  Mixing the two inside one
            decision is how the F-57 index/position confusions started.
            """
            n = 0
            c = s.hist_head(tid)
            for _li in range(s._cfg_hist_depth):
                if c == s._cfg_INVALID:
                    break
                n = n + 1
                c = s.hist_next_ptr(c)
            return n

        def _catchup_release(tid):
            """The commit release: free head rows until the list agrees with
            the retained latch `L`.

            ```
            L = last_commit_bb_idx[tid]
            if L is None:            return   # INERT until the first commit
            h = hist.head(tid)
            if h is INVALID:         return   # the arena emptied
            if h == L:               return   # commit and head AGREE
            assert is_reachable(L)            # ruling 3: never drain on a
                                              #   stale slot alias
            if release_head.rdy():   free h and its checkpoints   # ruling 4
            ```

            WHY A WALK AT ALL.  §3.3's released rate was ONE head row per
            releasing event.  The event stream is the commit stream, and a
            stranded loop stops committing (`rob_count=0`): measured on
            `rv64ua-p-lrsc` the arena pinned at 32 live rows with
            `alloc_total=113` against `rel_commit=67 + rel_squash=14`, frozen
            across ~40 loop iterations while `predict_ft` was refused
            18082/18855 times on `hist_full`.  The rows were complete; nothing
            was left to name them.  A commit that names row `L` PROVES every
            older row complete, so the honest release frees all of them — the
            old rule freed one and left 31 behind.

            WHY THE LATCH AND NOT A BIGGER STEP.  Ruling 4 rejects an unbounded
            one-cycle drain (not RTL-translatable): the walk frees at most
            `cfg_max_releases_per_cycle` rows per cycle — enforced through the
            StorageManager's own `release_head.rdy()` budget, so the bound is
            the SM's, not a second number that can drift — and RESUMES from the
            retained `L` on later cycles.  Retaining `L` is what makes the walk
            re-entrant: after the last commit of a strand the machine can still
            walk itself out, one row per cycle, with no further event.

            WHY `L`'S ROW SURVIVES.  It is the row still under commit; freeing
            it would release a row whose instructions may still be in flight
            ("continue until commit and head agree").

            `L` is READ here and written ONLY by `_do_update`.  The squash path
            never touches it (ruling 2), which is also why a squash that
            strands the retained row has to be caught by ruling 3's assert
            rather than papered over.
            """
            latch = s._next_last_commit_bb_idx[tid]
            if latch is None:
                # Ruling 2: out of reset there is no last commit, so the whole
                # commit release path is inert.  Nothing in this block may free
                # a row before the first commit arms `L`.
                return
            head = s.hist_head(tid)
            if head == s._cfg_INVALID:
                # The arena emptied: nothing left to walk (ruling 2's early
                # termination).  `L` keeps its value; the next commit overrides
                # it.
                return
            if int(head) == int(latch):
                # Commit and head agree -- `head` is the row still under commit.
                return

            # --- ruling 3: the latch's validity -----------------------------
            # A valid `L` MUST be reachable from the head.  It is not a
            # magnitude question: pool slots are RECYCLED (F-57), so a reused
            # index reads as "live" while the ROW `L` was armed on is long gone,
            # and `L < head` is not an age test either.  An unreachable `L`
            # means the walk would free rows on the way to a target that is not
            # on the list — i.e. it would release live rows and silently
            # corrupt the history chain.  FAIL THE RUN; NEVER DRAIN.
            assert s.hist_is_reachable(tid, latch), (
                "BPredUnitV2CL commit-release latch is UNREACHABLE from the "
                f"hist head (should-never-fire, 2026-09-25 ruling 3): "
                f"L={latch} head={head} tid={tid}. The walk stops at L because "
                "L is the row still under commit; if L is not on the live "
                "chain there is no such row and draining to it would free "
                "still-live history. StorageManager slots are recycled (F-57), "
                "so this is stale slot aliasing, not an ordering artifact -- "
                "either the commit stream named a dead row (see "
                "assertion_a_violation) or the squash path truncated the "
                "retained latch, which ruling 2 forbids."
            )

            # --- ruling 4's bound -------------------------------------------
            # The SM applies AT MOST `cfg_max_releases_per_cycle` buffered
            # releases per pass, and `release_head` asserts when its pending
            # buffer is full, so the walk must ask.  Reading the SM's own rdy
            # keeps the bound single-sourced: raising
            # `cfg_max_releases_per_cycle` widens the walk automatically, and
            # the head cannot advance twice inside one pass anyway (the SM
            # applies the whole pending set in its own `up_process`, after
            # this).
            if not s.hist_release_head.rdy():
                return

            # Free THE HEAD ROW and the checkpoints IT points to.  `-1` ckpts
            # are skipped: "no allocation since" (§2.4), and `release_head` on
            # an empty list is a no-op anyway.
            #
            # The row read is the HEAD's, not the commit's: under the walk the
            # two are different rows, and each released row owns exactly one
            # cPred checkpoint (allocated at its entry, §3.1) plus the optional
            # RAS/iPred checkpoints recorded on it.
            #
            # F-72.1: the head row this release frees can no longer be a
            # squash-orphan — clear its pending bit (the strand is
            # PERMANENT-only; a row any release frees is transient).
            row = _row_at(head)
            if row is not None and int(head) >= 0:
                s._next_sq_orphan_pending[tid] = s._next_sq_orphan_pending[
                    tid
                ] & ~(1 << int(head))
            s.hist_release_head(tid)
            if row is not None and row["valid"]:
                if row["ckpt_idx"] != NO_CKPT:
                    s.cpred_train_release_head(tid)
                if row["rasCkIdx"] != NO_CKPT:
                    s.ras_commit_req(
                        _make_ras_commit_req(tid, False, 0, row["rasCkIdx"])
                    )
                if s._cfg_ipred_enabled and row["indCkIdx"] != NO_CKPT:
                    s.ipred_commit_req(
                        _make_ipred_commit_req(tid, row["indCkIdx"])
                    )
            s._next_rel_commit = s._next_rel_commit + 1

        def _check_forward_progress(tid):
            """Ruling 6 — the CYCLE-DRIVEN forward-progress assert.

            Every existing instrument is blind to a row strand:

              * `release_accounting_residual` is the IDENTITY
                `alloc == rel_commit + rel_squash + live_rows`, so stranded
                rows are accounted as live rows and the residual is 0 by
                construction (measured: 0 at every pass of the lrsc deadlock).
              * `squash_orphan_residual` needs the FTQ flush set to CONTAIN the
                stranded row -- it does not -- and is additionally gated on
                `live_n >= depth`.
              * the F-72.1 orphan assert is sampled by `assert_should_never_fire`
                only AFTER halt, which a deadlock never reaches.

            So the detector keys on the STATE, evaluated every cycle, and
            allows it to persist only for `FORWARD_PROGRESS_STALL_LIMIT`
            consecutive cycles:

                arena saturated AND this cycle's predict refused
                AND the ROB empty AND no squash outstanding

            The first two conjuncts are this block's own settled state.  The
            last two are why the block needs the `(rob, bac)` read handle: the
            conjunction is a legal TRANSIENT whenever instructions are still in
            flight or a squash is still reordering the queue -- a full arena is
            ordinary backpressure, not a hang.
            """
            views = s._fp_views
            if views is None:
                # Standalone block tests have no ROB and no BAC: the two
                # control-side conjuncts are UNKNOWN, so the detector stays
                # silent (the same convention as `_evaluate_squash_pairs`).
                s._next_stall_cycles[tid] = 0
                return
            rob, bac = views
            stalled = (
                _live_row_count(tid) >= s._cfg_hist_depth
                and s._next_predict_refused[tid] == 1
                and rob._state_count[tid] == 0
                and bac._state_pending_squash[tid] is None
                and s._pending_squash[tid] is None
            )
            if not stalled:
                s._next_stall_cycles[tid] = 0
                return
            n = s._next_stall_cycles[tid] + 1
            assert n < FORWARD_PROGRESS_STALL_LIMIT, (
                "BPredUnitV2CL forward-progress (should-never-fire, 2026-09-25 "
                f"ruling 6): the prediction arena has been SATURATED with "
                f"`predict_ft` REFUSED, the ROB EMPTY and no squash outstanding "
                f"for {n} consecutive cycles (budget "
                f"{FORWARD_PROGRESS_STALL_LIMIT}, tid={tid}). Nothing can "
                "allocate a row again, so the frontend can never restart: this "
                "is the `rv64ua-p-lrsc` / `rv64ua-v-lrsc` hard-deadlock shape, "
                "and it is invisible to the event-driven leak checks "
                "(`release_accounting_residual` is an identity; the "
                "squash-orphan check needs the row in the FTQ flush set and is "
                "only sampled after halt, which a deadlock never reaches). "
                "Either a commit failed to carry a valid `bb_idx` (ruling 5), "
                "or the commit release walk is not reaching the stranded rows."
            )
            s._next_stall_cycles[tid] = n

        # ==================================================================
        # Layers 2-4 — @update_once (reads `state_*`, writes `next_*`)
        # ==================================================================

        @update_once
        def up_process():
            """Load the shadows from committed state, then drain this pass's
            buffered requests in the spec's order.

            `predict` -> `update` -> `squash` is the order the composition
            needs (§4.6): a squash whose anchor is a row this same pass
            allocated must see the allocation's tail, and `update`'s release
            must not race the corrective's truncation.
            """
            for tid in range(s.cfg_num_threads):
                s._next_ANB[tid] = s._state_ANB[tid]
                s._next_cur_bb_idx[tid] = s._state_cur_bb_idx[tid]
                s._next_sq_pair_bits[tid] = s._state_sq_pair_bits[tid]
                s._next_sq_pair_anchor[tid] = s._state_sq_pair_anchor[tid]
                s._next_sq_pair_seq[tid] = s._state_sq_pair_seq[tid]
                s._next_sq_pair_checked[tid] = s._state_sq_pair_checked[tid]
                s._next_sq_flush_checked[tid] = s._state_sq_flush_checked[tid]
                s._next_sq_orphan_pending[tid] = s._state_sq_orphan_pending[
                    tid
                ]
                s._next_last_commit_bb_idx[tid] = s._state_last_commit_bb_idx[
                    tid
                ]
                s._next_predict_refused[tid] = s._state_predict_refused[tid]
                s._next_stall_cycles[tid] = s._state_stall_cycles[tid]
                s._next_finalized[tid] = s._state_finalized[tid]
            s._next_alloc_total = s._state_alloc_total
            s._next_accept_count = s._state_accept_count
            s._next_finalize_count = s._state_finalize_count
            s._next_provisional_alloc = s._state_provisional_alloc
            s._next_rel_commit = s._state_rel_commit
            s._next_rel_squash = s._state_rel_squash
            s._next_predicted_ft = s._state_predicted_ft
            s._next_multimember_ft = s._state_multimember_ft
            s._next_k_cnt_nonzero = s._state_k_cnt_nonzero
            s._next_i1_violation = s._state_i1_violation
            s._next_mispred_squash = s._state_mispred_squash
            s._next_resolve_train = s._state_resolve_train
            s._next_resolve_install = s._state_resolve_install
            s._next_btb_window_hit = s._state_btb_window_hit
            # §6 I4: the report register is a CARRIED value, not a pass
            # counter (see `release_accounting_residual`).  The shadow is
            # still mirrored so the 5-layer invariant holds for it, but no
            # pass writes it -- both readers recompute from settled state.
            s._next_release_accounting_mismatch = (
                s._state_release_accounting_mismatch
            )
            s._next_assertion_a_violation = s._state_assertion_a_violation

            # --- F-72.1: pair the PREVIOUS pass's two squash halves -----
            # (runs on settled `_state_*` before this pass drains anything;
            # a squash drained below records into `_next_*` and is paired
            # by the NEXT pass's evaluation.)
            _evaluate_squash_pairs()

            # --- §1.5 `btb_window_hit`: pay this pass's buffered verdicts ----
            # Written by the `btb_window_req` callee, which is constrained
            # `M(s.btb_window_req) < U(up_process)` (below): this block is the
            # verdict's ONLY consumer and therefore its clearer.
            if s._pending_btb_window_hit:
                s._next_btb_window_hit = (
                    s._next_btb_window_hit + s._pending_btb_window_hit
                )
                s._pending_btb_window_hit = 0

            # --- 2A.4' T2: apply the kill set BEFORE the finalize stage ----
            # A void must leave BOTH halves of the transport empty: the window
            # that was accepted but not yet finalized (so it emits nothing) and
            # the record the shadow just carried over from `_state_finalized`
            # (ADR-0049 §8: "a global squash clears the skid and all in-flight
            # records").  Ordering is load-bearing: this runs ahead of
            # `_do_finalize`, so a window accepted in the SAME cycle as a
            # consume-void is not mistaken for the killed one.
            if s._cfg_l2_enable:
                for tid in range(s.cfg_num_threads):
                    if s._pending_void_inflight[tid]:
                        s._pending_void_inflight[tid] = False
                        s._pending_inflight[tid] = None
                        s._next_finalized[tid] = None

            # --- 2A.4' T1: the FINALIZE stage (cfg_l2_enable only) -------
            # BEFORE the predict drain on purpose: `_do_finalize` allocates the
            # row the accept leg could not allocate, and hands the register
            # effects over on the SAME `_pending_predict` channel the one-cycle
            # callee uses, so `cur_bb_idx`/ANB/`alloc_total`/the pulses are
            # applied by ONE piece of code in both configurations.  With L2
            # dark this block does not exist.
            if s._cfg_l2_enable:
                for tid in range(s.cfg_num_threads):
                    _do_finalize(tid)

            # --- predict_ft register effects (§3.1 entry / step 6) -------
            for tid in range(s.cfg_num_threads):
                p = s._pending_predict[tid]
                if p is not None:
                    row_idx, arm, allocated, count, i1_flag = p
                    s._next_cur_bb_idx[tid] = row_idx
                    if arm:
                        s._next_ANB[tid] = 1
                    else:
                        s._next_ANB[tid] = 0
                    # §1.5 perf pulses: `multimember_ft` proves the k>=2
                    # folding path ran (F-14).  They live here, not in the
                    # callee, because a CalleeIfcCL may not write `next_*`
                    # (R_FV05).
                    s._next_alloc_total = s._next_alloc_total + allocated
                    # The perf pulses read the CURRENT pass's working copy, not
                    # the pre-load, so they count this tick's FT (§1.5).
                    s._next_predicted_ft = s._next_predicted_ft + 1
                    if count > 1:
                        s._next_multimember_ft = s._next_multimember_ft + 1
                    # §0 I1: the PREDICATE is evaluated at the predict itself
                    # (in `predict_ft`, on the settled views that lookup used);
                    # only the accumulator write lives here, because a
                    # CalleeIfcCL may not write `_next_*` (R19/R_FV05).  The
                    # verdict rode in on this pass's `_pending_predict` record,
                    # whose last consumer (and therefore clearer) is this block.
                    if i1_flag:
                        s._next_i1_violation = s._next_i1_violation + 1
                    s._pending_predict[tid] = None

            # --- §1.5 pulse `predict_refused`: pay this pass's verdict -------
            # Buffered by the `predict_ft` callee (which may not write
            # `_next_*`); `up_process` is its only consumer and therefore its
            # clearer.  A LEVEL, not a latch: a cycle in which no predict was
            # refused at all is not a refused predict, so the pulse drops.
            for tid in range(s.cfg_num_threads):
                if s._pending_predict_refused[tid]:
                    s._next_predict_refused[tid] = 1
                    s._pending_predict_refused[tid] = False
                else:
                    s._next_predict_refused[tid] = 0

            # --- 2A.2 step 1: pay the accept/finalize marks ----------------
            for tid in range(s.cfg_num_threads):
                if s._pending_inflight[tid] is not None:
                    s._pending_inflight[tid] = None
                s._next_accept_count += s._pending_accept[tid]
                s._next_finalize_count += s._pending_finalize[tid]
                s._next_provisional_alloc += s._pending_provisional_alloc[tid]
                s._pending_accept[tid] = 0
                s._pending_finalize[tid] = 0
                s._pending_provisional_alloc[tid] = 0

            # --- update() (§3.3) ----------------------------------------
            # Plan Fix 7: this loop was DUPLICATED verbatim.  The first copy
            # nulls the slot it drains (`s._pending_update[tid] = None`), so
            # the second could never observe an event -- dead code, deleted.
            for tid in range(s.cfg_num_threads):
                ev = s._pending_update[tid]
                if ev is not None:
                    _do_update(tid, ev)
                    s._pending_update[tid] = None

            # --- §3.3 commit CATCH-UP RELEASE (2026-09-25 rulings 2-4) -------
            # A CYCLE-DRIVEN walk, not an event handler: it runs every pass and
            # makes progress only while the retained latch disagrees with the
            # head, at the StorageManager's per-cycle release budget.  Running
            # it unconditionally is the whole point -- the strand it exists to
            # clear is a state in which NO FURTHER COMMIT EVER ARRIVES.
            for tid in range(s.cfg_num_threads):
                _catchup_release(tid)

            # --- resolve (§3.8) -- BEFORE the corrective ----------------
            # Ordering law, ADR-0048 R5: a branch's own train must be visible
            # before its corrective truncates the row that supplied the image.
            # This is a branch inside the SAME @update_once, not a second block:
            # a second one would need resolve-vs-squash U<U edges (Trap #14
            # family), and the plan says that conversion is a report-back, not
            # a local decision.
            for tid in range(s.cfg_num_threads):
                rv = s._pending_resolve[tid]
                if rv is not None:
                    _do_resolve(tid, rv)
                    s._pending_resolve[tid] = None

            # --- squash (§3.4) ------------------------------------------
            for tid in range(s.cfg_num_threads):
                sq = s._pending_squash[tid]
                if sq is not None:
                    pair_bits, pair_anchor = _do_squash(tid, sq)
                    # F-72.1: one pair record per drained squash, committed
                    # by `up_commit` and paired against the FTQ's flush
                    # record (same-tick issuance) by the evaluator next pass.
                    s._next_sq_pair_bits[tid] = pair_bits
                    s._next_sq_pair_anchor[tid] = pair_anchor
                    s._next_sq_pair_seq[tid] = s._state_sq_pair_seq[tid] + 1
                    s._pending_squash[tid] = None

            # --- ruling 6: the cycle-driven forward-progress check ----------
            # LAST, after every drain, so a squash or a release that landed in
            # this same pass is already reflected in the state it reads.
            for tid in range(s.cfg_num_threads):
                _check_forward_progress(tid)

            # `cur_bb_idx` is the plain-attribute view of the newest allocated
            # row.  It is published AFTER the drains so it reflects this pass's
            # register effects.  NOTE (2026-09-25): it is NOT the squash anchor
            # — see the design-decision note at the top of this file.
            s.cur_bb_idx = s._next_cur_bb_idx[0]

        s.up_process = up_process
        # §2.1 I-B formation check, exposed for direct unit testing.  The
        # check is UNREACHABLE through `predict_ft`'s own steps 2/3 (an
        # always-taken class is forced taken and so IS the terminal), which is
        # exactly why §6 lists it as a should-never-fire assert — and why the
        # property needs a synthetic violating sequence to be pinned at all.
        s.check_ib = _check_ib
        # 2A.4' T1: the entry allocation pair, exposed for the SAME reason
        # `check_ib` is.  Under `cfg_l2_enable` the pair may be spent only by
        # `_do_finalize`; the census that catches any other caller is otherwise
        # UNREACHABLE by construction, and an unreachable should-never-fire
        # counter is an aspiration, not an instrument.  Calling this with a
        # non-finalize stage is how the T1 pins show `_state_provisional_alloc`
        # has teeth.
        s.alloc_entry_pair = _alloc_pair
        # §3.5's install gating and the `btb_update_req` payload builder,
        # exposed so the policy can be pinned directly (the class rule and the
        # condition-5b residency filter are decisions, not emergent DUT
        # properties).
        s.btb_install_allowed = _btb_install_allowed
        s.btb_resident = _btb_resident
        s.make_btb_update_req = _make_btb_update_req
        # §3.4-2's pure derivations, exposed so the spec's formulas can be
        # pinned directly (arithmetic, not the DUT's own helper).
        s.kcnt_of = _kcnt_of
        s.gprime_of = _gprime_of

        s.add_constraints(
            M(s.btb_window_req) < U(up_process),
            M(s.predict_ft) < U(up_process),
            # 2A.4' T2: `void_inflight` marks `_pending_void_inflight[tid]`,
            # which `up_process` drains ahead of `_do_finalize` — the same
            # M-before-U edge the other callee ports carry (Traps #14: without
            # it the drain order is a coin flip and a killed window can
            # finalize anyway).
            M(s.void_inflight) < U(up_process),
            M(s.void_inflight.rdy) < U(up_process),
            M(s.update_req) < U(up_process),
            M(s.squash_req) < U(up_process),
            M(s.resolve_req) < U(up_process),
            # §4.6 parent edge 2 (BPU is cPred's parent): the corrective's
            # set_ghr(g') issued from up_process must drain the SAME cycle so
            # _state_ghr commits g' at the edge and the S+1 ANB alloc (via
            # bac.up_tick) stores it — §4.4/I3. cPred's own M(cpred.*)<U edges
            # do NOT enforce caller-before-drain; without this edge the
            # redirected BB trains at a stale H0 (rv64ui-v-beq: 239/888 stale
            # trains; 35215 cycles vs 15508 with the edge).
            U(up_process) < U(s.cpred.up_process),
        )

        # ==================================================================
        # Layer 5 — @update_ff (the ONLY `state_*` writer)
        # ==================================================================

        @update_ff
        def up_commit():
            if s.reset:
                s._state_ANB = [1] * cfg_num_threads
                s._state_cur_bb_idx = [s._cfg_INVALID] * cfg_num_threads
                s._next_ANB = [1] * cfg_num_threads
                s._next_cur_bb_idx = [s._cfg_INVALID] * cfg_num_threads
                s.cur_bb_idx = s._cfg_INVALID
                s._state_alloc_total = 0
                s._state_rel_commit = 0
                s._state_rel_squash = 0
                s._state_predicted_ft = 0
                s._state_multimember_ft = 0
                s._state_k_cnt_nonzero = 0
                s._state_i1_violation = 0
                s._state_mispred_squash = 0
                s._state_resolve_train = 0
                s._state_resolve_install = 0
                s._state_btb_window_hit = 0
                s._state_release_accounting_mismatch = 0
                s._state_assertion_a_violation = 0
                s._state_sq_pair_bits = [0] * cfg_num_threads
                s._state_sq_pair_anchor = [-1] * cfg_num_threads
                s._state_sq_pair_seq = [0] * cfg_num_threads
                s._state_sq_pair_checked = [0] * cfg_num_threads
                s._state_sq_flush_checked = [0] * cfg_num_threads
                s._state_sq_orphan_pending = [0] * cfg_num_threads
                s._next_sq_pair_bits = [0] * cfg_num_threads
                s._next_sq_pair_anchor = [-1] * cfg_num_threads
                s._next_sq_pair_seq = [0] * cfg_num_threads
                s._next_sq_pair_checked = [0] * cfg_num_threads
                s._next_sq_flush_checked = [0] * cfg_num_threads
                s._next_sq_orphan_pending = [0] * cfg_num_threads
                s._next_assertion_a_violation = 0
                # R17: mirrored exactly -- the latch and ruling 6's two
                # instruments.  `L` resets to INVALID, which is what makes the
                # commit release path inert until the first commit.
                s._state_last_commit_bb_idx = [None] * cfg_num_threads
                s._next_last_commit_bb_idx = [None] * cfg_num_threads
                s._state_predict_refused = [0] * cfg_num_threads
                s._next_predict_refused = [0] * cfg_num_threads
                s._pending_predict_refused = [False] * cfg_num_threads
                s._state_stall_cycles = [0] * cfg_num_threads
                s._next_stall_cycles = [0] * cfg_num_threads
                s._next_alloc_total = 0
                s._next_accept_count = 0
                s._next_finalize_count = 0
                s._next_provisional_alloc = 0
                s._state_accept_count = 0
                s._state_finalize_count = 0
                s._state_provisional_alloc = 0
                s._next_rel_commit = 0
                s._next_rel_squash = 0
                s._next_predicted_ft = 0
                s._next_multimember_ft = 0
                s._next_k_cnt_nonzero = 0
                s._next_i1_violation = 0
                s._next_mispred_squash = 0
                s._next_btb_window_hit = 0
                s._next_release_accounting_mismatch = 0
                s._pending_predict = [None] * cfg_num_threads
                s._pending_update = [None] * cfg_num_threads
                s._pending_squash = [None] * cfg_num_threads
                s._pending_resolve = [None] * cfg_num_threads
                s._pending_btb_window_hit = 0
                # 2A.4' T2: R17 mirror for the kill-set mark.
                s._pending_void_inflight = [False] * cfg_num_threads
                # 2A.4' T1: the finalize skid.  R17 — mirrored exactly with the
                # construct initializers; `_next_finalized` is loaded from here
                # every pass, so the register can never hold a value the edge
                # did not commit.
                s._state_finalized = [None] * cfg_num_threads
                s._next_finalized = [None] * cfg_num_threads
            else:
                for tid in range(s.cfg_num_threads):
                    s._state_ANB[tid] = s._next_ANB[tid]
                    s._state_cur_bb_idx[tid] = s._next_cur_bb_idx[tid]
                    # 2A.4' T2: the clock edge is the LAST consumer of the
                    # kill-set mark when the void was raised BETWEEN ticks (BAC
                    # drives `clear_states`/`set_pc` that way).  Honoring it here
                    # is the only way to stop a record that already sits in
                    # `_next_finalized` from becoming visible in the view BAC
                    # reads, and clearing the mark here is what keeps this pass's
                    # `up_process` from re-applying the same void to a window
                    # accepted AFTER it — which would silently lose an FT.  A void
                    # raised INSIDE a tick (the squash/resteer legs, which run
                    # ahead of `up_process`) is drained there instead; see the
                    # kill-set block in `up_process`.
                    if s._pending_void_inflight[tid]:
                        s._pending_void_inflight[tid] = False
                        s._state_finalized[tid] = None
                    else:
                        s._state_finalized[tid] = s._next_finalized[tid]
                s._state_alloc_total = s._next_alloc_total
                s._state_accept_count = s._next_accept_count
                s._state_finalize_count = s._next_finalize_count
                s._state_provisional_alloc = s._next_provisional_alloc
                s._state_rel_commit = s._next_rel_commit
                s._state_rel_squash = s._next_rel_squash
                s._state_predicted_ft = s._next_predicted_ft
                s._state_multimember_ft = s._next_multimember_ft
                s._state_k_cnt_nonzero = s._next_k_cnt_nonzero
                s._state_i1_violation = s._next_i1_violation
                s._state_mispred_squash = s._next_mispred_squash
                s._state_resolve_train = s._next_resolve_train
                s._state_resolve_install = s._next_resolve_install
                s._state_btb_window_hit = s._next_btb_window_hit
                s._state_release_accounting_mismatch = (
                    s._next_release_accounting_mismatch
                )
                s._state_assertion_a_violation = s._next_assertion_a_violation
                for tid in range(cfg_num_threads):
                    s._state_sq_pair_bits[tid] = s._next_sq_pair_bits[tid]
                    s._state_sq_pair_anchor[tid] = s._next_sq_pair_anchor[tid]
                    s._state_sq_pair_seq[tid] = s._next_sq_pair_seq[tid]
                    s._state_sq_pair_checked[tid] = s._next_sq_pair_checked[
                        tid
                    ]
                    s._state_sq_flush_checked[tid] = s._next_sq_flush_checked[
                        tid
                    ]
                    s._state_sq_orphan_pending[tid] = (
                        s._next_sq_orphan_pending[tid]
                    )
                    s._state_last_commit_bb_idx[tid] = (
                        s._next_last_commit_bb_idx[tid]
                    )
                    s._state_predict_refused[tid] = s._next_predict_refused[
                        tid
                    ]
                    s._state_stall_cycles[tid] = s._next_stall_cycles[tid]

        s.up_commit = up_commit

        s.add_constraints(U(up_commit) < U(up_process))

    # ==================================================================
    # Spec-visible accessors (not ports; BAC reads `cur_bb_idx` directly)
    # ==================================================================

    def cur_bb_idx_value(s):
        """The newest allocated row as a callable (the construct attribute of
        the same name is the plain-attribute view; see `up_process`).

        NOT a squash anchor (2026-09-25): the anchor is the row of the
        instruction that caused the squash.  Reading the LIVE shadow only means
        this reflects the newest allocation.
        """
        return s._next_cur_bb_idx[0]

    def finalized_record(s, tid=0):
        """2A.4' T1: the one-deep finalize skid, as a settled `_state_*` read.

        The record `_do_finalize` emitted, or `None`.  T2's consume leg
        (`bac_v2_cl._consume_finalized`) is its consumer and reads THIS view,
        never `_next_finalized`: the composition edge `U(bac.up_tick) <
        U(bpu.up_process)` means a record the BPU produced in the same cycle is
        not readable by BAC until the next one, which is what
        `predict_latency >= 1` means.  A read of committed state, exactly like
        `cur_bb_idx_value`/the F-72.1 evaluator, so it is only meaningful
        between passes.
        """
        return s._state_finalized[tid]

    def attach_sq_pair_ftq(s, ftq):

        """F-72.1 — hand the BPU a READ handle to the FTQ's flush record.

        Called once at construction time (BAC's construct holds BOTH
        children — `cfg_bpu` and `cfg_ftq` — so it wires them; standalone
        block tests may leave it unattached, in which case the squash-orphan
        pairing is inert and the counter stays 0).  Not a port: no
        same-cycle data crosses here — the evaluator reads the FTQ's
        committed `_state_sq_flush_*` one tick after each squash, when both
        halves are settled.
        """
        s._sq_pair_ftq = ftq  # cl_check: allow=R_VAR,R14 construct-time attach

    # ==================================================================
    # §6 / §1.5 I4 leak assert (REVIVED 2026-09-22, F-71)
    # ==================================================================

    def attach_forward_progress_views(s, rob, bac):
        """Ruling 6 (plan-set 2026-09-24 §P2, grill 2026-09-25) — attach the
        two control-side READ views the forward-progress detector needs.

        Same shape and same justification as `attach_sq_pair_ftq`: the detector
        is a pure function of SETTLED state, so it reads the ROB's and BAC's
        committed `_state_*` one tick late and NEVER writes through the handle.
        The alternative — routing a "ROB is empty" flag down the backward
        control bus — is a new interface field (a spec change); this is a
        composition-time wire-up in the one component that owns both children
        (`O3CoreCL`).  Unattached (standalone block tests) => the detector is
        silent.
        """
        s._fp_views = (rob, bac)  # cl_check: allow=R_VAR,R14 attached children

    def last_commit_bb_idx(s, tid=0):
        """The retained commit-release latch `L` (§3.3, 2026-09-25 ruling 2).

        `None` means "no commit yet" and makes the whole commit release path
        inert; otherwise it is the `bb_idx` of the last commit that carried a
        valid one, and the catch-up walk frees head rows until the hist head
        agrees with it.

        Reads the LIVE shadow, exactly as `cur_bb_idx_value()` and the SM's own
        `head()` do: a commit that armed the latch this pass has already decided
        where the walk stops, and an accessor that lagged a cycle would report
        the walk as inert on the very cycle that armed it.
        """
        return s._next_last_commit_bb_idx[tid]

    def stall_cycles(s, tid=0):
        """Ruling 6's counter: consecutive cycles of the four-conjunct stall.

        Reported through `get_perf()` so the exported value and the asserted
        expression are the same thing (the I4 rule).
        """
        return s._state_stall_cycles[tid]

    def release_accounting_residual(s, tid=0):
        """§6 I4 residual, on SETTLED state: `alloc_total - rel_commit -
        rel_squash - live_rows(tid)`.  Zero on a correct model.

        **THE LIVE TERM IS MANDATORY.**  The normative invariant is

            alloc_total == rel_commit + rel_squash + live_rows(tid)

        and the form WITHOUT `live_rows` can never be right: §3.3's REVISED
        `!=` release rule deliberately leaves the NEWEST row outstanding ("a
        commit naming a newer row proves every OLDER row complete" -- nothing
        in the commit stream can name a row newer than itself), and a row
        allocated in a pass is legitimately live until a later event releases
        it.  The pre-revival form was therefore not merely dead, it was
        arithmetically incapable of being zero.

        **WHY THIS IS A FUNCTION AND NOT A PASS-COUNTER — measured, not
        assumed.**  The two sides of the sum live in different components and
        different pipeline generations, and NO point inside a pass is
        schedule-independent:

          * the BPU's `_state_*` counters are committed by OUR `up_commit`;
            its `_next_*` counters are finalised by our `up_process`.  The
            StorageManager's `_next_head` is written by ITS `up_process`, and
            its `_state_head` by ITS `up_commit` — and PyMTL3 fixes no order
            between two components' `@update_ff` blocks, nor between two
            `@update_once` blocks.
          * MEASURED (`SimpleSchedulePass` shuffles the unconstrained
            blocks): a top-of-pass evaluation read `live=1` against
            `alloc_total=0` under one `PYMTL3_SEED` and `live=0` under
            another; an end-of-pass evaluation read `-1` (the `_next_rel_*`
            counters are one buffer ahead of the pool) on the passes that
            drain a release.

        A read taken BETWEEN passes is not subject to any of that: the last
        flip published the BPU's counters and the SM's head together, so both
        are "end of the last pass" and cannot move until the next tick.  The
        walk therefore uses the SM's `_state_*` head/next pointers.
        (`hist_count_entries` is not usable: it is the `_next_*`-side walk.)
        A state-side pool accessor on the StorageManager would be the clean
        long-term form; this walk is exactly what such an accessor does.
        Reported as a spec gap -- the spec states the invariant but names no
        observation point, and none inside a pass exists.

        **MEASURED 2026-09-22 — `rv64ui-p-sw`, 12 003 passes:** this reads
        **0 at every pass boundary**, while the run's totals are
        `alloc=76 rel_commit=38 rel_squash=6 live=32` (32 = 76 - 38 - 6).  So
        this instrument is a LIVE-TERM LEAK DETECTOR and it does NOT report
        F-71: the 32 outstanding rows are accounted-for LIVE rows, not leaked
        ones.  The stall that hangs `rv64ui-p-sw` is a separate defect, and
        this assertion must not be bent to "catch" it -- there is nothing for
        it to catch.  (F67-31 finding.)
        """
        live = 0
        c = s.hist_buf._state_head[tid]
        for _ in range(s._cfg_hist_depth):
            if c == s._cfg_INVALID:
                break
            live = live + 1
            c = s.hist_buf._state_nxt_ptr[c]
        return (
            s._state_alloc_total
            - s._state_rel_commit
            - s._state_rel_squash
            - live
        )

    def squash_orphan_residual(s, tid=0):
        """F-72.1 — FATAL squash-orphans: rows flushed from the FTQ by a
        squash, neither freed by that squash (not strictly younger than the
        anchor, not the anchor itself) nor by any later release, WHILE the
        row arena is SATURATED.  Zero on a correct model; non-zero FAILS
        THE RUN.

        **Same shape as `release_accounting_residual`:** a pure function of
        settled state — the pending mask (set by the per-squash evaluator
        after EVERY squash, cleared by every release site) pruned by the
        CURRENT live chain, so a release that landed after the last squash
        is reflected and a recycled slot is never miscounted.
        `get_perf()["assertion_squash_orphan"]` and the gate both read THIS
        expression — they cannot disagree (I4 rule).

        **THE SATURATION CLAUSE — measured, not aesthetic.**  The literal
        one-shot set `flush − younger − anchor` fires on the CLEAN ELF
        `rv64ui-p-add` too (measured: its trap-vector endgame really does
        flush FTQ entries stamped to rows older than the anchor; two of
        them are still live when the sim halts on tohost).  What makes the
        `rv64ui-p-sw` case THE DEFECT is saturation: the never-released
        rows pin `live == cfg_hist_depth`, `hist_full` latches, `predict_ft`
        back-pressures forever, and the machine deadlocks (`ftq=0 rob=0,
        live=32`).  A strand the arena can still absorb is in-flight loss
        the program survives (add completes); a strand that fills the arena
        is the horizon exhaustion itself.  So the gate fails on pending
        rows exactly when `live >= cfg_hist_depth` — the measured onset of
        the deadlock — and stays silent while the arena has room.
        """
        pending = s._state_sq_orphan_pending[tid]
        if pending == 0:
            return 0
        live = 0
        live_n = 0
        c = s.hist_buf._state_head[tid]
        for _ in range(s._cfg_hist_depth):
            if c == s._cfg_INVALID:
                break
            live = live | (1 << int(c))
            live_n = live_n + 1
            c = s.hist_buf._state_nxt_ptr[c]
        if live_n < s._cfg_hist_depth:
            # Arena has room: the strand is absorbable in-flight loss, not
            # the horizon exhaustion this detector exists to catch.
            return 0
        return bin(pending & live).count("1")

    def i4_live_rows(s, tid=0):
        """The live-row term of the I4 residual, for reporting (tests/debug)."""
        live = 0
        c = s.hist_buf._state_head[tid]
        for _ in range(s._cfg_hist_depth):
            if c == s._cfg_INVALID:
                break
            live = live + 1
            c = s.hist_buf._state_nxt_ptr[c]
        return live

    def assert_release_accounting(s, tid=0):
        """§6 I4 — the HARD assert.  Fails the run on a leak.

        **NO-FALLBACK RULE (user, standing).**  This is a should-never-fire
        invariant, so a non-zero residual is an ASSERTION, not a counter that
        is merely exported: no back-compatibility and no silent fallback.
        The enforcement point is the TESTBENCH, which is the only level that
        can advance the clock: `settle_release_accounting()` (below) ticks
        until the two publishing components agree and then calls this.  The
        block tests do the same through their own `settle` helper.  `python
        -O` is not used, so the assert is live.
        """
        residual = s.release_accounting_residual(tid)
        assert residual == 0, (
            "BPredUnitV2CL I4 leak (should-never-fire, §6/§1.5): "
            f"alloc_total({s._state_alloc_total}) != "
            f"rel_commit({s._state_rel_commit}) + "
            f"rel_squash({s._state_rel_squash}) + "
            f"live_rows({s.i4_live_rows(tid)}) [tid={tid}] -- residual "
            f"{residual}. Every allocation must be released exactly once, by "
            "a commit or by a squash truncation."
        )
        return residual

    def assert_should_never_fire(s, tid=0):
        """§1.5 / §6 — the block's COMPLETE set of should-never-fire invariants.

        §1.5 says of this trio: *"should-never-fire assert counters — a
        non-zero value fails the run"*.  Exported-and-ignored is therefore a
        defect for each of them (F-71's class), so all three are enforced at
        one point.  Each is safe to read here for the same reason the I4
        residual is: they are settled counters (the `_state_*` images), read
        between passes.  `k_cnt_nonzero` is NOT here — it is a liveness pulse
        (§7 acceptance / F-14), not an invariant.

        Returns the residual for callers that report it.
        """
        residual = s.assert_release_accounting(tid)
        # §3.3 assertion A — a commit named a row NOT reachable from the hist
        # head, i.e. a row that is no longer live.  This is the property that
        # makes the `!=` release rule safe, so a violation must fail the run.
        assert s._state_assertion_a_violation == 0, (
            "BPredUnitV2CL assertion A (should-never-fire, §3.3): "
            f"{s._state_assertion_a_violation} commit(s) named a row not "
            "reachable from the hist head. The `!=` release rule frees the "
            "head on a commit naming a YOUNGER row; a commit naming an "
            "unreachable row would free a row that is still live."
        )
        # §0 I1 / §1.5 — the counter is the PER-PREDICT equality
        # `row.ckpt.ghr != curr_ghr`, evaluated inside `predict_ft` on every
        # non-reject predict whose BB row is live (the 2026-09-24 "observable,
        # not aspirational" clause; an existence-only probe is explicitly NOT
        # an implementation of it).  The §3.4-1 train-time dangling case adds
        # to the same accumulator.  Should never fire: a non-zero count means a
        # lookup and its row's H0 image disagreed, i.e. the §4.6 stale-drain
        # class.
        assert s._state_i1_violation == 0, (
            "BPredUnitV2CL I1 violation (should-never-fire, §0 I1/§1.5): "
            f"{s._state_i1_violation} predict(s) ran while the BB row's ckpt "
            "image differed from the live GHR (or a corrective anchored on a "
            "row whose ckpt was gone). I1 requires one image for every lookup "
            "AND every training inside a BB; a mismatch trains counters at a "
            "cell the lookup never consulted."
        )
        # 2A.4' T1 §3.9: stage 1 allocates NOTHING.  The census is raised by
        # `_alloc_pair` when the transport is armed and the call is not the
        # finalize stage's, so a non-zero count means an allocation reached
        # committed state from a window that had not been vetted by finalize —
        # the exact shape 2A.2's R19 incident produced by other means.  With
        # `cfg_l2_enable=False` the one-cycle configuration allocates at the
        # entry BY LAW and the counter cannot move (see `_alloc_pair`).
        assert s._state_provisional_alloc == 0, (
            "BPredUnitV2CL provisional-alloc census (should-never-fire, "
            f"§3.9/2A.4' T1): {s._state_provisional_alloc} allocation(s) "
            "happened outside the finalize stage while cfg_l2_enable was set."
        )
        # F-72.1 squash-orphan detector — the leak check triggered on EVERY
        # squash event, not only on commits (user ruling: "the assertion is
        # event driven is OK, it should also be triggered after every
        # squash").  A row whose FTQ entries were discarded by a squash but
        # whose row was neither freed (strictly younger than the anchor) nor
        # the anchor itself is an ORPHAN: its instructions can never commit,
        # so no commit-driven release can ever free it — the `rv64ui-p-sw`
        # deadlock class, which every commit/event-driven assertion reads 0
        # through.  Non-zero FAILS THE RUN (no-fallback rule).
        orphans = s.squash_orphan_residual(tid)
        assert orphans == 0, (
            "BPredUnitV2CL squash-orphan (should-never-fire, F-72.1): "
            f"{orphans} row(s) were flushed from the FTQ by a squash, were "
            "neither freed by that squash's hist_squash_to (not strictly "
            "younger than the anchor) nor the anchor itself, nor by any "
            "later release — a PERMANENT strand — and the row arena is "
            "SATURATED (live == cfg_hist_depth), so hist_full latches and "
            "the prediction horizon is exhausted: the `rv64ui-p-sw` "
            "deadlock class. The FTQ flush is thread-wide but the "
            "truncation is anchor-relative; instructions discarded from "
            "the queue can never commit, and with no room left nothing "
            "moves again."
        )
        return residual

    def get_perf(s):
        """The §1.5 perf pulses plus the I4 accounting counters (test/debug).

        `release_accounting_mismatch` is EVALUATED here (it is a function of
        settled state, not a pass-maintained counter — see
        `release_accounting_residual`), so the exported value and the asserted
        value are the same expression and cannot disagree.
        """
        return {
            "alloc_total": s._state_alloc_total,
            "rel_commit": s._state_rel_commit,
            "rel_squash": s._state_rel_squash,
            "predicted_ft": s._state_predicted_ft,
            "multimember_ft": s._state_multimember_ft,
            "k_cnt_nonzero": s._state_k_cnt_nonzero,
            "i1_violation": s._state_i1_violation,
            # §1.5 pulses (plan-set I1 §P3): plain liveness counts, exported
            # for the TB table. NOT should-never-fire, so they are absent from
            # `assert_should_never_fire` — like `k_cnt_nonzero` above.
            "mispred_squash": s._state_mispred_squash,
            "btb_window_hit": s._state_btb_window_hit,
            "release_accounting_mismatch": s.release_accounting_residual(0),
            # §3.3 assertion A (plan Fix 4, RE-SPECIFIED per F-57):
            # should-never-fire; a non-zero value FAILS the run.
            "assertion_a_violation": s._state_assertion_a_violation,
            # §3.3 commit-release latch `L` (2026-09-25 ruling 2): the retained
            # target of the catch-up walk.  `None` = inert.
            "last_commit_bb_idx": (
                -1
                if s._state_last_commit_bb_idx[0] is None
                else int(s._state_last_commit_bb_idx[0])
            ),
            # Ruling 6's instruments: the refusal pulse's cumulative count is
            # not a quantity of interest, but the STALL LENGTH is -- it is what
            # the budget is compared against, and reporting it is how the
            # margin over the passing workloads is measured.
            "predict_refused": sum(s._state_predict_refused),
            # 2A.4' T1: the two transport censuses and the should-never-fire
            # arm.  `accept_count` is marked by `predict_ft`, `finalize_count`
            # by `_do_finalize`, so their equality is the pin that the split did
            # not lose or duplicate a window; `provisional_alloc` is the
            # allocation-outside-finalize census (it is 0 in every legal run,
            # including the one-cycle configuration, whose allocation at accept
            # is normative and therefore NOT counted — see `_alloc_pair`).
            "accept_count": s._state_accept_count,
            "finalize_count": s._state_finalize_count,
            "provisional_alloc": s._state_provisional_alloc,
            # §8's bound, exported so a run can be read against it without
            # reaching into the model (the accept latch is the record this
            # counts; `in_flight_max` itself is T4's instrument).
            "in_flight_bound": s._cfg_inflight_bound,
            "stall_cycles": (
                max(s._state_stall_cycles) if s._state_stall_cycles else 0
            ),
            "hist_depth": s._cfg_hist_depth,
            # F-72.1 squash-orphan detector: evaluated after EVERY squash
            # (paired FTQ-flush vs hist-truncation), permanence-pruned; the
            # exported value IS the asserted expression (I4 rule).
            "assertion_squash_orphan": s.squash_orphan_residual(0),
        }
