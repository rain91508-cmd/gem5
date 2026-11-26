"""ADR-0057 directed tests (plan-set 2026-11-25, T-P1..T-P4, T-P7).

T-P1 per-class saturation: each register class drains at its own
     width, independently of the others.
T-P2 atomic deferral: a multi-class bundle defers WHOLE unless every
     written class has width left — no partial writeback.
T-P3 no-write stream: dest-less (Control-class) bundles are budgeted
     at WritebackWidth_Control per thread per cycle.
T-P4 JAL decoupling (Decision 8 / D2 pin): a mispredicting branch's
     resolve + corrective are emitted by the Phase-1 drain in the same
     cycle its completion is still buffered — the report does NOT wait
     for the bundle's Phase-2 completion, and the completion is not
     gated on the report.
T-P7 squashed drain: squashed bundles process for FREE (no class
     budget), so a squash burst cannot starve live completions or hold
     buffer slots.
"""

from conftest import capture_rf_write, make_write_back
from o3.interfaces.fu_complete_ifc import FUCompleteBundle, FUDestResult, WBInfo


def _bundle(seqnum, dests, data0=100):
    """dests: list of flat phys-reg indices (one per dest slot)."""
    w = WBInfo(dest_phys_reg=list(dests) + [0] * (2 - len(dests)))
    b = FUCompleteBundle(
        valid=True, seqnum=seqnum, tid=0, dest_count=len(dests), wbinfo=w
    )
    for d in range(len(dests)):
        b.result_data[d] = FUDestResult(valid=True, data=data0 + d)
    return b


class TestTP1PerClassSaturation:
    def test_each_class_drains_at_its_own_width(self):
        dut = make_write_back(
            cfg_writeback_width_per_class=[2, 1, 2, 2, 2, 2, 2, 2]
        )
        rf = capture_rf_write(dut)
        # 3 Int bundles (flat 10..12), 2 Float bundles (flat 266..267).
        for i, sn in enumerate([1, 2, 3]):
            dut.fu_complete(_bundle(sn, [10 + i]))
        for i, sn in enumerate([4, 5]):
            dut.fu_complete(_bundle(sn, [266 + i]))

        dut.sim_tick()
        int_writes = [c for c in rf if c[0] < 256]
        float_writes = [c for c in rf if c[0] >= 256]
        assert len(int_writes) == 2, "Int must drain at its width (2)"
        assert len(float_writes) == 1, "Float must drain at its width (1)"

        dut.sim_tick()
        int_writes = [c for c in rf if c[0] < 256]
        float_writes = [c for c in rf if c[0] >= 256]
        assert len(int_writes) == 3
        assert len(float_writes) == 2


class TestTP2AtomicDeferral:
    def test_multi_class_bundle_defers_whole(self):
        # Int width 1, Float width 1.
        dut = make_write_back(
            cfg_writeback_width_per_class=[1, 1, 2, 2, 2, 2, 2, 2]
        )
        rf = capture_rf_write(dut)
        # Slot order: a plain Int bundle first (eats the Int budget),
        # then a dual-class bundle (Int + Float dests).
        dut.fu_complete(_bundle(1, [10]))
        dual = _bundle(2, [11, 266])
        dut.fu_complete(dual)

        dut.sim_tick()
        # Only the first bundle wrote.  The dual bundle must NOT write
        # its Float dest alone (no partial writeback).
        assert rf == [(10, 100)], f"partial writeback leaked: {rf}"

        dut.sim_tick()
        # Now the dual bundle writes BOTH dests in one cycle.
        assert (11, 100) in rf and (266, 101) in rf


class TestTP3NoWriteStream:
    def test_dest_less_bundles_budgeted_by_control_width(self):
        rob_calls = []
        dut = make_write_back()  # WritebackWidth_Control = 2
        dut.wb_rob_update.method = lambda *args: rob_calls.append(args)
        for sn in [1, 2, 3, 4]:
            dut.fu_complete(_bundle(sn, []))

        dut.sim_tick()
        valids = [
            sum(1 for v in c[0].wb_rob_update_valid if v) for c in rob_calls
        ]
        assert valids == [2], f"cycle 1 must process 2, got {valids}"

        dut.sim_tick()
        valids = [
            sum(1 for v in c[0].wb_rob_update_valid if v) for c in rob_calls
        ]
        assert valids == [2, 2], f"cycle 2 must process 2 more, got {valids}"


class TestTP4JalDecoupling:
    def test_report_precedes_completion(self):
        resolve_calls = []
        mispredict_calls = []
        dut = make_write_back(
            cfg_wb_resolve_handler=lambda *a: resolve_calls.append(a),
            cfg_wb_mispredict_handler=lambda *a: mispredict_calls.append(a),
            cfg_writeback_width_per_class=[1, 2, 2, 2, 2, 2, 2, 2],
        )
        rf = capture_rf_write(dut)
        # A plain Int bundle first (lower slot, eats the Int width)...
        dut.fu_complete(_bundle(1, [10]))
        # ...then a mispredicting JAL: is_branch, writes a link reg.
        jal = _bundle(2, [11])
        jal.is_branch = True
        jal.branch_mispredict = True
        jal.branch_taken = True
        jal.actual_target = 0x4000
        jal.rob_idx = 5
        dut.fu_complete(jal)

        dut.sim_tick()
        # Phase 1 emitted BOTH reports this cycle...
        assert len(resolve_calls) == 1, "resolve must ride the Phase-1 drain"
        assert len(mispredict_calls) == 1
        assert mispredict_calls[0][0] == 2  # seqnum
        # ...while the JAL's own completion (its link-reg write) is
        # still buffered: only the plain bundle wrote.
        assert rf == [(10, 100)], f"JAL completed too early: {rf}"

        dut.sim_tick()
        # The completion lands next cycle, ungated by the report.
        assert (11, 100) in rf


class TestTP7SquashedDrain:
    def test_squashed_bundles_process_free(self):
        dut = make_write_back(
            cfg_writeback_width_per_class=[1, 2, 2, 2, 2, 2, 2, 2]
        )
        rf = capture_rf_write(dut)
        dut.fu_complete(_bundle(1, [10]))
        for sn in [2, 3, 4]:
            b = _bundle(sn, [10 + sn])
            b.squashed = True
            dut.fu_complete(b)

        dut.sim_tick()
        # The live bundle wrote; the three squashed bundles were
        # processed in the SAME pass despite the Int width of 1 (they
        # are marked processed without touching the class budget —
        # proven below by their slots freeing on the normal registered
        # latency, not one-per-cycle behind the width).
        assert rf == [(10, 100)]
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_cand_list == [], (
            "squashed bundles must drain without consuming class budget"
        )
        # All 8 slots are free again: a full burst inserts with no drop.
        for sn in range(10, 18):
            dut.fu_complete(_bundle(sn, [20]))
        dut.sim_tick()
        assert dut.state_insert_drop_count == 0
