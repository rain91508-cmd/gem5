"""ScoreboardCL ADR 0033 tests: setProducer / getProducer interfaces.

ADR 0033 §2, §11: Scoreboard extends each entry to {ready, producer_id}.
- setProducer(flat_index, producer_global_id) — CalleeIfcCL, buffered (Dispatch → Scoreboard)
- getProducer(flat_index) -> (ready, producer_id) — combinational query (Dispatch → Scoreboard)

Write path (ADR 0033 §2):
- Rename (unsetReg): marks ready=False; does NOT set producer_id
- Dispatch (setProducer): writes producer_id via pending buffer
- WriteBack (setReg): marks ready=True; clears producer_id

getProducer returns (ready, producer_id) tuple (2026-07-19 grill resolution).
The `ready` bit is the guard for `producer_id` validity — when ready=True,
producer_id is stale and MUST NOT be used; when ready=False, producer_id is
meaningful (0..63, all valid; no sentinel collision with global_id=0).
getProducer bypass: same-cycle setProducer visibility (reads pending_set_producer),
mirroring getReg's pending_unset bypass pattern.
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_scoreboard
from o3.interfaces.types import PhysRegId, REG_CLASS_INT


def _mk_phys(flat):
    """Build a PhysRegId with the given flat_index."""
    return PhysRegId(reg_class=REG_CLASS_INT, index=flat, flat_index=flat)


# ---------------------------------------------------------------------------
# 1. Interface existence
# ---------------------------------------------------------------------------

class TestInterfaceExistence:
    """ADR 0033 §11: setProducer and getProducer interfaces exist on ScoreboardCL."""

    def test_set_producer_port_exists(self):
        """setProducer CalleeIfcCL exists."""
        dut = make_scoreboard()
        assert hasattr(dut, "set_producer"), \
            "ADR 0033 §11: set_producer CalleeIfcCL must exist"

    def test_get_producer_port_exists(self):
        """getProducer CalleeIfcCL exists."""
        dut = make_scoreboard()
        assert hasattr(dut, "get_producer"), \
            "ADR 0033 §11: get_producer CalleeIfcCL must exist"


# ---------------------------------------------------------------------------
# 2. state_producer_id initialization and reset
# ---------------------------------------------------------------------------

class TestProducerIdInit:
    """ADR 0033 §2: state_producer_id[NumPhysRegs] init to 0, reset to 0."""

    def test_state_producer_id_exists(self):
        """state_producer_id array exists."""
        dut = make_scoreboard()
        assert hasattr(dut, "state_producer_id"), \
            "state_producer_id array must exist"

    def test_state_producer_id_all_zero_after_reset(self):
        """All producer_ids are 0 after reset."""
        dut = make_scoreboard()
        for e in range(dut.cfg_num_phys_regs):
            assert dut.state_producer_id[e] == 0, \
                f"producer_id[{e}] != 0 after reset"


# ---------------------------------------------------------------------------
# 3. setProducer — buffered write (visible next cycle)
# ---------------------------------------------------------------------------

class TestSetProducer:
    """ADR 0033 §2, §11: setProducer(flat_index, producer_global_id) buffers
    to pending_set_producer; @update_ff commits to state_producer_id.
    Visible at N+1, NOT at N (same as unsetReg/setReg timing).
    """

    def test_set_producer_visible_next_cycle(self):
        """setProducer at cycle N → state_producer_id[flat] = gid at N+1."""
        dut = make_scoreboard()
        dut.set_producer(flat_index=10, producer_global_id=5)
        # Same cycle: not yet committed
        assert dut.state_producer_id[10] == 0
        dut.sim_tick()
        # Next cycle: committed
        assert dut.state_producer_id[10] == 5

    def test_set_producer_not_visible_same_cycle(self):
        """setProducer is buffered — state unchanged in the same cycle."""
        dut = make_scoreboard()
        dut.set_producer(flat_index=20, producer_global_id=42)
        assert dut.state_producer_id[20] == 0

    def test_set_producer_overwrites_previous(self):
        """Second setProducer on same reg overwrites the first."""
        dut = make_scoreboard()
        dut.set_producer(10, 5)
        dut.sim_tick()
        assert dut.state_producer_id[10] == 5
        dut.set_producer(10, 30)
        dut.sim_tick()
        assert dut.state_producer_id[10] == 30


# ---------------------------------------------------------------------------
# 4. getProducer — combinational query with same-cycle bypass
# ---------------------------------------------------------------------------

class TestGetProducer:
    """ADR 0033 §11: getProducer(flat_index) -> (ready, producer_id) is a
    combinational query. Reads state_producer_id + pending_set_producer bypass
    (same-cycle visibility). The `ready` bit guards producer_id validity —
    when ready=True, producer_id is stale (no producer to wait for).
    """

    def test_get_producer_returns_ready_after_reset(self):
        """getProducer returns (ready=True, _) for all regs after reset.

        After reset all phys regs are ready; producer_id is irrelevant (0
        by init, but masked by ready=True).
        """
        dut = make_scoreboard()
        for e in range(0, dut.cfg_num_phys_regs, 37):  # sample every 37th
            ready, pid = dut.get_producer(e)
            assert ready is True or ready == 1, \
                f"get_producer({e}) ready bit must be True/1 after reset, got {ready!r}"

    def test_get_producer_returns_committed_value_when_not_ready(self):
        """After setProducer + tick, getProducer returns (ready=False, pid)."""
        dut = make_scoreboard()
        # Mark reg 10 as not-ready via unsetReg (Rename path)
        dut.unsetReg[0][0](_mk_phys(10))
        dut.sim_tick()
        # Now set producer_id=7 (Dispatch path)
        dut.set_producer(10, 7)
        dut.sim_tick()
        ready, pid = dut.get_producer(10)
        assert ready is False or ready == 0, \
            f"ready must be False/0 after unset+setProducer, got {ready!r}"
        assert pid == 7

    def test_get_producer_same_cycle_bypass(self):
        """getProducer sees pending_set_producer in the SAME cycle (bypass).

        This mirrors getReg's pending_unset bypass (Spec §3.4, §4.4).
        Without bypass, Dispatch couldn't resolve intra-batch producers.
        """
        dut = make_scoreboard()
        # Mark reg 10 as not-ready first so producer_id is meaningful
        dut.unsetReg[0][0](_mk_phys(10))
        dut.sim_tick()
        # Cycle N: setProducer(10, 7) — pending, not yet committed
        dut.set_producer(10, 7)
        # Same cycle: getProducer should see (not-ready, 7) via pending bypass
        ready, pid = dut.get_producer(10)
        assert ready is False or ready == 0, "ready must be False/0 (unset+pending setProducer)"
        assert pid == 7, \
            f"getProducer must bypass pending_set_producer (same-cycle visibility), got pid={pid}"

    def test_get_producer_bypass_overrides_stale_state(self):
        """Same-cycle setProducer bypass overrides stale state_producer_id."""
        dut = make_scoreboard()
        # Mark reg 10 as not-ready
        dut.unsetReg[0][0](_mk_phys(10))
        dut.sim_tick()
        # Commit producer_id=5
        dut.set_producer(10, 5)
        dut.sim_tick()
        assert dut.state_producer_id[10] == 5
        # Same cycle: setProducer(10, 99) — pending overrides committed
        dut.set_producer(10, 99)
        ready, pid = dut.get_producer(10)
        assert pid == 99
        assert ready is False or ready == 0

    # -------------------------------------------------------------------
    # ADR 0033 §2 sentinel rationale (2026-07-19 grill resolution):
    # global IQ ID 0 IS a valid producer (Int cluster, local_idx=0, base=0).
    # The `ready` bit eliminates the previous `producer_gid == 0` sentinel.
    # -------------------------------------------------------------------

    def test_get_producer_global_id_zero_is_valid_when_not_ready(self):
        """RED→GREEN: producer_id=0 (IntIQ slot 0) is valid when ready=False.

        Bug scenario before fix: Dispatch's `if producer_gid == 0: continue`
        treated global_id=0 as 'no producer', so IntIQ slot 0's consumers
        never got iq_set_dependency → never decremented pending_src_count →
        issued immediately reading stale PhysRegFile value.

        After fix: Dispatch uses `ready` as the guard; producer_id=0 is a
        real producer (IntIQ slot 0). The consumer's pending_src_count gets
        the iq_set_dependency increment.
        """
        dut = make_scoreboard()
        # Mark reg 10 as not-ready
        dut.unsetReg[0][0](_mk_phys(10))
        dut.sim_tick()
        # Set producer_id=0 (a valid producer — IntIQ slot 0)
        dut.set_producer(10, 0)
        dut.sim_tick()
        # getProducer must return (not-ready, 0) — NOT (ready, 0)
        ready, pid = dut.get_producer(10)
        assert ready is False or ready == 0, \
            f"ready must be False/0 (reg is unset); producer_id=0 is a valid producer. got ready={ready!r}"
        assert pid == 0, f"producer_id must be 0 (IntIQ slot 0), got {pid}"


# ---------------------------------------------------------------------------
# 5. setReg clears producer_id (WriteBack path)
# ---------------------------------------------------------------------------

class TestSetRegClearsProducerId:
    """ADR 0033 §2: WriteBack (setReg) marks ready=True AND clears producer_id.
    The producer has completed; no one should reference producer_id anymore.
    """

    def test_set_reg_clears_producer_id(self):
        """setReg[w][d] at cycle N → producer_id cleared at N+1."""
        dut = make_scoreboard()
        # Set producer_id=5 on reg 10
        dut.set_producer(10, 5)
        dut.sim_tick()
        assert dut.state_producer_id[10] == 5
        # Fire setReg[0][0] on reg 10 (marks ready=True, should clear producer_id)
        dut.setReg[0][0](_mk_phys(10))
        dut.sim_tick()
        # producer_id should be cleared
        assert dut.state_producer_id[10] == 0
        # ready bit should be set
        assert dut.state_reg_scoreboard[10] == 1

    def test_wb_set_req_clears_producer_id(self):
        """wb_set_req (bundle path) also clears producer_id."""
        dut = make_scoreboard()
        dut.set_producer(20, 15)
        dut.sim_tick()
        assert dut.state_producer_id[20] == 15
        # wb_set_req takes the flat_index (int) — the same form
        # WriteBack passes (ADR 0025; producer normalization 2026-12-03
        # removed the legacy PhysRegId arm).
        dut.wb_set_req(20)
        dut.sim_tick()
        assert dut.state_producer_id[20] == 0
        assert dut.state_reg_scoreboard[20] == 1


# ---------------------------------------------------------------------------
# 6. setRegSquash clears producer_id (squash restore path)
# ---------------------------------------------------------------------------

class TestSetRegSquashClearsProducerId:
    """ADR 0033 §2, §8: setRegSquash restores OLD phys reg (ready=True,
    producer_id cleared). The stale producer_id on the NEW phys reg is left
    as-is (per §8 — safe due to Rename→Dispatch pipeline latency).
    """

    def test_set_reg_squash_clears_producer_id(self):
        """setRegSquash[s][d] clears producer_id on the restored reg."""
        dut = make_scoreboard()
        dut.set_producer(30, 12)
        dut.sim_tick()
        assert dut.state_producer_id[30] == 12
        # Fire setRegSquash[0][0] on reg 30
        dut.setRegSquash[0][0](_mk_phys(30))
        dut.sim_tick()
        assert dut.state_producer_id[30] == 0
        assert dut.state_reg_scoreboard[30] == 1


# ---------------------------------------------------------------------------
# 7. unsetReg does NOT clear producer_id (Rename path)
# ---------------------------------------------------------------------------

class TestUnsetRegPreservesProducerId:
    """ADR 0033 §2: Rename (unsetReg) marks ready=False but does NOT set
    producer_id. The producer_id from a previous setProducer persists until
    overwritten by Dispatch's setProducer or cleared by setReg/setRegSquash.
    """

    def test_unset_reg_preserves_producer_id(self):
        """unsetReg marks ready=False but leaves producer_id unchanged."""
        dut = make_scoreboard()
        # Set producer_id=8 on reg 10
        dut.set_producer(10, 8)
        dut.sim_tick()
        assert dut.state_producer_id[10] == 8
        # Fire unsetReg[0][0] on reg 10
        dut.unsetReg[0][0](_mk_phys(10))
        dut.sim_tick()
        # ready bit should be 0 (unset)
        assert dut.state_reg_scoreboard[10] == 0
        # producer_id should still be 8 (NOT cleared)
        assert dut.state_producer_id[10] == 8


# ---------------------------------------------------------------------------
# 8. pending_set_producer buffer
# ---------------------------------------------------------------------------

class TestPendingSetProducerBuffer:
    """ADR 0033 §2: setProducer buffers to pending_set_producer.
    @update_ff commits and clears. Buffer has bounded capacity.
    """

    def test_pending_set_producer_exists(self):
        """pending_set_producer buffer exists."""
        dut = make_scoreboard()
        assert hasattr(dut, "pending_set_producer"), \
            "pending_set_producer buffer must exist"

    def test_set_producer_buffers_to_pending(self):
        """setProducer writes to pending_set_producer (not state directly)."""
        dut = make_scoreboard()
        dut.set_producer(10, 5)
        # pending_set_producer should have a pending entry
        found = False
        for slot in dut.pending_set_producer:
            if slot.valid and slot.flat_index == 10 and slot.producer_global_id == 5:
                found = True
                break
        assert found, "setProducer should buffer to pending_set_producer"

    def test_pending_cleared_after_tick(self):
        """pending_set_producer is cleared after @update_ff commits."""
        dut = make_scoreboard()
        dut.set_producer(10, 5)
        dut.sim_tick()
        for slot in dut.pending_set_producer:
            assert not slot.valid, \
                "pending_set_producer should be cleared after tick"


# ---------------------------------------------------------------------------
# 9. Reset clears producer_id
# ---------------------------------------------------------------------------

class TestResetClearsProducerId:
    """ADR 0033 §2: reset clears all producer_ids to 0."""

    def test_sim_reset_clears_producer_id(self):
        """sim_reset() clears all state_producer_id to 0."""
        dut = make_scoreboard()
        # Set some producer_ids
        dut.set_producer(10, 5)
        dut.set_producer(20, 10)
        dut.sim_tick()
        assert dut.state_producer_id[10] == 5
        assert dut.state_producer_id[20] == 10
        # Reset
        dut.sim_reset()
        for e in range(dut.cfg_num_phys_regs):
            assert dut.state_producer_id[e] == 0

    def test_sb_reset_clears_producer_id(self):
        """sb_reset CalleeIfcCL also clears producer_id."""
        dut = make_scoreboard()
        dut.set_producer(15, 3)
        dut.sim_tick()
        assert dut.state_producer_id[15] == 3
        # Fire sb_reset
        dut.sb_reset()
        dut.sim_tick()
        for e in range(dut.cfg_num_phys_regs):
            assert dut.state_producer_id[e] == 0
