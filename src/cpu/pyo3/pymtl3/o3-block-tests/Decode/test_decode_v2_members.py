"""L8 Decode v2 delta tests — combined-FT members (delta spec §3).

Spec reference:
  docs/block_spec_cl/FTQ_Fetch_Decode_CL_v2_Delta_Spec.md
    §3.1  early mispredict detection — rule unchanged in substance;
          a predicted-NOT-taken leading member is a FIRST-CLASS state,
          not a control miss; a leading member predicted NOT taken whose
          actual direction is taken is NOT caught here — Case 2 is gated
          on `isUncondControl ∨ pred_taken`, and Decode has no direction
          knowledge for a conditional (delta §3.1).  That is resolve-time.
    §3.2  `dec_bpu_*` correction payload — `k_cnt` deleted
    §3.3  Case 3 / BTB-miss unchanged (no decode-time row; the
          `dec_bpu_btb_miss` field itself is now DELETED)

The landed Decode already satisfies §3.1's substance: Fetch keeps the
FT-level `pred_taken` exit-scoped (delta §2.1), so an interior member
arrives with `fd_inst_pred_taken=False` and Case 1's predicate
`pred_taken ∧ ¬is_control` cannot fire for it.  These tests pin that
contract at the Decode boundary — the layer that would break if Fetch's
attach ever leaked the prediction onto an interior member.
"""

import pytest
from o3.decode_cl import DecodeStatus
from o3.interfaces.fetch_decode_ifc import DynInstFetchDecode

# conftest.py sets up real pymtl3 before any o3 imports
from .conftest import make_decode
from .test_decode_cl import make_fetch_req

# ======================================================================
# Instruction encodings (pyisa-verified)
# ======================================================================

ADDI = 0x00000093  # ADDI x1, x0, 0  — not a control instruction
BEQ = 0x00000463  # BEQ x0, x0, +8  — direct conditional, actual target pc+8
JAL = 0x0080006F  # JAL x0, +8      — direct unconditional, actual target pc+8
C_BEQZ_TAKEN = 0xC081  # C.BEQZ x8, +0 — direct conditional, actual target = pc


def make_member_inst(
    seqnum=1,
    tid=0,
    pc=0x1000,
    pred_pc=None,
    pred_taken=False,
    size=4,
    opcode=BEQ,
    ftq_is_branch=False,
    bb_idx=7,
    is_member=True,
    slot=2,
):
    """A combined-FT member instruction as Fetch attaches it (delta §2.1).

    Fix 6 (2026-09-22, plan-set remove-v1 step 3) removed Fetch's `end_of_bb`
    mark ① and the whole chain carrying it: the parameter is gone with it.
    What identifies an interior member here is `is_member` + `slot`; the
    Decode correction logic reads `pred_taken`/`is_branch`, never a block-end
    bit.
    """
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum,
        fd_inst_tid=tid,
        fd_inst_pc=pc,
        fd_inst_pred_pc=pc + size if pred_pc is None else pred_pc,
        fd_inst_static_opcode=opcode,
        fd_inst_size=size,
        fd_inst_pred_taken=pred_taken,
        fd_inst_ftq_is_branch=ftq_is_branch,
        fd_inst_bb_idx=bb_idx,
        fd_inst_is_member=is_member,
        fd_inst_slot=slot,
    )


def drive(dut, insts):
    """Push a Fetch→Decode req and tick once.

    NOTE: `FetchToDecodeReq` does not flag `fd_tid_not_empty` by default, so
    Decode's pull-model thread selection may leave the request in the
    preload buffer rather than draining it this cycle.  Assertions about
    the *decode decision* are therefore made against committed buffer state
    (`get_status` reads `_next_decode_status`, which runs in the same
    `@update_once`) or by driving the decision helper directly; assertions
    about *buffer occupancy* use `get_dr_count` after the commit tick.
    """
    dut.fetch_from(make_fetch_req(insts))
    dut.sim_tick()


# ======================================================================
# §3.1 — a predicted-NT leading member is not a control miss
# ======================================================================


class TestPredictedNotTakenLeadingMember:
    """Delta §3.1: a predicted-NOT-taken leading member is first-class.

    `pred_taken` is exit-scoped at attach, so a leading member carries
    pred_taken=False — Case 1's predicate is correct *provided* that
    scoping holds.
    """

    def test_predicted_nt_leading_member_is_not_a_control_miss(self):
        dut = make_decode()
        # A leading (interior) direct conditional member: is_member=1,
        # pred_taken=0, pred_pc is its own fallthrough (delta §2.1).
        inst = make_member_inst(
            pc=0x1000,
            pred_pc=0x1004,
            pred_taken=False,
            opcode=BEQ,
            bb_idx=7,
        )
        drive(dut, [inst])
        assert dut.get_status(0) != DecodeStatus.Squashing, (
            "a predicted-NOT-taken leading member must not be treated as a "
            "control miss (delta §3.1)"
        )

    def test_predicted_nt_leading_member_with_live_bb_idx_is_not_a_control_miss(
        self,
    ):
        """The member carries a LIVE bb_idx (the open BB row) — delta §1.2.

        A member is not a control miss merely because it shares the BB's
        row index; the row is open for every instruction of the combined FT.
        """
        dut = make_decode()
        inst = make_member_inst(
            pc=0x1008,
            pred_pc=0x100C,
            pred_taken=False,
            opcode=BEQ,
            bb_idx=55,
        )
        drive(dut, [inst])
        assert dut.get_status(0) != DecodeStatus.Squashing
        squash_req = dut._next_caller_decode_squash_to_fetch_req
        assert (
            squash_req is None or squash_req.dec_squash_valid is False
        ), "no decode squash may be driven for a predicted-NT member"

    def test_predicted_nt_member_still_reaches_rename(self):
        """It is an ordinary instruction: decoded and pushed to DR."""
        dut = make_decode()
        inst = make_member_inst(
            pc=0x1000,
            pred_pc=0x1004,
            pred_taken=False,
        )
        drive(dut, [inst])
        dut.sim_tick()  # commit the DR push
        assert (
            dut.get_dr_count(0) == 1
        ), "a predicted-NT leading member flows through Decode normally"


# ======================================================================
# §3.1 — a leading member whose actual direction is taken → Case 2
# ======================================================================


class TestLeadingMemberTakenDetectedByCase2:
    """Delta §3.1's Case-2 claim, pinned at the Decode boundary.

    SPIKE RESULT (reported as a spec-vs-code gap, not patched around).
    Delta §3.1 asserts: "a leading member predicted NT whose actual
    direction is taken is detected here — a leading member is a direct
    cond by construction, so its `pred_target` is fallthrough and an
    actual taken target mismatches → Case 2 fires".

    That is FALSE for the landed Case 2, which is gated

        `if branch_flags.isDirectControl and
            (branch_flags.isUncondControl or inst.fd_inst_pred_taken):`

    Decode cannot see taken-ness for a *conditional* (the branch's
    operands are not read until Execute), so an exclusively
    not-taken-predicted conditional member never enters Case 2 — a mismatch
    is unobservable here.  The §3.1 claim describes a resolve-time
    (IEW/commit) detection.  These two tests pin the LANDED behaviour so a
    future change to Case 2's gate is caught, and record the divergence.
    """

    def test_nt_predicted_conditional_member_is_not_a_case2_candidate(self):
        """The §3.1 claim does NOT hold: Case 2 is gated on
        `isUncondControl or pred_taken`, so a predicted-NT conditional
        member is not a Case-2 candidate at Decode.

        Pinned as the landed behaviour — see the class docstring for the
        divergence from the delta text.
        """
        dut = make_decode()
        inst = make_member_inst(
            pc=0x1000,
            pred_pc=0x1004,
            pred_taken=False,
            opcode=BEQ,
            # NOT the FT exit — an interior member
        )
        branch_flags = dut._populate_d_fields(inst, BEQ)
        assert branch_flags is not None
        assert branch_flags.isDirectControl is True
        assert inst.fd_inst_pred_taken is False
        squash_req = dut._pre_squash_req
        bpu_req = dut._pre_bpu_req
        mispredict = dut._check_early_mispredict(
            inst,
            branch_flags,
            BEQ,
            0,
            squash_req,
            bpu_req,
            False,
        )
        assert mispredict is False, (
            "Case 2's landed gate is `isDirectControl and (isUncondControl "
            "or pred_taken)`: a predicted-NT conditional cannot be a "
            "Decode-time mispredict (Decode has no direction knowledge)"
        )
        assert squash_req.dec_squash_valid is False

    def test_case2_fires_for_an_interior_member(self):
        """Case 2 must not depend on any block-end/terminal fact.

        An uncond direct member predicted NT in a non-branch FT is ALWAYS
        taken, so its target differs from the fallthrough `pred_pc`: a real
        mispredict.  Driving it as an INTERIOR member (`is_member=1`, not the
        FT exit) proves Case 2's reachability is not tied to a terminal mark
        — which is exactly the mistake the landed Case-1 form made.  Fix 6
        removed the mark itself, so this is now structural rather than
        conditional.
        """
        dut = make_decode()
        inst = make_member_inst(
            pc=0x1000,
            pred_pc=0x1004,
            pred_taken=False,
            opcode=JAL,
            # an interior member, NOT the FT exit
        )
        branch_flags = dut._populate_d_fields(inst, JAL)
        squash_req = dut._pre_squash_req
        bpu_req = dut._pre_bpu_req
        mispredict = dut._check_early_mispredict(
            inst,
            branch_flags,
            JAL,
            0,
            squash_req,
            bpu_req,
            False,
        )
        assert mispredict is True, (
            "an unconditional member always resolves taken; a mismatch with "
            "its fallthrough prediction is a Case-2 resteer even when the "
            "instruction is NOT the FT exit"
        )
        assert squash_req.dec_squash_valid is True
        assert squash_req.dec_squash_next_pc == 0x1008
        assert bpu_req.dec_bpu_branch_mispredict is True

    def test_leading_member_with_matching_fallthrough_is_not_case_2(self):
        """Actual target == pred_pc → no Case 2 (the not-taken member)."""
        dut = make_decode()
        # A non-control interior member can never be a Case-2 candidate.
        inst = make_member_inst(
            pc=0x1000,
            pred_pc=0x1004,
            pred_taken=False,
            opcode=ADDI,
        )
        drive(dut, [inst])
        assert dut.get_status(0) != DecodeStatus.Squashing


# ======================================================================
# §3.3 — BTB-miss path stays dead for members
# ======================================================================


class TestMemberBtbMissStaysDead:
    """Delta §3.3: no Case-3, no decode-time row, and no
    `dec_bpu_btb_miss` field at all.  A conditional that the FTQ did not flag
    flows through as a normal instruction."""

    def test_btb_missed_conditional_member_produces_no_btb_miss_correction(
        self,
    ):
        dut = make_decode()
        # A direct conditional with ftq_is_branch=False (the FTQ did not
        # flag it) and no prediction: the BTB-miss shape.
        inst = make_member_inst(
            pc=0x1000,
            pred_pc=0x1004,
            pred_taken=False,
            opcode=BEQ,
            ftq_is_branch=False,
            is_member=False,
        )
        drive(dut, [inst])
        assert dut.get_status(0) != DecodeStatus.Squashing, (
            "Case 3 is deferred to resolve: a BTB-missed conditional must "
            "not squash at Decode (delta §3.3)"
        )
        from dataclasses import fields

        from o3.decode_cl import DecodeBPUCorrectionReq

        bpu_req = dut._next_caller_decode_bpu_correction_req
        names = {f.name for f in fields(DecodeBPUCorrectionReq)}
        assert "dec_bpu_btb_miss" not in names, (
            "`dec_bpu_btb_miss` is DELETED from the correction payload, not "
            "merely unproduced (ADR-0015; BAC v2 §1.5)"
        )
        assert (
            bpu_req is None or not bpu_req.dec_bpu_squash
        ), "a BTB-missed conditional issues no decode squash at all"

    def test_member_carries_its_slot_and_bitmap_identity_to_decode(self):
        """The attach facts survive the Fetch→Decode boundary (delta §2.1),
        so a downstream consumer can re-derive membership without `k_cnt`."""
        dut = make_decode()
        inst = make_member_inst(
            pc=0x1008,
            pred_pc=0x100C,
            pred_taken=False,
            slot=4,
        )
        drive(dut, [inst])
        dut.sim_tick()  # commit the DR push
        assert dut.get_dr_count(0) == 1, (
            "a member with a live bb_idx decodes into the DR buffer like any "
            "other instruction — membership is not a Decode-side filter"
        )
        # The (D)-population pass preserves every (F) attach fact
        # (delta §2.1: attach `{bb_idx, is_member, slot}`, and bb_idx rides
        # every instruction of the FT, member or not).
        dut._populate_d_fields(inst, BEQ)
        assert inst.fd_inst_bb_idx == 7
        assert inst.fd_inst_is_member is True, (
            "the member identity must survive the Fetch→Decode (D)-population "
            "pass: Decode overwrites is_branch from the encoding but must not "
            "clobber is_member (delta §2.1)"
        )
        assert inst.fd_inst_slot == 4, "the absolute window slot is preserved"
        assert inst.fd_inst_is_branch is True, (
            "Decode re-derives is_branch from the encoding (the member IS a "
            "branch) — but that must not resurrect a terminal inference"
        )


# ======================================================================
# §3.2 — `k_cnt` is deleted from the correction payload
# ======================================================================


class TestCorrectionPayloadHasNoKcnt:
    def test_decode_bpu_correction_req_has_no_k_cnt_field(self):
        from dataclasses import fields

        from o3.decode_cl import DecodeBPUCorrectionReq

        names = {f.name for f in fields(DecodeBPUCorrectionReq)}
        assert not [n for n in names if "k_cnt" in n], (
            "`k_cnt` is deleted from the dec_bpu_* correction payload "
            "(delta §3.2: the BPU derives it from the retained row)"
        )

    def test_case1_correction_payload_has_no_k_cnt(self):
        dut = make_decode()
        inst = make_member_inst(
            pc=0x1000,
            pred_pc=0x1004,
            pred_taken=True,
            opcode=ADDI,
            ftq_is_branch=True,
        )
        drive(dut, [inst])
        bpu_req = dut._next_caller_decode_bpu_correction_req
        assert bpu_req is not None
        assert bpu_req.dec_bpu_squash is True
        assert not hasattr(bpu_req, "dec_bpu_k_cnt")
        assert (
            bpu_req.dec_bpu_bb_idx == 7
        ), "dec_bpu_bb_idx is still set from fd_inst_bb_idx (delta §3.2)"
