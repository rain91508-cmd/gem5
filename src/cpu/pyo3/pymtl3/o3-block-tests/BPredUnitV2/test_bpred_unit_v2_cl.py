"""BPredUnitV2CL — Layers 3-5 (predict_ft / update / squash).

Spec reference: BPredUnit_CL_v2_Block_Spec.md (the primary spec; §-cites below
are that document).
Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §6 (L3/L4/L5), D4
(mode routing, NO `trained[]`), D11 (commit mode DEFERRED).

TDD: every test in this file was watched fail first (RED) for the reason quoted
in the L3/L4/L5 report, before the production code satisfying it was written.

Port-surface reconciliation with BAC's `StubBPU` lives in
`test_bpu_v2_surface.py` — that is the L3 headline test and it is separate so a
divergence is reported before any behaviour is believed.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

#: BPU v2 §1.1/A-3 `pred_target = 0` sentinel for a terminal-less FT.
from o3.bpred_unit_v2_cl import ANBRow, NO_PRED_TARGET  # noqa: E402
from o3.interfaces.bpu_btb_ifc_v2 import (  # noqa: E402
    BTBWindowRecord,
    last2byte_key,
    start_from_key,
)
from o3.interfaces.bpu_cpred_ifc_v2 import SLOT_FOLD_MASK  # noqa: E402
from o3.interfaces.bpu_predict_ifc_v2 import (  # noqa: E402
    BPUPredictFTReq,
)
from o3.interfaces.types import BranchType  # noqa: E402
from pymtl3 import DefaultPassGroup  # noqa: E402

FT_SIZE = 32
MIN_INST_SIZE = 2
#: BPU v2 §7 default: the cPred key path's instruction shift (`instShiftAmt`).
INST_SHIFT = 2
#: BPU v2 §7 default `cfg_num_threads`.
N_TID = 1
#: §1.4: squash type is 1 bit — 0 bulk, 1 corrective.
SQUASH_TYPE_BULK = 0
SQUASH_TYPE_CORRECTIVE = 1

#: Always-taken record classes (§2.4): `taken_mask` is forced 1 for these and
#: they push no GHR bit.
ALWAYS_TAKEN = (
    BranchType.DirectUncond,
    BranchType.CallDirect,
    BranchType.Return,
    BranchType.CallIndirect,
    BranchType.IndirectCond,
    BranchType.IndirectUncond,
)


def make_bpu_v2(
    cpred_type="gshare",
    hist_depth=16,
    ghr_width=8,
    num_counters=256,
    inst_shift=INST_SHIFT,
    ras_depth=8,
    ipred=False,
):
    """Build a BPredUnitV2CL DUT ready for interface calls."""
    from o3.bpred_unit_v2_cl import BPredUnitV2CL, BPredUnitV2Cfg


    dut = BPredUnitV2CL(cfg=BPredUnitV2Cfg(cpred_type=cpred_type, hist_depth=hist_depth, ghr_width=ghr_width, num_counters=num_counters, inst_shift=inst_shift, num_threads=N_TID, ras_depth=ras_depth, ipred_enabled=ipred))
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


def mk_rec(
    offset,
    target=0,
    br_type=BranchType.DirectCond,
    inst_size=1,
    is_call=False,
    is_return=False,
    is_indirect=False,
    is_uncond=False,
):
    """One BTB window record at an ABSOLUTE window slot (§1.2).

    `offset` is the absolute 2B slot, NOT the FT-relative index.
    """
    return BTBWindowRecord(
        valid=True,
        offset=offset,
        target=target,
        br_type=int(br_type),
        is_call=is_call,
        is_return=is_return,
        is_indirect=is_indirect,
        is_uncond=is_uncond,
    )


def ft_req(start_pc, records, tid=0):
    """Build the `predict_ft` request BAC would issue for this FT."""
    wbase = start_pc & ~(FT_SIZE - 1)
    return BPUPredictFTReq(
        valid=True,
        tid=tid,
        start_pc=start_pc,
        window_base=wbase,
        count=len(records),
        records=list(records),
    )


def predict(dut, start_pc, records, tid=0):
    """One predict call, exactly as BAC issues it (§1.1/§1.8).

    BT3-A: BAC calls the leg its own configuration selects, and so
    does this helper -- `predict_ft_accept` armed (§1.8),
    `predict_ft` dark (§1.1).
    """
    req = ft_req(start_pc, records, tid)
    if dut._cfg_l2_enable:
        return dut.predict_ft_accept(req)
    return dut.predict_ft(req)


def install(array, pc, target, br_type=BranchType.DirectCond, inst_size=1):
    """One record into ONE array, addressed by the branch's START.

    #52: the install port belongs to the bank that owns `pc`; at the block-test
    geometry that is one bank, so this is the port every seeded array answered on
    before banks existed.

    This is the form a test uses when it names an instruction the way the pipeline
    does — pc and size — and it is exactly one conversion away from the array's own
    law. A test that already holds a window SLOT uses `install_at_key` instead, so
    it never has to state a size it does not have.
    """
    from o3.interfaces.bpu_btb_ifc_v2 import last2byte_key

    install_at_key(array, last2byte_key(pc, inst_size), target, br_type)


def install_at_key(array, key, target, br_type=BranchType.DirectCond):
    """One record into ONE array, addressed by its LAST-2-BYTE KEY.

    ADR-0051 / BAC §0.2(1): the record's window slot IS the key's slot, so a caller
    that knows the slot supplies `key_at(wbase, slot)` and no `inst_size` enters.
    This is the shape `arm_records` needs — a `BTBWindowRecord` list carries slots
    and no length, and re-deriving a length to install it would put every record one
    slot above where the request payload says it lives (which is how a §3.9 shape
    compare starts disagreeing with an array the same fixture filled).
    """
    from o3.interfaces.bpu_btb_ifc_v2 import BTBUpdateReqV2

    req = BTBUpdateReqV2(
        valid=True,
        key=key,
        target=target,
        tid=0,
        br_type=int(br_type),
        is_call=br_type in (BranchType.CallDirect, BranchType.CallIndirect),
        is_return=br_type == BranchType.Return,
        is_indirect=br_type
        in (BranchType.IndirectCond, BranchType.IndirectUncond),
        is_uncond=br_type
        not in (BranchType.DirectCond, BranchType.IndirectCond),
    )
    bank = array.banks[array.bank_of(key)]
    assert bank.update_req.rdy(), "the install buffer of the seeded array"
    bank.update_req(req)


def arm_records(dut, records, wbase, tid=0):
    """Put a window's records in BOTH arrays, then return them.

    WHY A FIXTURE HAS TO DO THIS NOW (2A.6 T7b B2b).  Before the retry, a test
    could hand `predict_ft` a record list without installing anything anywhere:
    the L1 side was the request payload and the L2 probe's answer was compared to
    NOTHING, so an L2 that held no record L1 "held" was invisible. §3.9's RETRY
    consumes that comparison, so the same fixture now produces a window that
    disagrees with an L2 it never populated, retries, and finalizes nothing --
    and the state it invented (`L1 ⊆ L2` with an L1 record L2 does not carry) is
    exactly the one §3.9 says allocate-always-in-L2 makes unreachable. Arming
    both arrays is not decoration: it is the invariant, asserted by construction
    at the only place a standalone test can assert it.

    ADDRESSING (ADR-0051). A `BTBWindowRecord` names an ABSOLUTE window slot, and
    under §0.2(1) that slot IS the last-2-byte key's slot, so the record is installed
    at `key_at(wbase, rec.offset)` — no size enters. Converting the slot to a start pc
    and re-deriving a key from it would install every record one slot above the slot
    the request payload claims, and the §3.9 compare would then veto a window the
    fixture itself made unreachable-looking.
    """
    for rec in records:
        key = key_at(wbase, int(rec.offset))
        install_at_key(
            dut.btb,
            key,
            int(rec.target),
            br_type=BranchType(int(rec.br_type)),
        )
        # With the transport dark there is no second array to keep in step (§7.1's
        # `L2Enable=false` leaves the one-cycle specification unchanged), so L2 is
        # armed only when the configuration built one.
        if getattr(dut, "l2", None) is not None:
            install_at_key(
                dut.l2,
                key,
                int(rec.target),
                br_type=BranchType(int(rec.br_type)),
            )
    return records


def predict_armed(dut, start_pc, records, tid=0):
    """`predict()` for a window that must survive §3.9's compare.

    Arms both arrays, SETTLES two ticks, then issues. The settle is not padding:
    an install lands in the array's `_next_*` during one pass and is published to
    `_state_*` at the following edge, and the L2 probe reads committed state — so
    a `predict_ft` issued in the same tick as its own arming would probe an array
    it had not yet filled and the window would (correctly) retry. Two ticks is
    the same wait `arm_window()` in `test_bpu_v7_triple_compare.py` performs.
    """
    wbase = start_pc & ~(FT_SIZE - 1)
    arm_records(dut, records, wbase, tid=tid)
    for _ in range(2):
        dut.sim_tick()
    # BT3-A: the issue follows the dut's configuration, as BAC's
    # call does -- this helper is also the dark comparison's driver
    # (test_bpu_v8a_k_hist drives it on a dark dut), so the leg is
    # selected per dut, not per helper.
    req = ft_req(start_pc, records, tid)
    if dut._cfg_l2_enable:
        return dut.predict_ft_accept(req)
    return dut.predict_ft(req)


def row_of(dut, bb_idx):
    """The BB row entry at `bb_idx` (the SM's `get_by_index`)."""
    return dut.hist_get_by_index(bb_idx)


def bitmap_of(dut, bb_idx):
    row = row_of(dut, bb_idx)
    assert row is not None, f"no row at bb_idx={bb_idx}"
    return row.ft_bitmap


def wbase_of(dut, bb_idx):
    row = row_of(dut, bb_idx)
    assert row is not None, f"no row at bb_idx={bb_idx}"
    return row.ft_wbase


def ckpt_ghr_of(dut, bb_idx):
    row = row_of(dut, bb_idx)
    assert row is not None, f"no row at bb_idx={bb_idx}"
    return dut.cpred_chkpt_ghr(0, row.ckpt_idx)


def ckpt_count(dut):
    return dut.cpred.checkpoint_count(0)


def ghr_of(dut):
    return dut.cpred_curr_ghr(0)


def counters_snapshot(dut):
    return list(dut.cpred._state_counters)


def index_of(dut, key, ghr):
    """The normative v2 counter index (§1.6.2 F-23), recomputed in the test.

    Deliberately NOT `dut._cpred._counter_index`: the test pins the rule the
    spec names — `((key >> cfg_inst_shift) ^ fold ^ ghr) % cfg_num_entries`,
    `fold` being the S21 slot term — not whatever the DUT happens to compute.
    """
    group = key >> INST_SHIFT
    if (key >> 1) & 1:
        group ^= SLOT_FOLD_MASK % dut._cfg_num_counters
    return (group ^ ghr) % dut._cfg_num_counters


def last2byte_key(pc, inst_size):
    """ADR-0018 key (§1.6.2), recomputed in the test."""
    sz = 4 if inst_size else 2
    return (pc + sz - 1) & ~1


def key_at(wbase, offset):
    """The key of the record at ABSOLUTE slot `offset`.

    ADR-0051 / BAC §0.2(1): the slot address IS the key — `wbase + 2*offset` is the
    low address of the record's last 2 bytes — so there is no second conversion and
    `inst_size` no longer participates.  Running `last2byte_key` over this value
    moves every 32-bit member one slot up, which is the mistake that produced #81
    while the two conventions coexisted.
    """
    return wbase + MIN_INST_SIZE * offset


def set_counter(dut, key, ghr, value):
    """Seed one direction counter in BOTH register images.

    Seeding `_state_counters` alone is not enough: the shadow is re-initialised
    from committed state on the next `up_process` and committed back on the
    next `up_gshare`, so a lone state write is overwritten by the value the
    shadow still holds (0) one tick later.  Both images is what "this is the
    counter's value" means for the model, and it is what makes the seed
    survive into the cycle under test.
    """
    idx = index_of(dut, key, ghr)
    dut.cpred._state_counters[idx] = value
    dut.cpred._next_counters[idx] = value


def counters_at(dut, key, ghr):
    """The committed direction counter at (key, ghr) — a READ of state."""
    return dut.cpred._state_counters[index_of(dut, key, ghr)]


# ---------------------------------------------------------------------------
# L3 — predict_ft
# ---------------------------------------------------------------------------


class TestL3EntryAllocation:
    """§3.1 entry (ANB): pool check -> alloc {row + ckpt}, ckpt.ghr = live GHR."""

    def test_anb_set_allocates_a_row_and_a_checkpoint_with_the_live_ghr(self):
        """§3.1 entry / §0 I1: on ANB the entry allocates one hist row AND one
        cPred checkpoint, whose stored image IS the live register read that
        same cycle; `cur_bb_idx` becomes the new row and ANB clears."""
        b = make_bpu_v2(ghr_width=8)
        assert b._state_ANB[0] == 1, "reset seeds ANB (§3.7)"

        # Move the register off zero first so a stale/zero read is visible.
        b.cpred._state_ghr[0] = 0b1011
        b.cpred._next_ghr[0] = 0b1011

        resp = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        assert resp.valid is True
        assert resp.hist_full is False

        # The checkpoint's stored image IS the live register read this cycle
        # (§3.1 entry / I1) -- not 0, not an advanced image.
        assert (
            ckpt_ghr_of(b, resp.bb_idx) == 0b1011
        ), "the checkpoint's image must be the LIVE GHR (H0)"

        # The register effect lands in `up_process`, which runs in this tick's
        # update phase (§4.1 "state applied at this pass's update") and is
        # committed by the NEXT tick's `@update_ff` (CL: ff -> flip -> update).
        b.sim_tick()
        assert (
            b._next_cur_bb_idx[0] == resp.bb_idx
        ), "cur_bb_idx must be updated to the allocated row"
        assert (
            b._next_ANB[0] == 1
        ), "count>0 is an ending FT, so it re-arms ANB for BB_{n+1}"
        b.sim_tick()
        assert (
            b._state_cur_bb_idx[0] == resp.bb_idx
        ), "the allocation did not commit to the register"
        assert b._state_ANB[0] == 1
        # ...and the ANB is CONSUMED by the next entry, i.e. a second BB
        # allocates its own row rather than reusing this one.
        resp2 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        assert (
            resp2.bb_idx != resp.bb_idx
        ), "the second BB did not allocate a fresh row (ANB never took effect)"

    def test_no_anb_means_no_allocation(self):
        """§3.1 entry is ANB-gated: with ANB clear a predict allocates nothing."""
        b = make_bpu_v2()
        # A branch-less FT CONSUMES ANB and re-arms nothing (§3.1 step 6), so
        # a SECOND branch-less FT is the ANB-clear case.
        predict(b, 0x1000, [])
        b.sim_tick()
        rows_after_first = b.hist_count_entries(0)
        ck_after_first = ckpt_count(b)
        predict(b, 0x1004, [])
        b.sim_tick()
        assert (
            b.hist_count_entries(0) == rows_after_first
        ), "an ANB-clear predict allocated a row"
        assert ckpt_count(b) == ck_after_first
        assert b._state_ANB[0] == 0


class TestL3BranchlessFT:
    """§3.1 `count == 0`: returns cur_bb_idx, no bitmap, no ANB arm."""

    def test_count_zero_returns_cur_bb_idx_and_arms_no_anb(self):
        """The note under §3.1: a branch-less FT still returns `cur_bb_idx`
        and sets no ANB (the BB continues); it is never an ending FT."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()

        # BB_{n+1}'s FIRST FT is branch-less: it consumes the ANB the ending FT
        # armed, so it allocates the new BB's row.
        r1 = predict(b, 0x1004, [])
        b.sim_tick()
        assert r1.bb_idx != r0.bb_idx, "the branch-less FT did not allocate"

        # The NEXT branch-less FT is ANB-clear: it duplicates its BB's row.
        resp = predict(b, 0x1008, [])
        assert resp.valid is True
        assert (
            resp.bb_idx == r1.bb_idx
        ), "a branch-less FT duplicates its BB's row idx (BAC §1.1)"
        assert resp.terminal_idx == -1
        assert resp.pred_target == 0
        b.sim_tick()
        assert b._state_ANB[0] == 0, "a branch-less FT must not arm ANB"

    def test_count_zero_leaves_the_previous_bitmap_untouched(self):
        """The branch-less FT writes no `ft_bitmap` (§3.1 step 6 is gated on
        `count > 0`), so the BB's earlier member set survives."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(2), mk_rec(6)])
        b.sim_tick()
        before = bitmap_of(b, r0.bb_idx)
        assert before == (1 << 2) | (1 << 6)
        predict(b, 0x1008, [])
        b.sim_tick()
        assert bitmap_of(b, r0.bb_idx) == before


class TestL3PoolsShortReject:
    """§1.1 `hist_full`: true backpressure, side-effect-free."""

    def test_pools_short_rejects_without_any_side_effect(self):
        """L3.3: `{valid=0, hist_full=1}` with NOTHING allocated, no lookup,
        no push, no RAS/BTB touch — every pool's occupancy AND `_ghr`
        unchanged."""
        b = make_bpu_v2(hist_depth=4, num_counters=256)
        # Fill the hist pool: each ending FT allocates exactly one row.
        for i in range(4):
            resp = predict(b, 0x2000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            assert resp.valid is True, f"FT {i} should still allocate"
            b.sim_tick()
        assert b.hist_count_entries(0) == 4, "the hist pool is now full"
        assert b._state_ANB[0] == 1, "ending FT armed ANB -> next entry allocs"

        ghr_before = ghr_of(b)
        hist_before = b.hist_count_entries(0)
        ck_before = ckpt_count(b)
        free_before = b.hist_free_head()
        counters_before = counters_snapshot(b)

        resp = predict(b, 0x3000, [mk_rec(0, target=0x9000)])
        assert resp.valid is False
        assert resp.hist_full is True

        assert b.hist_count_entries(0) == hist_before, "a row was allocated!"
        assert ckpt_count(b) == ck_before, "a checkpoint was allocated!"
        assert b.hist_free_head() == free_before
        assert ghr_of(b) == ghr_before, "the register moved on a reject!"
        assert counters_snapshot(b) == counters_before
        b.sim_tick()
        assert ghr_of(b) == ghr_before, "no push may land after a reject"


class TestL3TakenMaskAndTerminal:
    """§3.1 steps 2-4: batch lookup, forced-taken classes, terminal select."""

    def test_conditional_members_take_their_counter_opinion(self):
        """§3.1 step 2: `taken_mask[i]` is the counter read at
        `(key_i, H0)` for cond members."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4)]
        keys = [key_at(0x1000, r.offset) for r in recs]
        set_counter(b, keys[1], 0, 3)  # second member: taken
        set_counter(b, keys[0], 0, 0)  # first member: not taken
        resp = predict(b, 0x1000, recs)
        assert resp.taken_mask & 0b01 == 0
        assert (resp.taken_mask >> 1) & 1 == 1

    def test_always_taken_classes_are_forced_taken(self):
        """§3.1 step 2 / §2.4: `taken_mask[i] = 1` for always-taken classes,
        whatever the counters say (they are never looked up)."""
        b = make_bpu_v2(num_counters=256)
        recs = [
            mk_rec(
                0,
                target=0x3000,
                br_type=BranchType.DirectUncond,
                is_uncond=True,
            ),
            mk_rec(
                4, target=0x4000, br_type=BranchType.Return, is_return=True
            ),
        ]
        resp = predict(b, 0x1000, recs)
        assert resp.taken_mask & 0b01 == 1, "DirectUncond forced taken"
        assert (resp.taken_mask >> 1) & 1 == 1, "Return forced taken"

    def test_terminal_is_the_lowest_taken_record(self):
        """§3.1 step 3: `terminal_idx` = lowest i with `taken_mask[i]`."""
        b = make_bpu_v2(num_counters=256)
        # The taken terminal carries a real BTB target: `{terminal, target=0}`
        # is outlaws by the prediction-record law (plan-set 2026-09-24
        # §"RESOLVED (2026-09-25 grill)" ruling 3) and is demoted — see
        # test_targetless_taken_terminal_is_demoted_at_the_producer.
        recs = [mk_rec(0), mk_rec(4, target=0xABCD0), mk_rec(8)]
        keys = [key_at(0x1000, r.offset) for r in recs]
        set_counter(b, keys[0], 0, 0)
        set_counter(b, keys[1], 0, 3)  # lowest taken
        set_counter(b, keys[2], 0, 3)
        resp = predict(b, 0x1000, recs)
        assert resp.terminal_idx == 1

    def test_no_taken_record_yields_terminal_minus_one_and_zero_target(self):
        """§1.1 / A-3: `terminal_idx = -1` and `pred_target = 0`."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4)]
        resp = predict(b, 0x1000, recs)
        assert resp.terminal_idx == -1
        assert resp.pred_target == 0

    def test_terminal_target_comes_from_the_btb_record(self):
        """§3.1 step 4 target mux: for a plain cond the target is the BTB
        record's slot-resolved target."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4, target=0xABCD0)]
        keys = [key_at(0x1000, r.offset) for r in recs]
        set_counter(b, keys[1], 0, 3)
        resp = predict(b, 0x1000, recs)
        assert resp.terminal_idx == 1
        assert resp.pred_target == 0xABCD0

    def test_targetless_taken_terminal_is_demoted_at_the_producer(self):
        """PREDICTION-RECORD LAW (plan-set 2026-09-24 §"RESOLVED (2026-09-25
        grill) — P4 v-mode ghost record", ruling 3): `predict_ft` never emits
        `{terminal_idx >= 0, pred_target = NO_PRED_TARGET}`.

        A taken terminal with no target is not a prediction — it says the FT
        leaves its window and gives no address to leave to.  Downstream that
        pair was manufactured into `{pred_taken=True, pred_pc=pc+size}` and
        turned by Decode into an architectural resteer to the statically
        decoded target, which `_initiate_decode_squash` then TRAINED as taken,
        self-perpetuating the phantom.  Such an FT is now reported exactly as a
        not-taken FT: `terminal_idx = -1`, sequential next_pc at BAC, and the
        §1.1/A-3 sentinel legitimately paired with `terminal_idx < 0`.

        The direction the counter/opinion reported is untouched
        (`taken_mask` still records it); only the terminal — the thing that
        steers fetch — is withdrawn.
        """
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4)]  # index 1 taken by its counter, target 0
        keys = [key_at(0x1000, r.offset) for r in recs]
        set_counter(b, keys[1], 0, 3)
        resp = predict(b, 0x1000, recs)
        assert (
            resp.terminal_idx == -1
        ), "a taken terminal with no target must not be emitted as a terminal"
        assert resp.pred_target == NO_PRED_TARGET
        assert (
            resp.taken_mask >> 1
        ) & 1 == 1, (
            "the demote withdraws the TERMINAL, not the recorded direction"
        )

    def test_empty_ras_return_terminal_is_demoted_too(self):
        """The same law covers the OTHER legal producer of the sentinel that
        BPredUnit v2 §1.1/A-3 + §2.4 currently permit: a Return whose RAS pop
        is empty falls back to the BTB record, and a record with no target
        makes that the forbidden pair.  It is demoted, not emitted.
        """
        b = make_bpu_v2(num_counters=256)
        recs = [
            mk_rec(0),
            mk_rec(4, target=0, br_type=BranchType.Return, is_return=True),
        ]
        resp = predict(b, 0x1000, recs)
        assert (
            resp.taken_mask >> 1
        ) & 1 == 1, "Return is a forced-taken class"
        assert (
            resp.terminal_idx == -1
        ), "an empty-RAS Return with no BTB target must not steer fetch"
        assert resp.pred_target == NO_PRED_TARGET

    def test_only_records_up_to_the_terminal_push_history(self):
        """§3.1 step 5: pushes are issued for `records[0..terminal]` — a
        record after the terminal is dead (its FT is truncated)."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        # The terminal carries a target so it survives the prediction-record-law
        # demote (see test_targetless_taken_terminal_is_demoted_at_the_producer);
        # this test is about the PUSH RANGE, not the target.
        recs = [mk_rec(0), mk_rec(4, target=0xABCD0), mk_rec(8)]
        keys = [key_at(0x1000, r.offset) for r in recs]
        set_counter(b, keys[1], 0, 3)  # terminal at index 1
        set_counter(b, keys[2], 0, 3)  # after the terminal: must NOT push
        predict(b, 0x1000, recs)
        b.sim_tick()  # up_process drains the pushes into _next_ghr
        b.sim_tick()  # up_gshare commits _next_ghr -> _state_ghr
        # pushes: member 0 (0) then terminal 1 (1) => ghr = 0b01
        assert (
            b.cpred._state_ghr[0] == 0b01
        ), "pushes did not land, or a post-terminal record pushed"


class TestL3Bitmap:
    """§3.1 step 6 / §2.1: the row-resident member bitmap (R7/R11)."""

    def test_bitmap_sets_exactly_the_member_offsets(self):
        """The bitmap is indexed ABSOLUTELY and FULL-VECTOR written: bit i is
        set iff some record has `offset == i`."""
        b = make_bpu_v2()
        # Deliberately non-contiguous, non-zero-based absolute slots.
        recs = [mk_rec(3), mk_rec(7), mk_rec(11)]
        resp = predict(b, 0x1000, recs)
        assert bitmap_of(b, resp.bb_idx) == (1 << 3) | (1 << 7) | (1 << 11)
        assert wbase_of(b, resp.bb_idx) == 0x1000

    def test_bitmap_is_not_the_ft_relative_index(self):
        """A transpose (using the FT-relative index `i` instead of the
        absolute `offset`) must be caught: records start at slot 5."""
        b = make_bpu_v2()
        recs = [mk_rec(5), mk_rec(9)]
        resp = predict(b, 0x1000, recs)
        got = bitmap_of(b, resp.bb_idx)
        assert got == (1 << 5) | (1 << 9)
        assert got != 0b11, "the bitmap used FT-relative indices (transposed)"

    def test_a_second_ending_ft_in_the_same_window_overwrites_not_merges(self):
        """§3.1 step 6: FULL-VECTOR OVERWRITE, never an OR-merge — a second
        ending FT must not OR-in a sibling's bits."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0), mk_rec(6)])
        b.sim_tick()
        assert bitmap_of(b, r0.bb_idx) == (1 << 0) | (1 << 6)

        # BB_{n+1} starts at its own first FT; predict the SAME window again.
        r1 = predict(b, 0x1000, [mk_rec(2)])
        b.sim_tick()
        assert bitmap_of(b, r1.bb_idx) == (
            1 << 2
        ), "an OR-merge would have left bits 0 and 6 set here"

    def test_bb_n_plus_1_allocation_does_not_disturb_bb_n_row(self):
        """L3.7 / I-E: BB_{n+1}'s alloc writes a FRESH entry, so BB_n's
        `ft_wbase`/`ft_bitmap` are untouched (row reuse is safe because alloc
        writes the entry)."""
        b = make_bpu_v2()
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(6)])
        b.sim_tick()
        wbase_n = wbase_of(b, r_n.bb_idx)
        bitmap_n = bitmap_of(b, r_n.bb_idx)

        r_n1 = predict(b, 0x2000, [mk_rec(1), mk_rec(9)])
        b.sim_tick()
        assert r_n1.bb_idx != r_n.bb_idx, "a fresh row was not allocated"
        assert wbase_of(b, r_n.bb_idx) == wbase_n
        assert (
            bitmap_of(b, r_n.bb_idx) == bitmap_n
        ), "BB_{n+1}'s bitmap write disturbed BB_n's row"
        assert bitmap_of(b, r_n1.bb_idx) == (1 << 1) | (1 << 9)


class TestL3AnbPolicy:
    """§3.1-6 / §3.2: ANB is armed by an ending FT — including an all-NT set."""

    def test_an_all_not_taken_member_set_arms_anb(self):
        """R1/R8: an all-NT member set still ENDS the BB (at the window edge),
        so it writes the bitmap and arms ANB."""
        b = make_bpu_v2(num_counters=256)
        recs = [mk_rec(0), mk_rec(4)]
        resp = predict(b, 0x1000, recs)
        assert resp.terminal_idx == -1, "no member is taken"
        assert bitmap_of(b, resp.bb_idx) == (1 << 0) | (1 << 4)
        b.sim_tick()
        assert b._state_ANB[0] == 1

    def test_only_count_zero_leaves_anb_clear(self):
        """The ANB arm is exactly `count > 0` (§3.1 step 6)."""
        b = make_bpu_v2()
        predict(b, 0x1000, [mk_rec(0)])  # arming ending FT
        b.sim_tick()
        assert b._state_ANB[0] == 1
        predict(b, 0x1004, [])  # branch-less FT consumes ANB, arms nothing
        b.sim_tick()
        assert b._next_ANB[0] == 0, "the branch-less FT armed ANB"
        predict(b, 0x1008, [])
        b.sim_tick()
        assert b._state_ANB[0] == 0


class TestL3IBFormationAssert:
    """D7 / I-B: a member below a taken member's offset is a formation error."""

    def test_a_one_below_the_terminal_is_a_formation_error(self):
        """I-B (a): no member BELOW the terminal pushed 1 — `k_cnt` is the
        bitmap's prefix popcount, so a 1 below the terminal makes the popcount
        disagree with the pushed prefix.  Driven through the named formation
        check, which is the property §2.1 I-B states.

        (The check is UNREACHABLE through §3.1's own step 2/3 — an
        always-taken class is forced taken and so is the terminal itself —
        which is why §6 lists it as a should-never-fire assert rather than a
        tolerant path.)"""
        import pytest

        b = make_bpu_v2()
        cond = int(BranchType.DirectCond)
        classes = [cond, cond]
        with pytest.raises(AssertionError, match="I-B violation"):
            b.check_ib(classes, taken_mask=0b01, terminal_idx=1, count=2)

    def test_a_non_pushing_class_below_the_terminal_is_a_formation_error(self):
        """I-B (b): a member below the terminal must have PUSHED, i.e. be a
        cond.  An always-taken non-cond below the terminal is counted by the
        row bitmap while the GHR never advanced for it, so the prefix popcount
        (and therefore `g'`) is off by one."""
        import pytest

        b = make_bpu_v2()
        cond = int(BranchType.DirectCond)
        uncond = int(BranchType.DirectUncond)
        classes = [uncond, cond]
        with pytest.raises(AssertionError, match="I-B violation"):
            b.check_ib(classes, taken_mask=0b10, terminal_idx=1, count=2)

    def test_a_well_formed_member_set_passes_the_formation_check(self):
        """The check is not vacuous: a leading cond (pushed 0) followed by a
        taken-cond terminal passes."""
        b = make_bpu_v2()
        cond = int(BranchType.DirectCond)
        b.check_ib([cond, cond], taken_mask=0b10, terminal_idx=1, count=2)


class TestL3WriteEntryOrdering:
    """L3.11 / §2.1: same-cycle alloc + write_entry leaves the written value."""

    def test_same_cycle_alloc_and_write_entry_leaves_the_written_row(self):
        """The SM applies allocs before `write_entry`s, so a row allocated and
        given its bitmap in the SAME cycle carries the bitmap — the row's
        `ckpt_idx` from the alloc survives too."""
        b = make_bpu_v2()
        resp = predict(b, 0x1000, [mk_rec(2), mk_rec(8)])
        # Same cycle, before the tick: the row is readable and complete.
        row = row_of(b, resp.bb_idx)
        assert row is not None
        assert row.valid is True
        assert row.ft_bitmap == (1 << 2) | (1 << 8)
        assert row.ckpt_idx >= 0
        assert row.ft_wbase == 0x1000
        b.sim_tick()
        row2 = row_of(b, resp.bb_idx)
        assert row2.ft_bitmap == (1 << 2) | (1 << 8)
        assert row2.ckpt_idx == row.ckpt_idx

    def test_the_rows_checkpoint_is_the_one_the_entry_allocated(self):
        """§3.1 entry: the row's `ckpt_idx` names the checkpoint allocated at
        the entry, holding H0 — the row is self-describing for training."""
        b = make_bpu_v2(ghr_width=8)
        b.cpred._state_ghr[0] = 0b11001
        b.cpred._next_ghr[0] = 0b11001
        resp = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        row = row_of(b, resp.bb_idx)
        assert dut_ckpt_ghr(b, row.ckpt_idx) == 0b11001


def dut_ckpt_ghr(dut, ckpt_idx):
    return dut.cpred_chkpt_ghr(0, ckpt_idx)


# ---------------------------------------------------------------------------
# L4 — update() (§3.3): commit-time release, and the DEFERRED commit train
# ---------------------------------------------------------------------------


def commit(dut, bb_idx, tid=0, pc=0, train_taken=False):
    """One `update_req` exactly as BAC v2 issues it (§1.3).

    Fix 6 (2026-09-22): the request carries `{valid, tid, bb_idx}` ONLY.  The
    former `end_of_bb`/`tgt_end` discriminator is removed from the carrier, and
    the §3.3 release keys on the `bb_idx` DISAGREEMENT alone.  `train_member`
    stays the commit-mode-only field; the v2 landing does not carry it.
    """
    from o3.interfaces.bpu_update_ifc import BPUUpdateReq

    assert dut.update_req.rdy(), "the update slot must be free before a call"
    return dut.update_req(
        BPUUpdateReq(
            bpu_update_valid=True,
            bpu_update_bb_idx=bb_idx,
            bpu_update_tid=tid,
        )
    )


def rows(dut):
    return dut.hist_count_entries(0)


class TestL4Release:
    """§3.3 step (REVISED 2026-09-22, plan Fix 1; carriers removed by Fix 6):
    a commit whose `bb_idx` DISAGREES with the hist head releases the head row.
    `test_a_commit_matching_the_head_does_not_release` states the other half:
    a commit naming the head names a row still live, so nothing is freed."""

    def test_a_commit_naming_a_newer_row_releases_the_head_row_and_its_ckpt(
        self,
    ):
        """L4.1 / I4: the release is exactly one hist row plus its cPred
        checkpoint, and the ckpt count drops by exactly one.  The releasing
        event is the commit NAMING THE NEWER ROW (§3.3 REVISED)."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        assert rows(b) == 2
        assert ckpt_count(b) == 2
        assert b.hist_head(0) == r0.bb_idx, "r0 is the head"

        # The commit naming the NEWER row r1 proves r0 complete: it releases
        # exactly ONE row (the head r0) plus r0's checkpoint.
        commit(b, r1.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, "the newer-row commit did not release the head"
        assert ckpt_count(b) == 1, "the head's checkpoint was not released"
        assert b.hist_head(0) == r1.bb_idx, "the head did not advance to r1"
        perf = b.get_perf()
        assert perf["rel_commit"] == 1

    def test_the_catchup_walk_drains_every_older_row_over_successive_cycles(
        self,
    ):
        """§3.3 (2026-09-25 catch-up): one commit naming the newest row proves
        EVERY older row complete, and the walk frees them from the head one per
        cycle (the SM's `release_head.rdy()` budget), not one per commit event.

        Non-vacuity for the history StorageManager's release leg: with 4 live
        rows and one commit, the count must fall to 1 across successive cycles
        and stop at the named anchor.  The superseded one-step rule frees one
        row per releasing event and leaves the other two pinned, so it fails
        the final assertion.
        """
        b = make_bpu_v2()
        r = []
        for i in range(4):
            r.append(
                predict(b, 0x1000 + 0x1000 * i, [mk_rec(0, target=0x9000)])
            )
            b.sim_tick()
        assert rows(b) == 4, "fixture must start with 4 live rows"
        assert b.hist_head(0) == r[0].bb_idx, "r0 is the head"

        # The newest row's commit proves r0..r2 complete; the named row L=r3
        # survives (it is the row still under commit).
        commit(b, r[3].bb_idx)
        seen = []
        for _ in range(5):
            b.sim_tick()
            seen.append(rows(b))
        assert seen[-1] == 1, (
            "the catch-up walk did not drain to the named anchor: "
            f"rows={seen}"
        )
        assert all(
            seen[i] - seen[i + 1] <= 1 for i in range(len(seen) - 1)
        ), f"the walk freed more than the 1-row/cycle budget: {seen}"
        assert b.hist_head(0) == r[3].bb_idx, "the named anchor was released"
        assert b.get_perf()["rel_commit"] == 3, (
            "exactly the three older rows must be counted as commit releases; "
            f"got {b.get_perf()['rel_commit']}"
        )

    def test_a_commit_matching_the_head_does_not_release(self):
        """§3.3 basis: a commit naming the HEAD row names a row that is still
        live, so there is nothing proven complete and NOTHING is released.
        This is the surviving half of the superseded `ev.bb_idx ==
        hist.head(tid)` gate -- and it is what makes `!=` the rule: the
        equality case is exactly the non-releasing one."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        assert rows(b) == 2
        assert b.hist_head(0) == r0.bb_idx

        # r0 == head: names the live head, so no release -- the release keys
        # on the disagreement alone (plan Fix 1; carriers gone, Fix 6).
        commit(b, r0.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 2, "a head-naming commit released the head"
        assert ckpt_count(b) == 2
        assert b.get_perf()["rel_commit"] == 0
        # ...and the NEWER row's commit still releases exactly the head.
        commit(b, r1.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1
        assert ckpt_count(b) == 1

    def test_two_releases_on_one_head_do_not_double_free(self):
        """L4.3 / I4: each row frees EXACTLY once.  After the head advances,
        a repeated commit for the ALREADY-RELEASED row names a row that is NO
        LONGER REACHABLE from the head -- it must not release the NEXT live row
        (which would corrupt the list: free a live row while leaking nothing).
        Assertion A counts the event (`assertion_a_violation`), and
        `row_valid` keeps it off the release path.

        **Row-identity, not slot index (F-57).** The named row is proved gone
        by the LIST-POSITION predicate `not is_reachable(tid, bb_idx)`, not by
        an index comparison -- the pool REUSES slots, so `bb_idx < head` is not
        an age test.  This test binds that distinction: the row named below is
        a REUSED slot (it is live again).
        """
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        assert rows(b) == 2

        commit(b, r1.bb_idx)  # releases r0, head -> r1
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1
        assert b.hist_head(0) == r1.bb_idx, "the head did not advance to r1"
        # r0 is now unreachable -- the row-identity fact the assertion keys on.
        assert not b.hist_is_reachable(
            0, r0.bb_idx
        ), "the released row is still reachable from the head"

        # A LATER allocation takes the FREED slot r0 back (the pool reuses
        # indices).  Two allocations carry bb_idx 1 and 2, so a commit naming
        # `r0.bb_idx` afterwards is a commit naming a row that is live AGAIN.
        # This is the F-57 discriminator: an INDEX form (`bb_idx < head`) would
        # read this as "older than the head" and fire; row identity says the
        # named row is the YOUNGEST one on the list, so it names a younger row
        # and must stay quiet.
        r2 = predict(b, 0x3000, [mk_rec(0, target=0x4000)])
        b.sim_tick()
        assert (
            r2.bb_idx == r0.bb_idx
        ), "harness premise: the freed slot was not recycled"
        assert b.hist_is_reachable(0, r0.bb_idx)

        a_before = b.get_perf()["assertion_a_violation"]
        commit(b, r0.bb_idx)
        b.sim_tick()
        b.sim_tick()
        # The commit names the YOUNGEST live row, so it proves the OLDER head
        # (r1) complete and releases exactly that one row -- the release rule
        # is sound; what must NOT happen is assertion A firing on the name.
        assert (
            rows(b) == 1
        ), "a commit naming the reused (live) row did not release the head"
        assert ckpt_count(b) == 1
        assert b.hist_head(0) == r2.bb_idx, "the head did not advance to r2"
        assert b.get_perf()["assertion_a_violation"] == a_before, (
            "assertion A fired on a row that is LIVE -- an index comparison is "
            "not an age test (F-57)"
        )

        # Now the true stale case: r1's slot is genuinely off the list, so a
        # commit naming it names a row that is GONE -- A's actual trigger.
        a_before2 = b.get_perf()["assertion_a_violation"]
        assert not b.hist_is_reachable(0, r1.bb_idx)
        commit(b, r1.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert (
            rows(b) == 1
        ), "a stale commit double-freed (released the next live row)"
        assert (
            b.get_perf()["assertion_a_violation"] == a_before2 + 1
        ), "the stale commit was not counted as an assertion A violation"

    def test_releasing_a_row_whose_ckpt_was_never_allocated_is_safe(self):
        """§2.4: `rasCkIdx`/`indCkIdx` are `-1` when nothing was allocated, and
        the release must SKIP those (`-1` ckpts skipped) rather than call the
        SM with an invalid index."""
        b = make_bpu_v2()
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        row = row_of(b, r0.bb_idx)
        assert row.rasCkIdx == -1, "no call/return terminal => no RAS ckpt"
        assert row.indCkIdx == -1, "no indirect terminal => no iPred ckpt"
        commit(b, r1.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1
        assert ckpt_count(b) == 1


class TestL4BitmapResidency:
    """L4.8 — the F-16 regression: the bitmap must be ROW-RESIDENT."""

    def test_a_pre_terminal_member_reads_bb_n_image_after_bb_n1_predicts(self):
        """The reason the bitmap lives in the ROW and not in a BPU register:
        BB_n's pre-terminal members retire AFTER BB_{n+1} has begun predicting,
        and a register would have been overwritten by then.  The row still
        carries BB_n's `ft_wbase`/`ft_bitmap`/`ckpt_idx`, and its stored image
        is BB_n's H0."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        # BB_n: two leading conds, both NT, second one taken-terminal.
        b.cpred._state_ghr[0] = 0b101
        b.cpred._next_ghr[0] = 0b101
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4, target=0x9000)])
        b.sim_tick()
        n_wbase = wbase_of(b, r_n.bb_idx)
        n_bitmap = bitmap_of(b, r_n.bb_idx)
        n_ghr = ckpt_ghr_of(b, r_n.bb_idx)
        assert n_wbase == 0x1000
        assert n_bitmap == (1 << 0) | (1 << 4)
        assert n_ghr == 0b101

        # BB_{n+1} predicts (and advances the live register).
        r_n1 = predict(b, 0x2000, [mk_rec(2), mk_rec(8)])
        b.sim_tick()
        assert r_n1.bb_idx != r_n.bb_idx
        assert ghr_of(b) != n_ghr, "the live register must have moved on"

        # BB_n's pre-terminal member retires NOW, after BB_{n+1} began.
        assert (
            wbase_of(b, r_n.bb_idx) == n_wbase
        ), "BB_n's ft_wbase was overwritten by BB_{n+1}"
        assert (
            bitmap_of(b, r_n.bb_idx) == n_bitmap
        ), "BB_n's ft_bitmap was overwritten by BB_{n+1} (F-16)"
        assert (
            ckpt_ghr_of(b, r_n.bb_idx) == n_ghr
        ), "BB_n's ckpt image must still be BB_n's H0, not the live register"
        # The member IS identified from the row: ft_off = (pc - wbase) >> 1.
        ft_off = (0x1000 - wbase_of(b, r_n.bb_idx)) >> 1
        assert (
            n_bitmap >> ft_off
        ) & 1 == 1, (
            "the pre-terminal member is not identified by the row bitmap"
        )


class TestAssertionA:
    """**Assertion A (BAC v2 §0.1 req 4; BPU v2 §3.3), ENFORCED** (plan Fix 4).

    ONE counter, read from `get_perf()` so a violation FAILS THE RUN rather
    than living only in a probe:

    * `assertion_a_violation` -- **the LIST-POSITION form, should-never-fire**
      (re-specified 2026-09-22, review §11 F-57; SUPERSEDES the index form):

          violation  <=>  not hist_is_reachable(tid, ev.bb_idx)

      no commit may name a row that is NOT reachable from the hist head, i.e.
      a row that is no longer live.  The `hist` list is in AGE ORDER (head =
      oldest) and `is_reachable` walks it on the same `_next_*` convention the
      release gate uses, so a commit naming a row on the list names a row
      whose age is well-defined.

    **Why NOT the index form.** `bb_idx` is a `StorageManager` free-list SLOT
    and the pool REUSES slots (measured on `rv64ui-p-add`: 82 allocations onto
    3 live indices -- 0 x17, 1 x25, 2 x17).  `ev.bb_idx < hist.head(tid)` is
    therefore a comparison of slot numbers, not of row age; all 27 hits it
    reported on that ELF were index artifacts (`TestL4Release::
    test_two_releases_on_one_head_do_not_double_free` binds the discriminator).

    **DELETED instruments** (review §11 F-58 / F-59; they must NOT come back):

    * `assertion_a_overrelease` -- measured `freed & NOT re-allocated =
      0/2605`: every hit was index-reuse recency.  It measured nothing.
    * `assertion_a_unmarked` -- its mark register `_state_a_mark_bb_idx` was
      never assigned (self-assign only), so its third conjunct was always true
      and it degenerated into an up-transition count on the same broken index
      proxy.

    The end-to-end form of the same claim is
    `Fetch/test_fetch_cl.py::TestAssertionANoBBLeftUnmarked`.
    """

    def test_assertion_a_never_fires_over_a_commit_stream(self):
        """A: 0 violations over a long synthetic stream, and the counter is
        reported by `get_perf()` (not merely kept privately)."""
        b = make_bpu_v2(hist_depth=16)
        for i in range(12):
            b.predict_ft(ft_req(0x4000 + 0x40 * i, [mk_rec(0, target=0x9000)]))
            b.sim_tick()
        perf = b.get_perf()
        assert (
            "assertion_a_violation" in perf
        ), "assertion A is not enforced: the run cannot see its verdict"
        assert perf["assertion_a_violation"] == 0
        # The two deleted instruments must NOT be reported: their absence is
        # part of the fix (F-58/F-59 -- they were dead and pure noise).
        assert "assertion_a_unmarked" not in perf
        assert "assertion_a_overrelease" not in perf

    def test_assertion_a_fires_when_a_commit_names_an_older_row(self):
        """RED-first negative control (NON-VACUITY): a commit naming a row that
        is GONE is EXACTLY the condition the assertion exists to catch -- it
        means the release rule can free a row that is still live.  The
        assertion must be reachable, not vacuous."""
        b = make_bpu_v2(hist_depth=16)
        r0 = b.predict_ft(ft_req(0x4000, [mk_rec(0, target=0x9000)]))
        b.sim_tick()
        r1 = b.predict_ft(ft_req(0x4040, [mk_rec(0, target=0x9000)]))
        b.sim_tick()
        assert r0.bb_idx == 0 and r1.bb_idx == 1
        # r1's commit releases the head r0 and advances the head to 1.
        commit(b, r1.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert b.hist_head(0) == 1, "the head did not advance on the release"
        assert not b.hist_is_reachable(0, r0.bb_idx), (
            "the released row is still reachable -- the control is not a "
            "violation"
        )
        before = b.get_perf()["assertion_a_violation"]
        # A LATE commit for the already-superseded row 0.
        commit(b, r0.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert (
            b.get_perf()["assertion_a_violation"] == before + 1
        ), "assertion A did not fire on a commit naming a row that is gone"

    def test_assertion_a_is_not_an_index_comparison(self):
        """**The F-57 discriminator, as a test.**  A commit naming a RE-USED
        slot is a commit naming a LIVE row: it must stay quiet.  An index form
        (`bb_idx < hist.head(tid)`) fires here; the list-position form does
        not.  Without this test the two forms are indistinguishable on any
        workload whose allocation epoch agrees with its slot order."""
        b = make_bpu_v2(hist_depth=16)
        r0 = predict(b, 0x4000, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        r1 = predict(b, 0x4040, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        commit(b, r1.bb_idx)  # releases r0, head -> r1
        b.sim_tick()
        b.sim_tick()
        assert b.hist_head(0) == r1.bb_idx

        # The pool hands r0's freed slot to the NEXT allocation.
        r2 = predict(b, 0x4080, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        assert (
            r2.bb_idx == r0.bb_idx
        ), "harness premise: the freed slot was not recycled"
        # `r0.bb_idx < hist.head(0)` holds (0 < 1) -- the index form's trigger
        # -- while the named row is on the list and YOUNGER than the head.
        assert r0.bb_idx < b.hist_head(0)
        assert b.hist_is_reachable(0, r0.bb_idx)
        before = b.get_perf()["assertion_a_violation"]
        commit(b, r0.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert b.get_perf()["assertion_a_violation"] == before, (
            "assertion A fired on a LIVE (re-used-slot) row -- it is still an "
            "index comparison, not a row-identity test (F-57)"
        )


class TestL4ReleaseNonDegeneracy:
    """**Non-degeneracy, and the `!=` rule's load-bearing case.**

    The release rule's premise is "a commit naming a NEWER row proves every
    older row complete".  Two things must be shown, and neither is visible on
    a one-release run:

    1. it holds over a horizon LONGER than the pool's slot reuse (otherwise
       "one release" and "the right release" are the same observation); and
    2. it makes a commit whose `bb_idx` names the head AND a commit that jumps
       a row behave differently -- the former frees nothing, the latter frees
       exactly one row and exactly one head, however many rows are live.

    Fix 6 removed the end-of-BB discriminator (which is what previously
    distinguished these), so this is the test that binds the remaining
    mechanism: the `bb_idx` DISAGREEMENT alone.
    """

    def test_a_commit_naming_a_gap_row_walks_the_head_up_to_it(self):
        """A commit naming the YOUNGEST of five live rows frees the FOUR older
        rows and stops at the named one.  Five rows are live, so the walk is
        not a one-row artifact, and `L`'s own row surviving is what proves it
        cannot overshoot into a row that is still under commit.

        **PRE-EXISTING ASSERTION REVISED 2026-09-25** (plan-set 2026-09-24 §P2,
        grill ruling 2).  This test previously read
        `test_a_commit_naming_a_gap_row_releases_the_row_at_the_head_only` and
        asserted `rows(b) == 4` with the message "a commit naming a younger row
        must release exactly ONE row".  That pinned BPredUnit_CL_v2 §3.3's
        one-head-row-per-releasing-event rate, which the grill SUPERSEDED
        precisely because that rate is what fell behind 113 vs 67+14 and
        deadlocked `rv64ua-p-lrsc`.  The non-degeneracy the class exists for --
        "a head-naming commit and a gap-jumping commit behave DIFFERENTLY, and
        the release never touches a row still under commit" -- is unchanged and
        is now pinned by the `head == live[-1]` / `rows == 1` pair below
        against `test_the_head_naming_commit_is_inert_while_rows_are_live`.
        """
        b = make_bpu_v2(hist_depth=16)
        live = []
        for i in range(5):
            resp = predict(b, 0x4000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            b.sim_tick()
            live.append(resp.bb_idx)
        assert rows(b) == 5, "harness premise: five rows must be live"

        head_before = b.hist_head(0)
        assert (
            head_before == live[0]
        ), "harness premise: the head must be the OLDEST live row"
        perf_before = b.get_perf()
        # Names the NEWEST row -- a disagreement of four allocation epochs.
        commit(b, live[-1])
        for _ in range(len(live) + 4):
            b.sim_tick()
        assert rows(b) == 1, (
            f"the walk did not catch up: {rows(b)} rows still live, all of "
            f"them strictly older than the commit's own row {live[-1]}"
        )
        assert b.hist_head(0) == live[-1], (
            "the walk did not stop AT the commit's row -- it either stopped "
            "short or overshot into the row still under commit"
        )
        perf = b.get_perf()
        assert (
            perf["rel_commit"] == perf_before["rel_commit"] + 4
        ), "four rows were strictly older than the named row"
        assert (
            perf["assertion_a_violation"] == 0
        ), "a younger-row commit is the rule's TRIGGER, not a violation"

    def test_the_head_naming_commit_is_inert_while_rows_are_live(self):
        """The negative control, on the SAME multi-row premise: a commit
        naming the head frees NOTHING, however many rows are live.  This is
        the case the deleted `end_of_bb` discriminator used to gate, and it
        must still be gated -- by the disagreement test, not by a carrier."""
        b = make_bpu_v2(hist_depth=16)
        live = []
        for i in range(5):
            resp = predict(b, 0x4000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            b.sim_tick()
            live.append(resp.bb_idx)
        assert rows(b) == 5
        perf_before = b.get_perf()
        for _ in range(3):
            commit(b, live[0])  # names the head, repeatedly
            b.sim_tick()
            b.sim_tick()
        assert rows(b) == 5, (
            "a head-naming commit released a row: the release is not gated on "
            "the disagreement"
        )
        assert b.hist_head(0) == live[0]
        perf = b.get_perf()
        assert perf["rel_commit"] == perf_before["rel_commit"]
        assert perf["assertion_a_violation"] == 0


# ---------------------------------------------------------------------------
# L4 — the COMMIT CATCH-UP RELEASE (plan-set 2026-09-24 §P2, grill 2026-09-25)
# ---------------------------------------------------------------------------


class TestL4CatchupRelease:
    """Rulings 2-4 and 6 of `RESOLVED (2026-09-25 grill) — P2 lrsc row-strand`.

    The §3.3 "one head row per commit" rate is SUPERSEDED: it is the rule that
    fell behind (measured `alloc=113` vs `rel_commit=67 + rel_squash=14` frozen
    at `live_rows=32` with `rob_count=0` on `rv64ua-p-lrsc`) and deadlocked.
    The commit release is now a BOUNDED, RESUMABLE CATCH-UP WALK driven by a
    retained per-tid latch `L` (the last commit's `bb_idx`):

      * `L` is invalid on reset and the release path is INERT until the first
        commit establishes it;                                  (ruling 2)
      * each commit carrying a valid `bb_idx` sets `L := bb_idx`, then the walk
        frees head rows WHILE `head != L`, stopping at `L` (the row still under
        commit) and terminating early on an empty arena;        (ruling 2)
      * `L` belongs to the commit path alone — the squash path never reads or
        writes it;                                    (ruling 2, test below)
      * at most `max_releases_per_cycle` rows per cycle, resuming from the
        RETAINED `L` on later cycles; the latch is what makes the walk
        re-entrant;                                              (ruling 4)
      * a valid `L` must be REACHABLE from the head: unreachable means stale
        slot aliasing (F-57) and must fail the run, never drain. (ruling 3)
    """

    def alloc(self, b, n, base=0x4000):
        """`n` ANB allocations, one FT per cycle, all-not-taken (arms ANB)."""
        live = []
        for i in range(n):
            resp = predict(b, base + 0x40 * i, [mk_rec(0, target=0x9000)])
            assert resp.valid is True
            b.sim_tick()
            live.append(resp.bb_idx)
        return live

    # --- (iii) reset state: the release path is INERT ----------------------

    def test_the_release_path_is_inert_until_the_first_commit(self):
        """Ruling 2: `L` resets to invalid and NOTHING releases until the first
        commit establishes it.  Rows therefore survive an arbitrary number of
        cycles with no commit — and the very first commit arms the walk."""
        b = make_bpu_v2(hist_depth=16)
        assert (
            b.last_commit_bb_idx(0) is None
        ), "reset must leave the commit-release latch INVALID (`None`)"
        live = self.alloc(b, 8)
        assert rows(b) == 8
        for _ in range(20):
            b.sim_tick()
        assert (
            rows(b) == 8
        ), "the release path fired before any commit established `L`"
        assert b.get_perf()["rel_commit"] == 0
        assert (
            b.last_commit_bb_idx(0) is None
        ), "a cycle without a commit must not manufacture a latch"
        # The first commit arms `L` (on its drain pass, one edge after the
        # `update_req`) and the walk starts from there.
        commit(b, live[-1])
        b.sim_tick()
        assert b.last_commit_bb_idx(0) == live[-1]
        for _ in range(len(live) + 4):
            b.sim_tick()
        assert (
            rows(b) == 1
        ), "the first commit did not start a catch-up walk to its own row"
        assert b.hist_head(0) == live[-1]

    # --- (i) every strictly-older row is freed; L's row survives -----------

    def test_a_commit_frees_every_strictly_older_row_and_spares_its_own(self):
        """Ruling 2, the headline law: allocate several rows, commit naming a
        LATER one -> EVERY row strictly older than `L` is freed, and `L`'s own
        row SURVIVES (it is the row still under commit — "continue until commit
        and head agree")."""
        b = make_bpu_v2(hist_depth=16)
        live = self.alloc(b, 5)
        assert rows(b) == 5, "harness premise: five rows live"
        assert b.hist_head(0) == live[0], "harness premise: head is oldest"

        commit(b, live[-1])  # names the NEWEST of five
        for _ in range(len(live) + 4):
            b.sim_tick()

        assert rows(b) == 1, (
            f"the catch-up walk stopped early: {rows(b)} rows still live, but "
            f"every row strictly older than L={live[-1]} must be freed"
        )
        assert (
            b.hist_head(0) == live[-1]
        ), "the walk freed past `L` — the row still under commit must survive"
        assert (
            ckpt_count(b) == 1
        ), "each freed row must release its own cPred checkpoint head"
        perf = b.get_perf()
        assert perf["rel_commit"] == 4, (
            "four rows were strictly older than `L`; the accounting counts "
            "releases, so exactly four must be recorded"
        )
        assert (
            perf["assertion_a_violation"] == 0
        ), "a younger-row commit is the walk's TRIGGER, not a violation"
        assert (
            b.release_accounting_residual(0) == 0
        ), "I4 accounting must stay balanced across a catch-up walk"

    # --- (ii) the bound, and re-entrancy from the retained L ---------------

    def test_the_walk_is_bounded_per_cycle_and_resumes_from_the_retained_latch(
        self,
    ):
        """Ruling 4 — the re-entrancy proof.

        `max_releases_per_cycle` is ONE, so a backlog of five rows cannot be
        drained in one cycle (an unbounded drain is rejected as not
        RTL-translatable).  What makes the bound survivable is that the walk is
        DRIVEN BY THE RETAINED LATCH, not by a fresh commit event: ONE commit
        is issued below, five rows are reclaimed, and the cycles after the
        first carry NO commit event at all.
        """
        b = make_bpu_v2(hist_depth=16)
        live = self.alloc(b, 6)
        assert rows(b) == 6
        backlog = len(live) - 1  # five rows are strictly older than `L`

        commit(b, live[-1])  # THE ONLY COMMIT EVENT IN THIS TEST
        b.sim_tick()
        sizes = [rows(b)]
        for _ in range(2):
            b.sim_tick()
            sizes.append(rows(b))

        drops = [sizes[i] - sizes[i + 1] for i in range(len(sizes) - 1)]
        assert max(drops) <= 1, (
            f"the walk freed {max(drops)} rows in one cycle: the per-cycle "
            "bound is `max_releases_per_cycle` = 1"
        )
        assert min(drops) >= 0, "the arena grew — a row was re-allocated"
        assert sizes[0] > sizes[-1], (
            "no progress across cycles that carried no commit event: the walk "
            "is not resumable from the retained latch"
        )

        for _ in range(backlog + 4):
            b.sim_tick()
        assert rows(b) == 1, (
            f"the resumable walk did not retire the whole backlog "
            f"({rows(b)} rows live, {backlog} were older than L)"
        )
        assert b.hist_head(0) == live[-1]
        perf = b.get_perf()
        assert (
            perf["rel_commit"] == backlog
        ), "ONE commit event must still account for every row the walk freed"
        assert b.release_accounting_residual(0) == 0

    # --- ruling 2's exclusivity: the squash path must not touch L ----------

    def test_a_squash_never_reads_or_writes_the_latch(self):
        """Ruling 2: "`L` belongs to the commit release path only ... the
        squash release path must never read or write `L`", and "a new commit
        always overrides it".

        The latch is armed by a commit naming `live[2]`, a BULK squash anchored
        at the TAIL (it therefore truncates nothing and cannot strand `L`) runs
        across the walk, and the walk still finishes AT `L`.  A later commit
        then overrides the latch and the walk resumes from the new value.
        """
        b = make_bpu_v2(hist_depth=16)
        live = self.alloc(b, 5)
        commit(b, live[2])
        b.sim_tick()
        assert b.last_commit_bb_idx(0) == live[2]
        squash(b, live[4], 0x4100, 0x9000, True, squash_type=SQUASH_TYPE_BULK)
        for _ in range(len(live) + 4):
            b.sim_tick()
        assert (
            b.last_commit_bb_idx(0) == live[2]
        ), "the squash path read or wrote the commit-release latch"
        assert (
            b.hist_head(0) == live[2]
        ), "the walk did not stop at the retained latch across a squash"
        assert (
            rows(b) == 3
        ), f"expected live[2..4] to survive, got {rows(b)} rows"
        # A NEW commit overrides the latch unconditionally.
        commit(b, live[4])
        b.sim_tick()
        assert b.last_commit_bb_idx(0) == live[4]
        for _ in range(4):
            b.sim_tick()
        assert rows(b) == 1
        assert b.hist_head(0) == live[4]

    # --- (iv) ruling 3: an unreachable L must FAIL, never drain ------------

    def test_an_unreachable_latch_asserts_instead_of_draining_the_list(self):
        """Ruling 3: a valid `L` must be REACHABLE from the head.  Pool slots
        are recycled (F-57), so the magnitude of an index is not an age test and
        `is_reachable` on a reused slot is not validity.  When the latch names
        a row that is NOT on the list, the walk must fail the run rather than
        free its way down a list that no longer contains the row it was told to
        stop at.

        The illegal state is installed directly (the same white-box convention
        `set_counter` uses): a walk that has reached agreement leaves `L` live,
        and the only way to strand it is a squash anchored strictly older than
        `L`, whose own R15 anchor assert would fire first.
        """
        import pytest

        b = make_bpu_v2(hist_depth=16)
        live = self.alloc(b, 2)
        commit(b, live[1])
        for _ in range(4):
            b.sim_tick()
        assert rows(b) == 1
        assert b.last_commit_bb_idx(0) == live[1]

        # A free-list slot is by construction NOT reachable from the head.
        gone = b.hist_free_head()
        assert (
            gone != b._cfg_INVALID
        ), "harness premise: the pool has a free slot"
        assert not b.hist_is_reachable(
            0, gone
        ), "harness premise: a free slot must not be on the live list"
        head_before = b.hist_head(0)
        rel_before = b.get_perf()["rel_commit"]

        # cl_check: the test installs the guarded state directly.
        b._state_last_commit_bb_idx[0] = gone
        b._next_last_commit_bb_idx[0] = gone

        with pytest.raises(AssertionError, match="commit-release latch"):
            b.sim_tick()

        assert (
            b.hist_head(0) == head_before
        ), "the walk freed a row on the way to an unreachable latch"
        assert (
            b.get_perf()["rel_commit"] == rel_before
        ), "the walk accounted a release while `L` was unreachable"

    # --- ruling 6: the cycle-driven forward-progress detector --------------

    def drive_refused(self, b, n):
        """Hold BAC's retry shape: one refused `predict_ft` per cycle."""
        for _ in range(n):
            predict(b, 0x5000, [mk_rec(0, target=0x9000)])
            b.sim_tick()

    def test_the_stall_detector_fires_after_a_bounded_number_of_cycles(self):
        """Ruling 6: a CYCLE-DRIVEN forward-progress assert.  All three existing
        instruments are structurally blind to the `rv64ua-p-lrsc` strand:
        `release_accounting_residual` is an identity, `squash_orphan_residual`
        needs the FTQ flush set to contain the row and is gated on
        `live_n >= depth`, and the F-72.1 orphan assert is sampled only AFTER
        halt — which a deadlock never reaches.  So the state
        `arena saturated AND predict refused AND ROB empty AND no pending
        squash` must fail the run on a CYCLE budget, not on an event."""
        import pytest
        from o3.bpred_unit_v2_cl import FORWARD_PROGRESS_STALL_LIMIT

        b = make_bpu_v2(hist_depth=4)
        _wire_fp_views(b, _StubRob(0), _StubBac(False))
        self.alloc(b, 4)
        assert rows(b) == 4, "harness premise: the arena is saturated"

        ticks = 0
        with pytest.raises(AssertionError, match="forward-progress"):
            while True:
                predict(b, 0x5000, [mk_rec(0, target=0x9000)])
                b.sim_tick()
                ticks += 1
        # `ticks` is the number of COMPLETED cycles, so the cycle that tripped
        # the assert is `ticks + 1`.  The bound is a BUDGET, not an immediate
        # trip: nothing fires while legal transient stalls are still possible,
        # and the deadlocked state still fails the run instead of hanging.
        fired_cycle = ticks + 1
        assert (
            FORWARD_PROGRESS_STALL_LIMIT
            <= fired_cycle
            <= FORWARD_PROGRESS_STALL_LIMIT + 2
        ), (
            f"the detector fired on cycle {fired_cycle}; the budget is "
            f"{FORWARD_PROGRESS_STALL_LIMIT}"
        )

    def test_the_stall_detector_stays_quiet_while_any_conjunct_is_false(self):
        """Non-degeneracy for ruling 6: the SAME saturated-and-refused arena
        must NOT fire while the ROB still holds instructions (the commit supply
        can still drain it), nor while a squash is outstanding, nor while the
        arena has room.  Each of those is a legal transient."""
        from o3.bpred_unit_v2_cl import FORWARD_PROGRESS_STALL_LIMIT

        # ROB non-empty.
        b = make_bpu_v2(hist_depth=4)
        _wire_fp_views(b, _StubRob(7), _StubBac(False))
        self.alloc(b, 4)
        self.drive_refused(b, FORWARD_PROGRESS_STALL_LIMIT + 4)
        assert rows(b) == 4, "a ROB-full stall was misread as a deadlock"

        # A squash is outstanding.
        b2 = make_bpu_v2(hist_depth=4)
        _wire_fp_views(b2, _StubRob(0), _StubBac(True))
        self.alloc(b2, 4)
        self.drive_refused(b2, FORWARD_PROGRESS_STALL_LIMIT + 4)
        assert rows(b2) == 4, "an outstanding squash was misread as a deadlock"

        # Arena not saturated (no refusal is possible either).
        b3 = make_bpu_v2(hist_depth=4)
        _wire_fp_views(b3, _StubRob(0), _StubBac(False))
        self.alloc(b3, 2)
        for _ in range(FORWARD_PROGRESS_STALL_LIMIT + 4):
            b3.sim_tick()
        assert rows(b3) == 2

    def test_the_detector_is_inert_without_attached_views(self):
        """The block-level DUT has no ROB and no BAC: the two control-side
        conjuncts are then UNKNOWN and the detector must stay silent (the same
        "unattached => silent" convention as the F-72.1 squash-pair evaluator).
        Without this, every standalone BPredUnitV2 test that fills the pool
        would abort."""
        from o3.bpred_unit_v2_cl import FORWARD_PROGRESS_STALL_LIMIT

        b = make_bpu_v2(hist_depth=4)
        self.alloc(b, 4)
        self.drive_refused(b, FORWARD_PROGRESS_STALL_LIMIT + 4)
        assert rows(b) == 4


class _StubRob:
    """Minimal settled-view stand-in for the ROB (`_state_count[tid]`)."""

    def __init__(self, count):
        self._state_count = [count]

    def get_inflight_count(self, tid):
        return self._state_count[tid]


class _StubBac:
    """Minimal settled-view stand-in for BAC (`_state_pending_squash[tid]`)."""

    def __init__(self, pending):
        self._state_pending_squash = [None if not pending else object()]

    def get_pending_squash(self, tid):
        return self._state_pending_squash[tid]


def _wire_fp_views(b, rob, bac):
    """Wire the forward-progress detector's query ports to stub views."""
    b.rob_inflight_query.method = rob.get_inflight_count
    b.rob_inflight_query.rdy.method = lambda: True
    b.bac_squash_query.method = bac.get_pending_squash
    b.bac_squash_query.rdy.method = lambda: True


def _wire_sq_ftq(b, ftq):
    """Wire the squash-pair evaluator's query port to a real FTQ."""
    b.sq_flush_query.method = ftq.get_sq_flush.method
    b.sq_flush_query.rdy.method = lambda: True


class TestL4Accounting:
    """L4.9 / §6: `alloc_total == rel_commit + rel_squash` over a long run."""

    def test_allocation_accounting_balances_over_a_long_sequence(self):
        """The I4 leak assert's accounting: every allocation is released
        exactly once, by a commit or by a squash truncation."""
        b = make_bpu_v2(hist_depth=16)
        live = []
        for i in range(12):
            resp = predict(b, 0x4000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            assert resp.valid is True
            assert b.hist_count_entries(0) <= 16, "the hist pool overflowed"
            live.append(resp.bb_idx)
            b.sim_tick()
            # §3.3 REVISED: the event that releases the head is the commit
            # naming a NEWER row, so the OLDEST live row is released by the
            # NEXT allocation's commit -- keep one row in flight behind.
            if i >= 3:
                commit(b, live[-1])  # names the newer row
                live.pop(0)  # ...releases live[0]
                b.sim_tick()
                b.sim_tick()
        # Drain: walk the remaining rows, each commit naming the newest.
        while live:
            commit(b, live[-1])
            live.pop(0)
            b.sim_tick()
            b.sim_tick()
        perf = b.get_perf()
        assert perf["alloc_total"] == 12
        # §3.3 REVISED leaves exactly ONE row live: the newest row has no
        # newer row to name it, so nothing in the commit stream can release
        # it.  That is the design ("a commit naming a newer row proves every
        # OLDER row complete"), not a leak -- so the honest I4 invariant
        # carries the live count, and the live count must be exactly 1.
        assert rows(b) == 1, (
            f"the sequence leaked: {rows(b)} rows live, but the REVISED rule "
            f"can only ever leave the newest one outstanding"
        )
        assert ckpt_count(b) == 1, "the live row's checkpoint is not live"
        assert perf["alloc_total"] == (
            perf["rel_commit"] + perf["rel_squash"] + rows(b)
        ), (
            f"I4 accounting off: alloc={perf['alloc_total']} "
            f"commit={perf['rel_commit']} squash={perf['rel_squash']} "
            f"live={rows(b)}"
        )
        assert perf["release_accounting_mismatch"] == 0

    def test_the_accounting_counter_notices_a_missing_release(self):
        """The §6 assert is a real gate: with rows still live the two sides do
        NOT balance, so a run that leaked cannot report balance."""
        b = make_bpu_v2()
        predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()  # up_process records this tick's alloc
        b.sim_tick()  # up_commit publishes it to the state counters
        perf = b.get_perf()
        assert perf["alloc_total"] == 1
        assert perf["rel_commit"] == 0
        assert (
            perf["alloc_total"] != perf["rel_commit"] + perf["rel_squash"]
        ), "the accounting reported balance while a row is still live"
        # §3.3 REVISED: a commit naming the HEAD (the only live row) releases
        # nothing, so the check stays unbalanced...
        commit(b, b._state_cur_bb_idx[0])
        b.sim_tick()
        b.sim_tick()
        perf2 = b.get_perf()
        assert (
            perf2["rel_commit"] == 0
        ), "a head-naming commit released under the REVISED rule"
        # ...and a commit naming a NEWER row does release it, restoring the
        # balance -- so the check is not vacuous.
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        commit(b, r1.bb_idx)
        b.sim_tick()
        b.sim_tick()
        perf3 = b.get_perf()
        assert perf3["rel_commit"] == 1
        assert perf3["alloc_total"] == (
            perf3["rel_commit"] + perf3["rel_squash"] + rows(b)
        )


# ---------------------------------------------------------------------------
# L5 — squash(type=1): the corrective (§3.4)
# ---------------------------------------------------------------------------


def squash(
    dut,
    bb_idx,
    pc,
    target,
    taken,
    br_type=BranchType.DirectCond,
    inst_size=1,
    tid=0,
    squash_type=SQUASH_TYPE_CORRECTIVE,
    is_call=False,
    is_uncond=False,
):
    """One `squash_req` exactly as BAC issues it (§1.4).

    NOTE the field names are the FROZEN v1 bundle's
    (`interfaces/bpu_squash_ifc.py`); §1.4 restates the same fields.  `bb_idx`
    is `BPU.cur_bb_idx` for BOTH types (R14).
    """
    from o3.interfaces.bpu_squash_ifc import BPUSquashReq

    assert dut.squash_req.rdy(), "a second squash while one is outstanding"
    return dut.squash_req(
        BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=squash_type,
            bpu_squash_bb_idx=bb_idx,
            bpu_squash_tid=tid,
            bpu_squash_pc=pc,
            bpu_squash_target=target,
            bpu_squash_taken=taken,
            bpu_squash_branch_type=int(br_type),
            bpu_squash_is_call=is_call,
            bpu_squash_is_uncond=is_uncond,
            bpu_squash_inst_size=inst_size,
        )
    )


class TestL5CorrectiveTrain:
    """§3.4-1: train Z at `R.ckpt.ghr` — NEVER the live register."""

    def test_the_resolve_trains_at_the_rows_ckpt_image_not_the_live_ghr(
        self,
    ):
        """ADR-0048 / the H0 reader rule (§0): by the time Z resolves, the live
        register has advanced past Z's BB, so the training image MUST come from
        the retained row's checkpoint -- and training is now the RESOLVE event's
        (§3.8), not the corrective's. The test makes the two images DIFFER so a
        live-register read is caught."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        h0 = 0b101
        b.cpred._state_ghr[0] = h0
        b.cpred._next_ghr[0] = h0
        # BB_n: one leading cond (NT) then a taken terminal -> pushes 0,1.
        set_counter(b, key_at(0x1000, 4), h0, 3)
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4, target=0x9000)])
        b.sim_tick()
        b.sim_tick()
        b.sim_tick()
        live = b.cpred._state_ghr[0]
        assert live == 0b10101, f"BB_n's pushes did not land: {live:#b}"
        assert ckpt_ghr_of(b, r_n.bb_idx) == h0, "the row's H0 must be h0"

        z_pc = 0x1000  # the leading member: ft_off 0, k_cnt = 0
        z_key = last2byte_key(z_pc, 1)
        # The two images must index differently, or the test proves nothing.
        idx_h0 = index_of(b, z_key, h0)
        idx_live = index_of(b, z_key, live)
        # Clear any prior counter opinion so the delta is unambiguous.
        b.cpred._state_counters[idx_h0] = 0
        b.cpred._state_counters[idx_live] = 0
        assert (
            idx_h0 != idx_live
        ), "the test needs the two images to index differently"
        before_h0 = b.cpred._state_counters[idx_h0]
        before_live = b.cpred._state_counters[idx_live]

        # ADR-0048 R2: the resolve is the only counter writer, so it -- not the
        # corrective -- is what must read the row's H0. Drive the resolve, then
        # the corrective it rides alongside in the real chain.
        from o3.interfaces.backward_ctrl_ifc import BranchResolve

        b.resolve_req(
            BranchResolve(
                bc_resolve_valid=True,
                bc_resolve_bb_idx=r_n.bb_idx,
                bc_resolve_pc=z_pc,
                bc_resolve_inst_size=1,
                bc_resolve_taken=True,
                bc_resolve_target=0x9000,
                # The class gate (A2) refuses to train a non-conditional, and
                # NoBranch is the field's default -- so it must be stated.
                bc_resolve_branch_type=int(BranchType.DirectCond),
                bc_resolve_mispredict=True,
            )
        )
        squash(b, r_n.bb_idx, z_pc, 0x9000, True)
        b.sim_tick()  # up_process: resolve drains, then the corrective
        b.sim_tick()  # up_gshare commits _next_counters -> _state_counters
        b.sim_tick()
        after_h0 = b.cpred._state_counters[idx_h0]
        after_live = b.cpred._state_counters[idx_live]
        assert after_h0 == min(before_h0 + 1, 3), (
            "the counter at the ROW's H0 image was not trained (the corrective "
            "read the live register instead)"
        )
        assert after_live == before_live, (
            "the counter at the LIVE image moved: the corrective read the "
            "live register, violating the H0 reader rule"
        )


class TestL5Kcnt:
    """§3.4-2: `k_cnt` DERIVED from the row bitmap (no field anywhere)."""

    def test_k_cnt_is_the_prefix_popcount_of_the_row_bitmap(self):
        """L5.2: Z behind k leading members => `k_cnt == k`, uniform for a
        leading member, an interior BTB-miss branch and the terminal."""
        # (bitmap, ft_off) -> expected k_cnt.  k = popcount(bitmap[0:ft_off]),
        # i.e. the number of MEMBERS whose slot is below Z's slot -- §3.4-2's
        # formula, applied uniformly whether Z is a leading member, an interior
        # BTB-miss branch (one that has no bit of its own) or the terminal.
        cases = [
            (0b0000, 0, 0),  # Z is the only member
            (0b0001, 1, 1),  # one leading member
            (0b0011, 2, 2),
            (0b0101, 3, 2),
            (0b0010, 1, 0),  # the only member is ABOVE Z
            (0b0110, 2, 1),  # interior BTB-miss: 1 below
            (0b0101, 4, 2),  # terminal, 2 below
        ]
        b = make_bpu_v2()
        for bmap, ft_off, expect in cases:
            row = ANBRow(ft_wbase=0x1000, ft_bitmap=bmap)
            assert (
                b.kcnt_of(row, start_from_key(0x1000 + 2 * ft_off, 1), 1)
                == expect
            ), f"bitmap={bmap:#06b} ft_off={ft_off}: want k_cnt={expect}"

    def test_g_prime_is_h0_shifted_by_k_plus_one_or_the_taken_bit(self):
        """L5.3 / §3.4-2: `g' = (R.ckpt.ghr << (k_cnt + 1)) | taken`, for
        k in {0, 1, 2, 16} — the literal spec formula, verified as arithmetic.
        """
        b = make_bpu_v2(ghr_width=20, num_counters=256)
        h0 = 0b1011
        for k in (0, 1, 2, 16):
            for taken in (0, 1):
                # A bitmap with k leading members below Z's slot.
                bmap = (1 << k) - 1
                row = ANBRow(ft_wbase=0x1000, ft_bitmap=bmap)
                got = b.gprime_of(row, h0, k, taken)
                want = ((h0 << (k + 1)) | taken) & ((1 << 20) - 1)
                assert (
                    got == want
                ), f"k={k} taken={taken}: got {got:#b}, want {want:#b}"

    def test_the_window_guard_forces_k_cnt_to_zero(self):
        """L5.4 / I-D: `align_down(Z.pc) != R.ft_wbase => k_cnt = 0` — the
        branch's BB has no members in its window, so its pushed bits live in
        another row."""
        b = make_bpu_v2()
        row = ANBRow(ft_wbase=0x1000, ft_bitmap=0xFFFF)
        # Same window: the popcount applies.
        assert b.kcnt_of(row, start_from_key(0x1000 + 2 * 3, 1), 1) == 3
        # A DIFFERENT window: the guard forces 0, not 0xFFFF's popcount.
        assert (
            b.kcnt_of(row, start_from_key(0x1020 + 2 * 3, 1), 1) == 0
        ), "the window guard did not fire (k_cnt = a foreign row's popcount)"

    def test_a_corrective_uses_the_derived_k_cnt_for_g_prime(self):
        """L5.2/L5.3 end-to-end: with k leading members below Z's slot, the
        register AFTER the corrective is `(H0 << (k+1)) | taken` — asserted
        against the spec formula, not the DUT's own helper."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        h0 = 0b101
        b.cpred._state_ghr[0] = h0
        b.cpred._next_ghr[0] = h0
        # A three-member all-NT set: slots 0, 2, 4.  A branch at slot 2 has
        # exactly one member (slot 0) below it.
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(2), mk_rec(4)])
        b.sim_tick()
        b.sim_tick()
        row = row_of(b, r_n.bb_idx)
        assert row.ft_bitmap == 0b10101
        assert row.ckpt_idx >= 0

        # Z = the member at slot 2.  ONE member (slot 0) is below it, so
        # k_cnt = 1 and the spec formula gives g' = (H0 << 2) | taken.
        assert (
            b.kcnt_of(row, start_from_key(0x1000 + 2 * 2, 1), 1) == 1
        ), "the row bitmap did not give k_cnt = 1 for the slot-2 branch"
        # `h0` is 0b101 = 5, so a k_cnt=1 shift with taken=1 is 5<<2|1 = 21.
        want = ((h0 << 2) | 1) & 0xFF
        # The same slot-2 record, named the way a corrective really names it:
        # a START, with the size whose key lands at slot 2.
        squash(b, r_n.bb_idx, start_from_key(0x1000 + 2 * 2, 1), 0x9000, True)
        b.sim_tick()  # up_process: set_ghr -> _next_ghr; squash_to truncates
        b.sim_tick()  # up_gshare commits _next_ghr -> _state_ghr
        b.sim_tick()
        assert b.cpred._state_ghr[0] == want, (
            f"g' for k_cnt=1 must be (H0 << 2) | taken = {want:#b}; "
            f"got {b.cpred._state_ghr[0]:#b}"
        )
        assert (
            b.get_perf()["k_cnt_nonzero"] == 1
        ), "the k_cnt_nonzero pulse must fire for a folding corrective"


class TestL5TruncationAndAnb:
    """§3.4-3/4/5: `g'` survives the same-pass truncation; ANB re-armed."""

    def test_g_prime_survives_the_same_pass_squash_to(self):
        """L5.5 / F-6 integration: `squash_to` is TRUNCATION-ONLY, so the `g'`
        set by `set_ghr_req` in the same pass is not clobbered by it.  The
        counter-test is the ordering: the register after the cycle is `g'`,
        not the anchor's stored image."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        h0 = 0b101
        b.cpred._state_ghr[0] = h0
        b.cpred._next_ghr[0] = h0
        set_counter(b, key_at(0x1000, 4), h0, 3)
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(2)])
        b.sim_tick()
        b.sim_tick()
        assert (
            ckpt_ghr_of(b, r_n.bb_idx) == h0
        ), "the anchor's stored image is h0, so a restore would give h0"

        # Z = the terminal at slot 2 (k_cnt = 1, taken=0).
        # Z is the slot-2 record. ADR-0051: a corrective names a START, so a
        # 2-byte branch at 0x1004 keys at 0x1004 = slot 2, the bit the row marks.
        squash(b, r_n.bb_idx, 0x1004, 0x0, False, inst_size=0)
        b.sim_tick()
        b.sim_tick()
        want = (h0 << 2) | 0
        assert b.cpred._state_ghr[0] == want, (
            f"g' was clobbered by the same-pass squash_to: got "
            f"{b.cpred._state_ghr[0]:#b}, want {want:#b}"
        )

    def test_the_corrective_re_arms_anb(self):
        """§3.4-4: ANB ← 1 so the next `predict_ft` entry allocates the
        redirected BB's row."""
        b = make_bpu_v2()
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        # Drain the ANB the ending FT armed so "re-armed" is unambiguous.
        predict(b, 0x1004, [])
        b.sim_tick()
        b.sim_tick()
        assert b._state_ANB[0] == 0, "the branch-less FT did not consume ANB"

        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        b.sim_tick()
        b.sim_tick()
        assert b._state_ANB[0] == 1, "the corrective did not re-arm ANB"

    def test_younger_rows_and_checkpoints_are_truncated(self):
        """§3.4-5: rows/ckpts strictly younger than the anchor are truncated —
        including a poisoned successor row an ending FT already allocated."""
        b = make_bpu_v2(hist_depth=16)
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        r_n1 = predict(b, 0x2000, [mk_rec(0)])  # the poisoned successor
        b.sim_tick()
        r_n2 = predict(b, 0x3000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 3
        assert ckpt_count(b) == 3

        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        b.sim_tick()
        b.sim_tick()
        assert (
            rows(b) == 1
        ), f"the truncation kept {rows(b)} rows; the anchor alone must remain"
        assert dut_head_row_is(b, r_n.bb_idx)
        for _ in range(4):
            b.sim_tick()
        # The truncation of the successor rows is a squash release (counted
        # per squash call, not per row: the SM frees the chain in O(1)).
        perf = b.get_perf()
        assert perf["rel_squash"] >= 1, (
            "the corrective's truncation of the successor rows was not "
            "counted as a release"
        )
        assert perf["alloc_total"] == 3
        assert perf["alloc_total"] == (
            perf["rel_commit"] + perf["rel_squash"] + 1
        ), (
            f"only the retained anchor may remain outstanding after the "
            f"squash: alloc={perf['alloc_total']} commit={perf['rel_commit']} "
            f"squash={perf['rel_squash']}"
        )

    def test_the_retained_row_is_the_anchor_and_its_image_is_intact(self):
        """R (the retained row) is NOT released by the corrective: it frees at
        Z's marked retire commit (§3.3 ②).  Its bitmap and H0 therefore survive
        the truncation — that is what makes the pre-Z members trainable
        afterwards at BB_n's image (F-16)."""
        b = make_bpu_v2(ghr_width=8)
        b.cpred._state_ghr[0] = 0b101
        b.cpred._next_ghr[0] = 0b101
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4)])
        b.sim_tick()
        b.sim_tick()
        bitmap_before = bitmap_of(b, r_n.bb_idx)
        wbase_before = wbase_of(b, r_n.bb_idx)
        ghr_before = ckpt_ghr_of(b, r_n.bb_idx)

        squash(b, r_n.bb_idx, 0x1004, 0x0, True, inst_size=0)
        for _ in range(4):
            b.sim_tick()
        assert rows(b) == 1, "the corrective released the anchor row"
        assert bitmap_of(b, r_n.bb_idx) == bitmap_before
        assert wbase_of(b, r_n.bb_idx) == wbase_before
        # F-2 FIXED: R's own checkpoint must SURVIVE the corrective.  The
        # anchor holds the H0 the train just read (I1 / the H0 reader rule),
        # and §3.3's marked commit owns R's release (R2's mark (2)).
        #
        # Two defects were fixed together, and both are needed:
        #   1. the BPU never issued `cpred.chkpt.squash_to(R.ckpt)` at §3.4-5,
        #      so strictly-younger checkpoints were NEVER released on the
        #      corrective path (a ckpt-pool leak); it does now.
        #   2. the corrective `train_req` issued `chkpt_release_head`, which
        #      frees the list HEAD -- after that truncation, R itself.  It is
        # ADR-0048: a train releases NOTHING; release belongs to the COMMIT
        #      arm, where the row is genuinely retiring.
        assert ckpt_ghr_of(b, r_n.bb_idx) is not None, (
            "R's H0 checkpoint was freed by the corrective: the anchor must "
            "survive until its own marked commit (F-2)"
        )


def dut_ckpt_alive(dut, ckpt_idx):
    return dut.cpred_chkpt_ghr(0, ckpt_idx) is not None


def dut_head_row_is(dut, bb_idx):
    return dut.hist_head(0) == bb_idx


class TestL5ReachabilityAssert:
    """R15 / §2.2: an in-range-but-unreleased anchor FAILS rather than no-ops."""

    def test_an_unreachable_in_range_anchor_asserts(self):
        """L5.8: the BPU asserts `hist.is_reachable` BEFORE `squash_to`, so an
        out-of-list-but-in-range anchor (an already-released row idx) is a
        LOUD failure, not the StorageManager's tolerant no-op.  There is no
        back-compat shim and no silent fallback anywhere in v2."""
        import pytest

        b = make_bpu_v2(hist_depth=16)
        r0 = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        # Release r0 so its slot is in range but no longer in the list.
        # §3.3 REVISED: the releasing event names a NEWER row than the head.
        r1 = predict(b, 0x2000, [mk_rec(0)])
        b.sim_tick()
        commit(b, r1.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, "the head row r0 was not released"
        assert b.hist_is_reachable(0, r0.bb_idx) is False
        assert (
            b.hist_is_reachable(0, r0.bb_idx) is False
        ), "the fixture needs an in-range-but-unreleased anchor"
        with pytest.raises(AssertionError, match="reachable"):
            squash(b, r0.bb_idx, 0x1000, 0x9000, True)
            b.sim_tick()


class TestOneOwnerBothPoolsSameAnchor:
    """**BAC v2 §0.1 req 1 + user rulings 2026-09-23 (PART 1): BPU
    `_do_squash` owns BOTH pool truncations — `hist_squash_to` AND
    `cpred_squash_to_req` — keyed to the SAME anchor, on EVERY path
    (mispredict AND resteer/bulk); gshare's `_train_req_method` does
    counter write only (its squash-time arm is gone), so no path can
    issue two squashes of the same chkpt index in one tick
    (`cfg_max_squashes_per_cycle=1` → "squash buffer full").**

    Non-vacuity, both directions:
      (a) a mispredict (type-1) squash truncates BOTH pools at the same
          anchor — RED before this landed: the corrective issued NO
          `cpred_squash_to_req` (the `if not is_corrective` gate);
      (b) a type-0 (resteer/bulk) squash truncates BOTH pools at the same
          anchor — pinned here as the other direction of the rule;
      (c) a tail-row anchor frees ZERO rows — the old defect
          (`BPU.cur_bb_idx` = list tail), pinned as a NEGATIVE CONTROL so
          the anchor sourcing stays load-bearing.
    """

    @staticmethod
    def _wrap(caller):
        """Observe every call through a CallerIfcCL; returns the seen list."""
        seen = []
        orig = caller.method.method

        def wrapper(*a, **k):
            seen.append(a)
            return orig(*a, **k)

        caller.method.method = wrapper
        return seen

    @staticmethod
    def _three_rows(b):
        """Anchor row r0 plus two younger rows; 3 rows / 3 ckpts live."""
        r_n = predict(b, 0x1000, [mk_rec(0)])
        anchor_ckpt = row_of(b, r_n.bb_idx).ckpt_idx
        b.sim_tick()
        predict(b, 0x2000, [mk_rec(0)])
        b.sim_tick()
        predict(b, 0x3000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 3, "fixture must start with 3 live rows"
        assert ckpt_count(b) == 3, "fixture must start with 3 live ckpts"
        return r_n, anchor_ckpt

    def test_the_corrective_truncates_the_ckpt_chain_to_the_anchor(self):
        """Effect pin (kept from the plan-gap era): the corrective's effect
        on the ckpt pool must be a TRUNCATION to the anchor, observable as:
        anchor ckpt alive, younger ckpts gone."""
        b = make_bpu_v2(hist_depth=16)
        r_n, anchor_ckpt = self._three_rows(b)

        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        b.sim_tick()
        b.sim_tick()
        assert (
            dut_ckpt_alive(b, anchor_ckpt) is True
        ), "the corrective released the ANCHOR's checkpoint"
        assert ckpt_count(b) == 1, (
            f"the younger checkpoints were not truncated: "
            f"{ckpt_count(b)} ckpts live, the anchor alone must remain"
        )

    def test_a_mispredict_squash_truncates_both_pools_at_the_same_anchor(
        self,
    ):
        """(a) NON-VACUITY, corrective direction — §0.1 req 1: ONE owner
        (`_do_squash`), BOTH pools, SAME anchor, no path gate.

        RED before PART 1: `cpred_seen == []` — the `if not is_corrective`
        gate meant the corrective's ckpt truncation came only from gshare's
        train-arm side effect, not from a BPU issue of the §1.6.2 port."""
        b = make_bpu_v2(hist_depth=16)
        hist_seen = self._wrap(b.hist_squash_to)
        cpred_seen = self._wrap(b.cpred_squash_to_req)
        r_n, anchor_ckpt = self._three_rows(b)

        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)  # mispredict → type 1
        b.sim_tick()
        b.sim_tick()

        assert (
            0,
            r_n.bb_idx,
        ) in hist_seen, (
            "the BPU never issued hist_squash_to for the corrective"
        )
        assert [req.ckpt_idx for (req,) in cpred_seen] == [anchor_ckpt], (
            "mispredict (type 1) must truncate the ckpt pool through "
            "`cpred_squash_to_req` at the SAME anchor row's ckpt "
            f"({anchor_ckpt}) — BAC §0.1 req 1 / user ruling: the "
            f"`if not is_corrective` gate must be gone; "
            f"seen={[req.ckpt_idx for (req,) in cpred_seen]}"
        )
        # ...and both effects: anchor survives in BOTH pools, younger gone.
        assert rows(b) == 1, "hist pool: the two younger rows must be freed"
        assert (
            ckpt_count(b) == 1
        ), "ckpt pool: the two younger ckpts must be freed in lockstep"
        assert dut_ckpt_alive(b, anchor_ckpt) is True, (
            "the ANCHOR's ckpt must survive (both pools key to the same "
            "anchor — neither may outlive the other)"
        )

    def test_a_type0_resteer_squash_truncates_both_pools_at_the_same_anchor(
        self,
    ):
        """(b) NON-VACUITY, bulk/resteer direction — §0.1 req 1: the type-0
        path issues the SAME two truncations at the SAME anchor.  (This
        direction already held via the bulk leg; it is pinned so both
        directions of the one-owner rule stay proven.)"""
        b = make_bpu_v2(hist_depth=16)
        hist_seen = self._wrap(b.hist_squash_to)
        cpred_seen = self._wrap(b.cpred_squash_to_req)
        r_n, anchor_ckpt = self._three_rows(b)

        squash(b, r_n.bb_idx, 0x1000, 0, False, squash_type=SQUASH_TYPE_BULK)
        b.sim_tick()
        b.sim_tick()

        assert (
            0,
            r_n.bb_idx,
        ) in hist_seen, (
            "the BPU never issued hist_squash_to for the bulk squash"
        )
        assert [req.ckpt_idx for (req,) in cpred_seen] == [anchor_ckpt], (
            "type-0 (bulk/resteer) must truncate the ckpt pool through "
            f"`cpred_squash_to_req` at the same anchor ckpt ({anchor_ckpt}); "
            f"seen={[req.ckpt_idx for (req,) in cpred_seen]}"
        )
        assert rows(b) == 1, "hist pool: the two younger rows must be freed"
        assert (
            ckpt_count(b) == 1
        ), "ckpt pool: the two younger ckpts must be freed in lockstep"
        assert dut_ckpt_alive(b, anchor_ckpt) is True

    def test_a_tail_anchor_frees_zero_rows(self):
        """(c) NEGATIVE CONTROL — the old defect, pinned: an anchor taken
        from the list TAIL (`BPU.cur_bb_idx`) has no strictly-younger rows,
        so `hist_squash_to` frees ZERO rows and the squash is a no-op on the
        hist pool.  This is exactly why every type-0 source had to move off
        `cur_bb_idx` (PART 2); if this test ever frees a row, the truncation
        semantics themselves changed."""
        b = make_bpu_v2(hist_depth=16)
        cpred_seen = self._wrap(b.cpred_squash_to_req)
        r0 = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0)])
        b.sim_tick()
        r2 = predict(b, 0x3000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 3
        tail = r2.bb_idx  # last allocated == list tail == BPU.cur_bb_idx

        squash(b, tail, 0x3000, 0, False, squash_type=SQUASH_TYPE_BULK)
        b.sim_tick()
        b.sim_tick()

        assert rows(b) == 3, (
            "a TAIL anchor must free ZERO rows (no row is strictly younger "
            f"than the tail {tail}); got {rows(b)} live"
        )
        assert (
            b.get_perf()["rel_squash"] == 0
        ), "a tail-anchor squash must count NO squash releases"
        # The ckpt pool is keyed to the same anchor — equally nothing.
        assert (
            ckpt_count(b) == 3
        ), "a tail anchor must free ZERO ckpts (same anchor, same nothing)"
        assert [req.ckpt_idx for (req,) in cpred_seen] == [
            row_of(b, tail).ckpt_idx
        ], "the port is still issued (it truncates strictly-younger only)"


class TestL5Promotion:
    """R2 / §3.4: Z is promoted to its BB's end, so its OWN commit frees R."""

    def test_zs_own_marked_commit_releases_the_row_it_inherited(self):
        """L5.9 / I4: the corrected branch is promoted to be its BB's end, so
        its own marked retire releases the row it inherited — no head-gate
        beyond `bb_idx == head` is needed, and the row is NOT leaked."""
        b = make_bpu_v2()
        set_counter(b, key_at(0x1000, 4), 0, 3)
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4, target=0x9000)])
        b.sim_tick()
        r_n1 = predict(b, 0x2000, [mk_rec(0)])  # a poisoned successor row
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 2

        squash(b, r_n.bb_idx, 0x1000, 0x9000, False)
        b.sim_tick()
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, "the corrective must NOT release R"
        perf_mid = b.get_perf()
        assert perf_mid["alloc_total"] == 2
        assert perf_mid["rel_squash"] == 1, (
            "the corrective's truncation of the successor row is a release "
            "(the retained anchor R is not)"
        )

        # Z's own retire commit.  Under §3.3 REVISED the release is driven by
        # a commit NAMING A NEWER ROW, and Z's row is the head, so this event
        # names the live head and releases nothing -- the retained anchor R
        # waits for the NEXT BB's commit (or a squash), which is exactly what
        # "R is not released on the corrective" means.  The promotion claim
        # (Z's row is the head after its own commit) still holds.
        head_before = b.hist_head(0)
        commit(b, r_n.bb_idx)
        b.sim_tick()
        b.sim_tick()
        assert (
            b.hist_head(0) == head_before
        ), "Z's own commit (naming the live head) advanced the head"
        assert b.get_perf()["rel_commit"] == 0
        # The successor commit releases R: the newer row names it.
        r_next = predict(b, 0x3000, [mk_rec(0)])
        b.sim_tick()
        commit(b, r_next.bb_idx)
        b.sim_tick()
        b.sim_tick()
        # R is freed; the row the newer commit itself names stays live (it
        # is now the head and has no newer row yet) -- exactly one row live.
        assert rows(b) == 1, "the newer row's commit did not release R"
        assert b.hist_head(0) == r_next.bb_idx
        assert ckpt_count(b) == 1
        perf = b.get_perf()
        # 3 allocations: R (row n), the poisoned successor (truncated by the
        # corrective), and the successor row this final commit names.
        assert perf["alloc_total"] == 3
        assert perf["rel_commit"] == 1
        assert perf["rel_squash"] == 1
        assert perf["alloc_total"] == (
            perf["rel_commit"] + perf["rel_squash"] + rows(b)
        ), (
            f"I4 accounting off: alloc={perf['alloc_total']} "
            f"commit={perf['rel_commit']} squash={perf['rel_squash']} "
            f"live={rows(b)} "
            "(the corrective's truncation of a successor row is itself a "
            "release; R waits for a commit naming a NEWER row)"
        )


class TestL5Backpressure:
    """R9 / §1.4: a squash under `rdy()=False` is RETRIED, never dropped."""

    def test_rdy_is_false_while_a_squash_is_outstanding(self):
        """The one-outstanding rule: the port is not ready again until the
        buffered squash has been processed."""
        b = make_bpu_v2()
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        assert b.squash_req.rdy() is True
        squash(b, r_n.bb_idx, 0x1000, 0x9000, True)
        assert (
            b.squash_req.rdy() is False
        ), "the port advertised ready while a squash is outstanding"
        b.sim_tick()
        assert b.squash_req.rdy() is True

    def test_a_second_squash_does_not_displace_the_first(self):
        """L5.10: the oldest squash wins.  A second squash arriving while the
        first is outstanding must not override it — the corrective's register
        write uses its own H0 and cannot be reconstructed later, so dropping
        the older one is a bug, not a policy (§1.4)."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        h0 = 0b101
        b.cpred._state_ghr[0] = h0
        b.cpred._next_ghr[0] = h0
        r_n = predict(b, 0x1000, [mk_rec(0), mk_rec(4)])
        b.sim_tick()
        b.sim_tick()

        # The first (older) corrective: Z at slot 0, k=0, taken -> g' = h0<<1|1
        # Z is the slot-0 record: 2-byte, so its key IS its start (ADR-0051).
        squash(b, r_n.bb_idx, 0x1000, 0x9000, True, inst_size=0)
        # A younger bulk squash for the same tid, same cycle: it must MERGE.
        b.squash_req(
            __import__(
                "o3.interfaces.bpu_squash_ifc", fromlist=["BPUSquashReq"]
            ).BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=SQUASH_TYPE_BULK,
                bpu_squash_bb_idx=0,
                bpu_squash_tid=0,
            )
        )
        b.sim_tick()
        b.sim_tick()
        b.sim_tick()
        assert (
            b.cpred._state_ghr[0] == (h0 << 1) | 1
        ), "the younger bulk squash displaced the older corrective's g'"


class TestL5BulkSquash:
    """§1.4 type 0: truncate + redirect, no corrective train, no GHR write."""

    def test_a_type_zero_squash_truncates_without_training_or_writing_ghr(
        self,
    ):
        """L5.11: a bulk squash truncates strictly younger and writes no
        register and no counter."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        r_n1 = predict(b, 0x2000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 2
        ghr_before = b.cpred._state_ghr[0]
        counters_before = counters_snapshot(b)

        squash(
            b, r_n.bb_idx, 0x1000, 0x9000, False, squash_type=SQUASH_TYPE_BULK
        )
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1, "the bulk squash did not truncate younger rows"
        assert (
            b.cpred._state_ghr[0] == ghr_before
        ), "a type-0 squash wrote the GHR"
        assert (
            counters_snapshot(b) == counters_before
        ), "a type-0 squash trained a counter"
        assert (
            b._state_ANB[0] == 1
        ), "the bulk squash must still re-arm ANB (§3.4-4 applies to both)"

    def test_a_type_zero_squash_never_trains_even_when_taken(self):
        """The corrective train is gated on the TYPE, not on the payload: a
        type-0 request carrying `taken=1` still trains nothing (§3.4-1 applies
        to the corrective only)."""
        b = make_bpu_v2(ghr_width=8, num_counters=256)
        r_n = predict(b, 0x1000, [mk_rec(0)])
        b.sim_tick()
        b.sim_tick()
        counters_before = counters_snapshot(b)
        squash(
            b, r_n.bb_idx, 0x1000, 0x9000, True, squash_type=SQUASH_TYPE_BULK
        )
        b.sim_tick()
        b.sim_tick()
        assert (
            counters_snapshot(b) == counters_before
        ), "a type-0 squash trained a counter (type gate missing)"


# ---------------------------------------------------------------------------
# I4 — the LIVE-TERM accounting assertion (§6 / §1.5, revived 2026-09-22)
# ---------------------------------------------------------------------------


def quiesce(b, limit=16):
    """Advance to the first pass in which the model is QUIESCENT.

    The I4 residual is a function of settled state, so it may only be read
    when every buffered effect has landed: the BPU's counters come from its
    last `up_commit`, and the StorageManager's head advances by ITS own
    `up_commit`, one edge behind the BPU's buffered release.  Reading at a
    fixed tick count instead would sample the legitimate one-pass skew in
    which the released head has not landed yet and report a false leak --
    measured, deterministic, and the reason this helper exists rather than a
    bare `sim_tick()` pair.
    """
    h = b.hist_buf
    for _ in range(limit):
        idle = (
            h._pending_pa_count == 0
            and h._pending_pb_count == 0
            and h._pending_pr_count == 0
            and h._pending_ps_count == 0
            and b._pending_update[0] is None
            and b._pending_predict[0] is None
            and b._pending_squash[0] is None
            # 2026-09-25 (plan-set §P2 ruling 4): the commit release is now a
            # walk that issues a FRESH `release_head` on every pass in which the
            # retained latch still disagrees with the head, so an EMPTY pending
            # buffer does not imply "no release is coming".  Wait until the
            # release counter and the chain head have both been published by
            # their `@update_ff` (i.e. the walk has landed) instead.
            and b._next_rel_commit == b._state_rel_commit
            and h._next_head[0] == h._state_head[0]
        )
        b.sim_tick()
        if idle:
            return
    raise AssertionError("the model did not quiesce within the limit")


class TestI4ReleaseAccountingAssert:
    """§6 / §1.5: the revived I4 leak assert.

        alloc_total == rel_commit + rel_squash + live_rows(tid)

    `release_accounting_mismatch` was a DEAD instrument (F-71): written
    `= 0` at every `_do_update` and never evaluated, so the documented I4
    invariant could not fire and a 32-row leak went unreported on
    `rv64ui-p-sw`.  The old form also omitted the live term, which is why it
    could never be right: §3.3's REVISED `!=` release rule legitimately
    leaves the NEWEST row outstanding.

    It is a SHOULD-NEVER-FIRE value, so a non-zero value FAILS THE RUN --
    `assert_release_accounting()`, reached from the testbench at the end of
    every ELF, per the project's standing no-fallback rule.  `python -O` is
    not used in this suite.
    """

    def test_the_live_term_balances_at_every_settled_pass(self):
        """The I4 sum holds WITH the live term, at every settled pass of a
        long alloc/commit sequence -- the honest form of the invariant, and
        the one the dead counter could not express."""
        b = make_bpu_v2(hist_depth=16)
        live = []
        checks = 0
        for i in range(16):
            resp = predict(b, 0x4000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            assert resp.valid is True
            live.append(resp.bb_idx)
            quiesce(b)
            perf = b.get_perf()
            assert perf["release_accounting_mismatch"] == 0
            assert perf["alloc_total"] == (
                perf["rel_commit"] + perf["rel_squash"] + rows(b)
            ), (
                f"pass {checks}: alloc={perf['alloc_total']} "
                f"commit={perf['rel_commit']} squash={perf['rel_squash']} "
                f"live={rows(b)}"
            )
            checks += 1
            if i >= 3:
                commit(b, live[-1])
                live.pop(0)
                quiesce(b)
                perf = b.get_perf()
                assert perf["release_accounting_mismatch"] == 0
                assert perf["alloc_total"] == (
                    perf["rel_commit"] + perf["rel_squash"] + rows(b)
                )
                checks += 1
        assert checks >= 24, "the sweep must observe many settled passes"
        # §3.3 REVISED leaves the NEWEST rows outstanding: a commit can only
        # release rows OLDER than the one it names, so the last few
        # allocations have no later commit to name them.  That is the design,
        # not a leak -- and it is exactly why the live term is mandatory.
        assert rows(b) >= 1, "premise: the sequence ends with rows live"

    def test_the_assertion_fails_the_run_on_a_genuine_leak(self):
        """NON-VACUITY: a genuine leak FAILS THE RUN.

        This is the proof the dead instrument (F-71) could not give: it read
        0 unconditionally because nothing evaluated it.  A leak is
        constructed the only way the model allows -- a release with no
        matching release event.  The release bypasses the BPU entirely (the
        StorageManager's own callee method), so `rel_commit`/`rel_squash` are
        untouched while the live count drops; once it has landed, the
        accounting term is non-zero and the assertion raises."""
        import pytest

        b = make_bpu_v2(hist_depth=16)
        for i in range(4):
            predict(b, 0x5000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            quiesce(b)
        assert (
            b.release_accounting_residual(0) == 0
        ), "premise: the sequence balances before the leak"

        b.hist_release_head(0)  # an uncounted release
        quiesce(b)
        residual = b.release_accounting_residual(0)
        assert residual != 0, (
            "exactly one uncounted release left the accounting BALANCED: the "
            "instrument cannot see a leak (F-71)"
        )
        with pytest.raises(AssertionError):
            b.assert_release_accounting(0)

    def test_the_live_term_is_load_bearing(self):
        """The counter MUST include the live term.

        A row that is allocated and still live is NOT a leak.  The
        pre-revival form (`alloc == rel_commit + rel_squash`) would call this
        perfectly correct pass a mismatch -- the arithmetic reason the old
        form could never be zero, not merely the reason it was dead."""
        b = make_bpu_v2(hist_depth=16)
        predict(b, 0x7000, [mk_rec(0, target=0x8000)])
        quiesce(b)
        perf = b.get_perf()
        assert perf["alloc_total"] == 1
        assert perf["rel_commit"] == 0 and perf["rel_squash"] == 0
        assert rows(b) == 1, "premise: the row is live"
        assert (
            perf["alloc_total"] != perf["rel_commit"] + perf["rel_squash"]
        ), "premise: the live-free form IS unbalanced on a correct pass"
        assert perf["alloc_total"] == (
            perf["rel_commit"] + perf["rel_squash"] + rows(b)
        )
        assert (
            perf["release_accounting_mismatch"] == 0
        ), "the revived instrument called a live row a leak"
        assert b.assert_release_accounting(0) == 0

    def test_a_squash_truncation_is_counted_as_a_release(self):
        """The other live-term case: rows freed by a SQUASH are releases too
        (`rel_squash`).  A corrective that truncates younger rows must keep
        the sum balanced -- if the truncation were not counted, the revived
        assert would fire on a correct corrective."""
        b = make_bpu_v2(hist_depth=16)
        idx = []
        for i in range(5):
            resp = predict(b, 0x8000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            idx.append(resp.bb_idx)
            quiesce(b)
        assert rows(b) == 5, "premise: five rows live"
        before = b.get_perf()

        # A corrective anchored at the OLDEST row truncates the four younger
        # ones: four releases, counted in `rel_squash`.
        squash(
            b,
            idx[0],
            0x8000,
            0x9000,
            True,
            br_type=BranchType.DirectCond,
        )
        quiesce(b)
        perf = b.get_perf()
        assert perf["rel_squash"] == before["rel_squash"] + 4, (
            f"the corrective's truncation was not counted as releases: "
            f"{perf['rel_squash']} vs {before['rel_squash']}"
        )
        assert perf["alloc_total"] == (
            perf["rel_commit"] + perf["rel_squash"] + rows(b)
        ), (
            f"I4 accounting off after a counted truncation: "
            f"alloc={perf['alloc_total']} commit={perf['rel_commit']} "
            f"squash={perf['rel_squash']} live={rows(b)}"
        )
        assert perf["release_accounting_mismatch"] == 0
        assert b.assert_release_accounting(0) == 0

    def test_the_A_and_I1_counters_are_enforced_not_merely_exported(self):
        """**The F-71 class, for the OTHER two §1.5 should-never-fire values.**

        §1.5 says of `i1_violation` / `release_accounting_mismatch` (and §3.3
        of assertion A): *"should-never-fire assert counters — a non-zero
        value fails the run"*.  Both were exported and never enforced, which
        is the same defect as the dead I4 register.  `assert_should_never_fire`
        is the one enforcement point, and this test proves each of its three
        conjuncts is REACHABLE (non-vacuous) — a gate that cannot fire is not
        a gate.

        The A conjunct is constructed exactly as `TestAssertionA` does: a
        LATE commit for a row the release rule has already freed.  The I1
        conjunct is constructed by taking the anchor row's checkpoint away
        before a corrective resolves on it, which is precisely the situation
        §3.4-1 falls back from.
        """
        import pytest

        # (1) assertion A reaches the gate.
        b = make_bpu_v2(hist_depth=16)
        r0 = predict(b, 0x4000, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        r1 = predict(b, 0x4040, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        commit(b, r1.bb_idx)  # releases r0
        b.sim_tick()
        b.sim_tick()
        commit(b, r0.bb_idx)  # a late commit for the freed row
        b.sim_tick()
        b.sim_tick()
        assert (
            b.get_perf()["assertion_a_violation"] == 1
        ), "harness premise: the constructed A violation was not counted"
        with pytest.raises(AssertionError):
            b.assert_should_never_fire(0)

    def test_the_i1_conjunct_of_the_gate_is_reachable(self):
        """The I1 conjunct, constructed: a corrective whose anchor row has
        lost its checkpoint trains from the live GHR (the §3.4-1 fallback) and
        records `i1_violation`.  `assert_should_never_fire` must reject it."""
        import pytest

        b = make_bpu_v2(hist_depth=16, cpred_type="gshare")
        r0 = predict(b, 0x4000, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        b.sim_tick()
        assert (
            b.get_perf()["i1_violation"] == 0
        ), "premise: no I1 violation yet"
        # Take the anchor row's checkpoint out from under it, then resolve a
        # corrective on that anchor.  The row is still live (the release rule
        # has not freed it) but its ckpt image is gone -- exactly the situation
        # §3.4-1's H0-reader rule falls back from.  The ckpt SM is released
        # through its public callee interface, so the effect lands the way a
        # real release would.
        row = b.hist_get_by_index(r0.bb_idx)
        assert (
            row.ckpt_idx is not None and row.ckpt_idx >= 0
        ), f"harness premise: the row has a checkpoint ({row['ckpt_idx']})"
        assert (
            b.cpred_chkpt_ghr(0, row.ckpt_idx) is not None
        ), "harness premise: the checkpoint image is live before the release"
        b.cpred.chkpt_release_head(0)
        b.sim_tick()
        b.sim_tick()
        assert (
            b.cpred_chkpt_ghr(0, row.ckpt_idx) is None
        ), "harness premise: the checkpoint image is gone"
        squash(
            b,
            r0.bb_idx,
            0x4000,
            0x9000,
            True,
            br_type=BranchType.DirectCond,
        )
        b.sim_tick()
        b.sim_tick()
        assert b.get_perf()["i1_violation"] == 1, (
            f"harness premise: the constructed I1 fallback was not recorded "
            f"(row ckpt={row['ckpt_idx']})"
        )
        with pytest.raises(AssertionError):
            b.assert_should_never_fire(0)

    def test_k_cnt_nonzero_is_a_pulse_not_an_invariant(self):
        """§7 acceptance / F-14: `k_cnt_nonzero` proves the FOLDING path ran.

        It is a liveness pulse, NOT a should-never-fire value, so the gate
        must NOT reject a run in which it is non-zero — that is the whole
        point of the pulse."""
        b = make_bpu_v2(hist_depth=16)
        for i in range(3):
            predict(b, 0xB000 + 0x40 * i, [mk_rec(0, target=0xC000)])
            quiesce(b)
        assert (
            b.assert_should_never_fire(0) == 0
        ), "the gate rejected a balanced run"
        # No folding corrective has run here, so the pulse is 0 -- and it
        # must not be asserted on in either direction.
        assert b.get_perf()["k_cnt_nonzero"] == 0

    def test_the_exported_counter_is_the_asserted_expression(self):
        """The §1.5 export and the §6 assertion are the SAME expression.

        Pins the F-71 defect directly: a register written `= 0` and never
        evaluated made the export meaningless.  Here the exported value must
        track a constructed mismatch, so the report cannot disagree with the
        gate."""
        b = make_bpu_v2(hist_depth=16)
        for i in range(3):
            predict(b, 0x9000 + 0x40 * i, [mk_rec(0, target=0xA000)])
            quiesce(b)
        assert b.get_perf()["release_accounting_mismatch"] == 0

        b.hist_release_head(0)
        quiesce(b)
        assert (
            b.get_perf()["release_accounting_mismatch"] != 0
        ), "the exported counter is blind to a leak: it is DEAD (F-71)"
        assert b.get_perf()["release_accounting_mismatch"] == (
            b.release_accounting_residual(0)
        )


class TestI1PerPredictCheck:
    """§0 I1 / §1.5 (2026-09-24 "observable, not aspirational"): the counter is
    the PER-PREDICT equality `row.ckpt.ghr != curr_ghr`, evaluated at every
    non-reject `predict_ft` whose BB row is live — NOT an existence probe.

    The existence-only form is exactly what read 0 through the whole §4.6
    stale-drain window (239 stale trains, counter silent), so the non-vacuity
    of the replacement has to be pinned at both ends: the real defect class on
    `rv64ui-v-beq` with the parent edge removed (run out-of-band, see the
    plan-set P2 section), and THIS synthetic unit case, which reaches the
    predicate through the block interface alone.
    """

    def test_a_stale_ckpt_image_at_a_predict_fires_the_counter(self):
        """Drift the register WITHOUT a re-alloc, then predict on the row."""
        import pytest
        from o3.interfaces.bpu_cpred_ifc_v2 import CPredUpdateHistReqV2

        def settle(dut):
            """`quiesce` watches the BPU/hist pendings only; the GHR commit is
            cPred's own `@update_ff`, one edge behind its `up_process`, so the
            pushed bit needs a tick or two more before `curr_ghr` shows it."""
            quiesce(dut)
            dut.sim_tick()
            dut.sim_tick()

        b = make_bpu_v2(hist_depth=16, cpred_type="gshare")
        # BB0 opens on the reset ANB: the entry alloc stores the live GHR as
        # this BB's H0 image (§3.1 entry / §0).  `count == 0` writes no bitmap
        # and leaves ANB cleared, so the row STAYS the current BB's row.
        r0 = predict(b, 0x4000, [])
        settle(b)
        assert b.get_perf()["i1_violation"] == 0, (
            "premise: the allocation-time predict is the checker's own "
            "trivially-equal case and must not fire"
        )
        h0 = ckpt_ghr_of(b, r0.bb_idx)
        assert h0 == ghr_of(
            b
        ), f"premise: image {h0} and live {ghr_of(b)} agree before the drift"
        assert (
            b._next_ANB[0] == 0
        ), "premise: ANB is clear, no re-alloc pending"

        # Force the register forward with no matching allocation: a push
        # issued straight at cPred, bypassing the `predict_ft` path that would
        # have armed ANB and stored a fresh image.  The row now carries a stale
        # H0 relative to the live register — the §4.6 defect's shape.
        b.cpred.update_hist_req(CPredUpdateHistReqV2(taken_bit=True))
        settle(b)
        assert (
            ghr_of(b) != h0
        ), f"premise: the live register did not move ({ghr_of(b)} vs {h0})"
        assert (
            ckpt_ghr_of(b, r0.bb_idx) == h0
        ), "premise: the row's own image did NOT move with it"
        # Drift ALONE is not a violation: I1 is a statement about predicts.
        assert (
            b.get_perf()["i1_violation"] == 0
        ), "the checker fired on register drift with no predict on the row"

        # The next FT of the SAME BB reuses the row (ANB=0 ⇒ no alloc), so its
        # lookup indexes the live register while the row still names the old
        # image — the two views of §0 I1 disagree, and that is the violation.
        predict(b, 0x4020, [])
        settle(b)
        perf = b.get_perf()
        assert perf["i1_violation"] == 1, (
            f"the per-predict I1 predicate did not record the stale-image "
            f"predict: {perf['i1_violation']}"
        )
        # R15 posture: the export is the gate's own expression.
        with pytest.raises(AssertionError):
            b.assert_should_never_fire(0)

    def test_a_predict_on_an_allocation_free_path_stays_silent(self):
        """The negative control, so the case above is not a tautology.

        Back-to-back BBs each allocate their own row through ANB, so every
        predict compares an image the SAME cycle stored: equal by construction.
        The register DOES advance between them (a push each iteration) — drift
        the checker must not see, because the row and its image move together.
        """
        from o3.interfaces.bpu_cpred_ifc_v2 import CPredUpdateHistReqV2

        def settle(dut):
            quiesce(dut)
            dut.sim_tick()
            dut.sim_tick()

        b = make_bpu_v2(hist_depth=16, cpred_type="gshare")
        for i in range(6):
            # count > 0 ⇒ this FT ends the BB ⇒ ANB armed ⇒ the NEXT predict
            # re-allocates {row + ckpt} with the then-live register.
            predict(b, 0x4000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            settle(b)
            b.cpred.update_hist_req(CPredUpdateHistReqV2(taken_bit=True))
            settle(b)
        perf = b.get_perf()
        assert perf["predicted_ft"] == 6
        assert perf["alloc_total"] == 6
        assert ghr_of(b) != 0, (
            "premise: the register really did advance, so the equal case is "
            "not an artifact of an idle run"
        )
        assert perf["i1_violation"] == 0, (
            f"a correct ANB alloc/predict sequence fired the I1 checker: "
            f"{perf}"
        )
        assert b.assert_should_never_fire(0) == 0


class TestSquashOrphanGate:
    """F-72.1's DETECTOR — the leak check triggered on EVERY squash event.

    A squash has two halves keyed differently: BAC's `_squash` issues BOTH
    `ftq_squash(tid)` (thread-wide FTQ flush — discards EVERY entry) and
    `squash_req` (hist `squash_to(anchor)` — frees rows STRICTLY YOUNGER
    than the anchor only).  Because `anchor = cur_bb_idx` is the newest row,
    the truncation frees ~nothing while the flush discards instructions for
    rows OLDER than the anchor — instructions that can then never commit,
    so no commit-driven release can ever free those rows.  The detector
    pairs the two halves per squash (seq-matched, evaluated the tick after
    both records are settled) and tracks the difference as a PENDING set:

        pending |= {flushed} − {strictly younger} − {anchor}   (per squash)
        pending &= ~{rows any release frees}                   (clear-on-free)

    `assertion_squash_orphan` (`squash_orphan_residual`) = pending rows
    STILL LIVE while the arena is SATURATED (`live == cfg_hist_depth`) —
    the measured onset of the `rv64ui-p-sw` deadlock (`hist_full` latches,
    nothing moves).  Non-zero FAILS THE RUN via `assert_should_never_fire`.

    Measured amendments to the one-shot set (both directions pinned here):
      * PERMANENCE — a flushed-older row released later by the normal `!=`
        rule is transient, not a leak (happens on clean `rv64ui-p-add`).
      * SATURATION — even a permanent strand is absorbable while the arena
        has room; `rv64ui-p-add` halts with 2 such rows and must pass,
        `rv64ui-p-sw` pins the arena at 32/32 and must fail.
    """

    @staticmethod
    def _mk_ftq():
        """A real FTQCL the BPU can read its flush records from."""
        from o3.ftq_cl import FTQCL, FTQCfg


        ftq = FTQCL(cfg=FTQCfg(ftq_entries=16, max_threads=1))
        ftq.apply(DefaultPassGroup())
        ftq.sim_reset()
        return ftq

    @staticmethod
    def _tick(b, ftq, n=1):
        for _ in range(n):
            b.sim_tick()
            ftq.sim_tick()

    @staticmethod
    def _poke_flush(ftq, bits, seq=1):
        """Land a flush record through BOTH shadow and committed image —
        `up_ftq` commits `_next -> _state` at the next edge, so a
        `_state`-only poke is clobbered by the stale shadow (measured)."""
        ftq._next_sq_flush_bits[0] = bits
        ftq._state_sq_flush_bits[0] = bits
        ftq._next_sq_flush_seq[0] = seq
        ftq._state_sq_flush_seq[0] = seq

    def test_the_ftq_records_the_distinct_bb_idx_it_discards_on_a_flush(self):
        """Capture (mechanism step 1): the FTQ flush site records the
        DISTINCT `entry.bb_idx` of every entry it discards, as a settled
        record (`_state_sq_flush_*`) the BPU can read for that tick.

        Three inserts (bb_idx 3, 3, 5), one squash — the record must be the
        DISTINCT set {3, 5}, seq 1."""
        from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq

        ftq = self._mk_ftq()
        for bb in (3, 3, 5):
            assert ftq.insert.rdy(), "harness premise: insert slot free"
            ftq.insert(0, FTQInsertReq(ftq_tid=0, ftq_bb_idx=bb))
            ftq.sim_tick()
            ftq.sim_tick()
        assert ftq._state_ftq_count[0] == 3, "harness premise: 3 entries in"
        ftq.squash(0)
        ftq.sim_tick()
        ftq.sim_tick()
        assert ftq._state_sq_flush_bits[0] == (1 << 3) | (1 << 5), (
            f"the flush record is not the distinct discarded bb_idx set: "
            f"bits={ftq._state_sq_flush_bits[0]:#x}"
        )
        assert (
            ftq._state_sq_flush_seq[0] == 1
        ), "the flush record carries no event sequence for pairing"

    def test_the_gate_fires_when_a_strand_saturates_the_arena(self):
        """NON-VACUITY, firing direction — the `rv64ui-p-sw` defect class.

        hist_depth=2, both rows live (arena SATURATED).  A bulk squash
        anchors at the tail r1 (frees nothing); the paired FTQ flush
        discards entries for r0 (older — the orphan) and r1 (anchor).
        r0 is live, pending, and the arena is full — the residual must be
        non-zero and `assert_should_never_fire` must RAISE."""
        import pytest

        b = make_bpu_v2(hist_depth=2)
        ftq = self._mk_ftq()
        _wire_sq_ftq(b, ftq)
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        self._tick(b, ftq)
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        self._tick(b, ftq)
        assert (
            rows(b) == 2 == b._cfg_hist_depth
        ), "harness premise: arena SATURATED (2/2)"
        squash(b, r1.bb_idx, 0x2000, 0x9000, True)
        # Flush discarded entries for r0 (OLDER — the orphan) and r1
        # (anchor, kept by design).  r1 is the tail: no younger rows.
        self._poke_flush(ftq, (1 << r0.bb_idx) | (1 << r1.bb_idx))
        self._tick(b, ftq, 3)  # pair commits; the evaluator settles it
        assert b.get_perf()["assertion_squash_orphan"] >= 1, (
            "the squash-orphan detector is silent on a saturating strand: "
            f"perf={b.get_perf()}"
        )
        with pytest.raises(AssertionError, match="squash-orphan"):
            b.assert_should_never_fire(0)

    def test_a_strand_with_room_in_the_arena_is_not_yet_fatal(self):
        """The SATURATION clause — the `rv64ui-p-add` condition at unit
        scale.

        Same construction but hist_depth=4: the squash frees the younger r3
        (live drops to 3 < 4, arena HAS ROOM), and the flush discards an
        entry for the older r0 — a real pending strand — yet the residual
        must stay 0: with room in the arena this is absorbable in-flight
        loss, and `rv64ui-p-add` halts with exactly this shape (2 stranded
        rows, live 14/32) and MUST pass."""
        b = make_bpu_v2(hist_depth=4)
        ftq = self._mk_ftq()
        _wire_sq_ftq(b, ftq)
        rows_ = []
        for i in range(4):
            rows_.append(
                predict(b, 0x1000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            )
            self._tick(b, ftq)
        assert rows(b) == 4, "harness premise: 4 live rows"
        r0, r1, r2, r3 = rows_
        # Anchor at r2: strictly-younger r3 is freed by hist_squash_to,
        # live drops to 3 — arena HAS ROOM.
        squash(b, r2.bb_idx, 0x2000, 0x9000, True)
        # Flush discarded entries for r0 (older — a real pending strand),
        # r2 (anchor) and r3 (younger, freed by this squash).
        self._poke_flush(
            ftq, (1 << r0.bb_idx) | (1 << r2.bb_idx) | (1 << r3.bb_idx)
        )
        self._tick(b, ftq, 3)
        assert b._state_sq_orphan_pending[0] & (
            1 << r0.bb_idx
        ), "harness premise: r0 IS tracked as a pending strand"
        assert rows(b) == 3, "harness premise: arena has room (3/4)"
        assert b.get_perf()["assertion_squash_orphan"] == 0, (
            "a strand with room in the arena was counted fatal: "
            f"perf={b.get_perf()}"
        )
        assert (
            b.assert_should_never_fire(0) == 0
        ), "the gate rejected an absorbable (non-saturating) strand"

    def test_the_anchor_and_strictly_younger_rows_are_excluded(self):
        """NON-VACUITY of the EXCLUSIONS (pre-clause, pending-level).

        hist_depth=4, squash anchored at r2: r3 (strictly younger) is freed
        by `hist_squash_to`, r2 is the anchor.  The flush discarded exactly
        those two — the pending set must stay EMPTY (if either exclusion is
        broken, r2 or r3 lands in pending)."""
        b = make_bpu_v2(hist_depth=4)
        ftq = self._mk_ftq()
        _wire_sq_ftq(b, ftq)
        rows_ = []
        for i in range(4):
            rows_.append(
                predict(b, 0x1000 + 0x40 * i, [mk_rec(0, target=0x9000)])
            )
            self._tick(b, ftq)
        r0, r1, r2, r3 = rows_
        squash(b, r2.bb_idx, 0x2000, 0x9000, True)
        # Flush set = {anchor} ∪ {strictly younger} — exactly what this
        # squash is allowed to discard without leaking.
        self._poke_flush(ftq, (1 << r2.bb_idx) | (1 << r3.bb_idx))
        self._tick(b, ftq, 3)
        assert b._state_sq_orphan_pending[0] == 0, (
            "an excluded row (anchor or strictly-younger) entered the "
            f"pending set: {b._state_sq_orphan_pending[0]:#x}"
        )
        assert b.get_perf()["assertion_squash_orphan"] == 0
        assert (
            b.assert_should_never_fire(0) == 0
        ), "the gate rejected a clean squash pairing"
        assert b.get_perf()["assertion_a_violation"] == 0
        assert b.get_perf()["release_accounting_mismatch"] == 0

    def test_a_flushed_row_released_before_the_gate_is_not_an_orphan(self):
        """PERMANENCE — a TRANSIENT flush-older row is not a leak.

        Measured on `rv64ui-p-add`: the `!=` release rule keeps working
        after the flush (only the entries still in the FTQ die; everything
        already past the queue keeps committing and releases those rows
        anyway).  The pending set therefore clears a row the moment ANY
        release frees it, and the gate fails only on rows still pending.

        Constructed SATURATED (hist_depth=2, both rows live) so the
        premise asserts the non-zero residual; then a real `!=` commit
        releases r0 and the pending bit must clear (asserted directly, so
        the clear-path is pinned independently of the saturation clause)."""
        b = make_bpu_v2(hist_depth=2)
        ftq = self._mk_ftq()
        _wire_sq_ftq(b, ftq)
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        self._tick(b, ftq)
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        self._tick(b, ftq)
        assert (
            rows(b) == 2 == b._cfg_hist_depth
        ), "harness premise: arena SATURATED (2/2)"
        squash(b, r1.bb_idx, 0x2000, 0x9000, True)
        self._poke_flush(ftq, (1 << r0.bb_idx) | (1 << r1.bb_idx))
        self._tick(b, ftq, 3)
        assert b.get_perf()["assertion_squash_orphan"] >= 1, (
            "harness premise: the strand is fatal while saturated "
            f"(perf={b.get_perf()})"
        )
        # The normal commit stream releases r0: chain is [r0, r1]
        # (tail anchor freed nothing), so a commit naming r1 (≠ head r0)
        # releases the head through the REAL `!=` path.
        commit(b, r1.bb_idx)
        self._tick(b, ftq, 3)
        assert b._state_sq_orphan_pending[0] == 0, (
            "the released row's pending bit was not cleared: "
            f"{b._state_sq_orphan_pending[0]:#x}"
        )
        assert b.get_perf()["assertion_squash_orphan"] == 0, (
            "a flushed row freed by a later release still counts: "
            f"perf={b.get_perf()}"
        )
        assert (
            b.assert_should_never_fire(0) == 0
        ), "the gate rejected a run whose transient flush was released"


# ---------------------------------------------------------------------------
# 2026-09-23 (F-73 anchor fix, second half): the cPred ckpt chain must move
# with the row chain on a BULK squash (§3.4 step 5, §1.6.2, BAC §0.1 req 1)
# ---------------------------------------------------------------------------


class TestBulkSquashTruncatesCpredChain:
    """A squash frees rows strictly younger than its anchor; the 1:1 cPred
    checkpoint chain has the SAME shape and must be truncated TOGETHER
    (spec §3.4 step 5: `hist.squash_to(R) + cPred.chkpt.squash_to(R.ckpt) +
    RAS/iPred squash_to`), or every freed row strands its checkpoint.

    A CORRECTIVE gets its ckpt truncation through its own `train_req`
    (a train used to route its StorageManager op by arm) — issuing
    the port as well there would be a same-tick DUPLICATE and die with
    "StorageManager: squash buffer full" (the known plan-Fix-5 gap,
    escalated in bac/bpred step-5 comments).  A BULK (type-0) squash trains
    NOTHING, so `_do_squash` must drive the existing (never-called)
    `cpred_squash_to_req` itself.

    MEASURED without it (rv64ui-p-{sb,sh,sw} after the anchor fix): rows
    freed, ckpts stranded, ckpt pool fills, predict's `_can_cover_entry()`
    (`cpred_chkpt_alloc.rdy()`) goes false forever — FTQ empty, BAC
    Running, bacPC pinned at 0x80000190, live < hist_depth, all row
    accounting clean (I4/orphans/A all 0).
    """

    def test_a_bulk_squash_truncates_the_cpred_checkpoint_chain(self):
        b = make_bpu_v2(hist_depth=4)
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        assert rows(b) == 2, "harness premise: two live rows"
        assert (
            ckpt_count(b) == 2
        ), f"harness premise: 1:1 row/ckpt (got {ckpt_count(b)})"
        # Bulk (type-0) squash anchored at r0: frees r1's row strictly
        # younger — r1's checkpoint must go with it.
        squash(
            b, r0.bb_idx, 0x1000, 0x9000, False, squash_type=SQUASH_TYPE_BULK
        )
        b.sim_tick()
        b.sim_tick()
        assert (
            rows(b) == 1
        ), f"the bulk squash should free r1's row (rows={rows(b)})"
        assert ckpt_count(b) == 1, (
            "the bulk squash freed r1's ROW but stranded its cPred "
            f"checkpoint (ckpt_count={ckpt_count(b)}, rows={rows(b)}) — "
            "§3.4 step 5 requires hist.squash_to(R) + "
            "cPred.chkpt.squash_to(R.ckpt) in lockstep"
        )

    def test_a_corrective_still_truncates_via_its_train_not_a_second_port(
        self,
    ):
        """Regression pin for the corrective arm: the ckpt chain still
        shrinks on type-1 (through `train_req`), so the type-0 port issue
        must not be needed — and must not be added — there."""
        b = make_bpu_v2(hist_depth=4)
        r0 = predict(b, 0x1000, [mk_rec(0, target=0x2000)])
        b.sim_tick()
        r1 = predict(b, 0x2000, [mk_rec(0, target=0x3000)])
        b.sim_tick()
        assert rows(b) == 2 and ckpt_count(b) == 2
        squash(
            b,
            r0.bb_idx,
            0x1000,
            0x9000,
            True,  # type-1 corrective
            squash_type=SQUASH_TYPE_CORRECTIVE,
        )
        b.sim_tick()
        b.sim_tick()
        assert rows(b) == 1
        assert ckpt_count(b) == 1, (
            f"the corrective's train arm must free r1's ckpt "
            f"(ckpt_count={ckpt_count(b)})"
        )


class TestSec15MispredSquashPulse:
    """§1.5 `mispred_squash` (plan-set I1 §P3): ONE pulse per ACCEPTED type-1
    corrective, counted at the BPU's drain — never at BAC's signal time.

    The placement IS the semantics: BAC v2 §3.2 merges a younger corrective
    into an outstanding one and RETRIES while `squash_req.rdy()` is False (the
    BPU's §1.4 one-outstanding rule), so the caller-side event is not unique
    while the accepted issue is.  A pulse taken at BAC's signal, or one per
    call at the port, would count the same squash twice; the analyzer's
    `rv64ui-v-beq` anchor (153 type-1 events post-P1 with ZERO invalid anchors
    and ZERO dropped retried ones) is the run-level half of this pin, and this
    test is the block-level half.
    """

    def test_one_accepted_corrective_is_exactly_one_pulse_even_if_reissued(
        self,
    ):
        from o3.interfaces.bpu_squash_ifc import BPUSquashReq

        b = make_bpu_v2(hist_depth=16)
        r0 = predict(b, 0x4000, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        b.sim_tick()
        assert (
            b.get_perf()["mispred_squash"] == 0
        ), "premise: no corrective has been issued yet"

        # Issue ONE type-1 corrective. The helper asserts `rdy()` first, so
        # this is the accepted call.
        squash(
            b,
            r0.bb_idx,
            0x4000,
            0x9000,
            True,
            br_type=BranchType.DirectCond,
        )
        assert not b.squash_req.rdy(), (
            "premise: §1.4 one-outstanding — the squash is buffered, so a "
            "caller that does not honour rdy() is exactly the retry this "
            "test has to survive"
        )

        # The retry/merge: the SAME corrective (and any younger one) presented
        # again while the first is still outstanding. `_buffer_squash` keeps
        # the oldest (BAC's merge), so the BPU drains ONE squash.  The
        # different `pc` makes the merge OBSERVABLE below, so the `== 1` is
        # the drain-site placement doing the work and not a call that simply
        # never reached the port.
        accepted_pc = int(b._pending_squash[0].bpu_squash_pc)
        retried = b.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=SQUASH_TYPE_CORRECTIVE,
                bpu_squash_bb_idx=r0.bb_idx,
                bpu_squash_tid=0,
                bpu_squash_pc=0x6000,
                bpu_squash_target=0x9000,
                bpu_squash_taken=True,
                bpu_squash_branch_type=int(BranchType.DirectCond),
                bpu_squash_is_call=False,
                bpu_squash_is_uncond=False,
                bpu_squash_inst_size=1,
            )
        )
        assert retried is not None, (
            "premise: the retry reached the port (a second CALL is what the "
            "pulse must not count twice)"
        )
        assert int(b._pending_squash[0].bpu_squash_pc) == accepted_pc, (
            "premise: the port MERGED it — the oldest squash is still the one "
            "buffered for the drain (BAC v2 §3.2 / §1.4 one-outstanding)"
        )
        b.sim_tick()
        b.sim_tick()
        quiesce(b)
        assert b.get_perf()["mispred_squash"] == 1, (
            f"two squash_req calls, ONE accepted squash -> the pulse must be "
            f"1, not {b.get_perf()['mispred_squash']}: it is counted at the "
            "BPU's drain of the accepted squash, so a retry/merge may not "
            "duplicate it (§1.5 / BAC v2 §3.2)"
        )

        # And it is a type-1-only pulse: a bulk (type-0) squash of the same
        # shape adds nothing.
        b.sim_tick()
        before = b.get_perf()["mispred_squash"]
        r1 = predict(b, 0x4040, [mk_rec(0, target=0x9000)])
        b.sim_tick()
        b.sim_tick()
        squash(
            b,
            r1.bb_idx,
            0x4040,
            0x9000,
            False,
            squash_type=SQUASH_TYPE_BULK,
        )
        b.sim_tick()
        b.sim_tick()
        quiesce(b)
        assert b.get_perf()["mispred_squash"] == before, (
            "type-0 bulk squashes are not mispredicts (§1.4): the pulse is "
            "the type-1 corrective count only"
        )
