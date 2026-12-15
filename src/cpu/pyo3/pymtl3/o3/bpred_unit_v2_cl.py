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

from pymtl3 import *
from dataclasses import dataclass
from typing import List, Optional, Tuple

from .bimodal_v2_cl import BimodalV2CL, BimodalV2Cfg
from .btb_v2_cl import BTBv2CL, BTBv2Cfg
from .gshare_v2_cl import GshareV2CL, GshareV2Cfg
from .indirect_pred_cl import (
    SimpleIndirectPredictorCL,
    SimpleIndirectPredictorCfg,
)
from .tage_v2_cl import (
    TAGE_BANKS,
    TAGE_NUM_TABLES,
    TAGE_TAGGED_TABLES,
    BPChkptEntry,
    TageCheckpoint,
    TageV2CL,
    TageV2Cfg,
    checkpoint_terminal,
)
from .interfaces.bpu_btb_ifc_v2 import (
    BTBUpdateReqV2,
    BTBWindowReq,
    BTBWindowResp,
    last2byte_key,
)
from .interfaces.bpu_cpred_ifc_v2 import (
    CPredBatchLookupReq,
    CPredBatchLookupResp,
    CPredChkptAllocReq,
    CPredFillReqV2,
    CPredSetGhrReq,
    CPredSquashToReqV2,
    CPredTrainReqV2,
    CPredUpdateHistReqV2,
    sat_in_dir,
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
    BPUFinalizedRecord,
    BPUPredictFTReq,
    BPUPredictFTResp,
    BPUProvisionalResp,
    BPURetryReqV2,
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
from .interfaces.backward_ctrl_ifc import BranchResolve
from .interfaces.types import BranchType
from .params import O3Params as P
from .ras_cl import RASCL, RASCfg
from .storage_manager_cl import StorageManager, StorageManagerCfg


@dataclass
class TrainFilterOwed:
    """ADR-0057 §6 train_filter_query result: what a resolve event still
    owes the training path (counter write / BTB install / TAGE work).
    The all-True default is the query's answer on uncertainty."""

    counter_write_owed: bool = True
    install_owed: bool = True
    tage_work_owed: bool = True

@dataclass
class InflightRecord:
    """2A.4' T3a: one accepted window's in-flight record — the payload
    parked in the `_pending/_state/_next_inflight` rings at predict and
    drained by `_do_finalize`.  A fixed 18-field record (16 int,
    `is_branch`, and the L2 answer carried verbatim).  The
    transport-dark census mark fills only the first three fields and
    relies on the defaults for the rest (it is dropped unread)."""

    in_flight_id: int = 0
    window_base: int = 0
    tag_image: int = 0
    ghr_seq: int = 0
    ghr_n: int = 0
    terminal_idx: int = 0
    terminal_slot: int = 0
    end_pc: int = 0
    pred_target: int = 0
    count: int = 0
    bmap: int = 0
    ras_ck: int = 0
    ind_ck: int = 0
    start_pc: int = 0
    is_branch: bool = False
    l1_slot_dir: int = 0
    l1_sat_dir: int = 0
    l2_resp: Optional[BTBWindowResp] = None


#: §7: one aligned FT window, asserted equal to BAC/BTB (single source). ADR-0052:
#: derived from the dispatch width via `O3Params.FtSize`, so BAC, the BTB and the
#: counter tables cannot disagree about it.
FT_SIZE = P.FtSize
#: §7: RVC granularity -> 16 slots per window.
MIN_INST_SIZE = 2
#: §7: the slice cap; at this default over-cap splitting is unreachable.
FT_MAX_BRANCHES = P.FtSizeSlots
#: §7: the derived `k_cnt` local is `ceil(log2(cap+1))` = 5 bits.
K_CNT_WIDTH = 5
#: §1.1/A-3: `pred_target = 0` sentinel for a terminal-less FT.
NO_PRED_TARGET = 0
#: §1.4: squash type is 1 bit — 0 bulk, 1 corrective.
SQUASH_TYPE_BULK = 0
SQUASH_TYPE_CORRECTIVE = 1

#: The supported cPred_v2 implementations (plan D8/§7).  No TAGE (§9).
SUPPORTED_CPRED_TYPES = ("gshare", "bimodal")

#: 2A.4' T6 / §7.1: the selectable cPred-L2 engines — the SAME frozen port
#: surface at a larger, banked geometry, selected by `cfg_cpred_l2_type`.
#: TAGE is phase 2B's engine: it requires the armed transport and
#: `predict_latency = 4` (§1.6.2a), and a TAGE configuration never silently
#: builds a larger gshare table.
SUPPORTED_CPRED_L2_TYPES = ("gshare", "bimodal", "TAGE")

#: §2.4: the row's sentinel for "no allocation since" (RAS/iPred `-1`).
NO_CKPT = -1


@dataclass
class ANBRow:
    """§2.1 BB row — the hist_buf entry: a fixed record with a
    pointer-only payload.

    The defaults are the SM's fresh-entry shape (not a live row):
    `valid` False, the three checkpoint indices at the NO_CKPT
    sentinel.  A live row is born through `_make_row`, which sets
    valid/tid; the remaining fields carry their birth values as
    the defaults here.
    """

    valid: bool = False
    tid: int = 0
    ckpt_idx: int = NO_CKPT
    rasCkIdx: int = NO_CKPT
    indCkIdx: int = NO_CKPT
    seqnum: int = 0
    ft_wbase: int = 0
    ft_bitmap: int = 0
    # ADR-0050 D4: one saturation bit per member (see _make_row).
    sat_bitmap: int = 0


def _anb_row():
    """Factory for a default ANB row (the hist_buf entry factory)."""
    return ANBRow()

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


@dataclass(frozen=True)
class BPredUnitV2Cfg:
    cpred_type: str = "gshare"
    hist_depth: int = 32
    ghr_width: int = 20
    num_counters: int = 4096
    inst_shift: int = 2
    num_threads: int = 1
    ras_depth: int = 32
    ipred_enabled: bool = False
    ipred_num_entries: int = 64
    ipred_assoc: int = 4
    btb_num_sets: int = 16
    btb_ways: int = 4
    btb_tag_bits: int = 16
    btb_l1_num_banks: int = 1
    btb_l2_num_banks: int = 1
    cpred_num_banks: int = 1
    cpred_port_class: str = "2R1W"
    cpred_train_buf_depth: int = 2
    ft_size: int = FT_SIZE
    l2_enable: bool = False
    predict_latency: int = 2
    l2_sets_multiplier: int = 16
    l2_ways: int = 4
    cpred_l2_type: str = "gshare"
    cpred_l2_num_counters: int = 8192
    cpred_l2_ghr_width: int = 20
    cpred_l2_num_banks: int = 2
    cpred_l2_port_class: str = "1RW"
    cpred_l2_train_buf_depth: int = 4


class BPredUnitV2CL(Component):
    """Branch predictor unit (v2) — window BTB, BB-row history, combined-FT
    prediction."""

    def construct(s, cfg: BPredUnitV2Cfg = BPredUnitV2Cfg()):
        if cfg.cpred_type not in SUPPORTED_CPRED_TYPES:
            raise ValueError(
                f"BPredUnitV2CL: unsupported cfg_cpred_type="
                f"{cfg.cpred_type!r}; must be one of {SUPPORTED_CPRED_TYPES}"
            )
        # 2A.4' T6 / §7.1 `cPred_L2_type`: checked UNCONDITIONALLY, whether or
        # not the transport is armed.  TAGE is a real selection in phase 2B,
        # but it exists only with the armed four-stage transport; the two
        # requirements are checked here so a bad TAGE configuration fails at
        # construction rather than at its first finalize.
        if cfg.cpred_l2_type not in SUPPORTED_CPRED_L2_TYPES:
            raise ValueError(
                f"BPredUnitV2CL: unsupported cfg_cpred_l2_type="
                f"{cfg.cpred_l2_type!r}; must be one of "
                f"{SUPPORTED_CPRED_L2_TYPES}"
            )
        if cfg.cpred_l2_type == "TAGE":
            if not cfg.l2_enable:
                raise ValueError(
                    "BPredUnitV2CL §1.6.2a: TAGE requires L2Enable = true"
                )
            if cfg.predict_latency != 4:
                raise ValueError(
                    "BPredUnitV2CL §1.6.2a: TAGE requires predict_latency = 4 "
                    f"(got {cfg.predict_latency})"
                )
        s.cfg_cpred_type = cfg.cpred_type
        s.cfg_cpred_l2_type = cfg.cpred_l2_type
        # One decoded selector for the blocks/methods that branch on the L2
        # engine (R33: string comparisons live in construct only).  The config
        # surface is a string by design (§7.1's knob), so no Enum conversion.
        # cl_check: allow=R33
        s._cfg_cpred_l2_is_tage = cfg.cpred_l2_type == "TAGE"
        s._cfg_cpred_l2_num_counters = cfg.cpred_l2_num_counters
        s._cfg_cpred_l2_ghr_width = cfg.cpred_l2_ghr_width
        s._cfg_cpred_l2_num_banks = cfg.cpred_l2_num_banks
        s._cfg_cpred_num_banks = cfg.cpred_num_banks
        s._cfg_cpred_port_class = cfg.cpred_port_class
        s._cfg_cpred_l2_port_class = cfg.cpred_l2_port_class
        # ADR-0050 D3/R3: the per-bank train buffer depth, one knob per level.
        s._cfg_cpred_train_buf_depth = cfg.cpred_train_buf_depth
        s._cfg_cpred_l2_train_buf_depth = cfg.cpred_l2_train_buf_depth
        s._cfg_hist_depth = cfg.hist_depth
        s._cfg_ghr_width = cfg.ghr_width
        s._cfg_num_counters = cfg.num_counters
        s._cfg_inst_shift = cfg.inst_shift
        s._cfg_ras_depth = cfg.ras_depth
        s._cfg_ipred_enabled = cfg.ipred_enabled
        s._cfg_ft_size = cfg.ft_size
        s._cfg_slot_count = cfg.ft_size // MIN_INST_SIZE
        # ADR-0052 bridge. `FT_SIZE` is now derived from the dispatch width, but
        # the slot count is still baked into storage on the predictor side: the
        # 4-bit BTB `offset` mask (`interfaces/bpu_btb_ifc_v2.py`), the 16-bit
        # `taken_mask`/`sat_mask`/`slots_valid` masks (`bpu_cpred_ifc_v2.py`,
        # `ftq_*_ifc.py`, `per_thread_fetch_ifc.py`, `ftq_cl.py`), and the
        # engines' own `cfg_ft_max_branches`. Deriving those is a separate
        # package; WITHOUT this check a wider MaxWidth would elaborate into
        # silently truncated bitmaps instead of failing here.
        assert s._cfg_slot_count == 16, (
            f"BPredUnitV2CL: derived FT_SIZE={cfg.ft_size} gives "
            f"{s._cfg_slot_count} slots, but the predictor's bitmap widths are "
            "still hardcoded for 16. Derive the masks listed above before "
            "running at this width (ADR-0052 R5)."
        )
        s._cfg_ft_max_branches = FT_MAX_BRANCHES
        # The histogram's bucket count, as a constant a `range()` may use: R_FV02
        # will not accept `len(arr)` as a bound, and a shadow array whose length and
        # loop bound are spelled twice is a length that can drift.
        s._cfg_ft_k_buckets = s._cfg_ft_max_branches + 1
        s._cfg_ghr_mask = (1 << cfg.ghr_width) - 1
        s._cfg_k_cnt_mask = (1 << K_CNT_WIDTH) - 1
        s._cfg_requires_btb_hit = True  # §7: unchanged
        s._cfg_update_btb_at_resolve = True  # §7 composed default
        s._cfg_bpu_latency = 1  # §7: L1 stage is 1 cycle, not a knob (S9)
        # ADR-0049 §12. `predict_latency` is the L2 latency AND, with
        # maxFTPerCycle = 1 (S18), the in-flight bound and the skid depth.
        if cfg.l2_enable and cfg.predict_latency < 1:
            raise ValueError(
                "BPredUnitV2CL §7.1: cfg_predict_latency must be >= 1 when "
                f"cfg_l2_enable is set (got {cfg.predict_latency})"
            )
        # ADR-0050 R11 (2026-10-08). `L1 ⊆ L2` is a CAPACITY property, not a
        # write-law property: §3.9 gives L2 the authority precisely because L1 is
        # supposed to hold nothing L2 does not, and the refill can only ADD.  Two
        # conditions make that true, and only the second is a knob.
        #   (a) L2's set index refines L1's (`cfg_l2_sets_multiplier >= 1`), so
        #       every window colliding in an L2 set also collides in one L1 set;
        #   (b) L2 has at least L1's ways, so L1 can never RETAIN a window that L2
        #       has already replaced.
        # Violating (b) is not a slow configuration, it is the unrepaired shape:
        # measured at L1 8 / L2 4 on rv64uziccid-p-ziccid --l2 2, 19,713 subset
        # samples were all `L2 win_count=0` — whole windows L2 had thrown out and
        # L1 still carried — and because the retry's fill leg runs only when L2's
        # answer is non-empty, 6,551 shape retries performed ZERO fills of either
        # array (`retry_fill_btb = 0`, `retry_fill_cpred = 0`) and the run did not
        # halt in 20,000 cycles.  Raising here turns that livelock into a named
        # failure at construction.
        if cfg.l2_enable and cfg.l2_ways < cfg.btb_ways:
            raise ValueError(
                f"BPredUnitV2CL §7.1/ADR-0050 R11: cfg_l2_ways must be >= "
                f"cfg_btb_ways so that L1 ⊆ L2 holds by capacity — L2 is the "
                f"authority §3.9 refills from, and its refill can only ADD a "
                f"record, never remove one L1 kept (got L1 {cfg.btb_ways} ways / "
                f"L2 {cfg.l2_ways} ways)"
            )
        # 2A.4' T3a: the `cfg_predict_latency > 1` raise is DROPPED.  It existed
        # because the accept skid held ONE record per tid while the bound is
        # `latency x maxFTPerCycle` (S18) — a latency of 2 therefore asked for a
        # bound the storage could not keep, and refusing was honest.  The skid
        # is now a ring of `_cfg_inflight_bound` slots per tid, so the storage
        # keeps the whole bound and the guard's premise is gone.  What replaces
        # it is not a second ceiling but the sizing law itself: the ring is
        # allocated FROM the bound at construct time (see the `_next_inflight`
        # allocation below), so no literal depth exists to disagree with it.
        # ADR-0049 §8/S18: `maxFTPerCycle = 1` is what makes the per-cycle
        # occupancy arithmetic at accept exact, so it is a value this block
        # ASSERTS rather than assumes; `_inflight_at_bound` counts the accepts
        # of the cycle and the census `accept_multift_cycles` catches a cycle
        # that ever carried more than one per tid.
        s._cfg_max_ft_per_cycle = 1
        if s._cfg_max_ft_per_cycle != 1:
            raise ValueError(
                "BPredUnitV2CL §7.1/S18: the accept-side bound arithmetic is "
                f"only exact at maxFTPerCycle == 1 (got "
                f"{s._cfg_max_ft_per_cycle})"
            )
        s._cfg_l2_enable = cfg.l2_enable
        s._cfg_predict_latency = cfg.predict_latency
        s._cfg_l2_sets_multiplier = cfg.l2_sets_multiplier
        s._cfg_l2_ways = cfg.l2_ways
        s._cfg_INVALID = StorageManager.INVALID
        # R_FV02 house style (v1 `s.cfg_num_threads`): a `range()` bound must
        # name a cfg_ variable, not a bare construct local.
        s.cfg_num_threads = cfg.num_threads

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

        # ADR-0051 removes both local address helpers from this block.  The key rule
        # lives in `interfaces/bpu_btb_ifc_v2.last2byte_key` — one definition the BTB,
        # the BPU and both cPred engines share, which is what makes "two conventions
        # with one name" impossible rather than discouraged.  The size-to-bytes helper
        # goes with it: no range endpoint is computed from a byte count any more,
        # because every FT end, the not-taken successor and both RAS pushes are
        # `key + 2` for either size (BAC §0.2(2)).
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
                # BAC §0.2(1) / ADR-0051: the array is addressed by the branch's
                # LAST-2-BYTE key.  Commit and decode name an instruction by its
                # start, so this is the edge where that name becomes the array's
                # name — the one conversion, and the reason no consumer inside the
                # BTB can double-round.
                key=last2byte_key(pc, inst_size),
                target=target,
                tid=tid,
                br_type=bt,
                is_call=bool(is_call),
                is_return=bt == int(BranchType.Return),
                is_indirect=_is_indirect_class(bt),
                is_uncond=bool(is_uncond),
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
            if not s._cfg_l2_enable:
                # The one-cycle configuration: one array, and the port is the bank
                # that owns `pc` (ADR-0050 D1).  At the default one bank this is the
                # single port it always was.
                l1_bank = s._bank_of(s.btb, pc)
                if not s.btb_update_req[l1_bank].rdy():
                    return
                s.btb_update_req[l1_bank](
                    _make_btb_update_req(
                        tid, pc, target, br_type, inst_size, is_call, is_uncond
                    )
                )
                return
            # --- 2A.4' T5 point 3: ONE install, TWO arrays --------------------
            # §1.8/ADR-0021's "always allocates in L2" — whose antecedent
            # ADR-0048 moved to the RESOLVE event, and this is the only install
            # path there is.  The SAME `BTBUpdateReqV2` object goes to both
            # arrays: the update-if-disagreeing admission no-op is 2A.0's rule
            # and it lives inside `BTBv2CL` (`_record_agrees`/`_group_agrees`),
            # so applying it "per array" means applying it twice to two instances
            # of the one class.  There is deliberately no second copy of that
            # comparison here — a BPU-side re-derivation is exactly how the two
            # arrays would start disagreeing about what "already says this" means.
            req = _make_btb_update_req(
                tid, pc, target, br_type, inst_size, is_call, is_uncond
            )
            # The two legs are ROUTED SEPARATELY: L1 and L2 have independent bank
            # counts (ADR-0050 R2), so the same PC names a different port in each
            # array and an atomic dual install needs both of those ports free.
            l1_bank = s._bank_of(s.btb, pc)
            l2_bank = s._bank_of(s.l2, pc)
            # §3.9's write priority: fill → update.  A fill claimed L1's write
            # port in THIS pass (§7.1: 1R1W per array), so this update loses the
            # cycle and is DROPPED AND COUNTED.  Losing it is safe for the reason
            # §3.9 gives — the refill path recovers it on the next mismatch — and
            # it is exactly why the counter is an instrument and not an assert.
            # The same window is exempt: §3.6 admission rule 1 merges a window's
            # installs into one write, so it is one port cycle, not a collision.
            # ADR-0050 D5: this is the PORT leg, named for the resource that
            # refused.  §3.9's priority arbitrates ports and nothing else, so the
            # sweep of that law (#56) needs a column that moves only when a port
            # is lost.  L2's port is never asked here, which is why the pair's
            # identities come out asymmetric by construction rather than by luck.
            if s._l1_fill_claim >= 0:
                fill_rival = pc - (pc % s._cfg_ft_size)
                if fill_rival != s._l1_fill_claim:
                    s._next_btb_l1_fill_port_lost = (
                        s._next_btb_l1_fill_port_lost + 1
                    )
                    return
            # The dual install is ATOMIC, and that is what makes `L1 ⊆ L2` hold
            # by construction rather than by hope: if either array cannot take
            # the write, NEITHER gets it.  Dropping only L2's leg would put a
            # record in L1 that L2 has never seen — the one shape from which a
            # later L2 eviction can never recover, because L2 is the authority.
            # Dropping both merely defers: an unadmitted taken conditional
            # mispredicts on every execution and each mispredict re-enters this
            # corrective (the retry argument already documented above).
            #
            # ADR-0050 D5: this is the QUEUE leg, counted ONCE for the refused
            # pair.  The old vocabulary bumped an L1 counter here and an L2
            # counter here, which made `l1_update_dropped` the sum of two
            # different resources while `l2_update_dropped` was a rename of this
            # one site.  The identities are now arithmetic instead of implied:
            #   refused_l1 == btb_l1_fill_port_lost + btb_dual_install_queue_full
            #   refused_l2 == btb_dual_install_queue_full
            if (
                not s.btb_update_req[l1_bank].rdy()
                or not s.l2_update_req[l2_bank].rdy()
            ):
                s._next_btb_dual_install_queue_full = (
                    s._next_btb_dual_install_queue_full + 1
                )
                return
            s.btb_update_req[l1_bank](req)
            s.l2_update_req[l2_bank](req)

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
            cfg=BTBv2Cfg(
                num_sets=cfg.btb_num_sets,
                ways=cfg.btb_ways,
                tag_bits=cfg.btb_tag_bits,
                ft_size=cfg.ft_size,
                num_threads=cfg.num_threads,
                num_banks=cfg.btb_l1_num_banks,
            )
        )
        # L2 (ADR-0049 §2): the SAME window structure with more capacity —
        # 16 x L1 sets, 8 ways.  Constructed ONLY when enabled, so the default
        # tree is bit-identical to the one-cycle configuration; a probe-less
        # 131k-record array would slow every block test for nothing.
        # 2A.1 stopped here ("read by nobody, written by nobody"), and
        # `test_bpu_v2_l2_config` pinned that.  2A.4' T5 lifts the pin and gives
        # the array its three legs: the accept-time probe (point 1), the
        # install that always lands in L2 too (point 3) and the finalize-domain
        # fill back into L1 (point 4).
        if cfg.l2_enable:
            s.l2 = BTBv2CL(  # cl_check: allow=R30
                cfg=BTBv2Cfg(
                    num_sets=cfg.btb_num_sets * cfg.l2_sets_multiplier,
                    ways=cfg.l2_ways,
                    tag_bits=cfg.btb_tag_bits,
                    ft_size=cfg.ft_size,
                    num_threads=cfg.num_threads,
                    num_banks=cfg.btb_l2_num_banks,
                )
            )
            # 2A.4' T5 point 1/3: the L2 array's two caller legs, mirroring L1's
            # `btb_window_req_caller` / `btb_update_req` exactly.  They exist only
            # with the array, so the dark tree is bit-identical and no unused port
            # is elaborated (R29).  §1.8's row is
            # "`btb_window_req` (L1) / L2 probe | same window key, same cycle",
            # and both arrays are the SAME `BTBv2CL` class: same window
            # organization (§3.6), same install law, one 1R1W port EACH BANK (§7.1).
            # ADR-0050 D1/#52: both legs are PER BANK, because the array exposes no
            # read or write port at all — a shared guard could only answer for some
            # bank other than the one the address names.  L2 has its own bank count,
            # so an install routes through a different index in each array.
            s.l2_window_req_caller = [
                CallerIfcCL(Type=None) for _ in range(cfg.btb_l2_num_banks)
            ]
            s.l2_update_req = [
                CallerIfcCL(Type=None) for _ in range(cfg.btb_l2_num_banks)
            ]
            for _b in range(cfg.btb_l2_num_banks):
                s.l2_window_req_caller[_b] //= s.l2.banks[_b].window_req
                s.l2_update_req[_b] //= s.l2.banks[_b].update_req
        if cfg.cpred_type == "gshare":
            # cl_check: allow=R30  (same treatment as `btb`/`l2`/`hist_buf` above:
            # the array's own query ports — curr_ghr, chkpt_*, and since R10
            # window_at — are exercised by tests and by the L2 leg, not
            # re-exported at this level.)
            s.cpred = GshareV2CL(
                cfg=GshareV2Cfg(
                    ghr_width=cfg.ghr_width,
                    num_counters=cfg.num_counters,
                    inst_shift=cfg.inst_shift,
                    num_threads=cfg.num_threads,
                    hist_depth=cfg.hist_depth,
                    num_banks=cfg.cpred_num_banks,
                    port_class=cfg.cpred_port_class,
                    train_buf_depth=cfg.cpred_train_buf_depth,
                    shared_chkpt=False,
                )
            )
        else:
            # ADR-0050 D3 Phase A retired the raise that used to sit here. It
            # refused a non-1 `cfg_cpred_num_banks` for this engine because
            # bimodal's index had no bank field, so the count "would report
            # banking it does not perform" — and it named extending the rule to
            # bimodal as a SPEC decision rather than a wiring one, which is what
            # the phase did. Now that `BimodalV2CL._counter_index` puts the same
            # contract-owned `bank_field()` in the low bits and folds strictly
            # above it, threading the count and the class is wiring, and the two
            # engines cannot disagree about what §7.1's port budget means.
            s.cpred = BimodalV2CL(  # cl_check: allow R30
                cfg=BimodalV2Cfg(
                    num_entries=cfg.num_counters,
                    inst_shift=cfg.inst_shift,
                    num_threads=cfg.num_threads,
                    hist_depth=cfg.hist_depth,
                    num_banks=cfg.cpred_num_banks,
                    port_class=cfg.cpred_port_class,
                    train_buf_depth=cfg.cpred_train_buf_depth,
                )
            )
        # --- 2A.4' T6: the second counter stage (cPred-L2) ----------------
        # Constructed with the transport, exactly like `s.l2` is, so the dark
        # tree stays bit-identical and no unused port is elaborated (R29).
        #
        # SAME ENGINE CLASS at a larger, BANKED geometry (plan T6 point 1: "the
        # same family at a larger geometry ... needs no TAGE code and leaves the
        # TAGE slot open"), selected by `cfg_cpred_l2_type`, whose `TAGE` value
        # already raised above.
        #
        # ONE LIST OF IMAGES, TWO READERS.  The checkpoint list is the L1's
        # StorageManager and nothing else: this instance is handed the owner's
        # §1.6.2 QUERY ports (`chkpt_ghr_at`, `curr_ghr`) as plain callables, so
        # it owns no StorageManager, allocates nothing, truncates nothing and
        # cannot drift its own H0 list.  A second parallel chain would have to
        # be allocated a second time by a second event, and there is exactly one
        # allocation site in this block (`_alloc_pair`) — which is the whole
        # reason sharing is the only shape that keeps I1 true for both tables.
        #
        # The references are closures over the owner's ports rather than a
        # component attribute on purpose: `s.<attr> = <Component>` would
        # RE-PARENT the L1 cPred under the L2 one and give the hierarchy two
        # owners of the same subtree.
        if cfg.l2_enable:

            def _shared_chkpt_ghr(tid, idx):
                return s.cpred.chkpt_ghr_at(tid, idx)

            def _shared_chkpt_payload(tid, idx):
                return s.cpred_chkpt_payload(tid, idx)

            def _shared_curr_ghr(tid):
                return s.cpred.curr_ghr(tid)

            s.shared_chkpt_ghr = CalleeIfcCL(
                method=_shared_chkpt_ghr, rdy=lambda: True
            )
            s.shared_chkpt_payload = CalleeIfcCL(
                method=_shared_chkpt_payload, rdy=lambda: True
            )
            s.shared_curr_ghr = CalleeIfcCL(
                method=_shared_curr_ghr, rdy=lambda: True
            )

            if cfg.cpred_l2_type == "gshare":
                s.cpred_l2 = GshareV2CL(  # cl_check: allow=R30
                    cfg=GshareV2Cfg(
                        ghr_width=cfg.cpred_l2_ghr_width,
                        num_counters=cfg.cpred_l2_num_counters,
                        inst_shift=cfg.inst_shift,
                        num_threads=cfg.num_threads,
                        hist_depth=cfg.hist_depth,
                        num_banks=cfg.cpred_l2_num_banks,
                        port_class=cfg.cpred_l2_port_class,
                        train_buf_depth=cfg.cpred_l2_train_buf_depth,
                        shared_chkpt=True,
                    )
                )
                s.cpred_l2.chkpt_ghr_reader //= s.shared_chkpt_ghr
                s.cpred_l2.chkpt_payload_reader //= s.shared_chkpt_payload
                s.cpred_l2.ghr_reader //= s.shared_curr_ghr
            elif cfg.cpred_l2_type == "TAGE":
                if cfg.num_threads != 1:
                    raise ValueError(
                        "BPredUnitV2CL §1.6.2a: TAGE is single-thread in "
                        "phase 2B.  Its front/lookahead path registers and "
                        "retry/squash command slots are thread state (§7.1) "
                        "but are not yet replicated; a second thread would "
                        f"interleave two FT streams through one path.  Got "
                        f"cfg_num_threads={cfg.num_threads}; the checkpoint "
                        "payload is already per-thread, the path split is "
                        "TAGE-6c.3."
                    )
                s.cpred_l2 = TageV2CL(
                    cfg=TageV2Cfg(
                        num_tables=TAGE_NUM_TABLES,
                        table_size=TAGE_TAGGED_TABLES,
                        banks=TAGE_BANKS,
                        train_buf_depth=cfg.cpred_l2_train_buf_depth,
                    )
                )
                s.cpred_l2.chkpt_reader //= s.shared_chkpt_payload
            else:
                # §7.1's L2 stage selects {gshare, TAGE}; §7 keeps bimodal as
                # an engine, and this branch exists so the knob is total over
                # `SUPPORTED_CPRED_L2_TYPES` rather than accidentally
                # single-valued.
                #
                # D3 Phase A threads the geometry here too. The comment in this
                # branch used to reason that a bimodal table is unbanked because
                # it has "no path history to fold" — which conflates two different
                # terms. The BANK field is raw PC bits (`bank_field()` in the
                # contract: the 2-byte slot's parity XOR the 4-byte group), so it
                # needs no history at all; history is what the index applies
                # STRICTLY ABOVE the field. Bimodal loses the second term and keeps
                # the first, which is why it can be banked and why refusing to pass
                # the count was describing one engine's hash as if it were the
                # partition rule.
                s.cpred_l2 = BimodalV2CL(  # cl_check: allow R30
                    cfg=BimodalV2Cfg(
                        num_entries=cfg.cpred_l2_num_counters,
                        inst_shift=cfg.inst_shift,
                        num_threads=cfg.num_threads,
                        hist_depth=cfg.hist_depth,
                        num_banks=cfg.cpred_l2_num_banks,
                        port_class=cfg.cpred_l2_port_class,
                        train_buf_depth=cfg.cpred_l2_train_buf_depth,
                    )
                )
            # The L2's two legs this package actually drives: the per-member
            # direction read at FINALIZE (§1.8's stage law — the accept leg
            # answers from L1) and the resolve's training write (T6 point 5).
            # The rest of the frozen surface — alloc, squash_to, update_hist,
            # set_ghr — is the OWNER's and is not wired twice by design.
            s.cpred_l2_counter_at = CallerIfcCL(Type=None)
            s.cpred_l2_counter_at //= s.cpred_l2.counter_at
            # ADR-0050 R10: ONE window read per vetted window, at the carried image.
            # The BTB and cPred are read in parallel, so the L2 stage cannot know
            # which slots hold branches when it issues either; `counter_at` remains
            # for its own callers and is no longer this stage's access.
            s.cpred_l2_window_at = CallerIfcCL(Type=None)
            s.cpred_l2_window_at //= s.cpred_l2.window_at
            # BT5 (T3-delta, cpred_l2 port split): the accept read is
            # TAGE's alone -- its third argument is the pending
            # request's member-key list, a different kind of thing
            # from the vetting read's int H0 above, and one caller
            # port cannot carry both shapes to one callee signature.
            # It rides its own port onto the child's `window_accept`:
            # on TAGE the window pipeline's accept entry, on the
            # combinational engines an rdy-False facade (a
            # combinational engine never accepts a TAGE window).
            s.cpred_l2_window_accept = CallerIfcCL(Type=None)
            s.cpred_l2_window_accept //= s.cpred_l2.window_accept
            # The training write splits the same way.  The record
            # form (spec 1.6.2) keeps `cpred_l2_train_req`; the TAGE
            # form -- four scalars with ADR-0050 D5's bool refusal --
            # rides `cpred_l2_train_tage`.  The shapes cannot be
            # unified at the payload: CPredTrainReqV2's field set is
            # ADR-0050 D4/D6-frozen (the D6 bit is consumed at the
            # decision site in `_train_both_tables`, never carried).
            s.cpred_l2_train_req = CallerIfcCL(Type=None)
            if cfg.cpred_l2_type == "TAGE":
                s.cpred_l2_train_req //= s.cpred_l2.train_req_record
            else:
                s.cpred_l2_train_req //= s.cpred_l2.train_req
            s.cpred_l2_train_tage = CallerIfcCL(Type=None)
            s.cpred_l2_train_tage //= s.cpred_l2.train_tage
            if cfg.cpred_l2_type == "TAGE":
                # The TAGE's stage-3 result is a pipelined answer, not a
                # combinational return; the BPU reads it at finalize (6c.2).
                s.cpred_l2_window_result = CallerIfcCL(Type=None)
                s.cpred_l2_window_result //= s.cpred_l2.window_result
                s.cpred_l2_finalize_path = CallerIfcCL(Type=None)
                s.cpred_l2_finalize_path //= s.cpred_l2.finalize_path
                s.cpred_l2_retry_path = CallerIfcCL(Type=None)
                s.cpred_l2_retry_path //= s.cpred_l2.retry_path
                # The checkpoint's pre-window raw P + H_i image (6c.3a).
                s.cpred_l2_checkpoint_image = CallerIfcCL(Type=None)
                s.cpred_l2_checkpoint_image //= s.cpred_l2.checkpoint_image
                # §3.4/§6: the corrective's raw-P restore (6c.3c).
                s.cpred_l2_squash_path = CallerIfcCL(Type=None)
                s.cpred_l2_squash_path //= s.cpred_l2.squash_path
                # The transport's kill path: a squash (`void_inflight`) or a
                # retry voids every accepted-but-unfinalized window, and the
                # TAGE's stages hold exactly those windows' results.  Without
                # the flush the next finalize reads a dead window's counters.
                s.cpred_l2_flush = CallerIfcCL(Type=None)
                s.cpred_l2_flush //= s.cpred_l2.flush_pipeline
        s.ras = RASCL(
            cfg=RASCfg(
                depth=cfg.ras_depth,
                checkpoint_with_addr=True,
                num_threads=cfg.num_threads,
                hist_depth=cfg.hist_depth,
                max_squash_per_cycle=1,
                max_stack_writes_per_cycle=4,
            )
        )
        # ipred is ALWAYS instantiated (v1 rule kept: its CallerIfcCL
        # pass-throughs are wired unconditionally, R30); only its USE is gated
        # by `cfg_ipred_enabled`.
        s.ipred = SimpleIndirectPredictorCL(
            cfg=SimpleIndirectPredictorCfg(
                num_entries=cfg.ipred_num_entries,
                assoc=cfg.ipred_assoc,
                tag_bits=12,
                ghr_width=20,
                path_hist_width=12,
                inst_shift=cfg.inst_shift,
                num_threads=cfg.num_threads,
                hist_depth=cfg.hist_depth,
            )
        )
        s.hist_buf = StorageManager(  # cl_check: allow=R30
            StorageManagerCfg(
                depth=cfg.hist_depth,
                num_threads=cfg.num_threads,
                support_squash_at_idx=True,
                # I2: <= 1 allocation (row + ckpt) per cycle.
                max_allocs_per_cycle=1,
                max_inserts_per_cycle=1,
                max_squashes_per_cycle=1,
                max_releases_per_cycle=1,
                max_pops_per_cycle=1,
                max_clears_per_cycle=1,
                max_resets_per_cycle=1,
                # L3 step 6 issues one merged row write; L5's RAS
                # re-apply writes a second row in the same cycle.
                max_write_entries_per_cycle=2,
                enable_peek_port=False,
                max_peek_advances=1,
                pair_tag="",
            ),
            cfg_entry_factory=_anb_row,
        )

        # --- BPU-side registers (§2.3) -----------------------------------
        # R17: every initializer here is mirrored exactly in `up_commit`'s
        # `if s.reset:` arm.
        s.cur_bb_idx = s._cfg_INVALID
        s._state_ANB = [1] * cfg.num_threads
        s._state_cur_bb_idx = [s._cfg_INVALID] * cfg.num_threads
        s._next_ANB = [1] * cfg.num_threads
        s._next_cur_bb_idx = [s._cfg_INVALID] * cfg.num_threads
        # Perf accumulators (§1.5).  `alloc_total == rel_commit + rel_squash`
        # is the I4 leak assert's accounting (§6).
        s._state_alloc_total = 0
        s._state_rel_commit = 0
        s._state_rel_squash = 0
        s._state_predicted_ft = 0
        s._state_multimember_ft = 0
        # 2A.8a: the conditional-members-per-window HISTOGRAM, bucketed by `k`
        # (0 = a branch-less window).  ADR-0050 D2's bank count is the only
        # design number sized on `k`, and until this existed `k >= 2` had never
        # been observed outside a unit test (task #38: `multimember_ft` has no
        # workload producer).  Bucket 0..cfg_ft_max_branches, so
        # `sum(hist[1:])` is exactly `multimember_ft` — same pass, same `count`,
        # one expression, so the histogram cannot disagree with the census it
        # is supposed to explain.
        s._state_ft_k_hist = [0] * s._cfg_ft_k_buckets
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
        s._next_ft_k_hist = [0] * s._cfg_ft_k_buckets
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
        s._state_last_commit_bb_idx = [None] * cfg.num_threads
        s._next_last_commit_bb_idx = [None] * cfg.num_threads
        # --- ruling 6's two instruments ------------------------------------
        # `predict_refused` is the per-cycle pulse of a `predict_ft` call that
        # came back `valid=0` on `hist_full`.  The callee buffers it into
        # `_pending_predict_refused` (a callee may not write `_next_*`,
        # R19/R_FV05) and `up_process` is its only consumer and therefore its
        # clearer.  `stall_cycles` counts CONSECUTIVE cycles of the
        # four-conjunct stall and is asserted against
        # `FORWARD_PROGRESS_STALL_LIMIT` in `_check_forward_progress`.
        s._state_predict_refused = [0] * cfg.num_threads
        s._state_predict_refused_cycles = 0
        s._next_predict_refused_cycles = 0
        s._next_predict_refused = [0] * cfg.num_threads
        s._pending_predict_refused = [False] * cfg.num_threads

        # --- 2A.2 step 1: the accept record + censuses, no reordering ------
        # Nothing moves yet: the allocation statements stay exactly where they
        # are.  This step only adds the window record and the counters, so a
        # failure here implicates the addition itself and not the split.
        # R19/R_FV05: a CalleeIfcCL may write `_pending_*` but never `_next_*`,
        # so both stages mark pending buffers and `up_process` pays them.
        # `in_flight_id` is the tid slot index, never a seqnum (ADR-0049 §4 D1).
        # --- 2A.4' T3a: the bound, and the RING that is exactly that deep ----
        # ADR-0049 §8: `in_flight <= predict_latency x maxFTPerCycle`, and "by
        # Little's law at 1 FT/cycle the in-flight count EQUALS the latency in
        # steady state, so latency, bound and skid depth are ONE configuration".
        # The accept skid therefore becomes a fixed-size ring of
        # `_cfg_inflight_bound` record slots per tid: `_next_inflight[tid][k]`
        # (the record in slot k), `_next_inflight_age[tid][k]` (how many cycles
        # the slot's window has been in flight — a pipelined array cannot pause,
        # so a window becomes due for finalize after `bound` cycles whether or
        # not further windows arrive), `_next_inflight_head[tid]` (the slot of
        # the OLDEST in-flight window, which is the only slot finalize may take)
        # and `_next_inflight_occupancy[tid]` (the count the refusal reads).
        # Sized FROM the bound at construct time: there is no literal depth
        # anywhere in this file to drift out of agreement with §7.1, and every
        # loop below bounds itself on `s._cfg_inflight_bound`.
        s._cfg_inflight_bound = (
            cfg.predict_latency * s._cfg_max_ft_per_cycle
            if cfg.l2_enable
            else 1
        )
        if s._cfg_inflight_bound < 1:
            raise ValueError(
                "BPredUnitV2CL §8: the in-flight ring must be at least one "
                f"slot deep (bound = latency x maxFTPerCycle = "
                f"{s._cfg_inflight_bound})"
            )
        # cl_check: const_func
        def _make_inflight_slots() -> List[
            List[Optional[InflightRecord]]
        ]:
            """2A.4' T3a: the accept ring's per-thread record slots."""
            return [
                [None] * s._cfg_inflight_bound
                for _ in range(cfg.num_threads)
            ]

        s._pending_inflight = _make_inflight_slots()
        s._pending_inflight_count = [0] * cfg.num_threads
        s._state_inflight = _make_inflight_slots()
        s._next_inflight = _make_inflight_slots()
        s._state_inflight_age = [
            [0] * s._cfg_inflight_bound for _ in range(cfg.num_threads)
        ]
        s._next_inflight_age = [
            [0] * s._cfg_inflight_bound for _ in range(cfg.num_threads)
        ]
        s._state_inflight_head = [0] * cfg.num_threads
        s._next_inflight_head = [0] * cfg.num_threads
        s._state_inflight_occupancy = [0] * cfg.num_threads
        s._next_inflight_occupancy = [0] * cfg.num_threads
        # The upper guard of §7.1 point 6, stated as the sizing law rather than
        # as a ceiling: the ring the refusal counts against and the ring the
        # records live in must be the SAME depth.  This can only fail if a
        # future edit adds a hard-coded depth next to the derived one.
        for _tid in range(cfg.num_threads):
            assert (
                len(s._pending_inflight[_tid]) == s._cfg_inflight_bound
                and len(s._next_inflight[_tid]) == s._cfg_inflight_bound
                and len(s._state_inflight[_tid]) == s._cfg_inflight_bound
            ), (
                f"BPredUnitV2CL §8: the in-flight ring of tid {_tid} is not "
                f"sized from the bound ({s._cfg_inflight_bound})"
            )
        # 2A.4' T2 §3.9's kill set: BAC's squash/resteer leg asks this block to
        # void the window it accepted but has not finalized. Like every other
        # inbound request the callee only MARKS the pending slot and
        # `up_process` (the pending buffer's last consumer) applies it — a
        # CalleeIfcCL may write `_pending_*`, never `_next_*` (R19/R_FV05).
        s._pending_void_inflight = [False] * cfg.num_threads
        # A void raised BETWEEN ticks (BAC's clear_states/set_pc cadence) is
        # applied by `up_commit`, which may not call a child port.  It owes the
        # TAGE pipeline kill to the next `up_process` instead.
        s._state_tage_flush_owed = False
        s._next_tage_flush_owed = False
        # 2A.4' T3b RULING 2: the third transport census, `voided_count`.
        # §3.9's kill set voids EVERY in-flight window on a squash or a resteer,
        # so a window that was accepted and never finalized is not a lost window
        # but a VOICED one.  `accept == finalize` was never the law: it held at
        # `bound == 1` only because the ring is empty at every cycle boundary
        # there, so there was nothing to void.  The law is
        # `accept == finalize + voided`, and this is the term that carries the
        # residue (measured on `rv64ui-p-add` at bound 2: 49 voids, about the
        # run's squash count).  Incremented at BOTH apply sites of the kill mark
        # — `up_process` (a void raised inside the tick) and `up_commit` (a void
        # raised between ticks) — and only under `cfg_l2_enable`, so the dark
        # configuration keeps `voided == 0` and its old equality unchanged.
        s._state_voided_count = 0
        s._next_voided_count = 0
        # 2A.4' T3b §3.9's `ftq_full` term / BAC §4.6's "checked at finalize"
        # row: BAC reports its FTQ fullness once per cycle through the
        # `notify_ftq_full` callee below, and `_do_finalize` stalls while the
        # report says full.  It is a LEVEL, not a mark: BAC re-drives it every
        # cycle (low when the FTQ has room), so there is no second clearing
        # mechanism and no pulse to lose.  `_pending_*` because a CalleeIfcCL
        # may not write `_next_*` (R19/R_FV05); `_next_`/`_state_` are the
        # ordinary shadow pair so the level is observable and reset-mirrored.
        s._pending_ftq_full = [False] * cfg.num_threads
        s._state_ftq_full = [False] * cfg.num_threads
        s._next_ftq_full = [False] * cfg.num_threads
        s._state_accept_count = 0
        s._state_finalize_count = 0
        s._state_provisional_alloc = 0
        s._next_accept_count = 0
        s._next_finalize_count = 0
        s._next_provisional_alloc = 0
        # 2A.4' T3a §7.1/S18: the cycles in which ONE tid marked more than one
        # accept.  `maxFTPerCycle == 1` is what makes the refusal's arithmetic
        # exact, so it is asserted, not assumed: a cycle that violates it is
        # counted here (and the bound check still refuses the over-accept), and
        # the census is where a reader sees it.
        s._state_accept_multift = 0
        s._next_accept_multift = 0
        s._pending_accept = [0] * cfg.num_threads
        # Both marks are the DARK-mode accept leg's.  With the transport armed
        # the finalize stage runs in the `@update_once` phase, so it pays
        # `_next_finalize_count` and spends the allocation pair directly: a
        # `_pending_*` slot it also wrote would be a pending variable written
        # from two contexts (R_VAR), which is what the split in `_do_finalize`
        # exists to avoid.
        s._pending_finalize = [0] * cfg.num_threads
        s._pending_provisional_alloc = [0] * cfg.num_threads
        # --- 2A.4' T5: the L2 access path's own censuses ---------------------
        # §7.1's instruments for the access path, one law per number:
        #   `l2_reads`   — every ACCEPT probes L2 with the window's own key
        #                  (§1.8 "same window key, same cycle").  An L1 hit does
        #                  NOT suppress it, so `l2_reads` tracks `accept_count`
        #                  and NOT `accept_count - l1_hits`; §1.8's stated reason
        #                  is that discarding the L2 answer breaks `L1 ⊆ L2`
        #                  bookkeeping.
        #   `l2_hits`    — probes whose response carried members.
        #   `fill_count` — finalize-domain `L1 ← L2` fills (§3.9's last line).
        #   `btb_l1_fill_port_lost` — ADR-0050 D5's PORT leg: an L1 *update* that
        #                  lost §3.9's priority to a FILL claiming the same window
        #                  port in the same pass.  COUNTED, never asserted (§3.9:
        #                  dropping an update is safe because the refill path
        #                  recovers it on the next mismatch).  It was
        #                  `l1_update_dropped`, which also carried the queue leg.
        #   `btb_dual_install_queue_full` — D5's QUEUE leg: the atomic dual install
        #                  refused because one array's bank port was not rdy().
        #                  Counted ONCE for the pair (both legs lose together),
        #                  recoverable by §1.6.1's retry argument.
        #                  Identities the census checks:
        #                    refused_l1 == fill_port_lost + dual_install_queue_full
        #                    refused_l2 == dual_install_queue_full
        #                  Retired: `l1_update_dropped` (straddled the two
        #                  resources) and `l2_update_dropped` (a rename of the
        #                  queue site).
        #   `l1_subset_violation` — should-never-fire: an L1 record that L2 does
        #                  not carry.  This is point 6 as a NUMBER, not a
        #                  paragraph; `assert_should_never_fire` fails on it.
        # R19/R_FV05: the probe runs inside the `predict_ft` callee, so its two
        # verdicts are buffered as `_pending_*` counts and paid by `up_process`,
        # exactly like `_pending_btb_window_hit`.  The three finalize-domain
        # counters are written straight into `_next_*` by `_do_finalize` /
        # `_do_btb_install`, which are `up_process` code.
        s._pending_l2_reads = 0
        s._pending_l2_hits = 0
        s._state_l2_reads = 0
        s._state_l2_hits = 0
        s._state_fill_count = 0
        s._state_btb_l1_fill_port_lost = 0
        s._state_btb_dual_install_queue_full = 0
        s._state_l1_subset_violation = 0
        s._next_l2_reads = 0
        s._next_l2_hits = 0
        s._next_fill_count = 0
        s._next_btb_l1_fill_port_lost = 0
        s._next_btb_dual_install_queue_full = 0
        s._next_l1_subset_violation = 0
        # §7.1's "1R1W per array, read-first" becomes a REAL accounting the moment
        # two arrays exist, and §3.9's write priority (older squash → younger
        # resteer → **fill → update**) is what decides it.  The claim is a
        # SAME-PASS combinational fact, not a register: the fill is issued by
        # `_do_finalize` and the update by `_do_resolve`, both inside
        # `up_process`, in that order, so the claim needs no `_state_*` mirror and
        # must not have one (a register here would say "last cycle's fill", which
        # is not the cycle the priority law is about).  It holds the WINDOW BASE
        # the fill claimed, not a bare boolean: §3.6's admission rule 1 merges a
        # window's installs into ONE write, so an update of the very same window
        # shares the fill's port cycle instead of competing with it.
        # (same-pass claim, deliberately not `_pending_` / `_next_` /
        # `_state_`: cleared at the top of `up_process`, written by
        # `_do_finalize`, read by `_do_resolve` — all inside one pass.)
        s._l1_fill_claim = -1  # cl_check: allow=R_VAR
        # --- 2A.4' T6: the cPred-L2 direction stage's own censuses -----------
        # One law per number, in the same style as the T5 block above:
        #   `cpred_l2_reads`          — per-member counter reads the finalize
        #                  stage issued against cPred-L2 (§1.8: the accept leg
        #                  answers from L1, the FINALIZE stage is where the L2
        #                  direction exists; ADR-0049 §10/S15: EVERY BTB-resident
        #                  member, not only the nominated terminal).  This is the
        #                  plan's `l2_direction_reads`.
        #   `member_disagreements`    — a vetted member whose L2 DIRECTION differs
        #                  from the provisional L1 direction for the same slot.
        #                  THE non-vacuity number: at zero, per-member vetting is
        #                  dead code (plan T6 acceptance).
        #   `l2_new_members`          — a member L2 holds and L1 does not.  Kept
        #                  APART from the disagreement count on purpose: that is a
        #                  BTB-shape difference (T5's fill), not a direction-table
        #                  disagreement, and merging them would let a fill
        #                  discrepancy masquerade as the accuracy signal T6 exists
        #                  to read.
        #   `cpred_l1_train_writes` / `cpred_l2_train_writes` — the RULING
        #                  (2026-09-30): the resolve trains BOTH counter tables.
        #   ADR-0050 D5 splits the retired `cpred_lN_update_dropped` into the TWO
        #   resources that actually refuse a training leg, per table:
        #   `cpred_lN_train_law_skipped` — §3.8's one-write-per-cycle LAW refused
        #                  it because the table's claim was already held this pass.
        #                  Measured 0 on `median`'s 1104 eligible events (and 0 on
        #                  `add`/`bge`), because the model emits at most one RESOLVE
        #                  per cycle: the law bites upstream, not at this port. It
        #                  is a STATISTIC if it ever fires (wide resolve is a legal
        #                  future), and separating it is what makes the skid leg
        #                  below mean "under-sizing" rather than "busy".
        #   `cpred_lN_train_skid_full`  — the arrival SKID was not rdy(). A counter
        #                  has no re-attempt (D5's row 3), so an occurrence lost
        #                  here is gone: should-never-fire, asserted in the census.
        #                  `train_buf_overflow_attempts` is the third and separate
        #                  refusal — D3's port buffer, an assert inside the engine.
        #   `cpred_train_pair_skew`   — a resolve that reached ONE table and not
        #                  the other.  The ruling's rationale is that a silently
        #                  stale L1 makes L1/L2 disagree for a reason the model
        #                  introduced, so the skew must be VISIBLE, or the retry
        #                  census T6/T7 exist to read becomes an artifact of the
        #                  training rule.
        #                  ADR-0050 D5 (2026-10-06) RULED: it stays a
        #                  should-never-fire AND it is ATTRIBUTED — the losing
        #                  leg's cause is counted at the same site, so the report
        #                  says which table refused and whether it was the law or
        #                  the skid.  It is no longer "port-only": the claim is
        #                  PER TABLE (R2 made L1 and L2 separate ports, #45), so a
        #                  law skip on one leg against a place on the other is
        #                  reachable, and that pairing is exactly what the
        #                  attribution now distinguishes.
        #                  2A.8c's shadow briefly raised a SECOND reason — the
        #                  filter reaching one leg only — and the 2026-10-03
        #                  ruling closed it by construction: the filter is one
        #                  shared bit, so a filtered event never skews the pair.
        #   `cpred_train_filtered` — ADR-0050 D6 ENABLED (2A.8d): a training EVENT
        #                  whose write the resolve never issued, because D4's
        #                  predict-time bit said the cell was already saturated in
        #                  the direction this resolve agrees with.  It is counted
        #                  HERE, at the site that decides, and not in the table: the
        #                  whole content of the saving is that the table is never
        #                  addressed at all, and §7.1's read-before-write port is
        #                  what an RMW read would cost.
        #                  RULING 2026-10-03: ONE count, not one per table, because
        #                  the row carries ONE bit — the conjunction of both tables
        #                  being saturated in the SAME direction (see §2.1's
        #                  `sat_bitmap` and ADR-0050's amendment to R2).  A leg can
        #                  therefore never be filtered on its own, which is also why
        #                  the pair word has no `_filtered` sibling any more: after
        #                  the merge a skew between the two legs can only be a
        #                  refused port, which is exactly what
        #                  `cpred_train_pair_skew` was always built to mean.
        # All of them are `_next_*` working copies written by `up_process` code
        # (`_do_finalize`, `_do_resolve`) and committed by `up_commit`; none is
        # read by a control decision anywhere — T6 ships the read, the census and
        # the store, and the §3.9 compare that CONSUMES them is the next package.
        s._state_cpred_l2_reads = 0
        s._state_member_disagreements = 0
        s._state_l2_new_members = 0
        s._state_cpred_l1_train_writes = 0
        s._state_cpred_l2_train_writes = 0
        s._state_cpred_train_filtered = 0
        s._state_cpred_l1_train_law_skipped = 0
        s._state_cpred_l1_train_skid_full = 0
        s._state_cpred_l2_train_law_skipped = 0
        s._state_cpred_l2_train_skid_full = 0
        s._state_cpred_train_pair_skew = 0
        s._next_cpred_l2_reads = 0
        s._next_member_disagreements = 0
        s._next_l2_new_members = 0
        s._next_cpred_l1_train_writes = 0
        s._next_cpred_l2_train_writes = 0
        s._next_cpred_train_filtered = 0
        s._next_cpred_l1_train_law_skipped = 0
        s._next_cpred_l1_train_skid_full = 0
        s._next_cpred_l2_train_law_skipped = 0
        s._next_cpred_l2_train_skid_full = 0
        s._next_cpred_train_pair_skew = 0
        # --- 2A.6 T7a: the §3.9 triple compare, censused BY REASON ------------
        # Plan 2A.7 names `retry_count` **by reason (shape / target)**, and §3.9
        # explains why the reasons cannot be merged: "the triple subsumes every
        # trigger" — I-B turns a DIRECTION disagreement into a SHAPE change, so a
        # single "disagreed" bit would hide which of the two stages' laws moved,
        # which is exactly the difference T7b needs when it decides what a re-form
        # has to redo.
        #   `triple_compared` — finalized windows whose triple was evaluated.
        #                  The denominator: `retry_total <= triple_compared <=
        #                  finalize_count`, pinned because a compare that silently
        #                  stopped running would otherwise look like accuracy.
        #   `retry_shape`  — the terminal SLOT or `end_pc` differs, and BOTH stages
        #                  answered.  A new L2 member below the provisional
        #                  terminal and a terminal whose target L2 does not own
        #                  (return/indirect) land here.  It no longer includes "an
        #                  L1 member L2 does not carry": an EMPTY L2 window is an
        #                  ABSTENTION (2A.7e), counted in `l2_abstain_fallback`,
        #                  and it never reaches the compare.
        #   `retry_target` — SAME terminal slot, L2-owned target differs: the one
        #                  non-shape difference §3.9 admits.
        #   `retry_total`  — `retry_shape + retry_target`, exactly (the two reasons
        #                  are exhaustive, and the sum is pinned, not assumed).
        # None of them feeds a control decision: T7a compares and counts; the
        # RETRY that consumes this census is T7b, and a cycle moving at T7a means
        # the compare is already wired to control flow.
        s._state_triple_compared = 0
        s._state_retry_shape = 0
        s._state_retry_target = 0
        s._state_retry_total = 0
        s._next_triple_compared = 0
        s._next_retry_shape = 0
        s._next_retry_target = 0
        s._next_retry_total = 0
        # 2A.7e (2026-10-08): finalize decisions taken WITHOUT a compare, because L2
        # carried no answer for the window. §3.9's authority is an ANSWER, and an
        # empty L2 window is an abstention, so the record's own (stage-1) triple is
        # adopted. The compare identity reads this arm as
        # `triple_compared + l2_abstain_fallback == finalize_count + retry_total`.
        s._state_l2_abstain_fallback = 0
        s._next_l2_abstain_fallback = 0
        # --- 2A.6 T7c: §6.1's named states, and the finalize stall ----------
        #     (`ready` is not a port: it is `predict_ft_accept.rdy()`.  R20 waived
        #     user 2026-10-01 so the bound has one surface instead of two.)
        # §6.1 gives the multi-cycle configuration three states the one-cycle
        # table does not have.  They are DERIVED readings of conditions this block
        # already computes, never a fourth scheduler:
        #   Busy           — an accepted window is still in flight.
        #   FinalizeStall  — pools short OR ftq full: the head window is due and
        #                    `_do_finalize` returned without allocating, emitting,
        #                    dropping or moving the census.
        #   Ready          — neither of the above (the transport is idle).
        # `Retrying` is absent by design: the retry leg is T7b, and naming a state
        # no code can reach is how `dec_bpu_btb_miss` happened.
        # `stall_cycles` (the F-72 forward-progress detector) is a DIFFERENT
        # number and stays untouched; this one is named `finalize_stall_cycles`
        # so the two cannot be confused.
        s._state_finalize_stall_cycles = 0
        s._next_finalize_stall_cycles = 0
        # The per-tid, per-cycle face of the same condition, which is what
        # §6.1's state table is actually read from: `Busy` vs `FinalizeStall` is
        # a statement about THIS cycle, not a cumulative count.
        s._state_finalize_stalled = [0] * cfg.num_threads
        s._next_finalize_stalled = [0] * cfg.num_threads
        # --- 2A.6 T7b B2b: the RETRY leg -------------------------------------
        # §3.9's `RETRY` line and §1.8's `retry` row, both of which existed as prose
        # and a payload table until this package.  One per-tid, ONE-DEEP register:
        # `_do_finalize` sets it, the edge publishes it, and `up_process` clears it at
        # the top of every pass, so it is a pulse that BAC's next `up_tick` reads —
        # exactly the shape `finalize_stalled` above already has, and for the same
        # reason: §4.6's "the retry signal is consumed BEFORE generation" is a
        # statement about which cycle reads it, not about who drives the wire.
        # It carries `window_base` because §1.8's row names the field, and BAC asserts
        # it against its own committed front rather than acting on it: the restore
        # point IS `bacPC` for the OLDEST in-flight window, and if that ever stops
        # being true, §3.9's "retries target the oldest in-flight window only" is what
        # broke and the assert says so in those words.
        s._state_retry_info = [None] * cfg.num_threads
        s._next_retry_info = [None] * cfg.num_threads
        # §3.9's kill set now has TWO causes and they are different events: a squash or
        # resteer voids windows because the path died, a retry voids them because the
        # shape was vetoed. `voided_count` keeps its meaning (both), and the split is
        # what lets the census law say `accept == finalize + void_squash + void_retry +
        # live` instead of collapsing a repair into a discard.
        s._state_void_squash = 0
        s._state_void_retry = 0
        s._next_void_squash = 0
        s._next_void_retry = 0
        # The repair legs the retry issued, counted separately from the capacity fill
        # they share a port with: `retry_fills_bt b` and `retry_fills_cpred` are what
        # make a retry a STATEMENT ABOUT THE FUTURE rather than a re-do of the same
        # cycle, and a run where they read 0 while `retry_total` does not is a run that
        # retries forever.
        s._state_retry_fill_btb = 0
        s._state_retry_fill_cpred = 0
        s._next_retry_fill_btb = 0
        s._next_retry_fill_cpred = 0

        # §7.1's cPred accounting is `1R1W per table, read-first, collisions
        # counted not asserted` — the same law §7 states for the counter table
        # (`cpred_table_ports`).  READ-first needs no claim register: the read
        # consumes `_state_counters` and the train consumes `_next_counters`, and
        # `up_process` runs the finalize BEFORE the resolve, so a same-cycle read
        # and write on one table is exactly what 1R1W buys and never collides.
        # What DOES collide is two TRAINING writes to one table in one pass (the
        # table has one write port, §7 "one batch read + one train write per
        # cycle").  With `numThreads == 1` one resolve per cycle makes that
        # unreachable, and the counters therefore read 0; the claim is what makes
        # them real rather than decorative the day a second resolve arrives in
        # the same pass.  This is the T5 `_l1_fill_claim` pattern extended to the
        # training writes exactly as the ruling's consequence (b) requires.
        # (same-pass claim, cleared at the top of `up_process`, no
        # `_state_*` mirror by design.)
        s._cpred_l1_train_claim = False  # cl_check: allow=R_VAR
        s._cpred_l2_train_claim = False
        # --- 2A.4' T1: the one-deep per-tid finalize skid ----------------
        # §3.9's EMIT line lands here and stays here until T2 gives BAC the
        # consume leg: `l2` OFF never writes it (the finalize block is gated on
        # `cfg_l2_enable`), so the control path sees no new register at all.
        # R17: mirrored exactly in `up_commit`'s reset arm.
        s._state_finalized = [None] * cfg.num_threads
        s._next_finalized = [None] * cfg.num_threads
        s._state_stall_cycles = [0] * cfg.num_threads
        s._next_stall_cycles = [0] * cfg.num_threads
        s._state_finalize_stalled = [0] * cfg.num_threads
        # The detector needs two facts this block does not own: the ROB is
        # empty and no squash is outstanding.  Both arrive as query ports,
        # wired by O3CoreCL (the one component that owns both subtrees) to
        # callee interfaces whose methods read settled `_state_*` -- so the
        # detector sees committed state one tick late, exactly as it did
        # through the former read handle.  Unwired (standalone block
        # tests) the detector stays silent.
        s.rob_inflight_query = CallerIfcCL()
        s.bac_squash_query = CallerIfcCL()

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
        # The FTQ half arrives through the `sq_flush_query` port, wired
        # by BAC's construct (which holds both children) to the FTQ's
        # `get_sq_flush` interface -- the only supported view of the
        # record.  Pairing rule (per tid): consume when BOTH seq cursors
        # advanced -- BAC issues the two halves in one tick, so their
        # records commit in the same edge; the retry path's
        # flush-before-issue skew still pairs because the flush waits
        # unconsumed until its squash lands.  Unwired (standalone block
        # tests) the pairing stays inert.
        s.sq_flush_query = CallerIfcCL()
        # The BPU half of the pair: `_do_squash`'s strictly-younger mask +
        # anchor, one record per squash event (seq).
        s._state_sq_pair_bits = [0] * cfg.num_threads
        s._state_sq_pair_anchor = [-1] * cfg.num_threads
        s._state_sq_pair_seq = [0] * cfg.num_threads
        # Consumption cursors (BPU-owned; the FTQ's seq is read, never written)
        s._state_sq_pair_checked = [0] * cfg.num_threads
        s._state_sq_flush_checked = [0] * cfg.num_threads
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
        s._state_sq_orphan_pending = [0] * cfg.num_threads
        s._next_sq_pair_bits = [0] * cfg.num_threads
        s._next_sq_pair_anchor = [-1] * cfg.num_threads
        s._next_sq_pair_seq = [0] * cfg.num_threads
        s._next_sq_pair_checked = [0] * cfg.num_threads
        s._next_sq_flush_checked = [0] * cfg.num_threads
        s._next_sq_orphan_pending = [0] * cfg.num_threads

        # --- Layer 1 buffers (written ONLY by the callee methods) ---------
        # The `predict` record is `(row_idx, arm_anb, allocated, count,
        # i1_violation)`; the last slot carries THIS predict's §0 I1 verdict so
        # the accumulator increment can live in `up_process` (a callee may not
        # write `_next_*`, R19/R_FV05) without adding a second pending buffer
        # the `_predict_rdy` guard would then have to account for (R20).
        # With the transport ARMED this slot is never written: the accept leg
        # allocates nothing, and `_do_finalize` hands the same tuple back as its
        # return value (`up_process` applies both through
        # `_apply_predict_effects`), so no `@update_once` block writes here.
        s._pending_predict = [None] * cfg.num_threads
        s._pending_tage_req = [None] * cfg.num_threads
        # 6c.3b.2 (D5): a TAGE train the bank buffers refused is HELD here and
        # re-offered before the next resolve; it is never dropped.
        s._state_pending_tage_train = [None] * cfg.num_threads
        s._next_pending_tage_train = [None] * cfg.num_threads
        s._pending_update = [None] * cfg.num_threads
        s._pending_squash = [None] * cfg.num_threads
        # ADR-0048 §1.7: the resolve event, buffered SEPARATELY from
        # `_pending_squash`.  That slot is depth-1 and shared with resteers;
        # resolves arrive at branch rate, so sharing it would make resteer and
        # squash arbitration compete with ordinary training traffic — which is
        # why the resolve is its own event and not a no-squash mode on squash.
        # cl_check: const_func
        def _make_pending_resolve() -> List[Optional[BranchResolve]]:
            """ADR-0048 §1.7: per-thread buffered resolve-event slots."""
            return [None] * cfg.num_threads

        s._pending_resolve = _make_pending_resolve()
        # cl_check: const_func
        def _make_released_rows() -> List[List[int]]:
            """Per-thread held release record (see the ADR-0057 §6
            point-2 block comment at the assignment below).  A plain
            list of ints, not a set: the sole consumer membership-tests
            the taken rows, so duplicates -- possible when a row is
            freed, reallocated and freed again between BAC pulls -- are
            inert."""
            return [[] for _ in range(cfg.num_threads)]

        # ADR-0057 §6 point 2 (2026-11-26): the held record of hist rows
        # FREED since BAC last pulled it, per thread.  A held handoff
        # buffer in `_pending_resolve`'s category with the producer /
        # consumer roles swapped: written ONLY by the two release sites
        # inside up_process (`_catchup_release`, `_do_squash` step 5)
        # and read-and-cleared ONLY by the `released_rows_tid` callee.
        # It is never shadow-loaded or committed — it must be HELD
        # state, not a pulse: BAC's tick may precede this block's pass
        # in the release cycle, and a record BAC has not yet pulled
        # must survive until it does.  BAC invalidates any buffered
        # training anchored to a recorded row (its drain-time
        # reachability check cannot distinguish a freed row from the
        # same slot reallocated, which is the window this closes).
        s._pending_released_rows = _make_released_rows()  # cl_check: allow=R_VAR held handoff buffer — written by the release passes, consumed by one callee (the `_pending_resolve` roles swapped); see the block comment above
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
        # ADR-0050 D1 / #52: one port PER BANK on every addressed leg.  `BTBv2CL`
        # exposes no array-wide `window_req`/`update_req`/`fill_req` any more, and
        # the reason is the guard, not the wiring: a CL `rdy()` takes no argument,
        # so an array-wide guard can only say "SOME bank has room" — and a read
        # accepted on that promise, routed to a bank whose MRU slot is full, loses
        # its promotion with no signal (the §1(a) silent drop).  Asking the routed
        # port answers exactly.  `btb.bank_of(pc)` is the routing: the bank field of
        # the §3.6 set index, so the requester — which is the only party holding the
        # address — picks the port and the port never has to guess.
        # The routing itself is ONE accessor with ONE waiver, not six: `bank_of`
        # is the array's own §3.6 law and a pure read of configuration, so asking
        # it across a component boundary perturbs no state and no schedule — the
        # same class as this file's `committed_window`/`agrees_committed` accessors.
        # Inlining the arithmetic here instead would copy the index law into the
        # consumer, which is how an array and its requester start disagreeing.
        s._cfg_btb_l1_num_banks = cfg.btb_l1_num_banks

        def _bank_of(array, pc):
            """The bank that owns `pc`, asked of the array that holds it.

            L1 and L2 have independent bank counts (ADR-0050 R2), so the same PC
            names a different port in each array and every routing site has to say
            which array it means.
            """
            return array.bank_of(pc)  # cl_check: allow=R26

        s.btb_window_req_caller = [
            CallerIfcCL(Type=None) for _ in range(cfg.btb_l1_num_banks)
        ]
        s.btb_update_req = [
            CallerIfcCL(Type=None) for _ in range(cfg.btb_l1_num_banks)
        ]
        # ADR-0050 D1/R3: the fill leg.  L1's bank owns a window-shaped pending
        # buffer with its own writer, so a fill is ONE call carrying ONE window
        # rather than up to 16 record calls racing an install queue for room.
        # L2 has no fill caller: §3.9 makes L2 the authority, and a port with no
        # caller is a surface that can silently mislead (R29).
        s.btb_fill_req = [
            CallerIfcCL(Type=None) for _ in range(cfg.btb_l1_num_banks)
        ]
        for _b in range(cfg.btb_l1_num_banks):
            s.btb_window_req_caller[_b] //= s.btb.banks[_b].window_req
            s.btb_update_req[_b] //= s.btb.banks[_b].update_req
            s.btb_fill_req[_b] //= s.btb.banks[_b].fill_req
        # Flush stays ONE port: it has no address to route on, so the array is its
        # unit and `BTBv2CL` broadcasts it to every bank.  It is a CALLEE, not a
        # forwarding caller: BAC owns the BPU and is the only block that knows a
        # serialize-after (fence.i / CSR / sfence) squash is landing, so the
        # pulse arrives here and is fanned out below.  The fan-out is L1 AND —
        # when the transport is armed — L2: ADR-0049 requires one flush to clear
        # both arrays, because a stale L2 window re-installs on the next probe.
        #
        # The two aliases are the same shape as the per-bank
        # `btb_window_req_caller` legs above.  They exist so the callee body
        # reaches each array through an interface port rather than calling a
        # child attribute directly (R26), and so both arrays' `flush_req`
        # surfaces stay exposed at this level (R30, which keys on the name).
        s.btb_flush_caller = CallerIfcCL(Type=None)
        s.btb_flush_caller //= s.btb.flush_req
        if cfg.l2_enable:
            s.l2_flush_caller = CallerIfcCL(Type=None)
            s.l2_flush_caller //= s.l2.flush_req

        def _flush_all_arrays(req):
            """Invalidate every bank of L1, and of L2 when it exists."""
            s.btb_flush_caller(req)
            if cfg.l2_enable:
                s.l2_flush_caller(req)

        def _flush_all_arrays_rdy():
            """AND over both arrays' guards (each is itself the AND over banks)."""
            if not s.btb_flush_caller.rdy():
                return False
            if cfg.l2_enable and not s.l2_flush_caller.rdy():
                return False
            return True

        s.btb_flush_req = CalleeIfcCL(
            method=_flush_all_arrays,
            rdy=_flush_all_arrays_rdy,
            Type=None,
        )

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

        def _is_reachable_method(tid, bb_idx) -> bool:
            return s.hist_is_reachable(tid, bb_idx)

        # BAC-facing facade: BAC consumes reachability as a callee of
        # the BPU (its child), not by calling through this caller port.
        s.is_reachable = CalleeIfcCL(
            method=_is_reachable_method, rdy=lambda: True, Type=None
        )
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
        # 2A.6 T7b: the FRONT advance. Separate edge and separate pending buffer:
        # 1.8 names the stage of every port, and R14a gives one buffer one writer.
        s.cpred_advance_front_req = CallerIfcCL(Type=None)
        s.cpred_advance_front_req //= s.cpred.advance_front_req
        # 2A.6 T7b B2b: the two RETRY legs out of this block. `retry_restore` is
        # §3.9's `lookahead views <- front` and `fill_l1_req` is §3.9's
        # `L1 <- L2 fill` on the counter array — ruled 2026-10-07 to be the thing
        # that makes a direction disagreement converge, because the BTB fill cannot
        # touch a counter and every composed retry at shipped L1/L2 capacity IS a
        # direction disagreement (measured: `median --l2 2` unbanked, 495 retries,
        # 0 whole-window BTB misses, `member_disagreements = 693`).
        s.cpred_retry_restore_req = CallerIfcCL(Type=None)
        s.cpred_retry_restore_req //= s.cpred.retry_restore_req
        s.cpred_fill_l1_req = CallerIfcCL(Type=None)
        s.cpred_fill_l1_req //= s.cpred.fill_req
        s.cpred_train_req = CallerIfcCL(Type=None)
        s.cpred_train_req //= s.cpred.train_req
        s.cpred_set_ghr_req = CallerIfcCL(Type=None)
        s.cpred_set_ghr_req //= s.cpred.set_ghr_req
        s.cpred_squash_to_req = CallerIfcCL(Type=None)
        s.cpred_squash_to_req //= s.cpred.squash_to_req
        s.cpred_chkpt_alloc = CallerIfcCL(Type=None)
        s.cpred_chkpt_alloc //= s.cpred.chkpt_alloc
        # TAGE-6c.3a: finalize completes the TAGE checkpoint entry it allocated.
        s.cpred_chkpt_write = CallerIfcCL(Type=None)
        s.cpred_chkpt_write //= s.cpred.chkpt_write
        # The map reader shared by the TAGE's train/squash and its ports.
        s.cpred_chkpt_payload = CallerIfcCL(Type=None)
        s.cpred_chkpt_payload //= s.cpred.chkpt_payload_at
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

            The `sat_bitmap` field is ADR-0050 D4, merged per the 2026-10-03
            ruling: ONE saturation bit per member, set only when BOTH provider
            tables hold a cell already saturated in the SAME direction — the
            direction this row's prediction takes.  Same writer as `ft_bitmap`
            (the BB's ending FT, §3.1 step 6), same 16-bit absolute-slot key,
            same row lifetime — which is what invariant I-A ("one
            member-bearing FT per BB") buys.
            """
            return ANBRow(valid=True, tid=tid)

        # cl_check: const_func
        def _make_ckpt_req(ghr):
            return CPredChkptAllocReq(ghr=ghr)

        # cl_check: const_func
        def _make_batch_req(keys, count, window_keys=None, window_count=0):
            """ADR-0050 R10: `window_keys` carries the window's PORT occupancy; the
            answered keys stay the member list. Both are pre-allocated to the
            structural maximum (R24), and `window_count = 0` reverts to the
            member-counted access R6/R8/R9 measured."""
            return CPredBatchLookupReq(
                keys=keys,
                count=count,
                window_keys=list(window_keys) if window_keys else [],
                window_count=window_count,
            )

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
            """The row at `idx` (§2.1).  Reads committed plus
            same-cycle-pending data through the SM's own visibility
            rule; a never-written slot reads as the entry factory's
            invalid row (`valid` False)."""
            return s.hist_get_by_index(idx)

        def _member_ft_off(row, pc, inst_size):
            """§3.4-2 / I-D: `ft_off = (key - row.ft_wbase) >> 1`, guarded to 0 when
            `align_down(key, FT_SIZE) != row.ft_wbase`, `key` being §0.2(1)'s address.

            ADR-0051 moves this from `pc` to the KEY, and the reason is not tidiness:
            `ft_bitmap`'s bit position IS the key slot, so a start-derived `ft_off`
            reads the bit of the slot BELOW every 32-bit member — which makes
            membership (the commit-train mode and D6's `sat_bitmap` sample) answer for
            the wrong branch, silently.

            The guard is the I-D invariant: a branch whose BB has no members in its
            window keeps its bits in another row (k_cnt = 0).  For the member that
            straddles into this window the START's window differs from the row's, so
            the old form returned 0 and was right only because such a branch is its
            BB's only member (§0.2(8)) — agreement by discarding the index, not by
            computing it.  Keying the guard makes the agreement structural.
            """
            key = last2byte_key(pc, inst_size)
            if (key - (key % s._cfg_ft_size)) != row.ft_wbase:
                return 0
            return (key - row.ft_wbase) >> 1

        def _is_member(row, ft_off):
            """`row.ft_bitmap[ft_off]` — membership DERIVED, never signalled
            (§1.3 F-3, plan D5)."""
            if ft_off < 0 or ft_off >= s._cfg_ft_max_branches:
                return False
            return ((row.ft_bitmap >> ft_off) & 1) == 1

        def _btb_resident(row, pc, inst_size):
            """§3.5 condition 5b: was `pc`'s branch a BTB-RESIDENT member of the
            ending FT described by `row`?

            **Keyed, like the bitmap it reads** (ADR-0051, found by the
            2026-10-09 inbound-conversion audit). `ft_bitmap`'s bit position is the
            KEY slot (§0.2(1)), so testing a START address reads the bit of the slot
            BELOW every 32-bit branch — which answers 5b for a different branch than
            the resolve is asking about. The two directions are not equally bad: a
            false "resident" suppresses an install that was needed, and a suppressed
            install is a missing BTB entry that no later agreement test can restore.

            The window test comes FIRST and is not optional: `_member_ft_off` clamps
            an out-of-window address to offset 0, which would read a DIFFERENT
            branch's bit 0 as a false "resident" — and after the keying that clamp
            must be applied to the KEY, because a branch that straddles into this
            window is resident here while its start is in the previous window.
            Derived, never signalled (§1.3 F-3).
            """
            key = last2byte_key(pc, inst_size)
            if (key - (key % s._cfg_ft_size)) != row.ft_wbase:
                return False
            return _is_member(row, (key - row.ft_wbase) >> 1)

        # cl_check: const_func
        def _make_train_req(key, taken, ckpt_idx):
            return CPredTrainReqV2(key=key, taken=taken, ckpt_idx=ckpt_idx)

        # cl_check: const_func
        def _kcnt_of(row, pc, inst_size):
            """§0/§3.4-2: `k_cnt`, DERIVED — no `k_cnt` field exists anywhere.

            ```
            key    = last2byte_key(pc, inst_size)  # BAC §0.2(1), ADR-0051
            ft_off = (key - row.ft_wbase) >> 1     # I-D guard: 0 when the
            k_cnt  = popcount(row.ft_bitmap[0:ft_off])   windows differ
            ```
            """
            ft_off = _member_ft_off(row, pc, inst_size)
            k = 0
            for i in range(s._cfg_ft_max_branches):
                if i < ft_off and ((row.ft_bitmap >> i) & 1):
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

        def _row_target_of(rec, wbase):
            """The record's own BTB target (stored; the slot is §0.2(1)'s key)."""
            return int(rec.target)

        # ==================================================================
        # Layer 1 — CalleeIfcCL methods.  They write `pending_*` ONLY.
        # ==================================================================

        def _btb_window(req):
            """§1.2: forward the window read to BTB_v2 — through the owning bank.

            `rdy()` is the BTB's (its depth-1 MRU slot), and the response is
            the BTB's — the BPU adds no behaviour and no state on this path.

            The forwarding is ROUTED: `btb.bank_of(req.start_pc)` names the port
            (the bank field of §3.6's set index), and the assert below is the whole
            point of #52.  The array-wide port used to answer "SOME bank has a free
            MRU slot", so a read whose own bank was busy was accepted and its
            promotion dropped with no trace — the §1(a) silent drop.  Per-bank ports
            make the guard exact, and this makes a call the guard did not cover a
            named failure instead of a lost update: `btb_window_req.rdy()` below is
            the AND over the banks, so any call that asked it finds the routed bank
            free.  That AND is exact while one window read is issued per cycle
            (maxFTPerCycle is 1, §1.8) and coarser than the per-bank truth beyond
            it; the day more than one read is issued per cycle, the bank index moves
            out onto this port's own surface instead of staying hidden behind it.

            §1.5 `btb_window_hit`: this forwarding method is the ONE choke
            point every window read passes through exactly once (BAC issues
            one read per FT through it; the BTB's MRU buffering defers only
            the LRU PROMOTION inside `_window_req`, never the response, so a
            second call is a second read).  The verdict is buffered into the
            pending COUNT here and paid into the accumulator by `up_process`
            — a callee may not write `_next_*` (R19/R_FV05), the same split
            `predict_ft` uses for its I1 verdict.
            """
            bank = s._bank_of(s.btb, req.start_pc)
            assert s.btb_window_req_caller[bank].rdy(), (
                "BPredUnitV2CL §1.2/ADR-0050 D1: a window read was forwarded to "
                f"bank {bank} for 0x{req.start_pc:x} while that bank's MRU slot "
                "was taken — the silent drop per-bank ports exist to remove. "
                "`btb_window_req.rdy()` is the AND over banks, so a caller that "
                "asked it cannot reach here."
            )
            resp = s.btb_window_req_caller[bank](req)
            if resp is not None and resp.count > 0:
                s._pending_btb_window_hit = s._pending_btb_window_hit + 1
            return resp

        def _l2_probe(req):
            """2A.4' T5 point 1: the L2 probe, issued AT ACCEPT with L1's own key.

            §1.8's message row is normative and its two halves are both load
            - bearing: "`btb_window_req` (L1) / L2 probe | **same window key,
            same cycle**".  Same cycle: BAC issues the L1 window read and
            `predict_ft` in one tick, and this call sits inside `predict_ft`, so
            the two reads are the same cycle by construction — which is also why
            the probe is taken from `req.window_base` (the key the L1 read was
            issued with) rather than from anything this stage recomputes.  Same
            key: the response carries `window_base` back, and the T5 pins compare
            the two.  Same key does NOT mean same port: the probe is routed by
            `s._bank_of(s.l2, pc)` in L2's OWN numbering, whose bank count is its
            own knob (ADR-0050 R2), so a window can sit in bank 1 of L1 and bank 3
            of L2 and the two reads are two different interfaces.

            **There is deliberately no `if l1_hit: skip_l2` shortcut here, and
            adding one is a spec violation, not an optimisation.**  §1.8 states
            the rule and its reason together — "an L1 hit does **not** cancel the
            L2 probe: discarding the L2 response would break `L1 ⊆ L2`" — because
            the L2's answer is what §3.9's fill decision consumes and what keeps
            the two arrays' bookkeeping reconcilable.  A hit-skipping probe would
            silently make `l2_reads` a function of L1's hit rate.

            The response is STORED, not compared: point 2 of T5 keeps it in the
            in-flight record for finalize, and this package neither compares it
            against the provisional triple nor retries on disagreement (that is
            T6's `front` registers and §3.9's `RETRY` line).  Nothing in this
            method reads it except the two census verdicts below.

            A `CalleeIfcCL` may write `_pending_*` and never `_next_*`
            (R19/R_FV05), so both verdicts are buffered counts, paid into the
            accumulators by `up_process` — the same split `_btb_window` uses for
            §1.5's `btb_window_hit`.
            """
            resp = s.l2_window_req_caller[s._bank_of(s.l2, req.window_base)](
                BTBWindowReq(start_pc=req.window_base, tid=req.tid)
            )
            s._pending_l2_reads = s._pending_l2_reads + 1
            if resp is not None and resp.count > 0:
                s._pending_l2_hits = s._pending_l2_hits + 1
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

        def _tage_accept_admissible(tid):
            """TAGE-6c.4: can this pass's accept enter the shared pipeline?

            The accept is issued after the finalize, so a full pipe is still
            admissible when that finalize will consume the held result: the
            eldest window must be due (`age + 1 >= bound`) and the finalize
            must not stall on the terms it will test this pass (`ftq_full` and
            entry coverage).  Otherwise the accept would find
            `window_accept.rdy()` low and the ring would hold a window whose
            result the pipeline cannot deliver at its own finalize.
            """
            if s.cpred_l2_window_accept.rdy():
                return True
            if s._state_inflight_occupancy[tid] == 0:
                return False
            head = s._state_inflight_head[tid]
            due = (
                s._state_inflight_age[tid][head] + 1
                >= s._cfg_inflight_bound
            )
            stall = s._pending_ftq_full[tid] or (not _can_cover_entry())
            return due and not stall

        def _inflight_at_bound(tid):
            """2A.4' T1/§8, widened by T3a: is the in-flight bound reached?

            ADR-0049 §8: `in_flight <= predict_latency x maxFTPerCycle`, and
            with `maxFTPerCycle = 1` (S18) "latency, bound and skid depth are
            ONE configuration".  T3a's accept-side storage is that deep: a ring
            of `_cfg_inflight_bound` slots per tid, so the refusal reads the
            OCCUPANCY instead of testing one latch for `is not None`.

            The view is the same PENDING-INCLUSIVE one `_can_cover_entry()`
            already uses for `hist_is_full`/`chkpt_alloc.rdy`: the committed
            occupancy PLUS the windows this cycle's callee has already accepted
            into `_pending_inflight[tid]`.  That is what makes a refusal at
            accept sound even though the marks are paid later in the cycle by
            `up_process` — and it is why accepting up to the bound in one cycle
            cannot over-accept: the (bound+1)-th call sees `bound` and refuses
            side-effect free, whatever the ordering of the promotion.
            """
            occ = (
                s._state_inflight_occupancy[tid]
                + s._pending_inflight_count[tid]
            )
            if occ < s._cfg_inflight_bound:
                return False
            if s._cfg_cpred_l2_is_tage and occ == s._cfg_inflight_bound:
                # 6c.2b: the TAGE's stage-3 result is held one cycle before
                # the age-bound finalize consumes it, so the last window is
                # admissible only on the cycle the eldest is due.  Three
                # stages plus the finalize cycle is the effective capacity;
                # the bound itself stays `predict_latency`.
                head = s._state_inflight_head[tid]
                if s._state_inflight_occupancy[tid] == 0:
                    return False
                return (
                    s._state_inflight_age[tid][head] + 1
                    < s._cfg_inflight_bound
                )
            return True

        # cl_check: const_func
        def _make_inflight_record(
            in_flight_id=0,
            window_base=0,
            tag_image=0,
            ghr_seq=0,
            ghr_n=0,
            terminal_idx=0,
            terminal_slot=0,
            end_pc=0,
            pred_target=0,
            count=0,
            bmap=0,
            ras_ck=0,
            ind_ck=0,
            start_pc=0,
            is_branch=False,
            l1_slot_dir=0,
            l1_sat_dir=0,
            l2_resp=None,
        ) -> InflightRecord:
            """2A.4' T3a: build one in-flight record (R32: the pushes
            in `_predict_ft` construct through this factory, never
            directly)."""
            return InflightRecord(
                in_flight_id=in_flight_id,
                window_base=window_base,
                tag_image=tag_image,
                ghr_seq=ghr_seq,
                ghr_n=ghr_n,
                terminal_idx=terminal_idx,
                terminal_slot=terminal_slot,
                end_pc=end_pc,
                pred_target=pred_target,
                count=count,
                bmap=bmap,
                ras_ck=ras_ck,
                ind_ck=ind_ck,
                start_pc=start_pc,
                is_branch=is_branch,
                l1_slot_dir=l1_slot_dir,
                l1_sat_dir=l1_sat_dir,
                l2_resp=l2_resp,
            )

        def _push_inflight(tid, record):
            """2A.4' T3a: the callee's half of the ring — park the accepted
            window in the next pending slot.

            A `CalleeIfcCL` may write `_pending_*` and never `_next_*`
            (R19/R_FV05), so the accept leg cannot touch the ring registers; it
            fills this cycle's pending buffer and `up_process` promotes it.  The
            buffer is fixed-size (`_cfg_inflight_bound` slots) and the slot is
            chosen by the count, so an over-cap accept is impossible: the bound
            check in `_inflight_at_bound` is what refuses it before any lookup
            or push, and the index below can therefore never run off the array.
            """
            idx = s._pending_inflight_count[tid]
            assert idx < s._cfg_inflight_bound, (
                "BPredUnitV2CL §8: accept pushed past the in-flight ring "
                f"depth ({s._cfg_inflight_bound}) for tid {tid}"
            )
            s._pending_inflight[tid][idx] = record
            s._pending_inflight_count[tid] = idx + 1
            s._pending_accept[tid] = s._pending_accept[tid] + 1

        def _spend_alloc_pair(tid, tag_image):
            """The ONE site that spends `hist_alloc`+`chkpt_alloc`.

            `_do_finalize` is the only caller that needs no stage check: under
            the transport the pair IS finalize's, so a spend from here is by
            definition not provisional.  Every other caller goes through the
            guarded entry below, which is why the tripwire can live there
            without a second context writing the census buffer (R_VAR).
            """
            row_idx = s.hist_alloc(tid, _make_row(tid))
            ckpt_idx = s.cpred_chkpt_alloc(_make_ckpt_req(tag_image))
            return row_idx, ckpt_idx

        def _alloc_pair(tid, tag_image, stage):
            """§3.1 entry: the GUARDED allocation pair, for every non-finalize caller.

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
            return _spend_alloc_pair(tid, tag_image)

        # cl_check: const_func
        def _end_pc_of(req, terminal_idx):
            """§1.8: the FT's exclusive end PC, the second element of the
            provisional triple.

            BAC's rule (BAC v2 §3.3) restated here because the triple is
            formed at stage 1 and finalize may not re-derive it: a taken
            terminal ends the FT at its OWN end, any other FT ends at the
            window edge.

            BAC §0.2(2) makes the terminal end `key + 2` — ONE expression for a
            16-bit and a 32-bit branch, because the slot names the branch's LAST
            2 bytes.  So no byte count is formed here and the end cannot disagree
            with the key that indexes the counter and the record.
            """
            if terminal_idx >= 0:
                rec = req.records[terminal_idx]
                return req.window_base + MIN_INST_SIZE * (rec.offset + 1)
            return req.window_base + FT_SIZE

        # cl_check: const_func
        def _slot_dir_of(req, taken_mask, count):
            """2A.4' T6: the provisional per-member DIRECTION vector, keyed by
            ABSOLUTE WINDOW SLOT rather than by record index.

            The accept stage's `taken_mask` (§3.1 step 2) is indexed by the
            record LIST position; the L2 stage's member list comes from a
            DIFFERENT array read and therefore has a different list position for
            the same branch.  A disagreement census that compared list indices
            would be comparing whichever record happened to be k-th in each
            array, so the vector is re-keyed onto `rec.offset` — the one
            identifier two arrays agree on (§1.2/BAC §0.2(1): "key = wbase + 2*offset", the
            same key the BTB's own records are stored under, and the same slot
            field `bmap` uses).

            This is the PROVISIONAL answer, stored verbatim at accept: it is not
            re-derived at finalize by a second read of the L1 counter table,
            because §7.1's direction path would then have a third claimant on
            L1's read port and the comparison would measure a history difference
            instead of a counter-table difference.
            """
            slot_dir = 0
            for i in range(s._cfg_ft_max_branches):
                if i < count and ((taken_mask >> i) & 1):
                    slot_dir = slot_dir | (1 << req.records[i].offset)
            return slot_dir

        # cl_check: const_func
        def _demote_if_targetless(slot, end_pc, target, owned, edge_pc):
            """step 4b's PREDICTION-RECORD LAW, restated for the L2 triple.

            `{terminal >= 0, target = NO_PRED_TARGET}` is not a prediction on
            EITHER stage: it says "this FT leaves its window" and names no
            address.  The accept leg demotes such a terminal to not-taken, and
            `_end_pc_of` is then evaluated on the demoted value — so a targetless
            provisional triple is `(-1, window_edge, NO_PRED_TARGET)`.  An L2
            triple that skips the same rule censuses the DEMOTE as a
            disagreement, and measurement is what found it: all three
            `retry_shape` events on `rv64ui-p-jalr` were records whose target
            reads back 0 (the null pool slot a metadata-only record holds),
            IDENTICAL in L1 and L2, demoted on one side only.

            `edge_pc` is the caller's `wbase + FT_SIZE`, which the demoted
            triple's `end_pc` becomes.
            """
            if owned and target == NO_PRED_TARGET:
                return -1, edge_pc, NO_PRED_TARGET, True
            return slot, end_pc, target, owned

        # cl_check: const_func
        def _terminal_slot_of(req, terminal_idx):
            """2A.6 T7a: the provisional terminal's ABSOLUTE WINDOW SLOT.

            §3.9's triple names `terminal_idx`, which is an index into the
            member LIST — and the two stages read two different arrays, so their
            lists differ in length and content.  The one identifier both agree on
            is `rec.offset` (T6's `_slot_dir_of` re-keys onto it for exactly this
            reason), so the compare is done in slot space and this is where the
            re-key happens: at accept, where the index still names the list it
            came from.
            """
            if terminal_idx < 0 or terminal_idx >= req.count:
                return -1
            return int(req.records[terminal_idx].offset)

        # cl_check: const_func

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

        # BT3-A: the §3.1 derivation below is shared by the two leg
        # ports of the BT3-A split (`predict_ft` dark /
        # `predict_ft_accept` armed -- the wrappers after this body).
        # It returns the triple (armed, predict_args,
        # provisional_args): the flag -- `cfg_l2_enable`, read inside
        # the derivation -- selects the leg, the selected element
        # carries that leg's factory arguments, and the other element
        # carries inert defaults (never consumed: the other leg's
        # wrapper raises first).  No element is Optional, so the
        # intermediate crosses the helper boundary in one shape.
        # Each wrapper builds its own leg's response through its own
        # factory.  The two spec responses stay distinct (§1.1 vs
        # §1.8); only the derivation is shared.
        def _derive_predict_ft(req):
            """§3.1 `predict_ft` — one call per FT, INCLUDING `count == 0`.

            Returns the response SYNCHRONOUSLY; the register effects
            (`cur_bb_idx`, ANB) are applied by `up_process` this same tick
            (§4.1 "state applied at this pass's update").

            2A.4' T1 (ruling A) splits this method into the two stages ONLY
            when `cfg_l2_enable`.  With the transport DARK the body below is
            the one-cycle path, byte-for-byte unchanged: it still allocates at
            the entry and returns `bb_idx` synchronously.  With it ARMED this
            method is the ACCEPT leg: the window's SHAPE (the provisional
            triple, the member bitmap, the RAS/iPred checkpoint indices, the
            emit payload) is derived here and travels in the record, and it
            allocates NOTHING.  T3b ruling 1 moves the rest of the entry's
            ledger — the allocation verdict, the row index, the ANB mark and the
            I1 check — to `_do_finalize`: they are reads of `ANB`/`cur_bb_idx`,
            and at `bound > 1` this call happens before the window ahead of it
            has spent those registers.  It answers with `BPUProvisionalResp` (no
            `bb_idx`, no slot fields, `hist_full` never set) and hands the window
            to the in-flight ring, which `up_process` promotes out of
            `_pending_inflight[tid]` and `_do_finalize` later drains.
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
            # window.  `h0_image` is the tag image stage 1 snapshots so finalize
            # can spend the checkpoint WITHOUT re-reading the live register
            # (S3, §3.9 "allocate ... FROM w.tag_image").
            #
            # 2A.4' T3b RULING 1: there is NO accept-time `needs_alloc`, `row_idx`
            # or `arm_anb` any more.  §3.1's entry verdict is a property of the
            # FINALIZE cycle, not of this call: at `bound > 1` the window accepted
            # here is still `bound - 1` cycles from its finalize, so ANB and
            # `cur_bb_idx` read now describe the state BEFORE this window's
            # elders have spent it, and carrying the reading in the record makes
            # finalize rewind `cur_bb_idx` to a row its predecessor already
            # released.  The verdict keeps its substance and moves its stage
            # (§3.9 "the row is created at the BB's FIRST finalize ... a later
            # window of the same BB reuses `front_cur_bb_idx` unchanged"); only
            # the IMAGE still travels, and it travels for EVERY window because
            # which one of them allocates is finalize's answer.
            h0_image = None
            # This call is the cycle's predict: an ACCEPTED one clears the
            # refusal pulse (the pulse means "the predict of THIS cycle was
            # refused", which is what ruling 6's conjunct says).
            s._pending_predict_refused[tid] = False

            if l2 and _inflight_at_bound(tid):
                # 2A.6 consolidation: this site used to be the bound's THIRD live
                # description — `predict_ft_accept.rdy()` tested it, this callee refused
                # it, and a separate §1.8 `ready` port reported it.  Three
                # descriptions of one law is how three drift, and a refusal is a
                # *tolerant* path: it let a caller that never consulted the level
                # keep running with the violation hidden in a census.  `ready` IS
                # `predict_ft_accept.rdy()` now (R20 waived: the guard may state more
                # the pending buffer's occupancy — §1.8's row and the port's own
                # availability are the same question), so a call that arrives here
                # at the bound is a protocol violation and R15 makes that a raise
                # rather than a fallback.
                #
                # What is NOT changed is the side-effect-free posture: this is the
                # first thing the callee does, so a violation still costs no lookup,
                # no push, no RAS/iPred touch and no allocation — the ring is left
                # exactly as the caller found it, which is what the pins below
                # re-derived to assert.
                #
                # A known cost of the fold, stated rather than hidden: `rdy()` takes
                # no arguments, so it is the ANY-tid reduction of `_ready_now(tid)`
                # and closes for every thread when ONE fills its ring.  At
                # `numThreads == 1` that is the same statement; a second thread
                # makes it coarser than the per-thread level §1.8's row describes,
                # and the fold is what R20's waiver buys.
                raise RuntimeError(
                    "BPredUnitV2CL §1.8/§8: `predict_ft_accept` called for tid "
                    f"{tid} while `predict_ft_accept.rdy()` is False — the in-flight "
                    f"ring is already at its bound "
                    f"({s._cfg_inflight_bound} = predict_latency x "
                    "maxFTPerCycle, ADR-0049 §8/S18).  §1.8's `ready` IS this "
                    "port's guard: the caller holds on `predict_ft_accept.rdy()` "
                    "instead of issuing and expecting a refusal — §3.9 retired "
                    "the predict reject in this configuration, so a refusal here "
                    "has nothing to mean.  Nothing was allocated or pushed."
                )

            if l2:
                # 2A.4' T3b RULING 1: the image is snapshotted for EVERY window
                # this call accepts, not only for the ones that look like a BB
                # entry from here.  Which window allocates is finalize's answer
                # now, and S3 forbids re-reading the live register there, so the
                # one value stage 1 still owns is its own H0 — read BEFORE step
                # 5's pushes, exactly where the entry-only capture read it.
                h0_image = s.cpred_curr_ghr(tid)

            if s._next_ANB[tid]:
                # --- entry (ANB) -----------------------------------------
                if not _can_cover_entry() and not l2:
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
                    # 2A.6 T7c: this leg is now the ONE-CYCLE configuration's
                    # only reject.  Under `cfg_l2_enable` §3.9 retires it, and
                    # what replaces it is not a different refusal site — it is
                    # the ABSENCE of one: the window is accepted, and the
                    # finalize stall (`if pools_short or ftq_full: STALL`,
                    # T3b) holds it at the ring head, where it touches no
                    # committed state at all.  That is §3.9's stated reason the
                    # anchor-chain hazard this reject was written against
                    # "cannot arise" in the transport: a hazard that needs an
                    # emitted FT cannot be reached by a window that emits
                    # nothing.  `predict_refused` therefore stops meaning
                    # "pools short" when armed — the forward-progress detector
                    # reads `finalize_stalled` for that, which is why T7c
                    # ships the retire and the detector term together.
                    s._pending_predict_refused[tid] = True
                    return (
                        False,
                        (
                            False,
                            True,
                            s._next_cur_bb_idx[tid],
                            0,
                            -1,
                            NO_PRED_TARGET,
                        ),
                        (False, False, -1, 0, NO_PRED_TARGET),
                    )
                # 2A.4' T3b RULING 1: with the transport ARMED this entry block
                # contributes the side-effect-free refusal and NOTHING else.  The
                # allocation, the row index and ANB are §3.1's verdict on the
                # FINALIZE cycle — reading them here was what let a younger
                # window carry an index its elder had not spent yet.  The
                # refusal's own ANB read is left in place as a conservative
                # early-out (§3.9 makes the authoritative guard the finalize
                # stall, and a refused accept costs a retry, never a window).
                if not l2:
                    h0_image = s.cpred_curr_ghr(tid)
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
                    alloc_row.ckpt_idx = ckpt_idx
                    allocated = 1
                    # 2A.4' T3a: with the transport DARK this slot is a CENSUS
                    # MARK only — there is no finalize stage to promote it and
                    # no bound to count it against (`_cfg_inflight_bound` is 1
                    # here), so it is written directly into slot 0 and
                    # `up_process` drops it, exactly as before the ring existed.
                    # 2A.6 #33: `accept_count` / `finalize_count` are NOT marked
                    # here any more — they moved to the single post-refusal site
                    # above, which is what makes the dark unit equal the armed one
                    # and covers a branch-less accepted predict. The ring slot
                    # stays, because it is this allocation's own record.
                    s._pending_inflight[tid][0] = _make_inflight_record(
                        in_flight_id=tid,
                        window_base=req.window_base,
                        tag_image=h0_image,
                    )
                # 2A.4' T3b RULING 1: with the transport ARMED this entry block
                # contributes the side-effect-free refusal and NOTHING else.  The
                # allocation, the row index and ANB are §3.1's verdict on the
                # FINALIZE cycle — reading them here was what let a younger window
                # carry an index its elder had not spent yet.  The refusal's own
                # ANB read stays as a conservative early-out: §3.9 makes the
                # finalize stall the authoritative guard, and a refused accept
                # costs a retry, never a window.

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
            #
            # 2A.4' T3b RULING 1: with the transport armed there is NO row for
            # this window yet — BAC §4.6 rule 2 ("BAC holds no row concept for a
            # window in flight") is the same law from the consumer's side — so
            # the instrument moves to `_do_finalize`, which is the first cycle
            # that has a row to compare against (ADR-0049 §5: "left at the old
            # point it fires on every provisional lookup").
            if not l2 and row_idx >= 0:
                i1_row = _row_at(row_idx)
                if i1_row is not None and i1_row.valid:
                    i1_h0 = s.cpred_chkpt_ghr(tid, i1_row.ckpt_idx)
                    if i1_h0 != s.cpred_curr_ghr(tid):
                        i1_violation = 1

            count = req.count

            # --- 2A.4' T5 point 1/2: the L2 probe and the answer it carries ---
            # Issued HERE, after every refusal early-out above and before any
            # window work, so exactly the windows that are really accepted are
            # probed and no refused call spends an L2 read.  The response is not
            # consulted by this stage at all: point 2 stores it in the record for
            # FINALIZE to consume, and this package compares nothing.
            l2_resp = None
            if l2:
                l2_resp = _l2_probe(req)


            # 2A.6 #33: in the ONE-CYCLE configuration this is the single site
            # that marks an accepted predict, and it sits exactly where the L2
            # probe sits for the armed one — after every refusal early-out, before
            # any window work. It used to be marked at the ANB allocation below,
            # which made `accept_count` mean "cycles in which a row was allocated"
            # here (`_pending_accept[tid] = 1`, a flag, not a count) while armed it
            # meant "windows pushed into the ring" — one name, two units. The
            # magnitude on `rv64ui-p-add`: 66 marked against 1028 accepted, because
            # only a BB's ENTRY allocates and every CONTINUATION window inside a
            # live BB was invisible; and two allocations in one cycle collapsed into
            # one. Both legs move together because in the one-cycle path accept and
            # finalize are the same cycle (§1.8), which is what `accept == finalize`
            # in the census is really testing — now as agreement between two marks,
            # not as one site writing both names.
            if not l2:
                s._pending_accept[tid] = s._pending_accept[tid] + 1
                s._pending_finalize[tid] = s._pending_finalize[tid] + 1

            if count == 0:
                # §3.1 note: a branch-less FT returns `cur_bb_idx`, writes no
                # bitmap and arms no ANB (the BB continues).
                if l2 and s._cfg_cpred_l2_is_tage:
                    # 6c.4: a branch-less window is still a WINDOW and still
                    # owes the TAGE a read; its path advance is empty (no
                    # records), so the truncation law has nothing to cut.
                    wkeys = [0] * s._cfg_ft_max_branches
                    for i in range(s._cfg_ft_max_branches):
                        wkeys[i] = req.window_base + MIN_INST_SIZE * i
                    s._pending_tage_req[tid] = (wkeys, [])
                if l2:
                    # 2A.4' T1: a branch-less window is still a WINDOW — it is
                    # accepted, and what it owes finalize is whatever §3.1's entry
                    # verdict says THEN (no row write: a branch-less FT is never
                    # an ending FT, §3.1).  The provisional triple is the
                    # no-terminal one: `terminal_idx = -1`, the window edge, the
                    # A-3 sentinel target.  T3a: it is PARKED IN THE RING through
                    # the callee's own push helper.  T3b RULING 1: the record
                    # carries NO row index, NO entry verdict and NO ANB mark —
                    # finalize derives all three (§3.1's rule, one stage later).
                    _push_inflight(
                        tid,
                        _make_inflight_record(
                            in_flight_id=tid,
                            window_base=req.window_base,
                            tag_image=h0_image,
                            # 2A.6 T7b: a branch-less window pushes nothing, so the
                            # carried sequence is EMPTY -- 0 bits, not an absent
                            # field, so finalize's walk needs no special case.
                            ghr_seq=0,
                            ghr_n=0,
                            terminal_idx=-1,
                            # 2A.6 T7a: no terminal, so no slot (§3.9's compare
                            # reads this, not `terminal_idx`, because the L2's
                            # member list has different indices).
                            terminal_slot=-1,
                            end_pc=req.window_base + FT_SIZE,
                            pred_target=NO_PRED_TARGET,
                            count=0,
                            bmap=0,
                            ras_ck=NO_CKPT,
                            ind_ck=NO_CKPT,
                            start_pc=req.start_pc,
                            is_branch=False,
                            # 2A.4' T6: a branch-less window has no provisional
                            # direction for any slot — there is nothing to vet
                            # against, so an L2 member here is a NEW member
                            # (`l2_new_members`), never a disagreement.
                            l1_slot_dir=0,
                            # 2A.8c: likewise no saturation snapshot — no member
                            # was read, so no member can be saturated.
                            l1_sat_dir=0,
                            # 2A.4' T5 point 2: the L2 answer for this window,
                            # carried verbatim to finalize. NOTHING compares it
                            # to the provisional triple in this package — no
                            # retry, no second lookup; finalize uses it only for
                            # §3.9's `L2_hit and L1_miss → L1 ← L2 fill` line.
                            l2_resp=l2_resp,
                        ),
                    )
                    return (
                        True,
                        (False, False, -1, 0, -1, NO_PRED_TARGET),
                        (
                            True,
                            True,
                            -1,
                            req.window_base + FT_SIZE,
                            NO_PRED_TARGET,
                        ),
                    )
                s._pending_predict[tid] = (
                    row_idx,
                    arm_anb,
                    allocated,
                    0,
                    i1_violation,
                )
                return (
                    False,
                    (True, False, row_idx, 0, -1, NO_PRED_TARGET),
                    (False, False, -1, 0, NO_PRED_TARGET),
                )

            # --- step 1: the keys are the slot addresses (BAC §0.2(1)) ------
            # Neither the pc nor the key is a record field: the slot IS the key.
            keys = [0] * s._cfg_ft_max_branches
            classes = [0] * s._cfg_ft_max_branches
            for i in range(s._cfg_ft_max_branches):
                if i < count:
                    rec = req.records[i]
                    keys[i] = req.window_base + MIN_INST_SIZE * rec.offset
                    classes[i] = _slot_type(rec)

            # --- step 2: ONE batch lookup at H0 (I1) ---------------------
            # ADR-0050 R10: the counter read is the WINDOW, not the member list.
            # The BTB and cPred are read in parallel, so which slots hold branches
            # is not known when the read is issued; the hardware reads every
            # 2-byte slot in the range and selects afterwards. `wkeys` carries that
            # occupancy.  ADR-0051 is what makes this complete rather than nearly:
            # a member's key IS its slot address, so every member of the FT is one
            # of the 16 granules the window read fetches — there is no 17th cell,
            # no exception and no per-member access to charge.  (Before the ruling
            # this comment claimed the same thing while records were placed by
            # START, and the claim was false for a 32-bit branch in slot 15: that
            # is #81.)
            taken_mask = 0
            sat_mask = 0
            wkeys = [0] * s._cfg_ft_max_branches
            wslots = s._cfg_slot_count
            for i in range(s._cfg_ft_max_branches):
                if i < wslots:
                    wkeys[i] = req.window_base + MIN_INST_SIZE * i
            lk = s.cpred_batch_lookup_req(
                _make_batch_req(keys, count, wkeys, wslots)
            )
            if lk is not None:
                taken_mask = int(lk.taken_mask) & 0xFFFF
                # ADR-0050 D4: the same read's second answer. Forced-taken
                # classes below never reach a counter, so they are excluded from
                # this mask rather than decoded as saturated-taken.
                sat_mask = int(lk.sat_mask) & 0xFFFF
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

            # 6c.2b/6c.4: capture the TAGE accept only after the terminal is
            # known.  The FT is truncated at its terminal (§3.1 step 5's GHR
            # law), so records after it are dead and must not enter the raw-P
            # path or the checkpoint's H_i.  One accept per cycle.
            if l2 and s._cfg_cpred_l2_is_tage:
                wkeys = [0] * s._cfg_ft_max_branches
                member_keys = [0] * s._cfg_ft_max_branches
                n_keys = count if terminal_idx < 0 else terminal_idx + 1
                for i in range(s._cfg_ft_max_branches):
                    wkeys[i] = req.window_base + MIN_INST_SIZE * i
                    if i < n_keys:
                        member_keys[i] = (
                            req.window_base
                            + MIN_INST_SIZE * int(req.records[i].offset)
                        )
                s._pending_tage_req[tid] = (wkeys, member_keys[:n_keys])

            # --- step 4: terminal target mux (RAS > iPred > BTB) ---------
            pred_target = NO_PRED_TARGET
            ras_ck = NO_CKPT
            ind_ck = NO_CKPT
            if terminal_idx >= 0:
                rec = req.records[terminal_idx]
                bt = classes[terminal_idx]
                tkey = req.window_base + MIN_INST_SIZE * rec.offset
                if _is_call_class(bt):
                    # A call terminal PUSHES its return address and takes the
                    # BTB target (the call's own slot-resolved target).
                    push = s.ras_push_req(
                        # §0.2(2): the return address is `key + 2` for BOTH sizes,
                        # so no byte count is formed and the RAS cannot be handed an
                        # address derived by a second rule.
                        _make_push_req(tid, tkey + MIN_INST_SIZE)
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
                        # ADR-0051's unification, ruled 2026-10-09: the iPred is indexed by
                        # the SAME key as the BTB and the counters. Its index is
                        # `((addr >> inst_shift) ^ ghr ^ path_hist)`, so the address it is
                        # handed is the only place the two conventions could differ — and
                        # they may not, because `correct_req` in §3.4 writes the tags this
                        # lookup reads. A split would cost no correctness, only indirect
                        # hits, which is why it is asserted here rather than measured.
                        lk2 = s.ipred_lookup_req(_make_ipred_req(tkey, tid))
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
            #
            # 2A.6 T7b: the sequence is also ACCUMULATED here (bit `n` = the n-th
            # push, program order) and carried in the in-flight record, because
            # §3.9's `advance front GHR ... with the FINAL direction bits` fires at
            # FINALIZE, and re-deriving it there would be a second read of arrays
            # stage 1 already looked at -- what §3.9's "no 2nd lookup" forbids. With
            # the transport DARK there is no separate finalize cycle (accept IS
            # finalize), so the front advances in the same breath.
            ghr_seq = 0
            ghr_n = 0
            for i in range(s._cfg_ft_max_branches):
                if i < count and (terminal_idx < 0 or i <= terminal_idx):
                    if _is_cond_class(classes[i]):
                        bit = bool((taken_mask >> i) & 1)
                        s.cpred_update_hist_req(_make_hist_req(bit))
                        if not l2:
                            s.cpred_advance_front_req(_make_hist_req(bit))
                        ghr_seq = (ghr_seq << 1) | (1 if bit else 0)
                        ghr_n = ghr_n + 1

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
                # Everything the row WRITE needs travels in the record;
                # `_do_finalize` spends it and NOTHING of the window's shape is
                # re-derived here.  `_pending_predict` is deliberately NOT
                # written by this leg: `cur_bb_idx`/ANB are the allocation's
                # register effects and the row does not exist yet, so
                # `_do_finalize` writes them (it runs later in this same
                # `up_process`, after the ring promotion and before the census
                # payment loop that drains `_pending_accept`).
                #
                # 2A.4' T3b RULING 1: what does NOT travel is the entry verdict.
                # `needs_alloc`, `row_idx`, `arm_anb` and `i1_violation` were all
                # reads of a register this window's elders had not spent yet, and
                # at `bound > 1` publishing them at finalize rewound
                # `cur_bb_idx` onto a released row.  §3.1's rule is unchanged in
                # substance and is evaluated once, by `_do_finalize`, on the
                # cycle the row comes into existence.
                _push_inflight(
                    tid,
                    _make_inflight_record(
                        in_flight_id=tid,
                        window_base=req.window_base,
                        tag_image=h0_image,
                        # 2A.6 T7b: the program-order sequence stage 1 pushed into
                        # the LOOKAHEAD view, carried so finalize can push the same
                        # bits into the FRONT view without reading either array
                        # again.
                        ghr_seq=ghr_seq,
                        ghr_n=ghr_n,
                        # ---- the provisional triple (§1.8) + count ----
                        terminal_idx=terminal_idx,
                        # 2A.6 T7a: the slot-keyed restatement §3.9's compare
                        # needs — see `_terminal_slot_of`.
                        terminal_slot=_terminal_slot_of(req, terminal_idx),
                        end_pc=_end_pc_of(req, terminal_idx),
                        pred_target=pred_target,
                        count=count,
                        # ---- the deferred row write (the row itself is
                        # finalize's, including its index) ----
                        bmap=bmap,
                        ras_ck=ras_ck,
                        ind_ck=ind_ck,
                        # ---- the FTQInsertReq-shaped emit payload ----
                        start_pc=req.start_pc,
                        is_branch=True,
                        # 2A.4' T6: the provisional per-member direction vector
                        # (absolute-slot keyed), carried verbatim so finalize can
                        # vet each member against cPred-L2 without a second read
                        # of L1's counter table.
                        l1_slot_dir=_slot_dir_of(req, taken_mask, count),
                        # 2A.8c: the predict-time saturation snapshot, re-keyed by
                        # the SAME helper as the direction vector so the two masks
                        # cannot drift apart in keying (one law, one re-key).
                        l1_sat_dir=_slot_dir_of(req, sat_mask, count),
                        # 2A.4' T5 point 2: see the branch-less push above — the
                        # L2 window answer travels to finalize and is compared
                        # to NOTHING in this package.
                        l2_resp=l2_resp,
                    ),
                )
                return (
                    True,
                    (False, False, -1, 0, -1, NO_PRED_TARGET),
                    (
                        True,
                        True,
                        terminal_idx,
                        _end_pc_of(req, terminal_idx),
                        pred_target,
                    ),
                )

            wrow = _row_at(row_idx)
            wrow.ft_wbase = req.window_base
            wrow.ft_bitmap = bmap
            # L2 dark: ONE provider table, so the conjunction the merged bit is
            # defined as has one term.
            wrow.sat_bitmap = _slot_dir_of(req, sat_mask, count)
            if ras_ck != NO_CKPT:
                wrow.rasCkIdx = ras_ck
            if ind_ck != NO_CKPT:
                wrow.indCkIdx = ind_ck
            s.hist_write_entry(row_idx, wrow)

            s._pending_predict[tid] = (
                row_idx,
                arm_anb,
                allocated,
                count,
                i1_violation,
            )
            return (
                False,
                (True, False, row_idx, taken_mask, terminal_idx, pred_target),
                (False, False, -1, 0, NO_PRED_TARGET),
            )

        def _predict_ft(req):
            """§1.1: the one-cycle (dark) leg of the BT3-A split.

            Runs the shared derivation and builds the §1.1 response
            through `_make_predict_resp`.  In the armed configuration
            the derivation answers on the provisional element instead;
            calling this port there is a caller error (BAC calls the
            leg its own `cfg_l2_enable` selects).
            """
            _armed, predict_args, _provisional_args = _derive_predict_ft(req)
            if _armed:
                raise RuntimeError(
                    "BPredUnitV2CL §1.1: `predict_ft` called in the "
                    "armed (cfg_l2_enable) configuration -- the accept "
                    "leg's port is `predict_ft_accept` (§1.8)."
                )
            _valid, _hist_full, _bb_idx, _taken_mask, _tidx, _ptgt = (
                predict_args
            )
            return _make_predict_resp(
                _valid, _hist_full, _bb_idx, _taken_mask, _tidx, _ptgt
            )

        def _predict_ft_accept(req):
            """§1.8: the accept (armed) leg of the BT3-A split.

            Runs the shared derivation and builds the §1.8 response
            through `_make_provisional_resp`.  In the dark
            configuration the derivation answers on the predict
            element instead; calling this port there is a caller
            error.
            """
            _armed, _predict_args, provisional_args = _derive_predict_ft(req)
            if not _armed:
                raise RuntimeError(
                    "BPredUnitV2CL §1.8: `predict_ft_accept` called in "
                    "the dark (one-cycle) configuration -- the "
                    "answering leg's port is `predict_ft` (§1.1)."
                )
            _valid, _accepted, _tidx, _end_pc, _ptgt = provisional_args
            return _make_provisional_resp(
                req, _valid, _accepted, _tidx, _end_pc, _ptgt
            )

        # cl_check: const_func
        def _ring_next(idx):
            """T3a: the ring cursor's +1, wrapped by COMPARISON.

            The depth is `_cfg_inflight_bound` = `predict_latency x
            maxFTPerCycle`, which is not a power of two, so the wrap is a
            subtract (one is enough: every index fed here is below
            `2*bound - 1`), not a modulo (skill: non-power-of-2 ring buffers).
            """
            nxt = idx + 1
            if nxt >= s._cfg_inflight_bound:
                nxt = nxt - s._cfg_inflight_bound
            return nxt

        def _advance_inflight(tid):
            """2A.4' T3a: age the in-flight ring and admit this cycle's accepts.

            The accept leg parks a window in `_pending_inflight[tid]` (a
            `CalleeIfcCL` may write `_pending_*`, never `_next_*`); this pass is
            that buffer's last consumer and promotes it into the registered ring
            in the same step that ages every in-flight window by exactly one
            cycle.  Aging is driven by the CLOCK, not by arrivals: a pipelined
            array cannot pause (ADR-0049 §8), so a window is due for finalize
            `bound` cycles after its accept whether or not another window ever
            arrives behind it — which is what keeps a lone window from stranding
            in a ring that is wider than one.

            Slots are FIFO slots: the tail is `head + occupancy` wrapped, so the
            ring's order IS the accept order and `head` always names the oldest
            window — the only one `_do_finalize` may take (§3.9 "strictly in
            order").
            """
            bound = s._cfg_inflight_bound
            occ = s._state_inflight_occupancy[tid]
            head = s._state_inflight_head[tid]
            # --- 1. age: every in-flight window advances one slot ------------
            for k in range(bound):
                rec = s._state_inflight[tid][k]
                s._next_inflight[tid][k] = rec
                if rec is not None:
                    s._next_inflight_age[tid][k] = (
                        s._state_inflight_age[tid][k] + 1
                    )
                else:
                    s._next_inflight_age[tid][k] = 0
            # --- 2. admit this cycle's accepts, oldest first, at the tail -----
            p = s._pending_inflight_count[tid]
            for j in range(p):
                idx = head + occ + j
                if idx >= bound:
                    idx = idx - bound
                assert s._next_inflight[tid][idx] is None, (
                    "BPredUnitV2CL §8: the accept ring overflowed its depth "
                    f"({bound}) — the bound refusal did not bound"
                )
                s._next_inflight[tid][idx] = s._pending_inflight[tid][j]
                s._next_inflight_age[tid][idx] = 1
                s._pending_inflight[tid][j] = None
            s._pending_inflight_count[tid] = 0
            s._next_inflight_occupancy[tid] = occ + p
            s._next_inflight_head[tid] = head

        def _make_fill_req(tid, wbase, rec):
            """One L2 window record, restated as an install request for L1.

            2A.4' T5 point 4: the fill is NOT a special write path.  L1's
            admission, its pool-slot accounting and its update-if-disagreeing
            no-op all live in `BTBv2CL`, so handing L1 a `BTBUpdateReqV2` built
            from the L2 record puts the fill through exactly the same law an
            install goes through — which is the point of §3.6's "one merged
            window write per group".
            """
            bt = int(rec.br_type)
            return BTBUpdateReqV2(
                valid=True,
                # ADR-0051: a window record's slot address IS its key, so the fill
                # converts nothing — running `last2byte_key` over this value would
                # move every 32-bit record one slot out of the window it came from.
                key=wbase + MIN_INST_SIZE * rec.offset,
                target=rec.target,
                tid=tid,
                br_type=bt,
                is_call=bool(rec.is_call),
                is_return=bool(rec.is_return),
                is_indirect=bool(rec.is_indirect),
                is_uncond=bool(rec.is_uncond),
            )

        def _fill_l1_from_l2(w):
            """2A.4' T5 point 4: §3.9's `if L2_hit and L1_miss: L1 ← L2 fill`.

            Fires at FINALIZE, on the window's OWN carried L2 answer (point 2),
            and it is CAPACITY-DRIVEN: the condition is `L1 missed this window
            while L2 hit it`, nothing else.  It is explicitly INDEPENDENT of any
            retry decision — there is no retry in this package, and when T6 adds
            one §3.9 keeps the fill on its own line for exactly this reason.

            WHY A FILL IS NEVER DROPPABLE while an update is: §3.9 — "a record L1
            lacks is invisible to L1 forever", whereas a dropped *update* is
            recovered by the next mismatch.  So the fill claims L1's write port
            ahead of any update issued in the same pass (point 5, §3.9's
            `fill → update` priority; the squash/resteer terms above `fill` are
            hist-SM writes and never contend for this array), and a fill that
            cannot be placed is a FAILURE, not a drop — hence the assert below
            rather than a counter.

            All the window's records go out as one group, so §3.6 merges them
            into a single window write: one port cycle for the whole fill.
            """
            resp = w.l2_resp
            wbase = resp.window_base
            # The claim must be published BEFORE the first write is issued: the
            # update leg reads it later in this same `up_process`.
            s._l1_fill_claim = wbase
            s._next_fill_count = s._next_fill_count + 1
            # ADR-0050 D1: ONE call, ONE window, into a buffer that exists only to
            # hold it.  The leg used to issue up to `count` `btb_update_req`s and
            # assert they all fit, which conflated the fill with the install queue
            # it must never share: §1.6.1 sizes that queue at 8 pending records for
            # a class §3.9 says may be dropped, so a window larger than the free
            # space made a never-droppable write depend on droppable traffic.  The
            # refusal is now the fill buffer's own `rdy()` to answer, and it is
            # still a failure rather than backpressure.
            # ADR-0050 D1/#52: the fill goes to the ONE bank that owns the window
            # (§3.6's set index is a pure function of the window base, so a window
            # never spans banks), and the refusal that would drop it is that bank's
            # own `rdy()` to answer.
            fill_bank = s._bank_of(s.btb, wbase)
            assert s.btb_fill_req[fill_bank].rdy(), (
                "BPredUnitV2CL §3.9/T5: L1's fill buffer refused window "
                f"0x{wbase:x} in bank {fill_bank} — a fill is NEVER droppable (a "
                "record L1 lacks is invisible to L1 forever), so a port too busy "
                "to take it is a bug, not a backpressure case. ADR-0050 R3 sizes "
                "the buffer at `btb_fill_buf_depth` whole windows PER BANK."
            )
            s.btb_fill_req[fill_bank](resp)

        def _l1_subset_violations(wbase):
            """2A.4' T5 point 6: `L1 ⊆ L2` for ONE window, as a number.

            Every live record L1 holds at `wbase` must be a record L2 also holds,
            agreeing on class AND target.  The agreement test is L2's own
            `agrees_committed()` — the SAME §3.5 condition-5b predicate that makes
            an install a no-op, asked of committed state — so the invariant and
            the admission rule cannot drift apart.  Both arrays are read through
            `committed_window()`, which is the pure read: the `window_req` port
            buffers an MRU promotion and a check that perturbs replacement state
            would inspect a different run than the one it measured.

            L2 is the authority (§3.9), so an L1 record L2 does not carry is the
            one direction that can never be repaired: this returns a count that
            `assert_should_never_fire` fails the run on, and
            `assert_l1_subset_of_l2()` re-checks over a whole PC span at settle.

            #76: the COUNT cannot be the whole instrument, because three different
            defects wear it.  `agrees_committed` answers False when L2 holds no way
            for this window, when it holds the way but no record at this slot, and
            when it holds a record that differs in target or class — and only the
            last of the three is what a fill can repair.            """
            l1w = s.btb.committed_window(wbase)
            n = 0
            for k in range(s._cfg_ft_max_branches):
                if k < l1w.count:
                    rec = l1w.records[k]
                    inst = _make_fill_req(0, wbase, rec)
                    if not s.l2.agrees_committed(inst):
                        n = n + 1
            return n

        def _vet_l2_members(tid, w):
            """2A.4' T6 point 3: cPred-L2 vets EVERY BTB-resident member.

            ADR-0049 §10 (S15) is the whole reason this exists and not a
            terminal-only read: "the L2 stage predicts **every** BTB-resident
            member of the window, not only the nominated terminal — an interior
            member must be able to disagree, since I-B promotes it to terminal".
            Predicting only the nominated terminal is not a subset of this, it is
            a different (weaker) mechanism: an interior member flipping to taken
            CHANGES the terminal, which is exactly the difference the §3.9 triple
            compare will one day consume.

            Stage: FINALIZE, never accept (§1.8's "stage 1 answers the window it
            was asked about, finalize answers the window it commits").  The
            accept leg's L1 batch read is untouched.

            Image: the in-flight record's carried `tag_image` — the H0 the window
            looked up with (S3), so this read and the L1 read it is compared
            against differ ONLY in which counter table they consult, not in the
            path they hashed.  The H0-reader rule and I1 are unchanged and
            configuration-independent.

            Key: §1.6.2's rule, computed here from the record's own slot
            (`key = wbase + 2*offset`, BAC §0.2(1)) — the identical expression the
            accept leg used for its keys, so a member's key is the same value in both
            tables and the bank/slot partition of §10/S21b stays structural.

            2A.6 T7a: this ONE pass also FORMS the L2 triple, because the
            direction it reads per member is exactly what §3.9's compare consumes
            and a second loop would read every counter twice (inflating
            `cpred_l2_reads` and, worse, pretending the L2 stage is two lookups).
            Returns `(terminal_slot, end_pc, target, target_is_l2s_to_answer,
            sat_dir)` — the last being this pass's second answer, the per-member
            saturation of cPred-L2 in the DIRECTION THE ROW TAKES, which finalize
            ANDs with the accept leg's to form the row's one `sat_bitmap` (ADR-0050
            R5).  A member this pass does not read contributes no bit, so a window
            L2 does not hold, or a member only L2 holds, can never be filtered.

            NOTHING here changes control flow: no terminal is recomputed for the
            emit, no retry, no `front` restore.  T7a compares and counts; the
            compare-driven law is T7b's package.
            """
            tage_result = None
            if s._cfg_cpred_l2_is_tage:
                # 6c.2b: every finalized window consumes exactly one TAGE
                # result, including the L2-miss abstention below — otherwise
                # the stage-3 result would hold the pipeline for a window the
                # L2 BTB did not cover.
                tage_result = s.cpred_l2_window_result()
                assert tage_result is not None, (
                    "BPredUnitV2CL §1.6.2a: the TAGE result for a due window "
                    "was not ready at finalize"
                )
            l2w = w.l2_resp
            wbase = w.window_base
            # Declared BEFORE the L2-miss early-out because every return of this
            # function has the same shape (R23/R24: fixed vectors plus a count, never
            # a grown list), and an early return that names them must not be reading
            # a name that a later branch creates.
            inst_keys = [0] * s._cfg_ft_max_branches
            inst_vals = [0] * s._cfg_ft_max_branches
            inst_n = 0
            if l2w is None or l2w.count == 0:
                # L2 missed the window outright, so it ABSTAINS (2A.7e): the triple
                # returned here is the no-terminal one — the same shape §3.1 gives a
                # member-less FT — but finalize does NOT compare it against stage 1
                # and does not veto on it; it adopts the record's own terminal and
                # counts the arm in `l2_abstain_fallback`.  No member was read, so no
                # member is saturated, and the D6 AND contributes nothing — which is
                # exactly what R5's "a window L2 does not hold can never be filtered"
                # already said about this case.
                return (
                    -1,
                    wbase + FT_SIZE,
                    NO_PRED_TARGET,
                    True,
                    0,
                    inst_keys,
                    inst_vals,
                    0,
                    tage_result,
                )
            tag_image = w.tag_image
            bmap = w.bmap
            slot_dir = w.l1_slot_dir
            # ADR-0050 D4's L2 term, accumulated by the read this stage already
            # performs. Keyed by `rec.offset` directly — the slot key, not a list
            # position — because L2's member list comes from a different array than
            # L1's and the two must be comparable bit for bit at the resolve.
            #
            # THE DIRECTION IS NOT L2'S. The predicate is "this cell is saturated in
            # the direction the training event will apply", and the training event is
            # the resolve, whose direction is the RESOLVED one — which D6's own
            # exemption (`not mispredict`) makes equal to the row's PROVISIONAL
            # direction, i.e. L1's. Sampling L2's cell against L2's OWN direction
            # reads as the same sentence and is not the same fact: on a member where
            # the two tables disagree it says "saturated in a direction this resolve
            # is about to move away from", and a write withheld for that reason is
            # not the one-step loss a stale bit costs — the cell cannot move, so the
            # bit stays true, so the next occurrence is withheld too. That is a latch,
            # not a delay, and it is why the merged row bit is the conjunction of two
            # terms tested against ONE direction rather than an AND of two per-table
            # bits (an AND of per-table-direction bits is 1 exactly when the tables
            # disagree in OPPOSITE saturation, which is the latch case again).
            # A member L1 does not have (`bmap` clear) contributes no term: L2-only
            # means no provisional direction, and D6's rule under doubt is to write.
            # --- 2A.6 T7b B2b: the FILL LIST, built by the read that already happens.
            # One `(key, value)` pair per counter-owned member of THIS FT's range:
            # `key` is the slot address — the same key the accept leg indexes with —
            # and `value`
            # is cPred-L2's cell, so the BPU's retry installs L2's answer into exactly
            # the cell the re-issued predict will read. A forced-taken class contributes
            # no pair — it is not a counter question (§2.4, the same law that retired
            # `member_disagreements`' first non-vacuity claim).
            sat_dir = 0
            term_slot = -1
            term_rec = None
            # ADR-0050 R10 + ADR-0051: the L2 stage's access is the WINDOW, issued
            # once here, and a member's cell is selected by the member's OWN slot.
            # Because the slot IS the key (BAC §0.2(1)), the 16 granules this read
            # fetches are exactly the 16 addresses the FT's members can name — the
            # completeness R10 asserted could not hold while records sat on their
            # start and keys did not.
            wkeys = [0] * s._cfg_ft_max_branches
            for i in range(s._cfg_ft_max_branches):
                wkeys[i] = wbase + MIN_INST_SIZE * i
            if tage_result is not None:
                l2vals = [slot.value for slot in tage_result.slots]
            else:
                l2vals = s.cpred_l2_window_at(
                    wkeys, s._cfg_slot_count, tag_image
                )
            for k in range(s._cfg_ft_max_branches):
                if k >= l2w.count:
                    continue
                rec = l2w.records[k]
                off = int(rec.offset)
                # A member BEHIND this FT's start PC is not a member of this FT.
                # BAC's L1 read already filters by `start_pc` (BAC §3.3: an FT
                # begins at `bacPC`, which is mid-window after any resteer), and
                # the provisional triple is therefore formed from the window's
                # FORWARD part only.  Comparing that against a whole-window L2
                # read is a false disagreement, and MEASUREMENT caught it: the
                # only two `retry_shape` events on `add`/`bge`/`sw` at bound 2
                # were both `wbase=0x80000000` with `start_pc=0x80000004` and
                # `0x80000008`, i.e. the reset vector's slot-0 jump sitting
                # behind the FT — L1 and L2 held the IDENTICAL record.  Left
                # unfixed, T7b's RETRY would have thrashed on every mid-window
                # entry, which is exactly the class of bug §3.9's "retries target
                # the oldest in-flight window only" is written to make cheap.
                if wbase + MIN_INST_SIZE * off < w.start_pc:
                    continue
                bt = _slot_type(rec)
                counter = None
                if _is_always_taken_class(bt):
                    # §2.4, restated here rather than skipped: a non-cond member
                    # is not a counter QUESTION, so consulting its counter would
                    # census a disagreement the accept leg could never have had.
                    # It also keeps `cpred_l2_reads` a count of the reads this
                    # stage actually issues.
                    l2_taken = 1
                else:
                    key = wbase + MIN_INST_SIZE * off
                    # R10: a SELECTION from the window read above, not an access —
                    # the port was charged once for the whole window. `cpred_l2_reads`
                    # keeps its meaning as the directions this stage consumes, so the
                    # read-port truth lives in the array's own census (bank_reads),
                    # which is where §7.1 says it belongs.
                    #
                    # ADR-0051 makes the selection index the record's OWN slot: the key
                    # IS the slot address, so `(key - wbase) >> 1 == off` is an identity
                    # and not an arithmetic step that can leave the window.  Asserted,
                    # not assumed: before the ruling this expression reached 16 for a
                    # 32-bit branch in slot 15, and that IndexError was #81.
                    assert (key - wbase) >> 1 == off, (
                        f"BPredUnitV2CL §0.2(1)/ADR-0051: the member at window slot "
                        f"{off} keyed at 0x{key:x} selected slot {(key - wbase) >> 1} "
                        "of a window — a record's key and its slot have diverged, "
                        "which is the two-conventions-with-one-name failure ADR-0051 "
                        "exists to forbid."
                    )
                    counter = int(l2vals[off])
                    s._next_cpred_l2_reads = s._next_cpred_l2_reads + 1
                    l2_taken = 1 if counter >= 2 else 0
                    # 2A.6 T7b B2b: the pair that a retry installs. Collected
                    # unconditionally — NOT only for members `bmap` already has —
                    # because the case the fill exists for is the member whose L1 cell
                    # disagrees, and an L1-absent member has no cell of its own to
                    # trust either. The BTB fill decides whether the RECORD arrives;
                    # this list decides whether the DIRECTION arrives.
                    inst_keys[inst_n] = key
                    # BT4 (companion to T3-alpha): `counter` is bound
                    # from `int(l2vals[off])` above in this same branch,
                    # so the stored value is an int; the local's record
                    # is Optional (it is born None per member) and the
                    # bare store would widen the list's element type
                    # against the function's other returns.  The
                    # annotated binding states the branch's fact (the
                    # BT3-E mechanism); the else arm is unreachable.
                    _counter_v: int = counter if counter is not None else 0
                    inst_vals[inst_n] = _counter_v
                    inst_n = inst_n + 1
                if (bmap >> off) & 1:
                    l1_taken = (slot_dir >> off) & 1
                    if l1_taken != l2_taken:
                        s._next_member_disagreements = (
                            s._next_member_disagreements + 1
                        )
                    # D4's L2 term, tested against the direction THE ROW TAKES
                    # (`l1_taken`) and not against L2's own — see the note above
                    # `sat_dir`.  `counter is None` is the forced class, which has
                    # no cell to call saturated; a member absent from `bmap` never
                    # reaches here and so also contributes no term.
                    if counter is not None and sat_in_dir(
                        counter, l1_taken == 1
                    ):
                        sat_dir = sat_dir | (1 << off)
                else:
                    s._next_l2_new_members = s._next_l2_new_members + 1
                if l2_taken and term_slot < 0:
                    # The records arrive in ascending-slot order from the same
                    # `BTBv2CL._window_req` code L1's read uses, so the FIRST
                    # taken member is §3.1 step 3's lowest-taken terminal.
                    term_slot = off
                    term_rec = rec
            if term_rec is None:
                return (
                    -1,
                    wbase + FT_SIZE,
                    NO_PRED_TARGET,
                    True,
                    sat_dir,
                    inst_keys,
                    inst_vals,
                    inst_n,
                    tage_result,
                )
            # §0.2(2): the terminal's exclusive end is `key + 2` for both sizes, and
            # it is the SAME expression `_end_pc_of` forms at accept — which is what
            # lets §3.9 compare the two triples without a second rule.
            end_pc = wbase + MIN_INST_SIZE * (term_slot + 1)
            bt = _slot_type(term_rec)
            if _is_call_class(bt):
                # step 4's first arm: a call terminal takes the BTB target (its
                # RAS push only names a checkpoint, it never moves the target),
                # so the target IS L2's to answer.
                d_shape = _demote_if_targetless(
                    term_slot,
                    end_pc,
                    _row_target_of(term_rec, wbase),
                    True,
                    wbase + FT_SIZE,
                )
                return (
                    d_shape[0],
                    d_shape[1],
                    d_shape[2],
                    d_shape[3],
                    sat_dir,
                    inst_keys,
                    inst_vals,
                    inst_n,
                    tage_result,
                )
            if bt == int(BranchType.Return) or (
                bool(term_rec.is_indirect) and s._cfg_ipred_enabled
            ):
                # RAS and iPred are SINGLE-stage (§1.8's array rows name only
                # BTB-L2 and cPred-L2), so a return/indirect terminal's target is
                # not information this stage owns.  Inventing it would be the
                # second lookup §3.9 rules out; the compare therefore claims no
                # target difference for such a terminal and a terminal that only
                # L2 has is reported as a SHAPE retry — which is what §3.9's
                # "the triple subsumes every trigger" bullet means.
                return (
                    term_slot,
                    end_pc,
                    NO_PRED_TARGET,
                    False,
                    sat_dir,
                    inst_keys,
                    inst_vals,
                    inst_n,
                    tage_result,
                )
            d_shape = _demote_if_targetless(
                term_slot,
                end_pc,
                _row_target_of(term_rec, wbase),
                True,
                wbase + FT_SIZE,
            )
            return (
                d_shape[0],
                d_shape[1],
                d_shape[2],
                d_shape[3],
                sat_dir,
                inst_keys,
                inst_vals,
                inst_n,
                tage_result,
            )

        def _do_retry(tid, w, occ, inst_keys, inst_vals, inst_n):
            """2A.6 T7b B2b — §3.9's RETRY line, in the order the spec writes it.

            ```
            RETRY:  lookahead views <- front; kill w and every younger window
                    (and BAC's younger in-flight window records, §1.8)
                    re-form w from the L2 results already computed   # no 2nd lookup
            return                  # w re-enters stage 1 at the L2 shape
            ```

            "Re-form from the L2 results already computed" is what the two FILL legs
            do, and that is the whole reason this line is not merely a rewind.  The
            re-entry is BAC's, not this block's: §1.8's retry row exists precisely so
            the window is re-formed by stage 1, which is the only place the single-stage
            RAS/iPred work for a NEW terminal can happen (T7a's ruling refused to invent
            a return/indirect target at finalize, and inventing it here would be the
            same act wearing different clothes).  So:

              1. REPAIR — BTB window fill, and the cPred-L1 installs the vetting read
                 already produced.  §3.9 says the fill is "capacity-driven and
                 INDEPENDENT of the retry decision"; B2b makes it also retry-driven,
                 because a retry that repairs nothing re-derives nothing and the same
                 disagreement returns one cycle later forever.  Measured, that is not a
                 hypothetical: at shipped L1/L2 capacity with the arrays unbanked every
                 one of `median`'s 495 disagreements is a DIRECTION one (`l1count ==
                 l2count`, identical slot sets, `member_disagreements = 693`), so the
                 cPred leg is the one that closes the loop and the BTB leg alone would
                 retry forever.
              2. RESTORE — `lookahead <- front`.  Exact, not approximate, because w is
                 the OLDEST in-flight window: every elder finalized with bits that
                 matched its provisional ones (a window only finalizes when the triples
                 agree), so front == the image w itself captured, which is also the
                 image the installs are keyed by.  Killing w and every younger window is
                 what makes the two equal again.
              3. KILL — the ring is emptied, `void_retry` pays for every window lost.
                 `_next_finalized` is deliberately NOT cleared: the record already in
                 the skid is OLDER than the retry point and §4.6 says nothing younger
                 than that point had finalized, so it is on the committed path and
                 BAC's consume leg still owns it.  This is the one place the retry's kill
                 set differs from a squash's, and it is the difference between a veto
                 and a flush.
              4. NOTIFY — §1.8's pulse.  A one-cycle level on `window_base`, read by
                 BAC's next `up_tick` BEFORE generation, which rewinds its own
                 `lookaheadPC` to `bacPC` and discards its younger records.

            No allocation is spent and no row effect is returned, so the caller's
            `_apply_predict_effects` sees None and the entry verdict, ANB and
            `cur_bb_idx` all stay untouched — §3.9's "no allocation rollback exists"
            holds because nothing was allocated to roll back.
            """
            if s._cfg_cpred_l2_is_tage:
                # A retry kills w's younger windows and re-forms w, so the
                # TAGE paths rewind (`lookahead <- front`) and every accepted-
                # but-unfinalized result dies with the killed windows.  w's own
                # result was consumed by the vetting read above; the flush is
                # what keeps a younger window's held result from being handed
                # to the re-formed w.
                assert s.cpred_l2_retry_path.rdy()
                s.cpred_l2_retry_path()
                assert s.cpred_l2_flush.rdy()
                s.cpred_l2_flush()
                # BAC generates before this block decides the retry, so the
                # younger window's accept is already buffered.  It is one of
                # the killed set: issuing it after the flush would leave a
                # result for a window the ring no longer holds.
                s._pending_tage_req[tid] = None
            # 1. REPAIR.
            l2w = w.l2_resp
            # §3.9's `L1 ⊆ L2` sample moves onto BOTH finalize exits. It is a property
            # of the two arrays, not of the emit path, and the retry is precisely the
            # exit where an L1 record L2 does not carry stops being a number in a
            # census and becomes a window that can never be repaired: with L2's window
            # answer EMPTY and L1's non-empty, the triple disagrees by construction,
            # neither fill leg has anything to install, and the re-entered stage 1
            # reproduces the same provisional shape forever. `assert_should_never_fire`
            # already fails a composed run on this count; sampling it here is what
            # makes a STANDALONE fixture that installs into L1 only (which T7a could
            # get away with, because its compare consumed nothing) report the array
            # state it invented instead of a finalize that mysteriously never happens.
            s._next_l1_subset_violation = (
                s._next_l1_subset_violation
                + _l1_subset_violations(w.window_base)
            )
            if l2w is not None and l2w.count > 0:

                _fill_l1_from_l2(w)
                s._next_retry_fill_btb = s._next_retry_fill_btb + 1
            for i in range(s._cfg_ft_max_branches):
                if i >= inst_n:
                    continue
                key = inst_keys[i]
                value = inst_vals[i]
                assert s.cpred_fill_l1_req.rdy(), (
                    "BPredUnitV2CL §3.9/B2b: cPred-L1's fill buffer refused a retry "
                    f"install at window 0x{w.window_base:x} — a fill is never "
                    "droppable (D5: a record L1 lacks is invisible to L1 forever, and "
                    "the same argument now applies to a cell), so a refusal here is a "
                    "sizing bug in the pending window, not backpressure."
                )
                s.cpred_fill_l1_req(
                    CPredFillReqV2(key=key, value=value, ghr=w.tag_image)
                )
                s._next_retry_fill_cpred = s._next_retry_fill_cpred + 1
            # 2. RESTORE.
            s.cpred_retry_restore_req()
            # 3. KILL w and every younger window.
            s._next_void_retry = s._next_void_retry + occ
            # `voided_count` is the kill set's WHOLE census and the transport's law
            # is `accept == finalize + voided + live`, so a retry's kills have to be
            # in it too — `void_squash`/`void_retry` are a REFINEMENT of this number,
            # not a replacement for it. Measured the first time it was missing: on the
            # unbanked `median` bed the identity read 31647 != 28413+2695+1 and the
            # shortfall was exactly `void_retry` (538).
            s._next_voided_count = s._next_voided_count + occ
            for k in range(s._cfg_inflight_bound):
                s._next_inflight[tid][k] = None
                s._next_inflight_age[tid][k] = 0
            s._next_inflight_occupancy[tid] = 0
            s._next_inflight_head[tid] = 0
            # 4. NOTIFY (§1.8's retry row).
            s._next_retry_info[tid] = BPURetryReqV2(
                tid=tid,
                in_flight_id=w.in_flight_id,
                window_base=w.window_base,
            )
            return None

        def _do_finalize(tid):
            """2A.4' T1 §3.9: the FINALIZE stage — allocate, emit, drop.

            ONE window per cycle, strictly in order: `_advance_inflight` has
            just aged the ring, and this takes the HEAD — and only once the head
            has been in flight for `bound` cycles, i.e. only when the (L2) answer
            for it is due.  It is the ring's only consumer, so the hist/checkpoint
            pair is spent AT MOST once per cycle — which is what keeps the
            StorageManager's `cfg_max_allocs_per_cycle=1` budget honest (the
            coverage check that authorised the window was evaluated at accept on
            the SAME pending view this spends, and with `maxFTPerCycle = 1` (S18)
            nothing else can have taken the credit in between).

            Before T3a the accept latch was ONE record deep and this function
            consumed it in the same cycle it was written, so "latency 1" was the
            only configuration the storage could keep.  The due check replaces
            that: at `bound == 1` a window is due the moment it is admitted, so
            the one-window behaviour is bit-for-bit what T2b measured; at
            `bound == 2` the head is emitted one cycle after its accept and a
            window therefore costs `predict_latency + 1` front-end cycles —
            `predict_latency` in the ring and one more because BAC reads the
            COMMITTED view (`finalized_record`), never `_next_finalized`.

            It re-derives NOTHING of the window's SHAPE.  The triple on the
            emitted record is the triple the record carries, the
            bitmap/`rasCkIdx`/`indCkIdx` are the ones the accept stage computed,
            and the checkpoint is allocated FROM the record's `tag_image` (§3.9's
            allocate line; S3 is why the image was snapshotted at stage 1).  The
            one thing it DOES decide is §3.1's entry verdict — the row index, the
            allocation and the ANB mark (2A.4' T3b RULING 1): those are reads of
            registers this block's own previous finalizes write, so the cycle
            that spends them is the cycle that must evaluate them.  The
            `advance` line is already spent: the GHR pushes stayed at accept, so
            with one view per predictor accept and finalize advance the same
            register — the debt the plan states and T3 repays.

            The `i1_violation` instrument moves HERE from the predict
            (ADR-0049 §5: "left at the old point it fires on every provisional
            lookup, because no row exists at stage 1"), and so does §3.1's
            merged row write, which cannot run before the row does.
            """
            s._next_finalize_stalled[tid] = 0
            occ = s._next_inflight_occupancy[tid]
            if occ == 0:
                # BT3-A (latent): the no-effects exit is an explicit
                # None -- the caller's contract for this helper is
                # "effects tuple or None" (`l2_effects` is None-seeded
                # and None-checked), and the explicit form is the one
                # the return record carries.
                return None
            head = s._next_inflight_head[tid]
            if s._next_inflight_age[tid][head] < s._cfg_inflight_bound:
                # Not due: the window is still in flight (§8's bound counts
                # exactly these cycles), so nothing is allocated and nothing is
                # emitted this cycle.
                return None
            # --- 2A.4' T3b §3.9: the FINALIZE STALL -----------------------
            # §3.9's first line is `if pools_short or ftq_full: STALL
            # finalize`, and BAC §4.6's "FTQ full | checked at **finalize**; a
            # full FTQ stalls finalize and transitively `ready`" is the same
            # law from the consumer's side.  Both terms are ONE condition, not
            # two stall paths: a stalled finalize does nothing at all —
            #     * it does NOT allocate (`_spend_alloc_pair` is below, unreachable),
            #     * it does NOT emit (`_next_finalized` keeps the value
            #       `up_process` loaded from `_state_finalized`, so the record
            #       already in the skid SURVIVES the stall),
            #     * it does NOT drop the window (the head, its slot and its age
            #       are untouched, so the window stays at the head, in order,
            #       and the stall is one condition rather than a new queue),
            #     * it does NOT move the finalize census (`_next_finalize_count`
            #       is paid below the emit, and no row effects are returned), so
            #       the census stays a statement
            #       about delivery rather than about the clock.  RULING 2 says
            #       why that matters: the law this census is judged by is
            #       `accept == finalize + voided`, and a stall that moved the
            #       finalize census would break it on a window that is neither
            #       finalized nor voided.
            # Why this closes T3a's loss instead of papering over it: the BPU
            # emits at cycle X only when BAC's level for cycle X says
            # "not full"; BAC can fail to take that record at X+1 only when its
            # level at X+1 says "full".  C-01 makes that level pending-inclusive
            # (the FTQ count includes the insert buffered in the same pass), so
            # the cycle that fills the queue latches FTQFull and the record
            # stays in the skid; at X+1 the same level stalls this function.
            # C-05 makes BAC's insert `rdy`-checked, so a level/guard
            # disagreement is a loud failure rather than a silent drop.  The
            # record cannot be LOST; it can only be HELD.  A depth-`bound`
            # delivery FIFO would instead let stage 1 keep finalizing into a
            # stalled front end, which is the direction §3.9/§4.6 explicitly
            # rule out, so none is built.
            #
            # `ready` is transitive, not a second port (§1.8): the stall stops
            # the head from draining, the ring therefore fills, and
            # `_inflight_at_bound` — which IS §1.8's `ready`, carried by
            # `predict_ft_accept.rdy()` — closes the port.  No accept can overtake a
            # stalled finalize; one that tried would hit the callee's raise.
            if s._next_ftq_full[tid] or not _can_cover_entry():
                # 2A.6 T7c §6.1: name the stall.  The head window is DUE (the age
                # test above passed) and this returned without allocating,
                # emitting, dropping or moving the finalize census — that IS
                # `FinalizeStall`, and it is now a number a run can be read
                # against instead of a paragraph.  `_next_finalize_stalled` is
                # the same-cycle level the forward-progress detector reads;
                # `_next_finalize_stall_cycles` is the running census.
                s._next_finalize_stalled[tid] = 1
                s._next_finalize_stall_cycles = (
                    s._next_finalize_stall_cycles + 1
                )
                return None
            w = s._next_inflight[tid][head]
            # --- 2A.4' T6 point 3 + 2A.6 T7a: vetting, and the triple it forms --
            # FIRST thing finalize does with the window, ahead of the entry
            # verdict and the emit: §3.9 puts the L2 comparison at the top of
            # `finalize(w)` (it is what decides a RETRY before anything is spent),
            # so the read that feeds it cannot sit below the allocation without
            # pretending the ordering does not matter.  It reads and counts only.
            (
                l2_slot,
                l2_end,
                l2_tgt,
                l2_owned,
                l2_sat_dir,
                l2_inst_keys,
                l2_inst_vals,
                l2_inst_n,
                tage_result,
            ) = _vet_l2_members(tid, w)
            # --- 2A.6 T7a: §3.9's triple compare, and 2A.6 T7b B2b: its CONSEQUENCE --
            # Compared in SLOT space (`w.terminal_slot`), never by list index:
            # the two stages read two different arrays and their member lists are
            # therefore differently indexed, so an index compare would census the
            # array shapes rather than the prediction.  `end_pc` is compared
            # because §3.9's triple names it, and it is the field that catches a
            # same-slot record whose `inst_size` the two arrays disagree on.
            # T7a stopped at the census; B2b crosses it. The order matters and is the
            # reason this sits ABOVE the entry verdict: §3.9 puts the compare first in
            # `finalize(w)` precisely so a disagreement spends nothing — no row, no
            # checkpoint, no front advance, no emit, no register effect.
            #
            # 2A.7e RULING (2026-10-08): the compare needs TWO answers, so an L2 that
            # carries nothing for this window ABSTAINS rather than answering
            # "fall-through". Finalize then adopts the triple the record already
            # carries — which is what it emits in every non-veto case anyway (§3.9's
            # "finalize re-derives NOTHING of the window's shape") — and no retry is
            # raised. The old arm made an abstention a permanent shape veto, and
            # because §3.9's refill runs only on a non-empty L2 answer, nothing in the
            # model could ever clear it: measured at L1 8 / L2 4 ways, 6,551 shape
            # retries performed ZERO fills and the run did not halt. Progress is now
            # structural, not a property of the arrays: the committed path is a
            # decision, the branch it skips resolves, and the resolve's install is
            # atomic into BOTH arrays, so L2 regains the window. `l1_subset_violation`
            # stays a should-never-fire census — it detects the write/capacity laws
            # being violated (ADR-0050 R11), which is now merely survivable instead of
            # fatal.
            if w.l2_resp is None or w.l2_resp.count == 0:
                s._next_l2_abstain_fallback = s._next_l2_abstain_fallback + 1
            else:
                s._next_triple_compared = s._next_triple_compared + 1
                retry_shape = (
                    l2_slot != w.terminal_slot or l2_end != w.end_pc
                )
                retry_target = (
                    (not retry_shape)
                    and l2_owned
                    and l2_tgt != w.pred_target
                )
                if retry_shape:
                    s._next_retry_shape = s._next_retry_shape + 1
                    s._next_retry_total = s._next_retry_total + 1
                elif retry_target:
                    s._next_retry_target = s._next_retry_target + 1
                    s._next_retry_total = s._next_retry_total + 1
                if retry_shape or retry_target:
                    return _do_retry(
                        tid,
                        w,
                        occ,
                        l2_inst_keys,
                        l2_inst_vals,
                        l2_inst_n,
                    )
            # --- 2A.4' T3b RULING 1: §3.1's entry verdict lives HERE ----------
            # ANB and `cur_bb_idx` are read on the shadow this pass loaded from
            # `_state_*` at the top of `up_process` — the view the PREVIOUS
            # cycle's register effects produced, which is exactly the view the
            # one-cycle configuration reads at the callee's entry (§3.1, §4.2).
            # `arm_anb` is not a carried field either: §3.1 step 6 arms ANB
            # exactly when the FT has members, so the window's own `count` is the
            # whole rule.  Reading the verdict at accept was T3a's bug: at
            # `bound > 1` two consecutive windows of one BB both saw ANB set (the
            # elder had not spent it yet), each allocated a row, and finalize
            # rewound `cur_bb_idx` onto a row the hist list no longer held.
            arm_anb = w.count > 0
            row_idx = s._next_cur_bb_idx[tid]
            allocated = 0
            i1_violation = 0
            if s._next_ANB[tid]:
                row_idx, ckpt_idx = _spend_alloc_pair(tid, w.tag_image)
                # The row's own H0 image (I1): the row records WHICH checkpoint
                # holds its H0, so a later commit/squash trains at exactly the
                # image this BB looked up with — never the live register (§0's
                # H0 reader rule).  The SM keeps the dict reference it was
                # handed, so this mutation IS the row write that the merged
                # step-6 write below then carries.
                alloc_row = _row_at(row_idx)
                alloc_row.ckpt_idx = ckpt_idx
                allocated = 1
                if s._cfg_cpred_l2_is_tage:
                    # TAGE-6c.3a: the L1 store owns the entry; the TAGE's
                    # stage 4 completes it with the PRE-window raw P, the
                    # window's CARRIED H_i and the stage-3 terminal map.  The
                    # carried image is the one the read used (I1); it equals
                    # folds(P) in the steady state, but a type-0 bulk squash
                    # leaves the lookahead stale (the recorded open item), so
                    # the resolve must name the carried image, not re-derive it
                    # from P.  P is the committed front read before
                    # `finalize_path` advances it (in-order finalize).
                    p_path, _h_img = s.cpred_l2_checkpoint_image()
                    ckpt = TageCheckpoint(
                        p_path, tuple(tage_result.h_i), w.tag_image
                    )
                    if w.terminal_slot >= 0:
                        ckpt = checkpoint_terminal(
                            ckpt, tage_result.slots[w.terminal_slot]
                        )
                    assert s.cpred_chkpt_write.rdy(), (
                        "BPredUnitV2CL §1.6.2a §7: the checkpoint store's "
                        "write_entry buffer refused the finalize map"
                    )
                    s.cpred_chkpt_write(
                        ckpt_idx,
                        BPChkptEntry(valid=True, ghr=ckpt.ghr, ckpt=ckpt),
                    )
            # --- 2A.6 T7b B2a/B2b: `advance front GHR with the FINAL direction bits` --
            # B2a put this walk above the RETRY decision because no retry could cross
            # it; B2b moves it to §3.9's own order — allocate, ADVANCE, absorb, emit,
            # drop — which is below the compare AND below the allocation. Both halves
            # of that move carry weight: a killed window must not advance the front with
            # the shape that was just vetoed (the sequence it pushed is the provisional
            # one), and the front is the committed view, so it moves with the row it
            # belongs to, not before it. The bits themselves are the carried
            # `ghr_seq`/`ghr_n` rather than a re-derivation, which is what "no 2nd
            # lookup" requires of a stage that may not read either array again.
            for i in range(s._cfg_ft_max_branches):
                if i < w.ghr_n:
                    s.cpred_advance_front_req(
                        _make_hist_req(
                            bool((w.ghr_seq >> (w.ghr_n - 1 - i)) & 1)
                        )
                    )
            # §0 I1, evaluated at the cycle the row EXISTS (ADR-0049 §5: left at
            # the predict it "fires on every provisional lookup, because no row
            # exists at stage 1").  One site for the allocating and the
            # continuing window alike, on the row this finalize publishes.  The
            # second view is the record's OWN `tag_image` — the value this
            # window's lookup indexed with — and not `cpred_curr_ghr`: at
            # `bound > 1` a younger window has already pushed its bits into the
            # live register by the time this one finalizes, so comparing against
            # the live register would report the pipeline's depth instead of a
            # stale drain (§0 I1's multi-cycle clause: a branch-less window
            # pushes zero bits, which is exactly why these two images agree in a
            # legal run).
            if row_idx >= 0:
                i1_row = _row_at(row_idx)
                if i1_row is not None and i1_row.valid:
                    i1_h0 = s.cpred_chkpt_ghr(tid, i1_row.ckpt_idx)
                    if i1_h0 != w.tag_image:
                        i1_violation = 1
            if w.count > 0:
                wrow = _row_at(row_idx)
                wrow.ft_wbase = w.window_base
                wrow.ft_bitmap = w.bmap
                # ADR-0050 D4's row bit, one per member: the conjunction of the
                # accept batch read's saturation and THIS stage's, both tested
                # against the row's own provisional direction.  Conjunction, not
                # pair, because its only consumer (D6) withholds BOTH tables'
                # writes or neither, so a bit that is true is a statement about the
                # event, not about a table.
                wrow.sat_bitmap = int(w.l1_sat_dir) & int(l2_sat_dir)
                if w.ras_ck != NO_CKPT:
                    wrow.rasCkIdx = w.ras_ck
                if w.ind_ck != NO_CKPT:
                    wrow.indCkIdx = w.ind_ck
                s.hist_write_entry(row_idx, wrow)
            # --- EMIT (§3.9 / §1.8): the FTQInsertReq-shaped record ----------
            # The one-record-per-tid finalize skid — the read port BAC consumes.
            # `_next_*` because `up_process` is Layer 2-4 and `up_commit` is the
            # ONLY `state_*` writer; BAC reads the committed view, so this
            # register is exactly the "+1" of the window's cost (T3a point 5).
            # With L2 off this register is never written and never non-None.
            # 6c.2b: the TAGE front path advances with the FT's FINAL member
            # keys, once per non-retried finalize.  The checkpoint payload
            # (6c.3) reads the PRE-advance front, which is why this is a
            # buffered command and not a state write here.
            if s._cfg_cpred_l2_is_tage:
                fkeys = [0] * s._cfg_ft_max_branches
                fcount = 0
                term_slot = int(w.terminal_slot)
                for slot in range(s._cfg_ft_max_branches):
                    if (int(w.bmap) >> slot) & 1 and (
                        term_slot < 0 or slot <= term_slot
                    ):
                        fkeys[fcount] = (
                            int(w.window_base) + MIN_INST_SIZE * slot
                        )
                        fcount += 1
                assert s.cpred_l2_finalize_path.rdy()
                s.cpred_l2_finalize_path(fkeys[:fcount])
            s._next_finalized[tid] = BPUFinalizedRecord(
                valid=True,
                tid=tid,
                in_flight_id=w.in_flight_id,
                bb_idx=row_idx,
                start_pc=w.start_pc,
                end_pc=w.end_pc,
                pred_target=w.pred_target,
                terminal_idx=w.terminal_idx,
                is_branch=w.is_branch,
                window_base=w.window_base,
                slots_valid=w.bmap,
            )
            # The row effects go back to `up_process` as this call's RETURN
            # value, which the same pass hands to `_apply_predict_effects`
            # alongside the callee's `_pending_predict` record — so the
            # one-cycle configuration and this one publish `cur_bb_idx`/ANB from
            # ONE function, and the pending buffer stays a callee-only channel
            # (R_VAR).  A return value rather than a second buffer: this block
            # runs in the `@update_once` phase, so nothing it hands over can be
            # silently overwritten and no `rdy()` guard has to account for it
            # (R20 governs callee buffers, not intra-pass handoffs).
            row_effects = (
                row_idx,
                arm_anb,
                allocated,
                w.count,
                i1_violation,
            )
            # The finalize census is paid straight into this pass's accumulator,
            # which `up_process` seeded from `_state_finalize_count` above the
            # kill set.  The dark-mode accept leg cannot do the same (a callee
            # may not write `_next_*`, R19/R_FV05), which is why it marks
            # `_pending_finalize` and this stage does not.
            s._next_finalize_count = s._next_finalize_count + 1
            # --- DROP (§3.9): the window leaves the in-flight set ------------
            # T3a: dropping the head is a POP of the ring, not a clear of one
            # latch — the cursor advances to the next slot, which is also where
            # the next accept lands when the ring runs empty.
            s._next_inflight[tid][head] = None
            s._next_inflight_age[tid][head] = 0
            s._next_inflight_occupancy[tid] = occ - 1
            s._next_inflight_head[tid] = _ring_next(head)
            # --- 2A.4' T5 point 6: the `L1 ⊆ L2` census for THIS window --------
            # Sampled at finalize, the cycle the window is being retired, over
            # both arrays' committed state.  It is a NUMBER, and
            # `assert_should_never_fire` fails the run when it is non-zero, so
            # the invariant is enforced rather than asserted in prose.
            s._next_l1_subset_violation = (
                s._next_l1_subset_violation
                + _l1_subset_violations(w.window_base)
            )
            # --- 2A.4' T5 point 4: §3.9's `L2_hit and L1_miss → L1 ← L2 fill` ---
            # `w.count == 0` IS the L1 miss: BAC read this window out of L1 on
            # the accept cycle and got no members, and the provisional triple in
            # the same record was formed from that empty read.  `l2_resp.count >
            # 0` is the L2 hit, from the probe of that SAME cycle.  Nothing here
            # consults a retry: the fill is capacity-driven and stands on its own
            # (§3.9 keeps it as the LAST line of finalize for that reason).
            l2w = w.l2_resp
            if l2w is not None and l2w.count > 0 and w.count == 0:
                # ADR-0050 D1: the fill no longer threads `tid` — L1's fill buffer
                # is a copy of L2's window content and the array never reads a
                # pending record's thread, so the only thing the argument could
                # carry was a provenance nothing consumed.  The capacity check is
                # still INSIDE the fill rather than a `rdy()` guard here: a fill is
                # the one write in this model that may NOT be silently declined,
                # and a refusal must name itself as a failure.
                _fill_l1_from_l2(w)
            return row_effects

        def _apply_predict_effects(tid, p):
            """§3.1 entry / step 6: the ONE implementation of a window's register effects.

            `p` is `(row_idx, arm_anb, allocated, count, i1_violation)`.  Both
            producers hand the same tuple here — the callee through
            `_pending_predict[tid]`, `_do_finalize` through its return value —
            so `cur_bb_idx`, ANB, the allocation total and the §1.5/2A.8a
            pulses are published identically in the one-cycle and the armed
            configuration.  It writes `_next_*` because it runs inside
            `up_process`, which is the only `@update_once` pass that consumes a
            predict (R19/R_FV05: a CalleeIfcCL may not write `_next_*`, which is
            why the verdict rides in rather than being accumulated at the call).
            """
            # BT5 companion (C-delta1): both call sites guard
            # non-None (the pending slot's `is not None` test, the
            # finalize return's), so the tuple is the value that
            # always arrives; the narrowing binding states that
            # under the bare tuple type (the BT3-E idiom -- the
            # else arm restates the guards' own case and cannot
            # be taken).
            tup: Tuple[int, bool, int, int, int] = (
                p if p is not None else (0, False, 0, 0, 0)
            )
            row_idx, arm, allocated, count, i1_flag = tup
            s._next_cur_bb_idx[tid] = row_idx
            if arm:
                s._next_ANB[tid] = 1
            else:
                s._next_ANB[tid] = 0
            # §1.5 perf pulses: `multimember_ft` proves the k>=2 folding path
            # ran (F-14).
            s._next_alloc_total = s._next_alloc_total + allocated
            # The perf pulses read the CURRENT pass's working copy, not the
            # pre-load, so they count this tick's FT (§1.5).
            s._next_predicted_ft = s._next_predicted_ft + 1
            if count > 1:
                s._next_multimember_ft = s._next_multimember_ft + 1
            # 2A.8a: the same `count`, histogrammed.  `sum(hist[1:]) ==
            # multimember_ft` holds by expression, not by argument.
            assert count <= s._cfg_ft_max_branches, (
                "BPredUnitV2CL §1.2: a window reported more records "
                f"than FT_MAX_BRANCHES (count={count}, "
                f"max={s._cfg_ft_max_branches}) — the histogram "
                "bucket would overflow, and so would the window."
            )
            s._next_ft_k_hist[count] = s._next_ft_k_hist[count] + 1
            # §0 I1: the PREDICATE is evaluated at the predict itself (in
            # `predict_ft` / in `_do_finalize`, on the settled views that lookup
            # used); only the accumulator increment lives here.
            if i1_flag:
                s._next_i1_violation = s._next_i1_violation + 1

        def _buffer_update(req):
            """§1.3: buffer one commit event for this pass.

            The event carries the row idx, the BB-end mark and (commit mode
            only) the member identification fields.  Membership is DERIVED
            from the row's bitmap, never signalled (plan D5).

            C-04: the one-slot-per-tid buffer plus `_update_rdy`'s any-tid
            reduction is the **single-thread** contract.  At MaxThreads > 1
            one tid's pending update closes the port for every tid; that is a
            scope statement, not a per-tid port.
            """
            assert s.cfg_num_threads == 1, (
                "BPredUnitV2CL §1.3: update_req is single-thread scoped; "
                "cfg_num_threads=%d has no defined per-tid update port"
                % s.cfg_num_threads
            )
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
            outstanding windows and the record latched in the skid.

            A squash flushes the FTQ, so a window that finalizes AFTER the
            redirect would re-insert a dead path.  BAC owns the redirect
            (BAC §3.2 P1/P0), so it is the caller that names the tid whose
            in-flight windows die.  Like every other inbound request this only
            MARKS the pending slot; `up_process` — the last consumer of both
            buffers — applies it BEFORE `_advance_inflight`/`_do_finalize`, so
            the killed windows emit nothing, the WHOLE ring is emptied, and the
            carried-over skid entry is cleared.

            T3a: emptying the whole ring is not a detail.  With depth > 1 the
            T2a void cleared one latch and left every younger window alive to
            finalize into a flushed FTQ; §3.9's kill set says ALL in-flight
            windows, so the void now resets the slots, the head cursor and the
            occupancy together.

            No allocation is rolled back (§3.9: "no allocation rollback
            exists"), because a killed window never allocated: the pair is
            spent by finalize and finalize is what this void pre-empts.
            """
            s._pending_void_inflight[tid] = True

        def _notify_ftq_full(tid, level):
            """2A.4' T3b §3.9 / BAC §4.6: BAC's FTQ-full LEVEL for this tid.

            §3.9 puts the FTQ-full test at the head of `finalize(w)` —
            `if pools_short or ftq_full: STALL finalize` — and BAC §4.6's row
            says the same thing from its own side: "FTQ full | checked at
            **finalize**; a full FTQ stalls finalize and transitively `ready`".
            This block cannot evaluate that itself: the FTQ is BAC's child, not
            ours, and §1.8's message table gives this block no view of it.  So
            BAC informs us, once per cycle, with the level it observed AFTER its
            own post-insert check — the same `ftq_is_full(tid)` that latched its
            `FTQFull` status, so the two can never disagree.

            It is a LEVEL, not a handshake: BAC re-drives it every cycle, high
            while its FTQ is full and low when it is not, so "stop informing"
            IS the clearing and there is no second mechanism to keep in sync
            (which is what makes the pairing with `void_inflight` sound rather
            than accidental: that one is an idempotent mark, this one is
            re-written, and neither needs an explicit clear from the caller).

            Like every other inbound request this only writes `_pending_*`; a
            CalleeIfcCL may not write `_next_*` (R19/R_FV05).  `up_process` is
            the level's only consumer: it publishes `_next_ftq_full[tid]` and
            `_do_finalize` reads THAT, so the stall is same-cycle with the
            report — `U(bac.up_tick) < U(bpu.up_process)` (frontend_cl.py:389)
            puts the report ahead of the finalize of the same cycle, and
            without that edge the stall would land a cycle late, which is
            exactly the window-T3b-closes.
            """
            s._pending_ftq_full[tid] = bool(level)

        # --- rdy() guards -------------------------------------------------
        def _predict_rdy():
            # §1.1 (BT3-A): the dark leg's guard.  `rdy()` is True for
            # the one call per FT per cycle; TRUE backpressure is the
            # `hist_full` flag on the response.  The guard rejects a
            # SECOND call in the same tick (a protocol violation)
            # rather than silently overwriting the buffered request --
            # the buffer the dark callee writes is `_pending_predict`.
            # The armed leg's terms (the in-flight bound, the TAGE
            # accept slot) live on `predict_ft_accept`'s guard below:
            # BT3-A separated the one guard along the same `l2`
            # branch the derivation separates on.
            for tid in range(s.cfg_num_threads):
                if s._pending_predict[tid] is not None:
                    return False
            return True

        def _predict_accept_rdy():
            # §1.8 (BT3-A): the accept leg's guard -- §1.8's `ready`.
            # With the transport armed the accept leg does NOT write
            # `_pending_predict` (the row it names does not exist
            # yet), so the buffered request this guard protects is
            # the in-flight ring: a window is outstanding from its
            # accept until `_do_finalize` pops it, and the bound is
            # the ring's depth.  R20 -- `rdy()` checks the buffer the
            # callee actually writes, which is `_pending_inflight[tid]`
            # counted against `_state_inflight_occupancy[tid]`, asked
            # through `_ready_now(tid)`: the bound has ONE predicate
            # and `rdy()` is its ANY-tid reduction.
            #
            # 6c.2b: the TAGE accept request is the second slot this
            # callee fills; a second accept before the pass that
            # issues it would overwrite the first, so the guard
            # covers it too.
            for tid in range(s.cfg_num_threads):
                if s._pending_tage_req[tid] is not None:
                    return False
                if not _ready_now(tid):
                    return False
                if s._cfg_cpred_l2_is_tage and not _tage_accept_admissible(
                    tid
                ):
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

        # --- 2A.6 T7c: the ONE predicate behind §1.8's `ready`, which IS
        #     `predict_ft_accept.rdy()` (the port that row describes is this
        #     own guard — no separate signal), and behind the callee's over-accept
        #     raise.  Declared here so `_predict_accept_rdy`, which sits above the
        #     surface, reduces it instead of restating it. ----------------
        def _ready_now(tid):
            """2A.6 T7c / §1.8: the predicate `predict_ft_accept.rdy()` answers with.

            §1.8's row is `ready | BPU -> BAC | 1 | Deasserted at the in-flight
            bound, and TRANSITIVELY when finalize stalls (§3.9)`.  That signal is
            `predict_ft_accept`'s own `rdy()`, not a second port: a caller that
            send a request when a flag is low is exactly what a CL guard means,
            and two surfaces saying the same thing is two surfaces that can drift.
            §1.8's row is therefore about ARITY, not about a new interface — the
            spec's port table lists it as a signal because the spec's tables list
            every edge; in CL the edge is the guard on the request it gates.

            The bound term is the direct one and the stall reaches it transitively
            through the ring filling, NOT through a second condition: a `ready` that
            also tested the pools would deassert for windows that need no row and
            stall a productive fetch.  It is a pure read of the same
            pending-inclusive view the accept leg uses, so BAC's hold decision and
            the callee's raise cannot disagree about the cycle they are made in.

            Under `cfg_l2_enable=False` this answers True: the one-cycle
            configuration has no in-flight bound (§6.1's table is the truth there
            and `hist_full` is its backpressure), and the transport's dark run
            must stay bit-for-bit what it was.
            """
            if not s._cfg_l2_enable:
                return True
            return not _inflight_at_bound(tid)

        # --- The frozen §1.1-§1.5 port surface ----------------------------
        def _all_window_banks_ready():
            """`btb_window_req.rdy()` — the AND over the per-bank read ports.

            ADR-0050 D1 / #52.  This port has no address in its request until the
            request arrives, so it cannot name the bank a read would promote in;
            the only two array-wide answers are ANY and AND.  The array used ANY,
            which is the §1(a) silent drop wearing a guard: a read accepted because
            a SIBLING bank was free was then routed to a full one and its MRU
            promotion vanished.  AND is the honest half — refusing a read because
            another bank is busy costs a cycle and states nothing false — and
            `_btb_window` asserts the routed port so a call that skipped the guard
            fails by name.

            The AND is EXACT while one window read is issued per cycle, which is
            the configuration §1.8 fixes (maxFTPerCycle=1, and BAC's hold at
            `predict_ft.rdy()` issues at most one read per thread per cycle).
            Beyond that it is coarser than the per-bank truth, and the correction
            is to put the bank index on this port's own surface, not to weaken the
            guard back to ANY.

            `_pending_btb_window_hit` (§1.5 pulse) is not a slot with availability
            — it is an accumulator the consumer (`up_process`) zeroes every pass,
            so it is always writable and no guard can cover it.  Same shape as the
            bank's own `window_req` R20 waiver.
            """
            for b in range(s._cfg_btb_l1_num_banks):
                if not s.btb_window_req_caller[b].rdy():
                    return False
            return True

        # cl_check: allow=R20
        s.btb_window_req = CalleeIfcCL(
            method=_btb_window,
            rdy=_all_window_banks_ready,
            Type=BTBWindowReq,
        )
        s.predict_ft = CalleeIfcCL(
            method=_predict_ft, rdy=_predict_rdy, Type=BPUPredictFTReq
        )
        # BT3-A: the armed leg's own port (§1.8) -- the accept-stage
        # twin of `predict_ft` (§1.1), split along the configuration
        # branch the derivation already separates on.  §1.8's `ready`
        # is this port's guard (`_predict_accept_rdy`).
        s.predict_ft_accept = CalleeIfcCL(
            method=_predict_ft_accept,
            rdy=_predict_accept_rdy,
            Type=BPUPredictFTReq,
        )

        def _finalized_record_method(tid=0):
            """2A.4' T1: the one-deep finalize skid, as a settled
            `_state_*` read.

            The record `_do_finalize` emitted, or `None`.  T2's consume
            leg (`bac_v2_cl._consume_finalized`) is its consumer and
            reads THIS view, never `_next_finalized`: the composition
            edge `U(bac.up_tick) < U(bpu.up_process)` means a record
            the BPU produced in the same cycle is not readable by BAC
            until the next one, which is what `predict_latency >= 1`
            means.  A read of committed state, exactly like
            `cur_bb_idx_value`/the F-72.1 evaluator, so it is only
            meaningful between passes.
            """
            return s._state_finalized[tid]

        s.finalized_record = CalleeIfcCL(
            method=_finalized_record_method, rdy=lambda: True, Type=None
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
        # 2A.4' T3b: the §3.9 `ftq_full` term of the finalize stall.  Also
        # always-ready and also NOT a queue: it carries one level per tid that
        # the caller re-drives every cycle, so a second call in the same tick
        # just restates it (and a tick with no call leaves the previous level,
        # which is exactly what a level means).
        # cl_check: allow=R20  (same shape as `void_inflight` above: a
        # re-driven level, not a slot with an occupancy protocol; there is no
        # buffer for a guard to screen.)
        s.notify_ftq_full = CalleeIfcCL(
            method=_notify_ftq_full, rdy=lambda: True, Type=None
        )
        # 2A.6 T7b B2b — §1.8's `retry` row, BPU -> BAC, as the read BAC performs
        # before generation. It is a PULLED one-cycle level rather than a pushed
        # message for one structural reason: BAC constructs this block, so a push
        # would need a caller port on the child wired to a callee on the parent —
        # a new wiring direction for this pair — while `finalized_record`,
        # `hist_is_reachable` and the rest of the BPU's output side are already
        # reads BAC drives from its own `up_tick`. §4.6's law ("the retry signal is
        # consumed BEFORE generation") is a statement about which cycle reads it,
        # and a read at the top of that cycle satisfies it exactly. The payload is
        # §1.8's `{in_flight_id, window_base}` in full, so nothing about the row is
        # lost — and per #43's precedent on `ready`, a table row that names an edge
        # is not a mandate for a second surface that can drift.
        # cl_check: allow=R20  (a pure read of committed state: no buffer, so no
        # occupancy for a guard to screen.)
        def _retry_pending_method(tid: int) -> Optional[BPURetryReqV2]:
            return s._state_retry_info[tid]

        s.retry_pending = CalleeIfcCL(
            method=_retry_pending_method,
            rdy=lambda: True,
            Type=None,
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
                s._pending_resolve[t] is None for t in range(s.cfg_num_threads)
            ),
            Type=None,
        )

        # ADR-0057 §6: the BAC training FILTER QUERY.  Evaluates the
        # ADR-0050 D6 predicate against the LIVE row — the same inputs
        # _do_resolve sees at drain time (the predicate is a pure
        # function of the row's finalize-stamped sat_bitmap and the
        # event, and the row cannot change between query and drain
        # without the entry going stale, which BAC's drain-time anchor
        # check catches) — and reports what the event still OWES:
        #   counter_write_owed: trains (cond class ∧ (resident ∨ taken))
        #                       ∧ ¬D6-skip
        #   install_owed:       taken ∧ update_btb_at_resolve
        #   tage_work_owed:     cond class ∧ a TAGE engine configured
        #                       (Decision 14 pass-through: under TAGE the
        #                       useful/allocation work is owed even when
        #                       the counter write is D6-skippable, so BAC
        #                       never filter-drops a TAGE event)
        # _do_resolve's own D6 application at drain stays authoritative
        # (ADR-0057 §6).  An unreachable/invalid anchor answers ALL-OWED:
        # the query never drops on uncertainty (BAC anchor-validates
        # separately and raises there, as before).
        # cl_check: const_func
        def _make_train_filter_owed(
            counter_write_owed, install_owed, tage_work_owed
        ):
            return TrainFilterOwed(
                counter_write_owed=counter_write_owed,
                install_owed=install_owed,
                tage_work_owed=tage_work_owed,
            )

        # cl_check: allow=R20  (a pure read, like retry_pending.)
        def _train_filter_query(ev) -> TrainFilterOwed:
            _all_owed = _make_train_filter_owed(True, True, True)
            tid = ev.bc_resolve_tid
            anchor = ev.bc_resolve_bb_idx
            if (
                anchor is None
                or anchor < 0
                or anchor >= s._cfg_hist_depth
                or not s.hist_is_reachable(tid, anchor)
            ):
                return _all_owed
            row = _row_at(anchor)
            if row is None or not row.valid:
                return _all_owed
            pc = int(ev.bc_resolve_pc)
            size = int(ev.bc_resolve_inst_size)
            taken = bool(ev.bc_resolve_taken)
            bt = int(ev.bc_resolve_branch_type)
            resident = _btb_resident(row, pc, size)
            trains = _is_cond_class(bt) and (resident or taken)
            ft_off = _member_ft_off(row, pc, size)
            skip = (
                resident
                and (not bool(ev.bc_resolve_mispredict))
                and ((int(row.sat_bitmap) >> ft_off) & 1) == 1
            )
            return _make_train_filter_owed(
                bool(trains and not skip),
                bool(taken and s._cfg_update_btb_at_resolve),
                bool(
                    _is_cond_class(bt)
                    and (
                        str(s.cfg_cpred_type).upper() == "TAGE"
                        or s._cfg_cpred_l2_is_tage
                    )
                ),
            )

        s.train_filter_query = CalleeIfcCL(
            method=_train_filter_query, rdy=lambda: True, Type=None
        )

        # ADR-0057 §6: PER-THREAD resolve rdy.  The resolve_req rdy above
        # stays the all-threads conjunction (its other callers' contract);
        # BAC drains per thread and needs the per-thread answer as a
        # pulled read — retry_pending's shape.
        # cl_check: allow=R20  (a pure read of committed state.)
        s.resolve_rdy_tid = CalleeIfcCL(
            method=lambda tid: s._pending_resolve[tid] is None,
            rdy=lambda: True,
            Type=None,
        )

        # ADR-0057 §6 point 2 (2026-11-26): BAC's pull of the release
        # record — returns the hist rows freed for `tid` since BAC's
        # last pull and clears the record (consume-on-read; the record
        # is held state, so a pull that lands a cycle late loses
        # nothing).  BAC runs this pull BEFORE its train-buffer drain
        # (Amendment A ordering): a row freed in this block's pass can
        # be reallocated in the next SM pass and finalized ~2 cycles
        # after the free, so the pull must land ahead of any drain
        # that could meet the reallocated row.
        def _released_rows_take(tid):
            taken = s._pending_released_rows[tid]
            s._pending_released_rows[tid] = []
            return taken

        # Consume-on-read: the callee's only write replaces the
        # record with an empty list, so there is no pending-overwrite
        # hazard for rdy to guard.
        s.released_rows_tid = CalleeIfcCL(  # cl_check: allow=R20
            method=_released_rows_take, rdy=lambda: True, Type=None
        )

        # ADR-0057 §6: BAC's selective-clear ordering test — is the
        # entry at (bb_idx, pc) NOT YOUNGER than the bound (bound_bb_idx,
        # bound_pc)?  Walks the thread's history list from its head (the
        # oldest row; next_ptr walks younger): the entry is not-younger
        # iff it is met at or before the bound; same row → the pc test
        # (bound_pc None = the whole bound row is not-younger, matching
        # hist_squash_to freeing only strictly-younger rows).  An entry
        # (or bound) not in the list answers False — order unprovable is
        # treated as younger, the safe direction for a buffer clear.
        # cl_check: allow=R20  (a pure read, like retry_pending.)
        def _resolve_entry_not_younger(
            tid: int,
            bb_idx: int,
            pc: int,
            bound_bb_idx: int,
            bound_pc: Optional[int],
        ) -> bool:
            walk = s.hist_head(tid)
            for _i in range(s._cfg_hist_depth):
                if walk == s._cfg_INVALID:
                    break
                if walk == bb_idx and walk == bound_bb_idx:
                    if bound_pc is None:
                        return True
                    return int(pc) <= int(bound_pc)
                if walk == bb_idx:
                    return True
                if walk == bound_bb_idx:
                    return False
                walk = s.hist_next_ptr(walk)
            return False

        s.resolve_entry_not_younger = CalleeIfcCL(
            method=_resolve_entry_not_younger, rdy=lambda: True, Type=None
        )
        s.drain_complete_req = CalleeIfcCL(
            method=_drain_complete, rdy=lambda: True, Type=None
        )

        def _train_both_tables(key, taken, ckpt_idx, skip=False, tid=0):
            """2A.4' T6 point 5 / RULING 2026-09-30: the resolve trains BOTH
            counter tables, and a collision follows §3.9's port priority with a
            COUNTED DROP.

            The ruling settled the per-array question the plan left as this
            package's only genuine gap ("does the resolve train L1 and L2, or
            only L2?") as BOTH, on measurement grounds rather than area: an L1
            that drifts stale against the committed path makes L1 and L2 disagree
            for a reason the MODEL introduced, and the retry census T6/T7 exist
            to read would then be an artifact of the training rule.

            One event, one writer, unchanged (§10's first bullet): this is still
            the resolve, still the only counter writer in the model, and the
            image is still the retained row's checkpoint (I1 / the H0-reader
            rule).  Both tables read the SAME image — cPred-L2 resolves
            `ckpt_idx` through the owner's list, so "trains both" cannot mean
            "trains twice at two different histories".

            The pair is not atomic, and that is the ruling's second half. ADR-0050
            D5 names the two resources that can refuse a leg, and they are counted
            apart because they mean different things: `cpred_lN_train_law_skipped`
            is §3.8's one-write-per-cycle LAW (commitWidth is 8, so this is
            ordinary traffic and a STATISTIC), and `cpred_lN_train_skid_full` is
            the arrival SKID refusing — a counter has no re-attempt, so that one
            stays a should-never-fire. A resolve that reached one table only
            raises `cpred_train_pair_skew`, so the skew the ruling forbids being
            SILENT is visible instead — and attributed, because the losing leg's
            cause is counted at the same site.
            so the skew the ruling forbids being SILENT is visible instead.
            Read-first (§7.1) is what makes the finalize's vetting read and this
            write compatible: the read takes `_state_counters`, this takes
            `_next_counters`, and `up_process` runs finalize before the resolve.

            **ADR-0050 D6, ENABLED (2A.8d): a filtered event issues nothing at
            all.**  `skip` is the row's ONE saturation bit, and where it is set the
            event is dropped HERE — before either table is addressed, before either
            port is asked, before any read.  That placement is the whole point, and
            it is why the decision cannot live in a table: a 2-bit counter's RMW
            read IS a port access, so a table-side filter would skip the write and
            still pay for the read, which buys nothing.  (§7.1 counts "one batch
            read + one train write" per cycle and has never charged the RMW's read;
            D6 is what makes that omission cost something.)

            ONE bit for the PAIR, per the RULING 2026-10-03 that replaced ADR-0050
            R2's per-table bit: the filter withholds both writes or neither, so the
            row's bit is a statement about the training event, and the conjunction is
            formed at finalize where both terms exist.  Two consequences are load-
            bearing and are pinned in `test_bpu_v8d_train_filter.py`: a leg can no
            longer be filtered alone, so `cpred_train_pair_skew` keeps its original
            port-only meaning with no `_filtered` sibling; and BOTH terms are tested
            against the row's PROVISIONAL direction rather than each table's own —
            an AND of per-table-direction bits would be 1 exactly when the tables
            disagree in opposite saturation (L1 at 3, L2 at 0), and withholding the
            L2 write there is not a delayed step but a permanent one, since only that
            write could move the cell whose value keeps the bit set.

            Skipping also removes the model's only RUNTIME witness of a stale bit:
            shadow could grade one only because it paid for the read D6 now avoids.
            What remains is the argument, and the merged bit makes it joint.  A skip
            that turns out wrong leaves ONE cell a step below saturation; the
            direction (the MSB) is identical either way, so no prediction and no cycle
            changes; and the next occurrence re-reads BOTH cells, so the AND fails and
            both legs are trained — the already-saturated one by a step that is itself
            a no-op (`min(3+1,3)`, `max(0-1,0)`).  A single event therefore pays back
            the whole debt in both tables at once.
            """
            tage = s._cfg_cpred_l2_is_tage
            if skip:
                s._next_cpred_train_filtered = s._next_cpred_train_filtered + 1
                if not tage:
                    return
                # TAGE §5: the row's bit is the PROVIDER-only D6 sample.  The
                # event still executes the useful update, both allocations and
                # the base, so it is issued with `d6_sat`; the L1 leg keeps the
                # pair-level filter (its write is withheld).
            if skip:
                placed_l1 = 0
            elif (not s._cpred_l1_train_claim) and s.cpred_train_req.rdy():
                s.cpred_train_req(_make_train_req(key, taken, ckpt_idx))
                s._cpred_l1_train_claim = True
                placed_l1 = 1
                s._next_cpred_l1_train_writes = (
                    s._next_cpred_l1_train_writes + 1
                )
            else:
                placed_l1 = 0
                # ADR-0050 D5: two different resources refuse here, and the old
                # single counter made them indistinguishable.  A held claim is
                # §3.8's one-write-per-cycle LAW: commitWidth is 8, so two
                # resolves landing in one cycle is ordinary traffic and this leg
                # is a STATISTIC.  A `train_req` that is not rdy() is the SKID:
                # a counter has no re-attempt, so that leg stays a
                # should-never-fire.  The law wins the attribution when both
                # hold, because the law is the nearer cause and counting the skid
                # too would double-report one refusal.
                if s._cpred_l1_train_claim:
                    s._next_cpred_l1_train_law_skipped = (
                        s._next_cpred_l1_train_law_skipped + 1
                    )
                else:
                    s._next_cpred_l1_train_skid_full = (
                        s._next_cpred_l1_train_skid_full + 1
                    )
            if not s._cfg_l2_enable:
                # The one-cycle configuration has ONE counter table, so there is
                # no pair to skew and no second table to train; the censuses above
                # are the whole statement.
                return
            if tage:
                # 6c.3b: the spec-shaped port.  The TAGE reads the row's
                # checkpoint map for the event's H_i and recomputes provider/
                # alternate from the tables (S16); `skip` is its provider-only
                # D6 sample.  A false return is the bank-buffer refusal (D5:
                # held, never dropped) — counted as the should-never-fire skid
                # until the hold lands in 6c.3b.2.
                placed_l2 = 0
                if (not s._cpred_l2_train_claim) and s.cpred_l2_train_tage.rdy():
                    accepted = s.cpred_l2_train_tage(key, taken, ckpt_idx, skip)
                    if accepted:
                        s._cpred_l2_train_claim = True
                        placed_l2 = 1
                        s._next_cpred_l2_train_writes = (
                            s._next_cpred_l2_train_writes + 1
                        )
                    elif s._next_pending_tage_train[tid] is None:
                        # D5: the bank buffers refused; HOLD the whole event.
                        s._next_pending_tage_train[tid] = (
                            key,
                            taken,
                            ckpt_idx,
                            skip,
                        )
                    else:
                        s._next_cpred_l2_train_skid_full = (
                            s._next_cpred_l2_train_skid_full + 1
                        )
                else:
                    placed_l2 = 0
                    if s._cpred_l2_train_claim:
                        s._next_cpred_l2_train_law_skipped = (
                            s._next_cpred_l2_train_law_skipped + 1
                        )
                    elif s._next_pending_tage_train[tid] is None:
                        s._next_pending_tage_train[tid] = (
                            key,
                            taken,
                            ckpt_idx,
                            skip,
                        )
                    else:
                        s._next_cpred_l2_train_skid_full = (
                            s._next_cpred_l2_train_skid_full + 1
                        )
                # The pair-skew census is the gshare pair's.  With the TAGE the
                # L1 is filtered by the pair rule while the TAGE event still
                # executes its non-provider writes, so that combination is the
                # DESIGNED D6 behaviour, not a skew.
                if (not skip) and placed_l1 != placed_l2:
                    s._next_cpred_train_pair_skew = (
                        s._next_cpred_train_pair_skew + 1
                    )
                return
            if (not s._cpred_l2_train_claim) and s.cpred_l2_train_req.rdy():
                s.cpred_l2_train_req(_make_train_req(key, taken, ckpt_idx))
                s._cpred_l2_train_claim = True
                placed_l2 = 1
                s._next_cpred_l2_train_writes = (
                    s._next_cpred_l2_train_writes + 1
                )
            else:
                placed_l2 = 0
                if s._cpred_l2_train_claim:
                    s._next_cpred_l2_train_law_skipped = (
                        s._next_cpred_l2_train_law_skipped + 1
                    )
                else:
                    s._next_cpred_l2_train_skid_full = (
                        s._next_cpred_l2_train_skid_full + 1
                    )
            # ADR-0050 D5: this fires on ANY one-sidedness, and the ruling keeps it
            # a should-never-fire but demands ATTRIBUTION -- the losing leg's cause
            # is already counted above, so the report names which table refused and
            # whether it was the law or the skid.  Note the claim is per TABLE (R2
            # made L1 and L2 separate ports, #45), so a law skip on one leg and a
            # place on the other is reachable: that pairing is what this counter
            # will show if the two tables' ports disagree about a cycle's budget.
            if placed_l1 != placed_l2:
                s._next_cpred_train_pair_skew = (
                    s._next_cpred_train_pair_skew + 1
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
            if row is None or not row.valid:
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
            resident = _btb_resident(row, pc, size)
            # ADR-0049 §9 / ruling S6 as implemented: condition 5b's agreement test
            # is evaluated by `BTBv2CL._write_cell`, which is the only holder of the
            # record, so every taken resolve EMITS an install and the array keeps or
            # repairs.  The residency term survives only where it belongs -- the
            # training predicate below, which decides whether a counter exists to
            # train at all.
            arms = taken
            if _is_cond_class(bt) and (resident or arms):

                s._next_resolve_train = s._next_resolve_train + 1
                # ADR-0050 D6, ENABLED (2A.8d).  Three conjuncts, and the first is
                # not cosmetic: `ft_off` clamps an out-of-window PC to 0, so without
                # `resident` a bit of some other branch's slot would decide this
                # branch's training — the same clamping hazard the residency
                # primitive exists to close.  `not mispredict` is the filter's
                # exemption AND its direction source at once: on a correct
                # prediction the predicted direction is the resolved one, which is
                # why no `pred_dir` field is needed — and, per the 2026-10-03
                # ruling, why the row's single bit is sampled against that same
                # provisional direction in BOTH provider tables rather than against
                # each table's own.
                ft_off = _member_ft_off(row, pc, size)
                skip = (
                    resident
                    and (not bool(ev.bc_resolve_mispredict))
                    and ((int(row.sat_bitmap) >> ft_off) & 1) == 1
                )
                _train_both_tables(
                    last2byte_key(pc, size),
                    taken,
                    row.ckpt_idx,
                    skip,
                    tid,
                )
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
                    row.ckpt_idx,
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
            # C-06 (2026-10-31): this function enforces VALIDITY (non-None)
            # and LIVENESS (reachable from the hist head).  It does NOT check
            # IDENTITY -- that the row belongs to the committing instruction.
            # Identity is the producer's obligation (BAC §0.1 req 4); a
            # live-but-wrong row would pass, and no identity token exists.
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
            row_valid = row is not None and row.valid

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
            if anchor_idx < 0 or row is None or not row.valid:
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
                h0 = s.cpred_chkpt_ghr(tid, row.ckpt_idx)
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
                k_cnt = _kcnt_of(row, z_pc, z_size)
                if k_cnt > 0:
                    s._next_k_cnt_nonzero = s._next_k_cnt_nonzero + 1
                g_new = _gprime_of(row, int(h0), k_cnt, z_taken)

                # --- step 3: set_ghr (visible at the edge; survives step 5's
                #     truncation because `squash_to` writes no register) ----
                s.cpred_set_ghr_req(_make_set_ghr_req(g_new))

                # 6c.3c: the TAGE path's corrective (§6): restore raw P from
                # the anchor's map, then re-apply the row's leading resident
                # keys and Z's own key in program order — the path analogue of
                # `g'`.  A bulk squash (type 0) has no Z and leaves the path to
                # the pipeline flush.
                if s._cfg_cpred_l2_is_tage:
                    payload = s.cpred_chkpt_payload(tid, row.ckpt_idx)
                    if payload is not None:
                        leading = [0] * s._cfg_ft_max_branches
                        lead_n = 0
                        ft_off = _member_ft_off(row, z_pc, z_size)
                        ft_wbase = int(row.ft_wbase)
                        for slot in range(s._cfg_ft_max_branches):
                            if slot < ft_off and (
                                (int(row.ft_bitmap) >> slot) & 1
                            ):
                                leading[lead_n] = (
                                    ft_wbase + MIN_INST_SIZE * slot
                                )
                                lead_n += 1
                        assert s.cpred_l2_squash_path.rdy(), (
                            "BPredUnitV2CL §6: the TAGE path port refused the "
                            "corrective; one squash per cycle is the budget"
                        )
                        s.cpred_l2_squash_path(
                            payload,
                            leading[:lead_n],
                            last2byte_key(z_pc, z_size),
                        )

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
                # ADR-0057 §6 point 2: record each truncated row in
                # BAC's held release record (see
                # `_pending_released_rows`).  The anchor itself is NOT
                # recorded — `hist_squash_to` frees strictly-younger
                # rows only, and the anchor's own buffered training
                # must survive its squash (Decision 15).
                s._pending_released_rows[tid].append(int(walk))  # cl_check: allow=R24 -- Bounded append: held release record, bounded by rows freed between BAC pulls.
                walk = s.hist_next_ptr(walk)
            s.hist_squash_to(tid, anchor_idx)
            s._next_rel_squash = s._next_rel_squash + truncated
            # F-72.1: rows this truncation just freed cannot be orphans —
            # clear their pending bits in the same pass (the evaluator ran
            # before the drains, so any bit it added this pass is visible).
            s._next_sq_orphan_pending[tid] = (
                s._next_sq_orphan_pending[tid] & ~pair_bits
            )
            if row.rasCkIdx != NO_CKPT:
                s.ras_squash_to_req(_make_ras_squash_req(tid, row.rasCkIdx))
            if s._cfg_ipred_enabled and row.indCkIdx != NO_CKPT:
                s.ipred_squash_to_req(
                    _make_ipred_squash_req(tid, row.indCkIdx)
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
            if row.ckpt_idx != NO_CKPT:
                s.cpred_squash_to_req(_make_squash_to_req(row.ckpt_idx))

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
                        # §0.2(2) again: `key + 2`, one expression with the
                        # predict leg's push instead of a second formula for it.
                        _make_push_req(
                            tid, last2byte_key(z_pc, z_size) + MIN_INST_SIZE
                        )
                    )
                    if push is not None:
                        # The fresh checkpoint's index lands immediately after
                        # the anchor; record it on the row so the row remains
                        # the single description of what it owns (§2.1).
                        rrow = _row_at(anchor_idx)
                        rrow.rasCkIdx = int(push.ras_push_bb_idx)
                        s.hist_write_entry(anchor_idx, rrow)
                elif z_bt == int(BranchType.Return):
                    pop = s.ras_pop_req(_make_pop_req(tid))
                    if pop is not None and not pop.ras_pop_empty:
                        rrow = _row_at(anchor_idx)
                        rrow.rasCkIdx = int(pop.ras_pop_bb_idx)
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
                        row.indCkIdx,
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
            if s.sq_flush_query.rdy.method is None:
                # No FTQ wired (standalone block tests): nothing to pair
                # against; the counter stays silent.
                return
            for tid in range(s.cfg_num_threads):
                pseq = s._state_sq_pair_seq[tid]
                # F-09/G6: the FTQ's committed flush record is read through
                # its getter, never by reaching into `_state_sq_flush_*`.
                flush_bits, fseq = s.sq_flush_query(tid)
                if (
                    pseq == s._state_sq_pair_checked[tid]
                    or fseq == s._state_sq_flush_checked[tid]
                ):
                    # This tid has no NEW pair, no NEW flush, or one half is
                    # still waiting for its partner (retry path) — wait.
                    continue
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
            # ADR-0057 §6 point 2: record the freed head row in BAC's
            # held release record (see `_pending_released_rows`).
            s._pending_released_rows[tid].append(int(head))  # cl_check: allow=R24 -- Bounded append: held release record, bounded by rows freed between BAC pulls.
            if row is not None and row.valid:
                if row.ckpt_idx != NO_CKPT:
                    s.cpred_train_release_head(tid)
                if row.rasCkIdx != NO_CKPT:
                    s.ras_commit_req(
                        _make_ras_commit_req(tid, False, 0, row.rasCkIdx)
                    )
                if s._cfg_ipred_enabled and row.indCkIdx != NO_CKPT:
                    s.ipred_commit_req(
                        _make_ipred_commit_req(tid, row.indCkIdx)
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
            last two arrive through the block's query ports (the ROB's
            in-flight count, BAC's pending squash): the
            conjunction is a legal TRANSIENT whenever instructions are still in
            flight or a squash is still reordering the queue -- a full arena is
            ordinary backpressure, not a hang.
            """
            if s.rob_inflight_query.rdy.method is None \
                    or s.bac_squash_query.rdy.method is None:
                # Standalone block tests have no ROB and no BAC wired: the
                # two control-side conjuncts are UNKNOWN, so the detector
                # stays silent (the same convention as
                # `_evaluate_squash_pairs`).
                s._next_stall_cycles[tid] = 0
                return
            # 2A.6 T7c: which signal says "the front end is blocked on THIS
            # block" depends on the configuration, because T7c retired the armed
            # `hist_full` reject.  One-cycle: pools-short surfaces as a REFUSED
            # predict.  Armed: pools-short surfaces as a finalize that is DUE and
            # does not drain (`_next_finalize_stalled`), and an armed
            # `predict_refused` means only the in-flight bound — which is not a
            # hang, because the ring drains as soon as finalize emits.  Reading
            # the wrong term here would make the detector blind in exactly the
            # configuration that has the new deadlock shape.
            blocked = (
                s._next_finalize_stalled[tid] == 1
                if s._cfg_l2_enable
                else s._next_predict_refused[tid] == 1
            )
            stalled = (
                _live_row_count(tid) >= s._cfg_hist_depth
                and blocked
                and s.rob_inflight_query(tid) == 0
                and s.bac_squash_query(tid) is None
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

        def _flush_tage_pipeline():
            assert s.cpred_l2_flush.rdy()
            s.cpred_l2_flush()

        def _pay_owed_tage_flush():
            # A between-tick void is applied by `up_commit`, which cannot call
            # the TAGE port; the edge publishes the obligation and this helper
            # pays it in the next pass, before any accept.  Nested for the same
            # reason `_issue_tage_accepts` is: the L2-dark configuration must
            # never resolve `cpred_l2_*` at elaboration.
            if s._state_tage_flush_owed:
                _flush_tage_pipeline()
            s._next_tage_flush_owed = False

        def _reoffer_tage_train():
            # 6c.3b.2 (D5): a refused TAGE train is held and re-offered ahead of
            # this pass's resolve, so a newer event can never displace it.
            for tid in range(s.cfg_num_threads):
                held = s._next_pending_tage_train[tid]
                if held is not None:
                    if s.cpred_l2_train_tage.rdy() and s.cpred_l2_train_tage(
                        held[0], held[1], held[2], held[3]
                    ):
                        s._next_pending_tage_train[tid] = None
                        s._next_cpred_l2_train_writes = (
                            s._next_cpred_l2_train_writes + 1
                        )

        def _issue_tage_accepts():
            for tid in range(s.cfg_num_threads):
                treq = s._pending_tage_req[tid]
                if treq is not None:
                    assert s.cpred_l2_window_accept.rdy(), (
                        "BPredUnitV2CL §1.6.2a: the TAGE window port refused "
                        "an accepted window after finalize"
                    )
                    s.cpred_l2_window_accept(
                        treq[0], s._cfg_slot_count, treq[1], True
                    )
                    s._pending_tage_req[tid] = None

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
                s._next_pending_tage_train[tid] = s._state_pending_tage_train[
                    tid
                ]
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
                # 2A.4' T3b: the FTQ-full LEVEL.  The shadow starts from the
                # committed register exactly like every other `_next_*`, and the
                # finalize block below publishes this pass's `notify_ftq_full`
                # level over it — so a cycle in which the caller drove the level
                # finalizes on what the caller said, and a caller that says
                # nothing leaves the previous level in force (which is what a
                # level IS; there is no pulse to decay).
                s._next_ftq_full[tid] = s._state_ftq_full[tid]
            s._next_alloc_total = s._state_alloc_total
            s._next_accept_count = s._state_accept_count
            s._next_finalize_count = s._state_finalize_count
            # 2A.4' T5: the L2 access path's accumulators are loaded exactly like
            # the transport's three, because they are the same kind of thing —
            # `_next_*` working copies one pass increments and `up_commit`
            # commits.  `fill_count`/`btb_l1_fill_port_lost`/
            # `btb_dual_install_queue_full`/`l1_subset_violation` are
            # written by the finalize block below; `l2_reads`/`l2_hits` are paid
            # from the callee's pending counts.
            s._next_l2_reads = s._state_l2_reads
            s._next_l2_hits = s._state_l2_hits
            s._next_fill_count = s._state_fill_count
            s._next_btb_l1_fill_port_lost = s._state_btb_l1_fill_port_lost
            s._next_btb_dual_install_queue_full = (
                s._state_btb_dual_install_queue_full
            )
            s._next_l1_subset_violation = s._state_l1_subset_violation
            # 2A.4' T6: the cPred-L2 censuses are loaded exactly like the T5
            # ones — same kind of thing (`_next_*` working copies this pass
            # increments, committed by `up_commit`).
            s._next_cpred_l2_reads = s._state_cpred_l2_reads
            s._next_member_disagreements = s._state_member_disagreements
            s._next_l2_new_members = s._state_l2_new_members
            s._next_cpred_l1_train_writes = s._state_cpred_l1_train_writes
            s._next_cpred_train_filtered = s._state_cpred_train_filtered
            s._next_cpred_l2_train_writes = s._state_cpred_l2_train_writes
            s._next_cpred_l1_train_law_skipped = (
                s._state_cpred_l1_train_law_skipped
            )
            s._next_cpred_l1_train_skid_full = (
                s._state_cpred_l1_train_skid_full
            )
            s._next_cpred_l2_train_law_skipped = (
                s._state_cpred_l2_train_law_skipped
            )
            s._next_cpred_l2_train_skid_full = (
                s._state_cpred_l2_train_skid_full
            )
            s._next_cpred_train_pair_skew = s._state_cpred_train_pair_skew
            # 2A.6 T7a: the same pattern for the triple compare's accumulators.
            s._next_triple_compared = s._state_triple_compared
            s._next_retry_shape = s._state_retry_shape
            s._next_retry_target = s._state_retry_target
            s._next_retry_total = s._state_retry_total
            s._next_l2_abstain_fallback = s._state_l2_abstain_fallback
            # 2A.6 T7c: §6.1's stall level, re-derived every pass from THIS
            # pass's `_do_finalize` (the load below only matters for a tid whose
            # finalize never runs, where it must not carry a stale 1 forward).
            s._next_finalize_stall_cycles = s._state_finalize_stall_cycles
            for tid in range(s.cfg_num_threads):
                s._next_finalize_stalled[tid] = 0
            # 2A.6 T7b B2b: §1.8's retry is a ONE-CYCLE pulse, so it is CLEARED here
            # rather than shadowed — the same posture `finalize_stalled` has two lines
            # above, and for the same reason: it is a statement about THIS cycle. BAC's
            # `up_tick` runs before this block (`U(bac.up_tick) < U(bpu.up_process)`,
            # frontend_cl.py:388), so the pulse `_do_finalize` sets at cycle X is
            # committed at the edge and read by BAC at X+1, then cleared by this line at
            # X+1 — exactly one tick of visibility, which is what "consumed before
            # generation" needs and no more.
            for tid in range(s.cfg_num_threads):
                s._next_retry_info[tid] = None
            # The two void causes and the two repair legs, censused separately:
            # `voided_count` keeps its meaning as the SUM, so the transport law
            # `accept == finalize + voided + live` is unchanged and the new columns are
            # a REFINEMENT of it rather than a rival.
            s._next_void_squash = s._state_void_squash
            s._next_void_retry = s._state_void_retry
            s._next_retry_fill_btb = s._state_retry_fill_btb
            s._next_retry_fill_cpred = s._state_retry_fill_cpred

            # §7.1's "one 1R1W port per array" is a statement about THIS cycle, so
            # the fill's claim on L1's write port is opened fresh every pass and
            # lives no further than this block runs.  Clearing it here (not in
            # `up_commit`) is what keeps it combinational: the writer
            # (`_do_finalize`) and the reader (`_do_resolve`) are both below this
            # line in the same pass, in that order.
            # cl_check: allow=R_VAR
            s._l1_fill_claim = -1
            # 2A.4' T6: the counter tables' write ports are opened fresh every
            # pass for the same reason and with the same argument — §7.1's
            # "one train write per cycle per table" is a statement about THIS
            # cycle, so the claim lives no further than this block runs.
            # cl_check: allow=R_VAR
            s._cpred_l1_train_claim = False
            # cl_check: allow=R_VAR
            s._cpred_l2_train_claim = False
            # 2A.4' T3b RULING 2: `voided` is the kill set's census.  Like the
            # other two it is a `_next_*` working copy this pass loads from the
            # committed register, and like them it is only ever incremented — by
            # the two sites that apply a void mark (`up_process` below, and
            # `up_commit`'s edge, for a void raised between ticks).
            s._next_voided_count = s._state_voided_count
            s._next_provisional_alloc = s._state_provisional_alloc
            s._next_rel_commit = s._state_rel_commit
            s._next_rel_squash = s._state_rel_squash
            s._next_predicted_ft = s._state_predicted_ft
            s._next_multimember_ft = s._state_multimember_ft
            for i in range(s._cfg_ft_k_buckets):
                s._next_ft_k_hist[i] = s._state_ft_k_hist[i]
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

            # --- 2A.4' T5: pay this pass's L2 probe verdicts ----------------
            # Same shape as the pulse above: `_l2_probe` runs inside the
            # `predict_ft` callee (R19/R_FV05 forbids it touching `_next_*`), and
            # `up_process` — which `M(s.predict_ft) < U(up_process)` already orders
            # after that callee — is the buffers' last consumer and clearer.
            if s._pending_l2_reads:
                s._next_l2_reads = s._next_l2_reads + s._pending_l2_reads
                s._pending_l2_reads = 0
            if s._pending_l2_hits:
                s._next_l2_hits = s._next_l2_hits + s._pending_l2_hits
                s._pending_l2_hits = 0

            # --- 2A.4' T2: apply the kill set BEFORE the finalize stage ----
            # A void must leave BOTH halves of the transport empty: the windows
            # that were accepted but not yet finalized (so they emit nothing) and
            # the record the shadow just carried over from `_state_finalized`
            # (ADR-0049 §8: "a global squash clears the skid and all in-flight
            # records").  Ordering is load-bearing: this runs ahead of
            # `_advance_inflight`, so a window accepted in the SAME cycle as a
            # consume-void is not mistaken for the killed one — and a killed
            # ring is NOT aged, which would resurrect exactly those windows.
            #
            # 2A.4' T3a: with a ring deeper than one, T2a's void (which cleared
            # the single latch) became a BUG — it left every YOUNGER window alive
            # to finalize and re-insert a path the squash had already flushed.
            # The void therefore empties the WHOLE ring and resets the cursor and
            # the occupancy: that is §3.9's kill set ("voids all in-flight
            # windows") and it travels WITH the widening, not after it.
            #
            # --- 2A.4' T1/T3a: the FINALIZE stage (cfg_l2_enable only) -------
            # BEFORE the predict drain on purpose: `_do_finalize` allocates the
            # row the accept leg could not allocate, and RETURNS the register
            # effects, which the predict drain below applies through the same
            # `_apply_predict_effects` the one-cycle callee feeds — so
            # `cur_bb_idx`/ANB/`alloc_total`/the pulses are applied by ONE
            # function in both configurations, at the same point in the pass.
            # With L2 dark this block does not exist and every slot stays None.
            # T3a ages/admits the ring first and
            # only then emits the HEAD, if it is due.  RULING 1 moved §3.1's entry
            # verdict into that emit (`_do_finalize`), RULING 2 added the void
            # census to this kill set.
            l2_effects = [None] * s.cfg_num_threads
            if s._cfg_l2_enable:
                for tid in range(s.cfg_num_threads):
                    # 2A.4' T3b: publish this pass's FTQ-full level BEFORE the
                    # kill set / advance / finalize, so `_do_finalize` stalls on
                    # what BAC said in THIS cycle rather than last cycle's.
                    # `up_process` is the level's only consumer; it is not
                    # cleared because it is a level the caller re-drives, not a
                    # request (see `_notify_ftq_full`).
                    s._next_ftq_full[tid] = s._pending_ftq_full[tid]
                    if s._pending_void_inflight[tid]:
                        s._pending_void_inflight[tid] = False
                        # 2A.4' T3b RULING 2: THIS is the window-discard site,
                        # and §3.9's kill set makes it legal.  The census counts
                        # the live set at the moment of the kill: the COMMITTED
                        # occupancy (`_state_inflight_occupancy`, because this
                        # branch skips `_advance_inflight` and so the `_next_*`
                        # ring view may still describe an older pass) plus the
                        # accepts this cycle's callee pushed into the pending
                        # buffer and which will now never be promoted.  Both were
                        # already marked as accepts, so the transport's law is
                        # `accept == finalize + voided`.
                        s._next_voided_count += (
                            s._state_inflight_occupancy[tid]
                            + s._pending_inflight_count[tid]
                        )
                        # 2A.6 T7b B2b: the squash half of the split. The retry half is
                        # paid by `_do_retry`, and `voided_count` is their SUM so the
                        # transport law `accept == finalize + voided + live` keeps its
                        # published meaning while the census can still say WHICH kill
                        # set ran.
                        s._next_void_squash = (
                            s._next_void_squash
                            + s._state_inflight_occupancy[tid]
                            + s._pending_inflight_count[tid]
                        )
                        for k in range(s._cfg_inflight_bound):
                            s._pending_inflight[tid][k] = None
                            s._next_inflight[tid][k] = None
                            s._next_inflight_age[tid][k] = 0
                        s._pending_inflight_count[tid] = 0
                        s._next_inflight_occupancy[tid] = 0
                        s._next_inflight_head[tid] = 0
                        s._next_finalized[tid] = None
                        # The ring is what the TAGE's accepted windows shadow;
                        # clearing one without the other hands the next
                        # finalize a dead window's stage-3 result.  Issued
                        # here (before `_issue_tage_accepts`, after the kill),
                        # so the post-squash accept still enters stage 1.
                        if s._cfg_cpred_l2_is_tage:
                            _flush_tage_pipeline()
                    else:
                        _advance_inflight(tid)
                        l2_effects[tid] = _do_finalize(tid)

            # 6c.2b: the TAGE accept runs AFTER finalize in this same pass.  The
            # finalize just consumed the oldest window's stage-3 result, so the
            # TAGE's accept condition (the due-gated `_inflight_at_bound`) and its
            # `window_at.rdy()` are both true here; issuing it at the callee would
            # have seen the held result as unreleased.  It lives in a nested
            # helper so the L2-dark configuration never resolves `cpred_l2_*`.
            if s._cfg_cpred_l2_is_tage:
                # A void applied at the edge (BAC's between-tick cadence) could
                # not call this port itself; pay the kill before the accept so
                # the two land in the TAGE's same pass, flush-first.
                _pay_owed_tage_flush()
                _issue_tage_accepts()

            # --- predict_ft register effects (§3.1 entry / step 6) -------
            # TWO producers, ONE applier.  The dark-mode callee buffers its
            # record in `_pending_predict` (a callee may not write `_next_*`),
            # and the armed finalize stage returns the same tuple from
            # `_do_finalize`.  Which one is non-None is decided by the
            # configuration alone, so a cycle can never carry two claims on one
            # tid's registers -- and the pending slot stays callee-written
            # (R_VAR).
            for tid in range(s.cfg_num_threads):
                p = s._pending_predict[tid]
                if p is not None:
                    _apply_predict_effects(tid, p)
                    # This pass is the record's last consumer, so it clears.
                    s._pending_predict[tid] = None
                e = l2_effects[tid]
                if e is not None:
                    _apply_predict_effects(tid, e)

            # --- §1.5 pulse `predict_refused`: pay this pass's verdict -------
            # Buffered by the `predict_ft` callee (which may not write
            # `_next_*`); `up_process` is its only consumer and therefore its
            # clearer.  A LEVEL, not a latch: a cycle in which no predict was
            # refused at all is not a refused predict, so the pulse drops.
            for tid in range(s.cfg_num_threads):
                if s._pending_predict_refused[tid]:
                    # 2A.6 T7c: a CUMULATIVE refusal census.  The existing
                    # `predict_refused` is a per-cycle pulse, so reading it at the
                    # end of a run says only what the LAST cycle did -- which is
                    # how "the armed reject never fired" could be claimed either
                    # way.  Retiring that leg needs a number, not an argument.
                    s._next_predict_refused_cycles = (
                        s._next_predict_refused_cycles + 1
                    )
                    s._next_predict_refused[tid] = 1
                    s._pending_predict_refused[tid] = False
                else:
                    s._next_predict_refused[tid] = 0

            # --- 2A.2 step 1: pay the accept/finalize marks ----------------
            # T3a: the accept marks are now COUNTS (a ring admits up to the
            # bound, and `_pending_accept` counts what this cycle's callee
            # accepted), so a cycle that marked more accepts than
            # `maxFTPerCycle` is a cycle in which the bound arithmetic of
            # `_inflight_at_bound` was leaning on S18 instead of proving it —
            # counted here rather than assumed away (§7.1's asserted value).
            # Both marks are the DARK-mode callee's: with the transport armed the
            # finalize stage pays `_next_finalize_count` itself and the pair is
            # spent through `_spend_alloc_pair`, so these two slots contribute
            # nothing and the `+= 0` is what keeps the two configurations in ONE
            # accumulator rather than two census definitions.
            for tid in range(s.cfg_num_threads):
                if not s._cfg_l2_enable:
                    # Dark: slot 0 of the pending buffer is this cycle's census
                    # mark and nobody promotes it, so this pass drops it.
                    s._pending_inflight[tid][0] = None
                if s._pending_accept[tid] > s._cfg_max_ft_per_cycle:
                    s._next_accept_multift = s._next_accept_multift + 1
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

            # 6c.3b.2: a held TAGE train goes first, so the one pending slot
            # is empty by the time this pass's resolve event arrives.
            if s._cfg_cpred_l2_is_tage:
                _reoffer_tage_train()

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
        # TAGE-6c.4: the shared-pipeline admission rule, exposed for the same
        # reason — the finalize-stall term is a DECISION, and the composed
        # benchmarks are too coarse to pin its three cases.
        s.tage_accept_admissible = _tage_accept_admissible
        # 2A.4' T6: the dual counter write, exposed for the same reason — the
        # RULING ("both tables, a collision is a counted drop") and the §7
        # per-table write-port claim are DECISIONS, and a pin has to be able to
        # name them rather than infer them from a census the schedule may or may
        # not have exercised.
        s.train_both_tables = _train_both_tables
        # §3.5's install gating and the `btb_update_req` payload builder,
        # exposed so the policy can be pinned directly (the class rule and the
        # condition-5b residency filter are decisions, not emergent DUT
        # properties).
        s.btb_install_allowed = _btb_install_allowed
        s.btb_resident = _btb_resident
        s.make_btb_update_req = _make_btb_update_req
        s._bank_of = _bank_of
        # 2A.4' T5: the `L1 ⊆ L2` per-window check, exposed for the same reason
        # the two above are — it is a DECISION (which comparison, on which view),
        # and a pin has to be able to name it.  `assert_l1_subset_of_l2()` below
        # is the end-of-run form over a caller-supplied PC span.
        s.l1_subset_violations = _l1_subset_violations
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
            # 2A.4' T3b: `notify_ftq_full` writes `_pending_ftq_full[tid]`,
            # which `up_process` publishes and `_do_finalize` stalls on IN THE
            # SAME PASS.  Without this edge the publish/finalize order is a coin
            # flip (Traps #14) and a cycle BAC called "full" could still emit —
            # i.e. the loss this package exists to close would come and go with
            # the schedule permutation instead of with the FTQ.
            M(s.notify_ftq_full) < U(up_process),
            M(s.notify_ftq_full.rdy) < U(up_process),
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

        # 2A.4' T6: the SAME parent edge for the second counter table.  The
        # resolve's `cpred_l2.train_req` is buffered into cPred-L2's pending
        # array from THIS block's `up_process`, and its drain must run AFTER it
        # in the same pass, or the training writes a cell from a drained-early
        # request — Traps #14, and the exact failure the L1 edge above was
        # measured into existence for (rv64ui-v-beq: 239 stale trains without
        # it).  Conditional because the table only exists with the transport.
        # TAGE-6c.2b: TAGE needs this edge for the SAME reason on its accept
        # leg.  `window_at` is buffered by `_issue_tage_accepts` at the END of
        # `up_process` (after the due window's finalize), and its stage-1
        # register must enter at that cycle for the latency-4 result to be
        # ready when the same window finalizes.  Without the edge the TAGE's
        # `up_process` is free to run first, the accept slips a cycle, and the
        # finalize finds no stage-3 result (measured: transport pin failed).
        if s._cfg_l2_enable:
            s.add_constraints(U(up_process) < U(s.cpred_l2.up_process))

        # Method-carried RAW (fetchtail isolation, 2026-12-14):
        # this block's update leg installs observed-taken branches
        # into the BTB banks through each bank's `update_req`
        # method (`_do_btb_install` -> the bank's `_buffer_update`),
        # which APPENDS a BTBInstallV2 request to the bank's
        # `_pending_installs` buffer. The bank's own `up_process`
        # is the reader: it drains that buffer
        # (`_installs_pending` -> `_apply_write_pass`) into its
        # next-state, which the ff commit then publishes to
        # lookups. The dependency crosses components through a
        # method call into a pending buffer, so the signal-based
        # constraint analysis cannot see it and the pair is
        # otherwise UNORDERED: on a reader-first schedule the
        # install sits in the buffer overnight and becomes
        # lookup-visible a full cycle later (measured: BTB
        # window hits 22 vs 6 across the run, and the cycles
        # 1239-1242 fetch-tail divergence on rv64ui-p-add;
        # fetchtail_record.md). One U<U edge per bank pins
        # writer-before-reader, for the L1 array and, where
        # enabled, the L2 array (same buffered-apply shape).
        for _b in range(cfg.btb_l1_num_banks):
            s.add_constraints(
                U(up_process) < U(s.btb.banks[_b].up_process))
        if cfg.l2_enable:
            for _b in range(cfg.btb_l2_num_banks):
                s.add_constraints(
                    U(up_process) < U(s.l2.banks[_b].up_process))

        # ==================================================================
        # Layer 5 — @update_ff (the ONLY `state_*` writer)
        # ==================================================================

        @update_ff
        def up_commit():
            if s.reset:
                s._state_ANB = [1] * cfg.num_threads
                s._state_cur_bb_idx = [s._cfg_INVALID] * cfg.num_threads
                s._next_ANB = [1] * cfg.num_threads
                s._next_cur_bb_idx = [s._cfg_INVALID] * cfg.num_threads
                s.cur_bb_idx = s._cfg_INVALID
                s._state_alloc_total = 0
                s._state_rel_commit = 0
                s._state_rel_squash = 0
                s._state_predicted_ft = 0
                s._state_multimember_ft = 0
                for i in range(s._cfg_ft_k_buckets):
                    s._state_ft_k_hist[i] = 0
                s._state_k_cnt_nonzero = 0
                s._state_i1_violation = 0
                s._state_mispred_squash = 0
                s._state_resolve_train = 0
                s._state_resolve_install = 0
                s._state_btb_window_hit = 0
                s._state_release_accounting_mismatch = 0
                s._state_assertion_a_violation = 0
                s._state_sq_pair_bits = [0] * cfg.num_threads
                s._state_sq_pair_anchor = [-1] * cfg.num_threads
                s._state_sq_pair_seq = [0] * cfg.num_threads
                s._state_sq_pair_checked = [0] * cfg.num_threads
                s._state_sq_flush_checked = [0] * cfg.num_threads
                s._state_sq_orphan_pending = [0] * cfg.num_threads
                s._next_sq_pair_bits = [0] * cfg.num_threads
                s._next_sq_pair_anchor = [-1] * cfg.num_threads
                s._next_sq_pair_seq = [0] * cfg.num_threads
                s._next_sq_pair_checked = [0] * cfg.num_threads
                s._next_sq_flush_checked = [0] * cfg.num_threads
                s._next_sq_orphan_pending = [0] * cfg.num_threads
                s._next_assertion_a_violation = 0
                # R17: mirrored exactly -- the latch and ruling 6's two
                # instruments.  `L` resets to INVALID, which is what makes the
                # commit release path inert until the first commit.
                s._state_last_commit_bb_idx = [None] * cfg.num_threads
                s._next_last_commit_bb_idx = [None] * cfg.num_threads
                s._state_predict_refused = [0] * cfg.num_threads
                s._state_predict_refused_cycles = 0
                s._next_predict_refused_cycles = 0
                s._next_predict_refused = [0] * cfg.num_threads
                s._pending_predict_refused = [False] * cfg.num_threads
                s._state_stall_cycles = [0] * cfg.num_threads
                s._next_stall_cycles = [0] * cfg.num_threads
                s._state_finalize_stalled = [0] * cfg.num_threads
                s._next_finalize_stalled = [0] * cfg.num_threads
                s._state_finalize_stall_cycles = 0
                s._next_finalize_stall_cycles = 0
                s._next_alloc_total = 0
                s._next_accept_count = 0
                s._next_finalize_count = 0
                s._next_voided_count = 0
                s._next_provisional_alloc = 0
                s._state_accept_count = 0
                s._state_finalize_count = 0
                s._state_voided_count = 0
                s._state_provisional_alloc = 0
                # 2A.6 T7b B2b: R17 mirror for the retry leg — the pulse, the two void
                # causes and the two repair counts. A retry pulse that survived a reset
                # would rewind a fresh front end onto a window that no longer exists.
                s._next_void_squash = 0
                s._next_void_retry = 0
                s._state_void_squash = 0
                s._state_void_retry = 0
                s._next_retry_fill_btb = 0
                s._next_retry_fill_cpred = 0
                s._state_retry_fill_btb = 0
                s._state_retry_fill_cpred = 0
                s._state_retry_info = [None] * cfg.num_threads
                s._next_retry_info = [None] * cfg.num_threads
                s._next_rel_commit = 0
                s._next_rel_squash = 0
                s._next_predicted_ft = 0
                s._next_multimember_ft = 0
                for i in range(s._cfg_ft_k_buckets):
                    s._next_ft_k_hist[i] = 0
                s._next_k_cnt_nonzero = 0
                s._next_i1_violation = 0
                s._next_mispred_squash = 0
                s._next_btb_window_hit = 0
                s._next_release_accounting_mismatch = 0
                s._pending_predict = [None] * cfg.num_threads
                s._pending_tage_req = [None] * cfg.num_threads
                s._state_pending_tage_train = [None] * cfg.num_threads
                s._next_pending_tage_train = [None] * cfg.num_threads
                s._pending_update = [None] * cfg.num_threads
                s._pending_squash = [None] * cfg.num_threads
                s._pending_resolve = _make_pending_resolve()
                s._pending_released_rows = _make_released_rows()
                s._pending_btb_window_hit = 0
                # 2A.4' T2: R17 mirror for the kill-set mark.
                s._pending_void_inflight = [False] * cfg.num_threads
                # 6c.2b: R17 mirror for the TAGE pipeline-kill obligation.
                s._state_tage_flush_owed = False
                s._next_tage_flush_owed = False
                # 2A.4' T1: the finalize skid.  R17 — mirrored exactly with the
                # construct initializers; `_next_finalized` is loaded from here
                # every pass, so the register can never hold a value the edge
                # did not commit.
                s._state_finalized = [None] * cfg.num_threads
                s._next_finalized = [None] * cfg.num_threads
                # 2A.4' T3a: R17 mirror of the accept ring — the reset arm
                # clears exactly what the construct initializers built, sized
                # from the bound and nothing else.
                s._pending_inflight = _make_inflight_slots()
                s._pending_inflight_count = [0] * cfg.num_threads
                s._state_inflight = _make_inflight_slots()
                s._next_inflight = _make_inflight_slots()
                s._state_inflight_age = [
                    [0] * s._cfg_inflight_bound for _ in range(cfg.num_threads)
                ]
                s._next_inflight_age = [
                    [0] * s._cfg_inflight_bound for _ in range(cfg.num_threads)
                ]
                s._state_inflight_head = [0] * cfg.num_threads
                s._next_inflight_head = [0] * cfg.num_threads
                s._state_inflight_occupancy = [0] * cfg.num_threads
                s._next_inflight_occupancy = [0] * cfg.num_threads
                # 2A.4' T3b: R17 mirror of the FTQ-full level's initializers.
                # Reset has to drop a level BAC drove before `sim_reset()`
                # returned, or a stall would be armed on the first live cycle.
                s._pending_ftq_full = [False] * cfg.num_threads
                s._state_ftq_full = [False] * cfg.num_threads
                s._next_ftq_full = [False] * cfg.num_threads
                s._state_accept_multift = 0
                s._next_accept_multift = 0
                # 2A.4' T5: R17 mirror of the L2 access path's censuses and the
                # same-pass L1 port claim.
                s._state_l2_reads = 0
                s._state_l2_hits = 0
                s._state_fill_count = 0
                s._state_btb_l1_fill_port_lost = 0
                s._state_btb_dual_install_queue_full = 0
                s._state_l1_subset_violation = 0
                s._next_l2_reads = 0
                s._next_l2_hits = 0
                s._next_fill_count = 0
                s._next_btb_l1_fill_port_lost = 0
                s._next_btb_dual_install_queue_full = 0
                s._next_l1_subset_violation = 0
                s._pending_l2_reads = 0
                s._pending_l2_hits = 0
                # 2A.4' T6: R17 mirror of the cPred-L2 censuses and of the two
                # counter tables' same-pass write claims.
                s._state_cpred_l2_reads = 0
                s._state_member_disagreements = 0
                s._state_l2_new_members = 0
                s._state_cpred_l1_train_writes = 0
                s._state_cpred_train_filtered = 0
                s._state_cpred_l2_train_writes = 0
                s._state_cpred_l1_train_law_skipped = 0
                s._state_cpred_l1_train_skid_full = 0
                s._state_cpred_l2_train_law_skipped = 0
                s._state_cpred_l2_train_skid_full = 0
                s._state_cpred_train_pair_skew = 0
                s._next_cpred_l2_reads = 0
                s._next_member_disagreements = 0
                s._next_l2_new_members = 0
                s._next_cpred_l1_train_writes = 0
                s._next_cpred_train_filtered = 0
                s._next_cpred_l2_train_writes = 0
                s._next_cpred_l1_train_law_skipped = 0
                s._next_cpred_l1_train_skid_full = 0
                s._next_cpred_l2_train_law_skipped = 0
                s._next_cpred_l2_train_skid_full = 0
                s._next_cpred_train_pair_skew = 0
                # 2A.6 T7a: R17 mirror of the triple-compare accumulators.
                s._state_triple_compared = 0
                s._state_retry_shape = 0
                s._state_retry_target = 0
                s._state_retry_total = 0
                s._next_triple_compared = 0
                s._next_retry_shape = 0
                s._next_retry_target = 0
                s._next_retry_total = 0
                s._state_l2_abstain_fallback = 0
                s._next_l2_abstain_fallback = 0
                # cl_check: allow=R_VAR
                s._cpred_l1_train_claim = False
                # cl_check: allow=R_VAR
                s._cpred_l2_train_claim = False
                # cl_check: allow=R_VAR
                s._l1_fill_claim = -1
            else:
                # 2A.4' T3b RULING 2: the void mark raised BETWEEN ticks is
                # applied by THIS edge (the loop below), and the windows it
                # discards are voids too.  Accumulated per tid and published with
                # the other scalars after the loop, so `up_process`'s own kill-set
                # increment — which is in `_next_voided_count` already, from the
                # pass that ran before this edge — is never double counted: the
                # two sites consume the same one-shot mark and only one of them
                # ever sees it set.
                voided_at_edge = 0
                void_seen_at_edge = False
                for tid in range(s.cfg_num_threads):
                    s._state_ANB[tid] = s._next_ANB[tid]
                    s._state_cur_bb_idx[tid] = s._next_cur_bb_idx[tid]
                    s._state_pending_tage_train[tid] = (
                        s._next_pending_tage_train[tid]
                    )
                    # 2A.4' T2: the clock edge is the LAST consumer of the
                    # kill-set mark when the void was raised BETWEEN ticks (BAC
                    # drives `clear_states`/`set_pc` that way).  Honoring it here
                    # is the only way to stop a record that already sits in
                    # `_next_finalized` from becoming visible in the view BAC
                    # reads, and CLEARING the mark here is what keeps this pass's
                    # `up_process` from re-applying the same void to a window
                    # accepted AFTER it — which would silently lose an FT.  A void
                    # raised INSIDE a tick (the squash/resteer legs, which run
                    # ahead of `up_process`) is drained there instead; see the
                    # kill-set block in `up_process`.
                    #
                    # 2A.4' T3a: the same edge now also empties the WHOLE
                    # in-flight ring and the callee's pending buffer, because a
                    # void that only cleared the skid record would let a window
                    # that was already in the ring finalize one cycle after the
                    # squash that flushed the FTQ.  Clearing the pending buffer
                    # here is safe for exactly the same reason the mark is
                    # consumed here: `@update_ff` runs before every `@update_once`
                    # of this tick, so nothing accepted AFTER the void can be in
                    # either buffer yet — those accepts land in the fresh ring
                    # this same tick's `up_process` builds.
                    if s._pending_void_inflight[tid]:
                        s._pending_void_inflight[tid] = False
                        void_seen_at_edge = True
                        s._state_finalized[tid] = None
                        # 2A.4' T3b RULING 2: this is the kill set's OTHER apply
                        # site (a void raised between ticks), so it counts what it
                        # discards too.  The live set at the edge is the view the
                        # last pass wrote (`_next_inflight_occupancy`, not yet
                        # published) plus any accept the callee pushed after that
                        # pass and before this edge.
                        if s._cfg_l2_enable:
                            voided_at_edge += (
                                s._next_inflight_occupancy[tid]
                                + s._pending_inflight_count[tid]
                            )
                        # 2A.6 T7b B2b: a squash at this edge also invalidates any
                        # retry pulse `_do_finalize` left pending. Dropped on the
                        # COMMITTED side and not on `_next_*`, because `up_process`
                        # is that register's only writer (R_VAR — the same split
                        # that made `_do_finalize` return its effects instead of
                        # writing a callee buffer). The pulse tells BAC "re-form the
                        # window that starts at your committed front", and a squash
                        # has just moved that front.
                        s._state_retry_info[tid] = None
                        for k in range(s._cfg_inflight_bound):
                            s._state_inflight[tid][k] = None
                            s._state_inflight_age[tid][k] = 0
                            s._pending_inflight[tid][k] = None
                        s._pending_inflight_count[tid] = 0
                        s._state_inflight_occupancy[tid] = 0
                        s._state_inflight_head[tid] = 0
                    else:
                        s._state_finalized[tid] = s._next_finalized[tid]
                        # 2A.4' T3b: the FTQ-full level is ordinary register
                        # state — `up_commit` is the only writer of `_state_*`,
                        # and the edge carries the level `up_process` published
                        # to the next pass (which is what makes the level
                        # readable as `_state_ftq_full` after a `settle()`).
                        s._state_ftq_full[tid] = s._next_ftq_full[tid]
                        # 2A.4' T3a: the accept ring is ordinary `_next_*`/
                        # `_state_*` register state (only this edge writes it),
                        # so the window a caller parked in cycle N is in flight —
                        # visible to the bound's occupancy arithmetic — from
                        # cycle N+1 on.
                        for k in range(s._cfg_inflight_bound):
                            s._state_inflight[tid][k] = s._next_inflight[tid][
                                k
                            ]
                            s._state_inflight_age[tid][k] = (
                                s._next_inflight_age[tid][k]
                            )
                        s._state_inflight_head[tid] = s._next_inflight_head[
                            tid
                        ]
                        s._state_inflight_occupancy[tid] = (
                            s._next_inflight_occupancy[tid]
                        )
                        # 2A.6 T7b B2b: §1.8's retry pulse publishes with the ring it
                        # describes, from the same edge — inside this arm only, because
                        # the void arm above deliberately publishes `None`. BAC's
                        # `up_tick` runs before `up_process`, so exactly one tick of
                        # `_state_retry_info` is visible to it, which is what §4.6's
                        # "consumed BEFORE generation" is a statement about.
                        s._state_retry_info[tid] = s._next_retry_info[tid]
                s._state_alloc_total = s._next_alloc_total
                s._state_accept_count = s._next_accept_count
                s._state_finalize_count = s._next_finalize_count
                # 2A.4' T3b RULING 2: `voided_at_edge` is the kill set applied at
                # THIS edge (a void raised between ticks), added to the value the
                # last `up_process` left in the working copy.  The two apply sites
                # consume the same one-shot mark and only one of them ever sees it
                # set, so a window is counted once and once only.
                s._state_voided_count = s._next_voided_count + voided_at_edge
                # 6c.2b: a between-tick void is applied HERE, but the TAGE
                # pipeline kill is a child-port call that only `up_process` may
                # make.  Publish the obligation through the edge; the pass that
                # reads it flushes before it issues any accept.
                s._state_tage_flush_owed = (
                    s._next_tage_flush_owed or void_seen_at_edge
                )
                # 2A.6 T7b B2b: the two causes, and the law that keeps the sum honest —
                # `voided_count == void_squash + void_retry` at every halt, because both
                # kill sites pay one and only one of them.
                s._state_void_squash = s._next_void_squash + voided_at_edge
                s._state_void_retry = s._next_void_retry
                s._state_retry_fill_btb = s._next_retry_fill_btb
                s._state_retry_fill_cpred = s._next_retry_fill_cpred
                s._state_provisional_alloc = s._next_provisional_alloc
                s._state_accept_multift = s._next_accept_multift
                # 2A.4' T5: the L2 access path's censuses commit with the
                # transport's own — same edge, same one-writer discipline.
                s._state_l2_reads = s._next_l2_reads
                s._state_l2_hits = s._next_l2_hits
                s._state_fill_count = s._next_fill_count
                s._state_btb_l1_fill_port_lost = s._next_btb_l1_fill_port_lost
                s._state_btb_dual_install_queue_full = (
                    s._next_btb_dual_install_queue_full
                )
                s._state_l1_subset_violation = s._next_l1_subset_violation
                # 2A.4' T6: committed view of the direction stage's censuses.
                s._state_cpred_l2_reads = s._next_cpred_l2_reads
                s._state_member_disagreements = s._next_member_disagreements
                s._state_l2_new_members = s._next_l2_new_members
                s._state_cpred_l1_train_writes = s._next_cpred_l1_train_writes
                s._state_cpred_train_filtered = s._next_cpred_train_filtered
                s._state_cpred_l2_train_writes = s._next_cpred_l2_train_writes
                s._state_cpred_l1_train_law_skipped = (
                    s._next_cpred_l1_train_law_skipped
                )
                s._state_cpred_l1_train_skid_full = (
                    s._next_cpred_l1_train_skid_full
                )
                s._state_cpred_l2_train_law_skipped = (
                    s._next_cpred_l2_train_law_skipped
                )
                s._state_cpred_l2_train_skid_full = (
                    s._next_cpred_l2_train_skid_full
                )
                s._state_cpred_train_pair_skew = s._next_cpred_train_pair_skew
                # 2A.6 T7a: the triple compare's censuses.
                s._state_triple_compared = s._next_triple_compared
                s._state_retry_shape = s._next_retry_shape
                s._state_retry_target = s._next_retry_target
                s._state_retry_total = s._next_retry_total
                s._state_l2_abstain_fallback = s._next_l2_abstain_fallback
                # 2A.6 T7c: the stall census commits with the rest.
                s._state_finalize_stall_cycles = s._next_finalize_stall_cycles
                s._state_rel_commit = s._next_rel_commit
                s._state_rel_squash = s._next_rel_squash
                s._state_predicted_ft = s._next_predicted_ft
                s._state_multimember_ft = s._next_multimember_ft
                for i in range(s._cfg_ft_k_buckets):
                    s._state_ft_k_hist[i] = s._next_ft_k_hist[i]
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
                for tid in range(cfg.num_threads):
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
                    s._state_predict_refused_cycles = (
                        s._next_predict_refused_cycles
                    )
                    s._state_stall_cycles[tid] = s._next_stall_cycles[tid]
                    # 2A.6 T7c: §6.1's per-cycle stall level.
                    s._state_finalize_stalled[tid] = s._next_finalize_stalled[
                        tid
                    ]

        s.up_commit = up_commit

        s.add_constraints(U(up_commit) < U(up_process))

        # Serialize-after BTB invalidation: `_flush_all_arrays` calls the two
        # arrays from PYTHON, so the scheduler sees only this block's callee
        # node — it cannot derive that the arrays' own `flush_req` nodes (and
        # therefore every bank's `up_process`) must follow it.  These edges
        # state exactly that, and they are what makes the bank apply the
        # invalidate in the redirect cycle R rather than a pass later.
        s.add_constraints(M(s.btb_flush_req) < M(s.btb.flush_req))
        if cfg.l2_enable:
            s.add_constraints(M(s.btb_flush_req) < M(s.l2.flush_req))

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

    def bpu_status(s, tid=0):
        """§6.1's multi-cycle state name, DERIVED — there is no state register.

        Three readings of conditions this block already computes:
          `FinalizeStall` — the head window is due and the stall held it;
          `Busy`          — an accepted window is still in flight;
          `Ready`         — neither.
        `Retrying` is deliberately absent: the retry leg is T7b, and naming a
        state no code can reach is the `dec_bpu_btb_miss` mistake (a field with no
        producer, an arm with no test, both green).
        """
        if s._state_finalize_stalled[tid]:
            return "FinalizeStall"
        if s._state_inflight_occupancy[tid]:
            return "Busy"
        return "Ready"



    # ==================================================================
    # §6 / §1.5 I4 leak assert (REVIVED 2026-09-22, F-71)
    # ==================================================================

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

    def assert_l1_subset_of_l2(self, window_bases):
        """2A.4' T5 point 6: the `L1 ⊆ L2` invariant, as a RAISING check.

        The per-finalize census inside the model samples the windows the program
        is actually running through; this is the whole-span form a run settles
        with, and it is what makes the invariant an instrument instead of a
        paragraph.  The caller supplies the window bases because enumerating them
        is the caller's knowledge (an ELF's text span, a test's PC set): the two
        arrays key a window differently (`index = win % num_sets`, and L2 has
        16x the sets), so a way's `(set, tag)` in L1 does not name a unique
        `(set, tag)` in L2 without the base PC.

        Reads committed state only, and only through each array's own pure
        queries, so calling it changes nothing it then inspects.
        """
        total = 0
        for wbase in window_bases:
            n = self.l1_subset_violations(wbase)
            assert n == 0, (
                "BPredUnitV2CL §3.9/T5 `L1 ⊆ L2` (should-never-fire): "
                f"{n} record(s) of window 0x{wbase:x} are live in L1 but not "
                "carried by L2. L2 is the authority and every install goes to "
                "both arrays atomically, so the only ways to reach this are an "
                "L2 eviction under a full L1 (the §3.9 recovery argument does NOT "
                "run in that direction — L1 can never learn what L2 lost) or an "
                "install path that wrote L1 without L2."
            )
            total = total + n
        return total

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
        # 2A.4' T5 point 6: `L1 ⊆ L2`, counted per finalize over the windows the
        # run actually visits and failed here like every other should-never-fire.
        # With the transport dark the counter cannot move (the finalize stage does
        # not run), so the one-cycle configuration is unaffected.
        assert s._state_l1_subset_violation == 0, (
            "BPredUnitV2CL `L1 ⊆ L2` census (should-never-fire, §3.9/2A.4' T5): "
            f"{s._state_l1_subset_violation} L1 record(s) were live without a "
            "matching L2 record. §3.9 makes L2 the authority and the "
            "allocate-always-in-L2 law is what makes L1 eviction harmless; the "
            "reverse — L1 holding what L2 never carried — is unrecoverable."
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
            # 2A.8a: the k histogram, flattened so every row is an int like
            # every other perf entry.  `sum(ft_k*) == predicted_ft` and
            # `sum(ft_k2..) == multimember_ft` are the two self-checks; the
            # ADR-0050 D2 bank count is sized on this distribution and on
            # nothing else.
            **{
                f"ft_k{i}": s._state_ft_k_hist[i]
                for i in range(s._cfg_ft_k_buckets)
            },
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
            # 2A.6 T7c: the cumulative form of the same fact.  The line above is
            # a PULSE summed over tids, so it reports what the last cycle did;
            # this is the number a retire decision is judged on.
            "predict_refused_cycles": s._state_predict_refused_cycles,
            # 2A.4' T1: the two transport censuses and the should-never-fire
            # arm.  `accept_count` is marked by `predict_ft`, `finalize_count`
            # by `_do_finalize`, `voided_count` by the two sites that apply
            # §3.9's kill set.  T3b RULING 2: the law that ties them is
            # `accept == finalize + voided` — a squash or a resteer discards
            # windows that were accepted and could never be finalized, and at
            # `bound > 1` there is always something in the ring to discard.
            # `provisional_alloc` is the
            # allocation-outside-finalize census (it is 0 in every legal run,
            # including the one-cycle configuration, whose allocation at accept
            # is normative and therefore NOT counted — see `_alloc_pair`).
            "accept_count": s._state_accept_count,
            # 2A.6 #33: the over-bound witness. Before the marks moved to one
            # site per accepted predict, the dark path wrote `_pending_accept` as a
            # FLAG, so it could not exceed `maxFTPerCycle` and the counter was
            # armed-only in practice. It is now live in BOTH configurations and it
            # was not in `get_perf()` at all — a guard no instrument can read is
            # the same failure #33 is about, so it ships with the fix rather than
            # after it.
            "accept_multift": s._state_accept_multift,
            "finalize_count": s._state_finalize_count,
            "voided_count": s._state_voided_count,
            # 2A.6 T7b B2b: the kill set BY CAUSE, and the two repair legs a retry
            # issued. `void_squash + void_retry == voided_count` is the identity the
            # census checks; `retry_fill_cpred >= retry_total` says every retry tried to
            # repair the table that actually disagreed (a retry with no fill behind it
            # is a window re-formed from nothing).
            "void_squash": s._state_void_squash,
            "void_retry": s._state_void_retry,
            "retry_fill_btb": s._state_retry_fill_btb,
            "retry_fill_cpred": s._state_retry_fill_cpred,
            "provisional_alloc": s._state_provisional_alloc,
            # 2A.4' T5: the L2 access path.  `l2_reads`/`l2_hits` are the accept
            # -time probe and its verdicts (§1.8: every accept probes, an L1 hit
            # does not cancel it); `fill_count` is §3.9's `L2_hit and L1_miss`
            # refill at finalize; `btb_l1_fill_port_lost` is the counted (never
            # asserted) loser of §3.9's `fill -> update` port priority and
            # `btb_dual_install_queue_full` is the queue leg, counted once for the
            # atomic pair (ADR-0050 D5 split the old single `l1_update_dropped`
            # into exactly these two);
            # `l1_subset_violation` is point 6's should-never-fire census.
            "l2_reads": s._state_l2_reads,
            "l2_hits": s._state_l2_hits,
            "fill_count": s._state_fill_count,
            "btb_l1_fill_port_lost": s._state_btb_l1_fill_port_lost,
            "btb_dual_install_queue_full": s._state_btb_dual_install_queue_full,
            "l1_subset_violation": s._state_l1_subset_violation,
            # 2A.4' T6: the cPred-L2 direction stage.  `cpred_l2_reads` is the
            # plan's `l2_direction_reads` (per-member counter reads issued at
            # finalize); `member_disagreements` is THE non-vacuity number for
            # per-member vetting (§10/S15) and a run that reports 0 on a
            # branch-heavy ELF has a dead stage; `l2_new_members` is the BTB-shape
            # difference kept apart from it; the `cpred_*_train_writes` /
            # `_train_law_skipped` / `_train_skid_full` numbers and
            # `cpred_train_pair_skew` are the RULING's "both tables, counted drop"
            # as ADR-0050 D5 re-split it: the law leg (§3.8 one write per cycle) is
            # a statistic, the skid leg is a should-never-fire, and the pair word
            # is attributed by the same sites.  `btb_dual_install_queue_full` is
            # the BTB queue leg.  Only the skid and the pair word are asserted in
            # the census: a law-limited drop is legal, a silent one is not.
            "cpred_l2_reads": s._state_cpred_l2_reads,
            "member_disagreements": s._state_member_disagreements,
            "l2_new_members": s._state_l2_new_members,
            "cpred_l1_train_writes": s._state_cpred_l1_train_writes,
            "cpred_l2_train_writes": s._state_cpred_l2_train_writes,
            "cpred_l1_train_law_skipped": s._state_cpred_l1_train_law_skipped,
            "cpred_l1_train_skid_full": s._state_cpred_l1_train_skid_full,
            "cpred_l2_train_law_skipped": s._state_cpred_l2_train_law_skipped,
            "cpred_l2_train_skid_full": s._state_cpred_l2_train_skid_full,
            "cpred_train_pair_skew": s._state_cpred_train_pair_skew,
            "cpred_train_filtered": s._state_cpred_train_filtered,
            # ADR-0050 D5: the DENOMINATOR every training law is written against,
            # exported so the census can check it instead of a test reaching into
            # `_state_resolve_train`. The per-table law is
            #   writes + law_skipped + skid_full == resolve_train - filtered
            # and `resolve_train - filtered` is exactly the events that reached a
            # port — no second counter is needed for the same quantity.
            "resolve_train": s._state_resolve_train,
            # 2A.6 T7a: §3.9's triple compare, censused by reason.  The law is
            # `retry_total == retry_shape + retry_target`, and since 2A.7e the
            # compare identity is `triple_compared + l2_abstain_fallback ==
            # finalize_count + retry_total` — a window L2 abstained on emits without
            # being compared, and a veto compares without emitting. `retry_shape`'s
            # own law (a terminal L2 cannot
            # answer the target of, and a member-set difference, both land there)
            # is in `_vet_l2_members`.  T7a counts them and NOTHING consumes them
            # — the RETRY is T7b.
            "triple_compared": s._state_triple_compared,
            "retry_shape": s._state_retry_shape,
            "retry_target": s._state_retry_target,
            "l2_abstain_fallback": s._state_l2_abstain_fallback,
            "retry_total": s._state_retry_total,
            # 2A.6 T7c: §6.1's named states.  `finalize_stalled` is THIS cycle's
            # level (a run reads it as "the head window is due and cannot
            # drain"), `finalize_stall_cycles` the cumulative census, and
            # `bpu_status` the state name the spec's table uses.
            "finalize_stalled": (
                max(s._state_finalize_stalled)
                if s._state_finalize_stalled
                else 0
            ),
            "finalize_stall_cycles": s._state_finalize_stall_cycles,
            "bpu_status": s.bpu_status(0),
            # 2A.4' T3a: the ring's own face of §8.  `in_flight_bound` is the
            # depth the ring was sized from, `in_flight_occupancy` is what is in
            # it right now, and `accept_multift_cycles` is the cycles that broke
            # the `maxFTPerCycle == 1` assumption the bound arithmetic leans on.
            "in_flight_occupancy": sum(s._state_inflight_occupancy),
            "accept_multift_cycles": s._state_accept_multift,
            # §8's bound, exported so a run can be read against it without
            # reaching into the model (the accept ring is the record this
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
