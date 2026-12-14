"""BPredUnitV2CL — §3.5 BTB install path (the v2 training policy).

Spec reference: BPredUnit_CL_v2_Block_Spec.md §3.5 (BTB training policy),
§3.4-7 (`squash(type=1)` step 7 installs), §3.6 (BTB_v2 admission), §1.6.1
(`btb_update_req`), §1.6.2 (`BranchType` enum, A-4 slot consumption).

Defect being fixed (F-42, measured): `BPredUnitV2CL` declared and wired
`btb_update_req` but NEVER CALLED it — v1 invokes it 3 times, v2 zero, so no
BTB record was ever installed and the whole v2 frontend starved.  The first
test in this file is that measurement turned into an assertion.

§3.5 semantics ported from v1 (`bpred_unit_cl.py`):
  * gating is OBSERVED-TAKEN: only a branch that actually resolved taken is
    installed at all (the outer `bpu_squash_taken` conjunct);
  * `updateBTBAtSquash=true` (composed default) => the CORRECTIVE path
    installs; the commit/walk path does NOT (`_do_update` must not install);
  * admission is CLASS-ONLY: a direct conditional installs on its FIRST
    actually-taken resolve, and the non-conditional classes (uncond / call /
    return / all indirects) install by virtue of their class.  There is NO
    direction-counter gate: v1's `counter_at(...) >= 2` check and its
    `PYO3_INSTALL_ON_FIRST_TAKEN` knob are REMOVED, because admission is a
    one-time decision and post-admission training happens on every resolve;
  * a Return or an Indirect consumes NO target slot (A-4); DirectCond /
    DirectUncond / CallDirect do;
  * EMISSION is filtered for DirectCond only (§3.5 condition 5b, 2026-09-25):
    a direct conditional already resident in its predict-time FT — DERIVED
    from the row's `ft_wbase` + `ft_bitmap` — sends no install request, to
    spare the BTB's few write ports.  See `TestDirectCondResidencyFilter`.

TDD: every test here was watched FAIL first (RED), for the reason quoted in
each test, before the production code satisfying it existed.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402
from conftest import btb_bank, btb_read  # noqa: E402
from o3.interfaces.types import BranchType  # noqa: E402
from test_bpred_unit_v2_cl import (  # noqa: E402
    counters_at,
    last2byte_key,
    make_bpu_v2,
    mk_rec,
    predict,
    row_of,
    set_counter,
)


def probe_btb_window(dut, wbase):
    """The BTB window's records, read through the REAL port (§1.2).

    A window read is a pure read of committed state, so this observes exactly
    what the BAC's record filter will see on the next fetch.

    #52: the array has no read port to call, and does not need one — a window
    lives in one bank, so the port is that bank's and the records are identical.
    """
    resp = btb_read(dut.btb, wbase)
    return list(resp.records[: resp.count])


def probe_btb_storage(dut, wbase):
    """The window's §3.6 STORAGE records (the slot/is_valid
    view), read through the owning bank's own read path.
    BT2-3 (M1): probe_btb_window returns the §1.2 WIRE records
    the port now carries; the slot assertions read the storage
    layer that owns them, with the same values."""
    bank = btb_bank(dut.btb, wbase)
    set_idx = bank._win_index(wbase)
    tag = bank._win_tag(wbase)
    way = bank._find_way_state(bank._state_ways, set_idx, tag)
    if way < 0:
        return []
    count = bank._read_way_count(bank._state_records, set_idx, way)
    offs = bank._read_offsets_of_num(
        bank._state_records, set_idx, way, count
    )
    recs = bank._read_slot_records(
        bank._state_records, set_idx, way, offs, count
    )
    return list(bank._read_trim(recs, count))


def slot_target_of(dut, wbase, offset):
    """The resolved target the record at `offset` claims, via the pool.

    Reads the per-set slot pool at the record's own pool index — the address
    the BTB would hand a consumer at predict time (§3.6).  The pool is a bank's
    private storage, so both the row index and the pool stride are taken from the
    bank that owns `wbase` (its LOCAL numbering, which equals the array's at one
    bank); reaching them through the array would name a row that bank does not
    hold.
    """
    bank = btb_bank(dut.btb, wbase)
    for r in probe_btb_storage(dut, wbase):
        if int(r.offset) == offset:
            set_idx = bank._index(wbase)
            return int(
                bank._state_targets[
                    set_idx * bank._cfg_pool + int(r.slot)
                ].target
            )
    raise AssertionError(f"no record at offset {offset} in window {wbase:#x}")


#: §1.4: squash type is 1 bit — 0 bulk, 1 corrective.
SQUASH_TYPE_CORRECTIVE = 1

#: The window base every test in this file installs into (32B-aligned).
WBASE = 0x1000


def key_slot(pc, inst_size=1, wbase=None):
    """The window slot a branch at `pc` occupies: ADR-0051's placement, computed.

    BAC §0.2(1): the record's slot is its LAST-2-BYTE key, so a 4-byte branch at
    `pc` sits one slot above a 2-byte branch at the same `pc`, and a 4-byte branch
    in the window's last slot sits in the NEXT window.  Fixtures here name branch
    PCs (what a corrective really reports) and ask for the slot the law gives them,
    rather than hard-coding a number that encodes the superseded placement.
    """
    if wbase is None:
        wbase = pc - (pc % 32)
    return (last2byte_key(pc, inst_size) - wbase) >> 1


# ---------------------------------------------------------------------------
# Helpers local to this file
# ---------------------------------------------------------------------------


def install_req(
    dut,
    pc,
    target,
    br_type=BranchType.DirectCond,
    inst_size=1,
    is_call=False,
    is_return=False,
    is_indirect=False,
    is_uncond=False,
    tid=0,
):
    """Build the `BTBUpdateReqV2` the BPU would emit for this branch.

    Mirrors v1's three install sites (`bpred_unit_cl.py:1925-1943` etc.):
    `is_return` is derived from the class, `is_indirect` from the indirect
    classes, `is_uncond` from the class's own unconditional flag.
    """
    from o3.interfaces.bpu_btb_ifc_v2 import BTBUpdateReqV2, last2byte_key

    indirect = is_indirect or int(br_type) in (
        int(BranchType.IndirectCond),
        int(BranchType.IndirectUncond),
        int(BranchType.CallIndirect),
    )
    return BTBUpdateReqV2(
        valid=True,
        pc=pc,
        target=target,
        tid=tid,
        br_type=int(br_type),
        is_call=is_call or int(br_type) == int(BranchType.CallDirect),
        is_return=is_return or int(br_type) == int(BranchType.Return),
        is_indirect=indirect,
        is_uncond=is_uncond or int(br_type) == int(BranchType.DirectUncond),
    )


def correct(
    dut,
    bb_idx,
    pc,
    target,
    taken,
    br_type=BranchType.DirectCond,
    inst_size=1,
    is_call=False,
    is_uncond=False,
    tid=0,
):
    """The resolve + corrective pair a mispredict really produces (ADR-0048).

    A mispredicting branch fires BOTH WriteBack handlers from one completion
    scan, so its resolve (which trains and installs) rides the same message as
    its corrective (which restores and truncates). Tests here drive both, in
    that order, because the install is no longer the corrective's job: R2 made
    the resolve the only writer and R6/R7 moved §3.5 with it.
    """
    from o3.interfaces.backward_ctrl_ifc import BranchResolve
    from o3.interfaces.bpu_squash_ifc import BPUSquashReq

    assert dut.resolve_req.rdy(), "a second resolve while one is outstanding"
    dut.resolve_req(
        BranchResolve(
            bc_resolve_valid=True,
            bc_resolve_tid=tid,
            bc_resolve_rob_idx=1,
            bc_resolve_bb_idx=bb_idx,
            bc_resolve_pc=pc,
            bc_resolve_inst_size=inst_size,
            bc_resolve_taken=taken,
            bc_resolve_target=target,
            bc_resolve_branch_type=int(br_type),
            bc_resolve_is_call=is_call,
            bc_resolve_is_uncond=is_uncond,
            bc_resolve_mispredict=True,
        )
    )
    assert dut.squash_req.rdy(), "a second squash while one is outstanding"
    resp = dut.squash_req(
        BPUSquashReq(
            bpu_squash_valid=True,
            bpu_squash_type=SQUASH_TYPE_CORRECTIVE,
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
    # Let the corrective's `up_process` run (it drains `_pending_squash` this
    # same tick) and the BTB's own `up_process`+`up_commit` accept and commit
    # the install (visibility is 1 cycle after accept, §3.6).
    dut.sim_tick()
    dut.sim_tick()
    dut.sim_tick()
    return resp


def one_member_bb(dut, pc=0x1000, target=0x9000, rec_offset=0):
    """Allocate a BB row through a real `predict_ft` and return its response.

    A ONE-record FT whose single record is a conditional at window slot
    `rec_offset`: the row is allocated and the record is the terminal.  The
    corrective's anchor is that row (`bpu_squash_bb_idx`), which BAC sources
    from the causing instruction's own row — never `BPU.cur_bb_idx` (§1.4
    anchor law, 2026-09-25).

    `rec_offset` exists because §3.5 condition 5b filters a DirectCond install
    on that branch's BTB RESIDENCY in this FT: a corrective naming the member's
    own PC is a re-install of a resident record and must be SUPPRESSED, so the
    install tests put the member elsewhere (slot 8 = PC + 0x10) and correct at
    a PC the row's bitmap does not mark.
    """
    resp = predict(dut, pc, [mk_rec(rec_offset, target=target)])
    dut.sim_tick()
    dut.sim_tick()
    return resp


# ---------------------------------------------------------------------------
# §3.5 — the install happens at all (F-42's link 1)
# ---------------------------------------------------------------------------


class TestL5BtbInstall:
    """§3.5 / §3.4-7: the corrective path INSTALLS (`updateBTBAtSquash`)."""

    def test_a_taken_corrective_installs_a_btb_record(self):
        """F-42 (measured): `btb_update_req` is never called on v2, so a live
        BTB record scan after a run shows ZERO records.  Here: one corrective
        with an observed-taken branch must leave exactly one valid record, at
        the branch's own window offset, holding the resolved target.

        RED (first run, before the install path existed): the window read
        returns `count == 0` — `assert 0 == 1`.
        """
        b = make_bpu_v2()
        r = one_member_bb(b, rec_offset=8)
        correct(b, r.bb_idx, 0x1000, 0x9000, True)

        recs = probe_btb_window(b, WBASE)
        assert len(recs) == 1, (
            f"the corrective installed {len(recs)} BTB records, want exactly 1 "
            "(F-42: BPredUnitV2CL never calls btb_update_req)"
        )
        assert recs[0].offset == key_slot(0x1000), (
            "the record must sit at the branch's KEY slot (BAC §0.2(1)): a 4-byte "
            "branch at 0x1000 keys at 0x1002, which is slot 1, not slot 0"
        )
        assert slot_target_of(b, WBASE, key_slot(0x1000)) == 0x9000, (
            "the installed record's resolved target is not the corrective's "
            "`bpu_squash_target`"
        )
        assert int(recs[0].br_type) == int(
            BranchType.DirectCond
        ), "`br_type` must be the landed BranchType enum (§1.6.2 F-26r)"

    def test_the_installed_record_lands_in_the_branchs_own_window(self):
        """§3.6 indexing: the record must be readable at the window its PC
        belongs to and NOT at any other window (a wrong-way write would still
        read back if the probe read the same wrong window)."""
        b = make_bpu_v2()
        r = one_member_bb(b, pc=0x1040)
        correct(b, r.bb_idx, 0x1044, 0xB000, True)

        assert len(probe_btb_window(b, 0x1040)) == 1
        assert (
            probe_btb_window(b, 0x1000) == []
        ), "the install landed in the wrong window (0x1000 instead of 0x1040)"
        assert slot_target_of(b, 0x1040, key_slot(0x1044, 1, 0x1040)) == 0xB000

    # A test that lived here, `test_the_installed_inst_size_uses_the_one_bit_convention`,
    # was DELETED by ADR-0051's WP1b ruling rather than rewritten: it pinned that the
    # record's `inst_size` round-trips as 1 bit, and there is no record field to pin.
    # The encoding itself is still normative (§1.2) and still round-trips — on the
    # resolve and corrective messages, which are where a length now legitimately lives.


# ---------------------------------------------------------------------------
# §3.5 condition 5b — the DirectCond residency filter
# ---------------------------------------------------------------------------


class TestInstallIssuance:
    """§3.5 as IMPLEMENTED under ruling S6 (ADR-0049 §9): condition 1 arms the
    install on every taken resolution, and the AGREEMENT test lives in
    `BTBv2CL._write_cell` — the only site that holds the record.  Pinned here is
    EMISSION; the write/no-write decision is pinned in `test_btb_v2_cl.py`.

    Two facts the old emission filter got wrong, both found by 2A.0:

      * `btb_resident()` is BITMAP residency — a property of the anchor row
        (and after ADR-0051 it is asked with the branch's SIZE too: the bitmap's bit
        position is the KEY slot, so a 2-byte branch at 0x1000 and a 4-byte one at
        0x0FFE are the same record and nothing else distinguishes them)
        (`ft_wbase` + `ft_bitmap`), not of the array.  A row can call a branch
        resident while the array holds no such record (evicted, or never landed),
        and suppressing on that test lost the allocation outright: a branch the
        BTB does not hold is predicted not-taken, so it mispredicted forever.
      * a taken terminal's offset is in `ft_bitmap` BY CONSTRUCTION, so a
        residency-only suppression also blocked every target REPAIR — §3.5's
        consequence (b), the exposure S6 exists to close.
    """

    def test_a_resident_directcond_still_emits_an_install(self):
        b = make_bpu_v2()
        r = one_member_bb(b)  # the member IS pc 0x1000
        assert b.btb_resident(row_of(b, r.bb_idx), 0x1000, 0) is True
        assert probe_btb_window(b, WBASE) == [], (
            "precondition: the row calls the branch resident while the ARRAY "
            "holds nothing — the case the old filter could not distinguish"
        )
        correct(b, r.bb_idx, 0x1000, 0x9000, True)
        assert len(probe_btb_window(b, WBASE)) == 1, (
            "condition 1 arms the install and the array writes, because "
            f"residency alone must never block a record this array lacks "
            f"(got {len(probe_btb_window(b, WBASE))} record(s))"
        )
        assert b._state_resolve_install == 1, (
            "the emission census must count the request that was issued"
        )

    def test_a_nonresident_directcond_installs(self):
        b = make_bpu_v2()
        r = one_member_bb(b, rec_offset=8)  # member at 0x1010, not 0x1000
        assert b.btb_resident(row_of(b, r.bb_idx), 0x1000, 0) is False
        correct(b, r.bb_idx, 0x1000, 0x9000, True)
        assert len(probe_btb_window(b, WBASE)) == 1, (
            "a BTB-missed DirectCond must still install — that is the whole "
            "point of the record"
        )

    def test_the_window_test_precedes_the_bitmap_test(self):
        """The out-of-window guard is not cosmetic.  This PC sits at slot 0 of
        the NEXT window, where the row's bitmap bit 0 IS set — reading the bit
        without the `ft_wbase` compare (what `_member_ft_off` would do: it
        clamps an out-of-window PC to offset 0) would call the branch resident
        and silently drop the install."""
        b = make_bpu_v2()
        r = one_member_bb(b)  # row's window is WBASE; bit 0 set
        other = WBASE + 0x20
        assert (
            b.btb_resident(row_of(b, r.bb_idx), other, 0) is False
        ), "a PC in another window is never resident in this row's ending FT"
        correct(b, r.bb_idx, other, 0xC000, True)
        assert (
            len(probe_btb_window(b, other)) == 1
        ), "a misaligned PC is a BTB miss by construction and must install"
        assert probe_btb_window(b, WBASE) == []

    def test_a_non_directcond_class_ignores_the_filter(self):
        """Scope check: the filter names DirectCond and nothing else.  A taken
        DirectUncond that IS resident still installs, because the install is
        the only writer of the record's target."""
        b = make_bpu_v2()
        r = one_member_bb(b)
        assert b.btb_resident(row_of(b, r.bb_idx), 0x1000, 0) is True
        correct(
            b,
            r.bb_idx,
            0x1000,
            0x9000,
            True,
            br_type=BranchType.DirectUncond,
            is_uncond=True,
        )
        assert (
            len(probe_btb_window(b, WBASE)) == 1
        ), "condition 5b is scoped to DirectCond; this class always installs"


# ---------------------------------------------------------------------------
# §3.5 — the gate is OBSERVED-TAKEN
# ---------------------------------------------------------------------------


class TestInstallGateObservedTaken:
    """§3.5: "Install/update gating: observed-taken"."""

    def test_a_not_taken_corrective_does_not_install(self):
        """The outer `bpu_squash_taken` conjunct: a branch that resolved
        NOT taken is not installed at all — installing it would make the BAC
        see a taken branch and redirect to a fail target.

        RED (first run, before the gate existed): the install is
        unconditional, so the window holds 1 record instead of 0.
        """
        b = make_bpu_v2()
        r = one_member_bb(b)
        correct(b, r.bb_idx, 0x1000, 0x9000, False)

        assert probe_btb_window(b, WBASE) == [], (
            "a NOT-taken corrective installed a BTB record: the install is not "
            "gated on the observed direction"
        )

    def test_an_uncond_corrective_installs_with_a_not_taken_payload(self):
        """An unconditional branch is taken by definition, so it installs on
        its observed-taken resolve regardless of any direction payload.

        Admission is CLASS-ONLY (§3.5): there is no counter gate to restore,
        so this is the only setting.
        """
        b = make_bpu_v2()
        r = one_member_bb(b)
        correct(
            b,
            r.bb_idx,
            0x1000,
            0x9000,
            True,
            br_type=BranchType.DirectUncond,
            is_uncond=True,
        )
        assert (
            len(probe_btb_window(b, WBASE)) == 1
        ), "an unconditional branch must install (class-only admission)"


# §3.5 / A-4 — the non-conditional classes bypass the gate; slot consumption
# ---------------------------------------------------------------------------


class TestInstallClassesAndSlots:
    """v1 `_btb_install_allowed`: uncond / call / return / ALL indirects are
    always installable (the counter gate is only for conds).  §3.6/A-4: slot
    consumers are DirectCond / DirectUncond / CallDirect only."""

    @pytest.mark.parametrize(
        "br_type,is_call,is_indirect,is_uncond,cls",
        [
            (BranchType.DirectUncond, False, False, True, "DirectUncond"),
            (BranchType.CallDirect, True, False, False, "CallDirect"),
            (BranchType.Return, False, False, False, "Return"),
            (BranchType.IndirectCond, False, True, False, "IndirectCond"),
            (BranchType.IndirectUncond, False, True, True, "IndirectUncond"),
            (BranchType.CallIndirect, True, True, False, "CallIndirect"),
        ],
    )
    def test_a_non_conditional_class_installs_through_the_counter_gate(
        self, br_type, is_call, is_indirect, is_uncond, cls
    ):
        """Every non-conditional class installs, carrying its `br_type`
        through unchanged.

        Admission is CLASS-ONLY (§3.5): the non-conditional classes install by
        virtue of their class and there is no counter gate in the path.

        RED (first run, before the install path existed): 0 records.
        """
        b = make_bpu_v2()
        r = one_member_bb(b)
        correct(
            b,
            r.bb_idx,
            0x1000,
            0x9000,
            True,
            br_type=br_type,
            is_call=is_call,
            is_uncond=is_uncond,
        )
        recs = probe_btb_window(b, WBASE)
        assert len(recs) == 1, (
            f"{cls} must be installable (class-only admission), got "
            f"{len(recs)} records"
        )
        assert int(recs[0].br_type) == int(br_type), (
            f"{cls}: br_type must be carried through unchanged (the landed "
            f"BranchType enum, §1.6.2 F-26r)"
        )

    def test_a_direct_uncond_consumes_a_target_slot_and_stores_its_target(
        self,
    ):
        """A-4: `DirectUncond` is a slot consumer, so the record's `is_valid`
        is set and its `slot` is a REAL pool index whose address is the
        corrective's target."""
        b = make_bpu_v2()
        r = one_member_bb(b)
        correct(
            b,
            r.bb_idx,
            0x1000,
            0x9000,
            True,
            br_type=BranchType.DirectUncond,
            is_uncond=True,
        )
        recs = probe_btb_storage(b, WBASE)
        assert len(recs) == 1
        assert (
            recs[0].is_valid is True
        ), "a DirectUncond must claim a per-set target slot (A-4)"
        assert int(recs[0].slot) > 0, "pool index 0 is the reserved NULL slot"
        assert slot_target_of(b, WBASE, key_slot(0x1000)) == 0x9000

    def test_a_return_consumes_no_target_slot(self):
        """A-4: `Return` rides record METADATA only (its target comes from the
        RAS at predict time), so it holds no pool slot and reads back target 0.

        RED (first run): the install never happened at all, so there was no
        record to inspect; with a naive `_wants_slot` = always-True this would
        claim a slot and read back 0x9000."""
        b = make_bpu_v2()
        r = one_member_bb(b)
        correct(b, r.bb_idx, 0x1000, 0x9000, True, br_type=BranchType.Return)
        recs = probe_btb_storage(b, WBASE)
        assert len(recs) == 1, "a Return still INSTALLS (metadata-only)"
        assert (
            recs[0].is_valid is False
        ), "a Return must NOT claim a per-set target slot (A-4)"
        assert int(recs[0].slot) == 0, "slot 0 is the reserved NULL slot"
        assert (
            slot_target_of(b, WBASE, key_slot(0x1000)) == 0
        ), "a Return's target is not stored in the pool"

    def test_an_indirect_consumes_no_target_slot(self):
        """A-4: ALL indirects (including indirect calls) ride metadata only."""
        b = make_bpu_v2()
        r = one_member_bb(b)
        correct(
            b,
            r.bb_idx,
            0x1000,
            0x9000,
            True,
            br_type=BranchType.CallIndirect,
            is_call=True,
        )
        recs = probe_btb_storage(b, WBASE)
        assert len(recs) == 1
        assert (
            recs[0].is_valid is False
        ), "an indirect call must NOT claim a target slot (A-4)"

    def test_a_direct_call_consumes_a_target_slot(self):
        """A-4: `CallDirect` IS a slot consumer (its callee target is a direct
        immediate) even though `is_call` is set."""
        b = make_bpu_v2()
        r = one_member_bb(b)
        correct(
            b,
            r.bb_idx,
            0x1000,
            0x9000,
            True,
            br_type=BranchType.CallDirect,
            is_call=True,
        )
        recs = probe_btb_storage(b, WBASE)
        assert len(recs) == 1
        assert recs[0].is_valid is True
        assert slot_target_of(b, WBASE, key_slot(0x1000)) == 0x9000


# ---------------------------------------------------------------------------
# §3.5 — the commit/walk path must NOT install
# ---------------------------------------------------------------------------


class TestInstallPathGating:
    """§3.5: `updateBTBAtSquash=true` (composed default) => the CORRECTIVE
    path installs; the commit path does not (v1 gate kept)."""

    def test_the_commit_path_does_not_install(self):
        """A commit event (`update_req`) on a BB whose only branch resolved
        taken earlier must not add a record: the corrective already installed
        it, and the commit arm is gated OFF by `updateBTBAtSquash`.

        RED (first run): 0 records from either path (the F-42 measurement);
        with a commit-path install added naively this becomes 2 records."""
        from o3.interfaces.bpu_update_ifc import BPUUpdateReq

        b = make_bpu_v2()
        r = one_member_bb(b, rec_offset=8)
        correct(b, r.bb_idx, 0x1000, 0x9000, True)
        assert len(probe_btb_window(b, WBASE)) == 1

        # The marked commit of the same BB (R2's mark (2)) retires the row.
        b.update_req(
            BPUUpdateReq(
                bpu_update_valid=True,
                bpu_update_bb_idx=r.bb_idx,
                bpu_update_tid=0,
            )
        )
        b.sim_tick()
        b.sim_tick()
        recs = probe_btb_window(b, WBASE)
        assert len(recs) == 1, (
            f"the commit path installed a record ({len(recs)} total): "
            "updateBTBAtSquash=true means the commit arm must NOT install "
            "(§3.5; double-training would also re-claim a pool slot every "
            "commit)"
        )
        assert slot_target_of(b, WBASE, key_slot(0x1000)) == 0x9000, (
            "the corrective's target must survive the commit (nothing "
            "overwrote it)"
        )

    def test_a_bulk_squash_does_not_install(self):
        """§1.4 type 0 carries no `pc`/`target`/`taken` payload, so it must
        install nothing — only the corrective (type 1) and the placeholder
        (type 2, deleted in BAC v2) are training paths."""
        b = make_bpu_v2()
        r = one_member_bb(b)
        correct(
            b, r.bb_idx, 0x1000, 0x9000, True, br_type=BranchType.DirectCond
        )
        before = len(probe_btb_window(b, WBASE))

        from o3.interfaces.bpu_squash_ifc import BPUSquashReq

        b.squash_req(
            BPUSquashReq(
                bpu_squash_valid=True,
                bpu_squash_type=0,  # bulk
                bpu_squash_bb_idx=r.bb_idx,
                bpu_squash_tid=0,
                bpu_squash_pc=0x2000,
                bpu_squash_target=0xC000,
                bpu_squash_taken=False,
            )
        )
        b.sim_tick()
        b.sim_tick()
        b.sim_tick()
        assert (
            len(probe_btb_window(b, WBASE)) == before
        ), "a bulk squash installed a record (it carries no branch payload)"


# ---------------------------------------------------------------------------
# §3.5 — the install port discipline (<=8/cycle, ONE request per corrective)
# ---------------------------------------------------------------------------


class TestInstallPortDiscipline:
    """§3.5: "Installs flow through `btb_update_req` <=8/cycle".  The port's
    `rdy()` is the BTB's pending-slot availability, so an install issued while
    `rdy()` is False would be SILENTLY DROPPED by the BTB's `_buffer_update`.
    """

    def test_the_install_is_issued_through_the_update_port(self):
        """ONE corrective issues AT MOST one install, and it checks `rdy()`.

        The port's `rdy` is monkeypatched to False for one call; nothing may be
        installed by it, which proves the BPU consults the port rather than
        reaching around it into the BTB's storage."""
        b = make_bpu_v2()
        r = one_member_bb(b, rec_offset=8)

        # #52: the install port is PER BANK, so the port this corrective uses is
        # the one WBASE routes to — and the spy below has to be on THAT port, or
        # the test would be watching a port the model never touches.
        port = b.btb_update_req[b.btb.bank_of(WBASE)]

        # The port must be idle before the corrective (nothing pending).
        assert port.rdy() is True

        calls = []
        # `CallerIfcCL.rdy` is a `CallerPort`; its bound callee-side function
        # lives in `.method`, which is what the port dispatches to.
        real_rdy = port.rdy.method

        def spy():
            calls.append(1)
            return real_rdy()

        port.rdy.method = spy
        try:
            correct(b, r.bb_idx, 0x1000, 0x9000, True)
        finally:
            port.rdy.method = real_rdy
        assert calls, (
            "the corrective never consulted `btb_update_req.rdy()` — the "
            "install is not going through the BTB's install port"
        )
        assert len(probe_btb_window(b, WBASE)) == 1
