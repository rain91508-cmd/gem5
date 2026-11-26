"""ScoreboardCL component tests.

Spec reference: Scoreboard_Block_Spec.md (all sections)
Covers: §1 interfaces, §2 internal data structures, §3 functionalities,
        §4 timing, §5 data flows, §6 FSM, §7 params.
"""

import os
import sys

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_scoreboard

# `make_scoreboard` is a plain helper function (not a pytest fixture),
# matching the BAC/PhysRegFile test pattern. Tests call it directly.


# ---------------------------------------------------------------------------
# Spec §2.1, §3.6 — Reset initializes all bits to 1
# ---------------------------------------------------------------------------


class TestReset:
    """Group 1: Reset behavior (Spec §2.1, §3.6)."""

    def test_after_reset_all_bits_ready(self):
        """Spec §2.1, §3.6: reset → state_reg_scoreboard[e] = 1 for all e."""
        dut = make_scoreboard()
        for e in range(dut.cfg_num_phys_regs):
            assert dut.state_reg_scoreboard[e] == 1, (
                f"bit {e} not 1 after reset (Spec §2.1, §3.6)"
            )

    def test_reset_clears_all_pending(self):
        """Spec §3.6: reset clears all pending_* slots to invalid."""
        dut = make_scoreboard()
        # Pre-load some pending ops (post-reset, pre-tick)
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.setReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=20, flat_index=20))
        dut.setRegSquash_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=30, flat_index=30))
        # Reset
        dut.sim_reset()
        for slot in dut.pending_unset:
            assert slot.valid is False
        for slot in dut.pending_wb_set:
            assert slot.valid is False
        for slot in dut.pending_sq_set:
            assert slot.valid is False
        for e in range(dut.cfg_num_phys_regs):
            assert dut.state_reg_scoreboard[e] == 1


# ---------------------------------------------------------------------------
# Spec §3.1, §4.3 — unsetReg marks bit 0 next cycle
# ---------------------------------------------------------------------------


class TestUnsetReg:
    """Group 2: unsetReg behavior (Spec §3.1, §4.3)."""

    def test_unset_visible_next_cycle_not_same_cycle(self):
        """Spec §3.1, §4.3: unsetReg cycle N → state=0 at N+1 (not same cycle)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # Cycle N: call unsetReg_0_0
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        # Same cycle: state still 1
        assert dut.state_reg_scoreboard[10] == 1
        dut.sim_tick()
        # Cycle N+1: state = 0
        assert dut.state_reg_scoreboard[10] == 0


# ---------------------------------------------------------------------------
# Spec §3.2, §4.3 — setReg marks bit 1 next cycle
# ---------------------------------------------------------------------------


class TestSetReg:
    """Group 3: setReg behavior (Spec §3.2, §4.3)."""

    def test_set_visible_next_cycle(self):
        """Spec §3.2, §4.3: setReg cycle N → state=1 at N+1."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # First mark bit 10 busy
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0
        # Cycle N: setReg_0_0
        dut.setReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 1


# ---------------------------------------------------------------------------
# Spec §3.3, §3.4, §4.4 — setRegSquash same-cycle bypass in getReg
# ---------------------------------------------------------------------------


class TestSetRegSquashBypass:
    """Group 4: setRegSquash same-cycle bypass (Spec §3.3, §3.4, §4.4)."""

    def test_squash_set_same_cycle_getReg_bypass(self):
        """Spec §3.3, §3.4, §4.4: setRegSquash cycle N → getReg cycle N returns 1 (sq_bypass)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # First mark bit 10 busy
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0
        # Cycle N: setRegSquash + getReg same cycle
        dut.setRegSquash_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        ready = dut.getReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        assert ready == 1  # sq_bypass
        dut.sim_tick()
        # Cycle N+1: state committed to 1
        assert dut.state_reg_scoreboard[10] == 1


# ---------------------------------------------------------------------------
# Spec §4.4 — Intra-group RAW bypass
# ---------------------------------------------------------------------------


class TestIntraGroupRAW:
    """Group 5: Intra-group RAW bypass (Spec §4.4)."""

    def test_earlier_unset_makes_getReg_return_0_same_cycle(self):
        """Spec §4.4: earlier unsetReg in same cycle → getReg returns 0 (unset_bypass)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # bit 10 is initially 1 (ready)
        # Cycle N: unsetReg_0_0 then getReg_0_0 for same phys_reg
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        ready = dut.getReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        assert ready == 0  # unset_bypass


# ---------------------------------------------------------------------------
# Spec §3.4 — getReg does NOT bypass pending_wb_set
# ---------------------------------------------------------------------------


class TestNoWBBypass:
    """Group 6: No WB bypass in getReg (Spec §3.4)."""

    def test_getReg_does_not_see_wb_set_same_cycle(self):
        """Spec §3.4: setReg cycle N → getReg cycle N returns state (no wb bypass)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # Mark bit 10 busy
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0
        # Cycle N: setReg + getReg same cycle
        dut.setReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        ready = dut.getReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        assert ready == 0  # NO wb bypass — state still 0
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 1


# ---------------------------------------------------------------------------
# Spec §2.3, §1.4 — isAlwaysReady short-circuit
# ---------------------------------------------------------------------------


class TestIsAlwaysReady:
    """Group 7: isAlwaysReady LUT short-circuit (Spec §2.3, §1.4)."""

    def test_misc_reg_always_ready_after_unset(self):
        """Spec §2.3: misc regs have isAlwaysReady=True; unsetReg is no-op."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_MISC

        dut = make_scoreboard()
        misc_base = dut.cfg_misc_base
        # unsetReg should be no-op
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_MISC, index=0, flat_index=misc_base))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[misc_base] == 1  # still ready

    def test_misc_reg_getReg_returns_1(self):
        """Spec §2.3, §1.4: getReg on misc reg returns 1 (short-circuit)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_MISC

        dut = make_scoreboard()
        misc_base = dut.cfg_misc_base
        ready = dut.getReg_0_0(PhysRegId(reg_class=REG_CLASS_MISC, index=0, flat_index=misc_base))
        assert ready == 1

    def test_misc_reg_setReg_no_op(self):
        """Spec §2.3: setReg on misc reg is no-op (already ready)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_MISC

        dut = make_scoreboard()
        misc_base = dut.cfg_misc_base
        dut.setReg_0_0(PhysRegId(reg_class=REG_CLASS_MISC, index=0, flat_index=misc_base))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[misc_base] == 1


# ---------------------------------------------------------------------------
# Spec §3.5, §4.5 — Write-port priority (squash > unset > wb)
# ---------------------------------------------------------------------------


class TestWritePortPriority:
    """Group 8: Write-port priority arbitration (Spec §3.5, §4.5)."""

    def test_squash_overrides_unset(self):
        """Spec §4.5: priority squash > unset. Both same cycle → state=1."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.setRegSquash_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 1  # squash wins

    def test_unset_overrides_wb(self):
        """Spec §4.5: priority unset > wb. Both same cycle → state=0."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # First make bit 10 = 0
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0
        # Now simultaneously unset (different slot) and wb set
        dut.unsetReg_1_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.setReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0  # unset wins


# ---------------------------------------------------------------------------
# Spec §2.2 — Multi-slot positional indexing
# ---------------------------------------------------------------------------


class TestMultiSlotPositional:
    """Group 9: Positional slot indexing (Spec §2.2)."""

    def test_each_unset_slot_writes_unique_pending_entry(self):
        """Spec §2.2: slot = i*MaxDestRegs + d; each slot maps to distinct pending entry."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.unsetReg_0_1(PhysRegId(reg_class=REG_CLASS_INT, index=11, flat_index=11))
        dut.unsetReg_1_0(PhysRegId(reg_class=REG_CLASS_INT, index=12, flat_index=12))
        # Check pending_unset slots
        assert dut.pending_unset[0 * 2 + 0].valid is True
        assert dut.pending_unset[0 * 2 + 0].phys_reg.flat_index == 10
        assert dut.pending_unset[0 * 2 + 1].valid is True
        assert dut.pending_unset[0 * 2 + 1].phys_reg.flat_index == 11
        assert dut.pending_unset[1 * 2 + 0].valid is True
        assert dut.pending_unset[1 * 2 + 0].phys_reg.flat_index == 12

    def test_each_wb_slot_writes_unique_pending_entry(self):
        """Spec §2.2: wb slot = w*MaxDestRegs + d."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        dut.setReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=20, flat_index=20))
        dut.setReg_0_1(PhysRegId(reg_class=REG_CLASS_INT, index=21, flat_index=21))
        dut.setReg_1_0(PhysRegId(reg_class=REG_CLASS_INT, index=22, flat_index=22))
        assert dut.pending_wb_set[0 * 2 + 0].valid is True
        assert dut.pending_wb_set[0 * 2 + 0].phys_reg.flat_index == 20
        assert dut.pending_wb_set[0 * 2 + 1].valid is True
        assert dut.pending_wb_set[0 * 2 + 1].phys_reg.flat_index == 21
        assert dut.pending_wb_set[1 * 2 + 0].valid is True
        assert dut.pending_wb_set[1 * 2 + 0].phys_reg.flat_index == 22

    def test_each_squash_slot_writes_unique_pending_entry(self):
        """Spec §2.2: sq slot = s*MaxDestRegs + d."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        dut.setRegSquash_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=30, flat_index=30))
        dut.setRegSquash_0_1(PhysRegId(reg_class=REG_CLASS_INT, index=31, flat_index=31))
        dut.setRegSquash_1_0(PhysRegId(reg_class=REG_CLASS_INT, index=32, flat_index=32))
        assert dut.pending_sq_set[0 * 2 + 0].valid is True
        assert dut.pending_sq_set[0 * 2 + 0].phys_reg.flat_index == 30
        assert dut.pending_sq_set[0 * 2 + 1].valid is True
        assert dut.pending_sq_set[0 * 2 + 1].phys_reg.flat_index == 31
        assert dut.pending_sq_set[1 * 2 + 0].valid is True
        assert dut.pending_sq_set[1 * 2 + 0].phys_reg.flat_index == 32


# ---------------------------------------------------------------------------
# Spec §1.2 — Multiple reads same cycle
# ---------------------------------------------------------------------------


class TestMultipleReads:
    """Group 10: Multiple getReg calls same cycle (Spec §1.2)."""

    def test_multiple_getReg_calls_same_cycle(self):
        """Spec §1.2: MaxRenameWidth × MaxSrcRegs read ports; each independent."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        # Multiple getReg calls same cycle
        r0 = dut.getReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))  # busy
        r1 = dut.getReg_0_1(PhysRegId(reg_class=REG_CLASS_INT, index=11, flat_index=11))  # ready
        r2 = dut.getReg_1_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))  # busy
        assert r0 == 0
        assert r1 == 1
        assert r2 == 0


# ---------------------------------------------------------------------------
# Spec §4.6 — End-to-end lifecycle example
# ---------------------------------------------------------------------------


class TestLifecycle:
    """Group 11: End-to-end readiness lifecycle (Spec §4.6, §5.1)."""

    def test_unset_then_set_lifecycle(self):
        """Spec §5.1: Free → unsetReg → Busy → setReg → Ready."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # Free (ready=1)
        assert dut.state_reg_scoreboard[10] == 1
        # Rename allocates → unsetReg
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0  # Busy
        # Producer completes → setReg
        dut.setReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 1  # Ready

    def test_squash_recovery_reverses_busy_to_ready(self):
        """Spec §5.3: Busy → setRegSquash → Ready (squash recovery)."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # Mark busy
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0
        # Squash recovery
        dut.setRegSquash_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 1


# ---------------------------------------------------------------------------
# Spec §1.3 — sb_reset_valid explicit reset
# ---------------------------------------------------------------------------


class TestSbResetValid:
    """Group 12: Explicit sb_reset pulse via CalleeIfcCL (Spec §1.3, §3.6).

    SB-1 fix: state_sb_reset_valid (plain int with <<=, a 5-layer violation)
    is replaced by a CalleeIfcCL `sb_reset` that buffers to pending_sb_reset
    (Layer 1); @update_ff commits pending → state and clears the pending flag
    (Layer 5). Mirrors the ic_squash pattern used across the CL model.
    """

    def test_sb_reset_is_callee_ifc_cl(self):
        """SB-1: sb_reset is a CalleeIfcCL with method + rdy."""
        from pymtl3 import CalleeIfcCL

        dut = make_scoreboard()
        assert isinstance(dut.sb_reset, CalleeIfcCL)
        assert callable(dut.sb_reset.method)
        assert callable(dut.sb_reset.rdy)

    def test_sb_reset_rdy_always_true(self):
        """SB-1: sb_reset.rdy() always True (always ready to accept pulse)."""
        dut = make_scoreboard()
        assert dut.sb_reset.rdy() is True

    def test_sb_reset_sets_pending_flag(self):
        """SB-1, Layer 1: calling sb_reset() sets pending_sb_reset = True."""
        dut = make_scoreboard()
        assert dut.pending_sb_reset is False
        dut.sb_reset()
        assert dut.pending_sb_reset is True

    def test_sb_reset_valid_sets_all_bits_to_1(self):
        """Spec §1.3, §3.6: sb_reset pulse → all bits = 1 at next edge."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # Mark some bits busy
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.unsetReg_0_1(PhysRegId(reg_class=REG_CLASS_INT, index=11, flat_index=11))
        dut.sim_tick()
        assert dut.state_reg_scoreboard[10] == 0
        assert dut.state_reg_scoreboard[11] == 0
        # Pulse sb_reset via CalleeIfcCL
        dut.sb_reset()
        dut.sim_tick()
        # All bits should be 1
        for e in range(dut.cfg_num_phys_regs):
            assert dut.state_reg_scoreboard[e] == 1

    def test_sb_reset_clears_pending_after_commit(self):
        """SB-1, Layer 5: pending_sb_reset cleared after @update_ff commit."""
        dut = make_scoreboard()
        dut.sb_reset()
        assert dut.pending_sb_reset is True
        dut.sim_tick()
        assert dut.pending_sb_reset is False

    def test_sb_reset_clears_all_pending_buffers(self):
        """Spec §3.6: sb_reset also clears pending_unset/wb_set/sq_set."""
        from o3.interfaces.types import PhysRegId, REG_CLASS_INT

        dut = make_scoreboard()
        # Pre-load some pending ops
        dut.unsetReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=10, flat_index=10))
        dut.setReg_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=20, flat_index=20))
        dut.setRegSquash_0_0(PhysRegId(reg_class=REG_CLASS_INT, index=30, flat_index=30))
        # Pulse reset same cycle (pending ops should be discarded)
        dut.sb_reset()
        dut.sim_tick()
        for slot in dut.pending_unset:
            assert slot.valid is False
        for slot in dut.pending_wb_set:
            assert slot.valid is False
        for slot in dut.pending_sq_set:
            assert slot.valid is False


# ---------------------------------------------------------------------------
# Spec §2.2 — Pending buffer sizing
# ---------------------------------------------------------------------------


class TestPendingSizing:
    """Group 13: Pending buffer sizing (Spec §2.2, §7)."""

    def test_pending_unset_sized_to_max_rename_width_x_max_dest_regs(self):
        """Spec §2.2: pending_unset has MaxRenameWidth × MaxDestRegs slots."""
        dut = make_scoreboard()
        assert len(dut.pending_unset) == dut.cfg_max_rename_width * dut.cfg_max_dest_regs

    def test_pending_wb_set_sized_to_wb_width_x_max_dest_regs(self):
        """Spec §2.2 as amended by ADR-0057 §7: pending_wb_set is the sum
        of the per-class production-peak partitions."""
        dut = make_scoreboard()
        assert len(dut.pending_wb_set) == sum(dut.cfg_wb_peak_per_class)
        assert len(dut.pending_wb_set) == dut.cfg_pending_wb_set_size

    def test_pending_sq_set_sized_to_squash_width_x_max_dest_regs(self):
        """Spec §2.2: pending_sq_set has SquashWidth × MaxDestRegs slots."""
        dut = make_scoreboard()
        assert len(dut.pending_sq_set) == dut.cfg_squash_width * dut.cfg_max_dest_regs


# ---------------------------------------------------------------------------
# Spec §7 — Design parameters
# ---------------------------------------------------------------------------


class TestDesignParams:
    """Group 14: Design parameters (Spec §7)."""

    def test_num_phys_regs_total(self):
        """Spec §7: NumPhysRegs = sum of all per-class counts + misc."""
        dut = make_scoreboard()
        expected = (
            dut.cfg_num_int
            + dut.cfg_num_float
            + dut.cfg_num_vec
            + dut.cfg_num_vecelem
            + dut.cfg_num_vecpred
            + dut.cfg_num_mat
            + dut.cfg_num_cc
            + dut.cfg_num_fflags
            + dut.cfg_num_misc
        )
        assert dut.cfg_num_phys_regs == expected

    def test_misc_base_after_renameable(self):
        """Spec §2.1: misc flat-index base = sum of renameable class counts."""
        dut = make_scoreboard()
        expected = (
            dut.cfg_num_int
            + dut.cfg_num_float
            + dut.cfg_num_vec
            + dut.cfg_num_vecelem
            + dut.cfg_num_vecpred
            + dut.cfg_num_mat
            + dut.cfg_num_cc
            + dut.cfg_num_fflags
        )
        assert dut.cfg_misc_base == expected


# ---------------------------------------------------------------------------
# Spec §1.1/§2.2 — Per-slot CalleeIfcCL method existence
# ---------------------------------------------------------------------------


class TestMethodExistence:
    """Group 15: Per-slot CalleeIfcCL methods exist (Spec §1.1, §1.2, §2.2)."""

    def test_unsetReg_methods_exist_for_all_slots(self):
        """Spec §1.1, §2.2: unsetReg_<i>_<d> for all (i, d)."""
        dut = make_scoreboard()
        for i in range(dut.cfg_max_rename_width):
            for d in range(dut.cfg_max_dest_regs):
                assert hasattr(dut, f"unsetReg_{i}_{d}"), (
                    f"missing unsetReg_{i}_{d}"
                )

    def test_setReg_methods_exist_for_all_slots(self):
        """Spec §1.1, §2.2: setReg_<w>_<d> for all (w, d)."""
        dut = make_scoreboard()
        for w in range(dut.cfg_wb_lanes):
            for d in range(dut.cfg_max_dest_regs):
                assert hasattr(dut, f"setReg_{w}_{d}"), (
                    f"missing setReg_{w}_{d}"
                )

    def test_setRegSquash_methods_exist_for_all_slots(self):
        """Spec §1.1, §2.2: setRegSquash_<s>_<d> for all (s, d)."""
        dut = make_scoreboard()
        for s in range(dut.cfg_squash_width):
            for d in range(dut.cfg_max_dest_regs):
                assert hasattr(dut, f"setRegSquash_{s}_{d}"), (
                    f"missing setRegSquash_{s}_{d}"
                )

    def test_getReg_methods_exist_for_all_slots(self):
        """Spec §1.2, §2.2: getReg_<i>_<s> for all (i, s)."""
        dut = make_scoreboard()
        for i in range(dut.cfg_max_rename_width):
            for s in range(dut.cfg_max_src_regs):
                assert hasattr(dut, f"getReg_{i}_{s}"), (
                    f"missing getReg_{i}_{s}"
                )
