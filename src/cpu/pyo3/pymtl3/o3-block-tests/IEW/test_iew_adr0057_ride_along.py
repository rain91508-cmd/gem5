"""ADR-0057 train-path completion directed tests at IEW (2026-11-26):
the ride-along JOIN (A1).

At `up_emit`, the occupied branch-squash slot is joined to the
resolve lane with the same rob_idx whose mispredict flag is set, and
that resolve is embedded in the IEWCommitBranchSquash payload as its
`companion`.  The embedding is a COPY — the lane still carries the
resolve (Commit suppresses the lane copy when the slot wins).  No
matching lane → no companion: a faulting mispredict emits a corrective
with no resolve, and IEW never synthesizes one.

The slots are poked directly (they are plain per-thread registers
filled by the WriteBack report handlers); the pin is on up_emit's
packing, not on the completion path that fills them.
"""

from conftest import make_iew


def _emit(dut):
    """Tick until up_emit fires iew_to_commit; return the request."""
    calls = []
    dut.iew_to_commit.method = lambda req: calls.append(req)
    for _ in range(3):
        if calls:
            break
        dut.sim_tick()
    assert calls, "iew_to_commit never fired — up_emit did not pack the slots"
    return calls[0]


class TestRideAlongJoin:
    def test_matching_mispredict_lane_is_embedded_as_companion(self):
        dut = make_iew()
        # Lane 0: the mispredicted branch's resolve (rob 5).
        dut.slot_resolve[0][0] = (5, True, 0x4000, True)
        # Lane 1: an unrelated correct resolve (rob 6).
        dut.slot_resolve[0][1] = (6, False, 0x2000, False)
        # The branch-squash slot for rob 5.
        dut.slot_squash_branch[0] = (77, 0x4000, True, 5, 0)
        req = _emit(dut)
        slot = req.ic_squash_branch[0]
        assert slot is not None
        assert slot.rob_idx == 5
        # The companion is the rob-5 lane's resolve — the SAME object
        # the lane carries (copy semantics: the lane is still sent).
        assert slot.companion is not None
        assert slot.companion is req.ic_resolve[0][0]
        assert slot.companion.bc_resolve_rob_idx == 5
        assert slot.companion.bc_resolve_mispredict is True
        # The unrelated lane is untouched and carries no companion
        # relationship.
        assert req.ic_resolve[0][1] is not None
        assert req.ic_resolve[0][1].bc_resolve_rob_idx == 6

    def test_no_matching_lane_no_companion(self):
        dut = make_iew()
        # A corrective with NO resolve lane at all (the faulting
        # mispredict shape): the slot goes out companion-less.
        dut.slot_squash_branch[0] = (77, 0x4000, True, 5, 0)
        req = _emit(dut)
        slot = req.ic_squash_branch[0]
        assert slot is not None
        assert slot.companion is None

    def test_matching_rob_idx_but_not_mispredict_no_companion(self):
        dut = make_iew()
        # The rob-5 lane resolved CORRECTLY (not a mispredict): the
        # squash slot for rob 5 must not adopt it as a companion.
        dut.slot_resolve[0][0] = (5, True, 0x4000, False)
        dut.slot_squash_branch[0] = (77, 0x4000, True, 5, 0)
        req = _emit(dut)
        slot = req.ic_squash_branch[0]
        assert slot is not None
        assert slot.companion is None
        # The lane itself is still sent normally.
        assert req.ic_resolve[0][0] is not None
        assert req.ic_resolve[0][0].bc_resolve_rob_idx == 5
