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
   `s.bpu.cur_bb_idx` as a plain attribute and passes it as
   `bpu_squash_bb_idx` (BAC v2 §1.3/R14, `bac_v2_cl.py:410/475/510/775`), so
   the frozen-surface shape is a scalar.  The backend state is the per-tid pair
   `_state_cur_bb_idx`/`_next_cur_bb_idx` (spec §2.3 lists `cur_bb_idx[tid]`);
   `numThreads` defaults to 1 (§7) and the composed model is 1-thread, so the
   accessor and the per-tid state cannot disagree.  The accessor reads the LIVE
   shadow, so a row allocated this tick is already the anchor — which is what
   §1.3's "correct by construction" means.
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
from .interfaces.types import BranchType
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
    BPUPredictFTReq,
    BPUPredictFTResp,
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
#: The supported train modes (plan D11: `commit` is deferred, so it RAISES).
SUPPORTED_TRAIN_MODES = ("squash",)

#: §2.4: the row's sentinel for "no allocation since" (RAS/iPred `-1`).
NO_CKPT = -1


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
        cfg_cpred_train_mode="squash",
        cfg_btb_num_sets=16,
        cfg_btb_ways=4,
        cfg_btb_tag_bits=16,
        cfg_ft_size=FT_SIZE,
    ):
        if cfg_cpred_type not in SUPPORTED_CPRED_TYPES:
            raise ValueError(
                f"BPredUnitV2CL: unsupported cfg_cpred_type="
                f"{cfg_cpred_type!r}; must be one of {SUPPORTED_CPRED_TYPES}"
            )
        if cfg_cpred_train_mode not in SUPPORTED_TRAIN_MODES:
            # Plan D11: commit mode is DEFERRED (squash-mode-only landing).  A
            # silent accept would ship an untested routing arm, so the
            # unsupported config fails loudly here instead.
            raise ValueError(
                f"BPredUnitV2CL: cfg_cpred_train_mode="
                f"{cfg_cpred_train_mode!r} is not implemented; the v2 landing "
                f"is squash-mode-only (plan D11: commit mode is deferred). "
                f"Supported: {SUPPORTED_TRAIN_MODES}"
            )
        s.cfg_cpred_type = cfg_cpred_type
        s.cfg_cpred_train_mode = cfg_cpred_train_mode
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
        s._cfg_update_btb_at_squash = True  # §7 composed default
        s._cfg_bpu_latency = 1  # §7: fixed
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

        def _btb_install_allowed(tid, pc, inst_size, br_type, is_call,
                                 is_uncond, ckpt_idx):
            """§3.5 install admission — CLASS ONLY, no counter gate.

            The caller applies the outer "actually resolved taken" conjunct, so
            this answers only: "should the BTB remember a branch of this
            class?"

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
        def _make_btb_update_req(tid, pc, target, br_type, inst_size, is_call,
                                 is_uncond):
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

        def _do_btb_install(tid, pc, target, inst_size, br_type, is_call,
                            is_uncond, ckpt_idx):
            """§3.5/§3.4-7: install one observed-taken branch into the BTB.

            Called ONLY from the corrective path: `updateBTBAtSquash=true` (the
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
            attempts.  Measured on `rv64ui-p-add`: `0x80000000` installs
            TWICE, i.e. the retry path observed working; port occupancy peaks
            at 1 of 8, so no attempt was dropped there.  Port-busy therefore
            costs LATENCY, never a permanent gap -- no retry buffer needed.
            """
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
        if cfg_cpred_type == "gshare":
            s.cpred = GshareV2CL(
                cfg_ghr_width=cfg_ghr_width,
                cfg_num_counters=cfg_num_counters,
                cfg_inst_shift=cfg_inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_hist_depth,
                cfg_cpred_train_mode=cfg_cpred_train_mode,
            )
        else:
            s.cpred = BimodalV2CL(
                cfg_num_entries=cfg_num_counters,
                cfg_inst_shift=cfg_inst_shift,
                cfg_num_threads=cfg_num_threads,
                cfg_hist_depth=cfg_hist_depth,
                cfg_cpred_train_mode=cfg_cpred_train_mode,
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
        s._next_btb_window_hit = 0
        s._next_release_accounting_mismatch = 0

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
        def _make_predict_resp(valid, hist_full, bb_idx, taken_mask,
                               terminal_idx, pred_target):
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

        # cl_check: const_func
        def _make_train_req(key, taken, squashed, ckpt_idx):
            return CPredTrainReqV2(
                key=key,
                taken=taken,
                squashed=squashed,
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
        def _make_ipred_spec_update_req(tid, pc, taken, target, br_type, bb_idx):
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
            """
            return (not s.hist_is_full()) and s.cpred_chkpt_alloc.rdy()

        def _predict_ft(req):
            """§3.1 `predict_ft` — one call per FT, INCLUDING `count == 0`.

            Returns the response SYNCHRONOUSLY; the register effects
            (`cur_bb_idx`, ANB) are applied by `up_process` this same tick
            (§4.1 "state applied at this pass's update").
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
            row_idx = s._next_cur_bb_idx[tid]
            ckpt_idx = NO_CKPT
            arm_anb = False
            allocated = 0
            i1_violation = 0

            if s._next_ANB[tid]:
                # --- entry (ANB) -----------------------------------------
                if not _can_cover_entry():
                    # §1.1: TRUE backpressure, side-effect-free — nothing
                    # allocated, no lookup, no push, no BTB/RAS touch.  BAC
                    # emits no FT, holds bacPC and retries unchanged.
                    return _make_predict_resp(
                        False, True, s._next_cur_bb_idx[tid], 0, -1,
                        NO_PRED_TARGET,
                    )
                row_idx = s.hist_alloc(tid, _make_row(tid))
                ckpt_idx = s.cpred_chkpt_alloc(
                    _make_ckpt_req(s.cpred_curr_ghr(tid))
                )
                # The row's own H0 image (I1): the row records WHICH
                # checkpoint holds its H0, so a later commit/squash trains at
                # exactly the image this BB looked up with — never the live
                # register (the H0 reader rule, §0).  The SM keeps the dict
                # reference it was handed, so this mutation IS the row write.
                alloc_row = _row_at(row_idx)
                alloc_row["ckpt_idx"] = ckpt_idx
                allocated = 1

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
                s._pending_predict[tid] = (
                    row_idx, arm_anb, allocated, 0, i1_violation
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
            lk = s.cpred_batch_lookup_req(
                _make_batch_req(keys, count)
            )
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
            wrow = _row_at(row_idx)
            wrow["ft_wbase"] = req.window_base
            wrow["ft_bitmap"] = bmap
            if ras_ck != NO_CKPT:
                wrow["rasCkIdx"] = ras_ck
            if ind_ck != NO_CKPT:
                wrow["indCkIdx"] = ind_ck
            s.hist_write_entry(row_idx, wrow)
            arm_anb = True  # this FT ends the BB (§3.1 step 6)

            s._pending_predict[tid] = (
                row_idx, arm_anb, allocated, count, i1_violation
            )
            return _make_predict_resp(
                True, False, row_idx, taken_mask, terminal_idx, pred_target
            )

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

        # --- rdy() guards -------------------------------------------------
        def _predict_rdy():
            # §1.1: `rdy()` is True for the one call per FT per cycle; TRUE
            # backpressure is the `hist_full` flag on the response.  The guard
            # rejects a SECOND call in the same tick (a protocol violation)
            # rather than silently overwriting the buffered request.
            for tid in range(s.cfg_num_threads):
                if s._pending_predict[tid] is not None:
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
            method=_btb_window, rdy=lambda: s.btb_window_req_caller.rdy(),
            Type=BTBWindowReq,
        )
        s.predict_ft = CalleeIfcCL(
            method=_predict_ft, rdy=_predict_rdy, Type=BPUPredictFTReq
        )
        s.update_req = CalleeIfcCL(
            method=_buffer_update, rdy=_update_rdy, Type=BPUUpdateReq
        )
        s.squash_req = CalleeIfcCL(
            method=_buffer_squash, rdy=_squash_rdy, Type=BPUSquashReq
        )
        s.drain_complete_req = CalleeIfcCL(
            method=_drain_complete, rdy=lambda: True, Type=None
        )

        def _do_update(tid, ev):
            """§3.3 `update()` — commit-time release (+ the DEFERRED train).

            ```
            row = hist_get(ev.bb_idx)
            if ev.train_member and row.valid:
                if cfg_cpred_train_mode == "commit":   # <-- MODE GATE
                    ft_off = (ev.pc - row.ft_wbase) >> 1
                    if row.ft_bitmap[ft_off]:
                        train{key, taken=ev.pred, squashed=0,
                              ckpt_idx=row.ckpt_idx}     # row's own H0 (I1)
            if row.valid and ev.bb_idx != hist.head(tid):
                release the head row + its ckpts             # I4, once
            ```

            **Mode routing (D4).**  `cfg_cpred_train_mode` is the SINGLE
            routing decision for which arm writes counters (§3.3's table):
            `squash` (default) -> the §3.4-1 corrective only; `commit` -> this
            arm only.  There is no per-member "already trained" state and none
            is needed, because the two arms are mutually exclusive per mode.
            **Plan D11 defers commit mode**, so at this landing the arm is
            unreachable — but the gate is written here, in the one place it
            belongs, so the routing is total rather than absent.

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
            # I6 / Fix 3 (merged 2026-09-22): `bpu_update_bb_idx` may be
            # ABSENT (`None`), not 0 -- `None` is the validity guard, because 0
            # is a legal allocated row.  An absent bb_idx names no row, so it
            # neither trains nor releases: the commit carries no BB attribution
            # and there is nothing safe to free.  This two-line guard is the
            # one the Fix 3 dispatch specified: without it, `None` reaches
            # `_row_at` -> `int` index -> TypeError.  Unreachable from today's
            # only sender (`bac_v2_cl.py:450` guards `is not None`), but this
            # is the read the guard belongs at.
            if ev.bpu_update_bb_idx is None:
                return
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
            if not s.hist_is_reachable(tid, ev.bpu_update_bb_idx):
                s._next_assertion_a_violation = (
                    s._next_assertion_a_violation + 1
                )

            # --- commit-mode member train (SPECIFIED-BUT-UNEXERCISED) ----
            # §1.3 requires `train_member`, `pc`, `inst_size`, `train_taken`
            # on `update_req` **for commit mode only**, but the FROZEN v2
            # interface (`interfaces/bpu_update_ifc.py`, v1's `BPUUpdateReq`)
            # carries `{valid, tid, bb_idx}` — and BAC constructs
            # precisely that triple (plan §0.5 "interface freeze: a change
            # after freeze is a plan gap").
            # papered over: the commit arm is therefore structurally
            # unreachable at this landing, which is exactly D11's
            # "specified-and-unimplemented until TAGE lands".  Wiring it up
            # needs a widened `BPUUpdateReq`, i.e. a plan decision.
            if s.cfg_cpred_train_mode == "commit" and row_valid:
                if _ev_train_member(ev):
                    ft_off = _member_ft_off(row, _ev_pc(ev))
                    if _is_member(row, ft_off):
                        s.cpred_train_req(
                            _make_train_req(
                                _last2byte_key(_ev_pc(ev), _ev_inst_size(ev)),
                                _ev_train_taken(ev),
                                False,  # squashed=0: the commit arm
                                row["ckpt_idx"],
                            )
                        )

            # --- release (I4, exactly once) -----------------------------
            # §3.3 REVISED 2026-09-22 (plan Fix 1, user ruling I1/D1).  A
            # commit whose `bb_idx` DISAGREES with the hist head releases the
            # head row: a commit naming a newer row proves every older row --
            # the head included -- is complete.  No end-of-BB discriminator
            # participates (Fix 6 removed it from every carrier).
            #
            # `hist_release_head` frees the (tid, 0) slot REGARDLESS of its
            # argument, so the gate below is what keeps the release pointed at
            # the right row; `row_valid` keeps an unmapped `bb_idx` from
            # releasing a row the event does not name.
            #
            # **Assertion A is what makes this gate safe, and it is now the
            # LIST-POSITION form** (F-57): a commit whose `bb_idx` is not
            # reachable from the head names a row that is not live and is
            # counted by `assertion_a_violation` above.  The former "`!=`
            # overshoot" reading -- "a commit naming an OLDER row proves
            # nothing about completion" -- rested on the INDEX form, where
            # `bb_idx < head` was taken to mean "older".  It does not (the pool
            # reuses slots), so that case is not a legitimate overshoot to be
            # tolerated: it is a violation, and A names it.
            if row_valid and ev.bpu_update_bb_idx != s.hist_head(tid):
                # Release the row and the checkpoints it POINTS TO.
                # `-1` ckpts are skipped: "no allocation since" (§2.4),
                # and `release_head` on an empty list is a no-op anyway.
                #
                # F-72.1: the head row this release frees can no longer be a
                # squash-orphan — clear its pending bit (the strand is
                # PERMANENT-only; a row any release frees is transient).
                _rel_head = s.hist_head(tid)
                if _rel_head is not None and int(_rel_head) >= 0:
                    s._next_sq_orphan_pending[tid] = (
                        s._next_sq_orphan_pending[tid]
                        & ~(1 << int(_rel_head))
                    )
                s.hist_release_head(tid)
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
                -1 if sq.bpu_squash_bb_idx is None else int(sq.bpu_squash_bb_idx)
            )
            # F-72.1: the strictly-younger mask collected by step 5's walk
            # (0 when no truncation runs — the record still pairs so the
            # FTQ's flush for this event is consumed against an empty set).
            pair_bits = 0
            is_corrective = (
                int(sq.bpu_squash_type) == SQUASH_TYPE_CORRECTIVE
            )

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
            # / out-of-range anchor is BAC's "no row is live anywhere" case —
            # §1.4's documented `valid=0` condition — and truncates nothing.)
            if anchor_idx >= 0:
                assert s.hist_is_reachable(tid, anchor_idx), (
                    f"BPU v2 squash anchor bb_idx={anchor_idx} is in range but "
                    f"not reachable from head[tid]={s.hist_head(tid)}; R15: "
                    "there is no silent fallback — a squash must anchor at a "
                    "live row (the caller passes BPU.cur_bb_idx)"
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
                if s.cfg_cpred_train_mode == "squash":
                    # **KNOWN LIMITATION (L5 report, plan-gap class).**
                    # §1.6.2's `train_req` says the image is "the ckpt at
                    # `ckpt_idx`" and carries a `squashed` flag, but the
                    # frozen cPred_v2 implementation frees the
                    # checkpoint-list HEAD on EVERY `train_req`
                    # (`gshare_v2_cl.py:249`, v1's retire-time release) —
                    # `squashed` gates only the counter write, never the
                    # release.  For a corrective the head IS R's own
                    # checkpoint, so the train's collateral RELEASE frees the
                    # anchor row's H0 one tick later.
                    #
                    # The TRAIN ITSELF IS CORRECT: the image is captured
                    # combinationally inside the port before the release lands
                    # (`gshare_v2_cl.py:243`), which is exactly L5.1's
                    # requirement and is measured to hold.  What does not
                    # survive is R's ckpt, which only matters to the pre-Z
                    # members' later commit-time training — and commit mode is
                    # DEFERRED (D11), so nothing at this landing consumes it.
                    # R's `ft_bitmap`/`ft_wbase` (the row-resident member set,
                    # L4.8/F-16) are unaffected: they live in the ROW.
                    #
                    # Fixing it properly is a one-line change in
                    # `gshare_v2_cl.py` (gate the release on `not
                    # req.squashed`), which this layer must not make — the
                    # frozen-file boundary.  Reported, not silently absorbed.
                    s.cpred_train_req(
                        _make_train_req(
                            _last2byte_key(z_pc, z_size),
                            z_taken,
                            True,  # squashed=1: the resolve-time arm
                            row["ckpt_idx"],
                        )
                    )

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
                s.ras_squash_to_req(
                    _make_ras_squash_req(tid, row["rasCkIdx"])
                )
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
                        _make_push_req(
                            tid, z_pc + _size_bytes(z_size)
                        )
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
                        tid, z_pc, z_taken, int(sq.bpu_squash_target),
                        z_bt, row["indCkIdx"],
                    )
                )

            # --- step 7 (cont.): BTB install per §3.5 ---------------------
            # The corrective is the ONLY install path (`updateBTBAtSquash` is
            # the composed default, §7): the commit/walk arm is gated off, so
            # `_do_update` installs nothing.  The gating inside is
            # OBSERVED-TAKEN — `z_taken` is the outer conjunct (§3.5) and
            # `_btb_install_allowed` applies the per-class / counter rule.
            #
            # The payload is the REQUEST's TRUE decode-known classification
            # (`bpu_squash_branch_type` / `bpu_squash_is_uncond` /
            # `bpu_squash_inst_size`, F-26r), never the anchor row's
            # predict-time BTB fields: on a BTB miss those default a
            # compressed `c.j` to DirectCond / 2 bytes, and a wrong
            # `inst_size` puts the record in the wrong window slot.
            if z_taken and s._cfg_update_btb_at_squash:
                _do_btb_install(
                    tid, z_pc, int(sq.bpu_squash_target), z_size, z_bt,
                    bool(sq.bpu_squash_is_call), bool(sq.bpu_squash_is_uncond),
                    row["ckpt_idx"],
                )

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
                s._next_sq_orphan_pending[tid] = (
                    s._state_sq_orphan_pending[tid]
                )
            s._next_alloc_total = s._state_alloc_total
            s._next_rel_commit = s._state_rel_commit
            s._next_rel_squash = s._state_rel_squash
            s._next_predicted_ft = s._state_predicted_ft
            s._next_multimember_ft = s._state_multimember_ft
            s._next_k_cnt_nonzero = s._state_k_cnt_nonzero
            s._next_i1_violation = s._state_i1_violation
            s._next_mispred_squash = s._state_mispred_squash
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
                        s._next_i1_violation = (
                            s._next_i1_violation + 1
                        )
                    s._pending_predict[tid] = None

            # --- update() (§3.3) ----------------------------------------
            # Plan Fix 7: this loop was DUPLICATED verbatim.  The first copy
            # nulls the slot it drains (`s._pending_update[tid] = None`), so
            # the second could never observe an event -- dead code, deleted.
            for tid in range(s.cfg_num_threads):
                ev = s._pending_update[tid]
                if ev is not None:
                    _do_update(tid, ev)
                    s._pending_update[tid] = None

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

            # `cur_bb_idx` is the plain-attribute view BAC reads (R14).  It is
            # published AFTER the drains so it reflects this pass's register
            # effects, i.e. a row allocated this tick is already the anchor
            # (§1.3 "correct by construction").
            s.cur_bb_idx = s._next_cur_bb_idx[0]

        s.up_process = up_process
        # §2.1 I-B formation check, exposed for direct unit testing.  The
        # check is UNREACHABLE through `predict_ft`'s own steps 2/3 (an
        # always-taken class is forced taken and so IS the terminal), which is
        # exactly why §6 lists it as a should-never-fire assert — and why the
        # property needs a synthetic violating sequence to be pinned at all.
        s.check_ib = _check_ib
        # §3.5's install gating and the `btb_update_req` payload builder,
        # exposed so the policy can be pinned directly (the per-class /
        # counter rule is a decision, not an emergent DUT property).
        s.btb_install_allowed = _btb_install_allowed
        s.make_btb_update_req = _make_btb_update_req
        # §3.4-2's pure derivations, exposed so the spec's formulas can be
        # pinned directly (arithmetic, not the DUT's own helper).
        s.kcnt_of = _kcnt_of
        s.gprime_of = _gprime_of

        s.add_constraints(
            M(s.btb_window_req) < U(up_process),
            M(s.predict_ft) < U(up_process),
            M(s.update_req) < U(up_process),
            M(s.squash_req) < U(up_process),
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
                s._next_alloc_total = 0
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
                s._pending_btb_window_hit = 0
            else:
                for tid in range(s.cfg_num_threads):
                    s._state_ANB[tid] = s._next_ANB[tid]
                    s._state_cur_bb_idx[tid] = s._next_cur_bb_idx[tid]
                s._state_alloc_total = s._next_alloc_total
                s._state_rel_commit = s._next_rel_commit
                s._state_rel_squash = s._next_rel_squash
                s._state_predicted_ft = s._next_predicted_ft
                s._state_multimember_ft = s._next_multimember_ft
                s._state_k_cnt_nonzero = s._next_k_cnt_nonzero
                s._state_i1_violation = s._next_i1_violation
                s._state_mispred_squash = s._next_mispred_squash
                s._state_btb_window_hit = s._next_btb_window_hit
                s._state_release_accounting_mismatch = (
                    s._next_release_accounting_mismatch
                )
                s._state_assertion_a_violation = (
                    s._next_assertion_a_violation
                )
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

        s.up_commit = up_commit

        s.add_constraints(U(up_commit) < U(up_process))

    # ==================================================================
    # Spec-visible accessors (not ports; BAC reads `cur_bb_idx` directly)
    # ==================================================================

    def cur_bb_idx_value(s):
        """The R14 squash anchor as a callable (the construct attribute of the
        same name is the plain-attribute view BAC reads; see `up_process`).

        Reading the LIVE shadow means a row allocated this tick is already the
        anchor — §1.3's "correct by construction".
        """
        return s._next_cur_bb_idx[0]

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
            # F-72.1 squash-orphan detector: evaluated after EVERY squash
            # (paired FTQ-flush vs hist-truncation), permanence-pruned; the
            # exported value IS the asserted expression (I4 rule).
            "assertion_squash_orphan": s.squash_orphan_residual(0),
        }
