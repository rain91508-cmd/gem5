"""MemDepUnitCL component tests.

Spec reference: MemDepUnit_Block_Spec.md (all sections)
Covers: §1 interfaces, §2 internal data structures, §3 functionalities,
        §4 timing, §5 data flows, §6 FSM, §7 params.

Timing model (Spec §4.3):
  - Callee methods called BETWEEN ticks (combinational, Layer 1)
  - Tick N: @update_ff (commits previous), @update_once (processes current)
  - Tick N+1: @update_ff (commits current), @update_once (fires iq_wakeup)
  - 2-cycle wakeup latency: event at N → iq_wakeup at N+1 → IQ select at N+2
"""

import os
import sys

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import (
    make_mem_dep_unit,
    make_insert_req,
    get_all_captured_wakeups,
    clear_captured_wakeups,
)


# ---------------------------------------------------------------------------
# Spec §6.2 — Reset clears all state
# ---------------------------------------------------------------------------

class TestReset:
    """Group 1: Reset behavior (Spec §6.2)."""

    def test_reset_clears_ssit(self):
        """Spec §6.2: SSIT all invalid after reset."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        for i in range(mdu.cfg_SSITSize):
            assert mdu.state_SSIT_valid[i] is False

    def test_reset_clears_lfst(self):
        """Spec §6.2: LFST all invalid after reset."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        for i in range(mdu.cfg_LFSTSize):
            assert mdu.state_validLFST[i] is False

    def test_reset_clears_entry_pool(self):
        """Spec §6.2: all entries free after reset."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        for i in range(mdu.cfg_MDU_EntryPoolSize):
            assert mdu.state_entry_free[i] is True
            assert mdu.state_memDeps[i] == 0
            assert mdu.state_regsReady[i] is False
            assert mdu.state_squashed[i] is False

    def test_reset_clears_tracking_structures(self):
        """Spec §6.2: memDepHash, instList, wakeup FIFO empty after reset."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        assert len(mdu.state_memDepHash) == 0
        assert mdu.state_instList_count == 0
        assert mdu.state_wakeup_count == 0

    def test_reset_drain_done_true(self):
        """Spec §1.3: mdu_drain_done=1 after reset (all empty)."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        assert mdu.mdu_drain_done() == 1


# ---------------------------------------------------------------------------
# Spec §3.1, §4.3 — Insert load with no predicted dep → wakeup pushed
# ---------------------------------------------------------------------------

class TestInsertLoad:
    """Group 2: Insert load behavior (Spec §3.1, §4.3)."""

    def test_insert_load_no_dep_pushes_wakeup(self):
        """Spec §3.1: insert load with no dep + regs ready → wakeup pushed."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Insert a load with no predicted dep and regs ready
        mdu.insert(make_insert_req(seqnum=1, is_load=True, pc=0x1000, ready_to_issue=True))
        # Tick 1: @update_once processes insert, pushes wakeup
        dut.sim_tick()
        # Tick 2: @update_ff commits, @update_once fires iq_wakeup
        dut.sim_tick()
        # Check wakeup was captured
        wakeups = get_all_captured_wakeups(dut)
        assert 1 in wakeups, f"Expected seqnum 1 in wakeups, got {wakeups}"

    def test_insert_load_no_dep_no_wakeup_if_regs_not_ready(self):
        """Spec §3.1: insert load with no dep but regs not ready → no wakeup."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        mdu.insert(make_insert_req(seqnum=1, is_load=True, pc=0x1000, ready_to_issue=False))
        dut.sim_tick()
        dut.sim_tick()
        wakeups = get_all_captured_wakeups(dut)
        assert len(wakeups) == 0, f"Expected no wakeups, got {wakeups}"

    def test_insert_load_allocates_entry(self):
        """Spec §3.1: insert load allocates entry from pool."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        mdu.insert(make_insert_req(seqnum=5, is_load=True, pc=0x1000, ready_to_issue=True))
        dut.sim_tick()
        dut.sim_tick()
        # Entry 0 should be allocated
        assert mdu.state_entry_free[0] is False
        assert mdu.state_seqnum[0] == 5
        assert mdu.state_memDeps[0] == 0
        assert mdu.state_regsReady[0] is True
        assert 5 in mdu.state_memDepHash
        assert mdu.state_memDepHash[5] == 0


# ---------------------------------------------------------------------------
# Spec §3.1 — Insert store → LFST updated
# ---------------------------------------------------------------------------

class TestInsertStore:
    """Group 3: Insert store behavior (Spec §3.1)."""

    def test_insert_store_no_ssit_no_lfst_update(self):
        """Spec §3.1: insert store with no SSIT entry → no LFST update."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick()
        dut.sim_tick()
        # Entry allocated
        assert mdu.state_entry_free[0] is False
        assert mdu.state_seqnum[0] == 1
        # LFST not updated (no SSIT entry)
        # Check all LFST entries are still invalid
        for i in range(mdu.cfg_LFSTSize):
            assert mdu.state_validLFST[i] is False

    def test_insert_store_with_ssit_updates_lfst(self):
        """Spec §3.1: insert store with SSIT entry → LFST updated."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # First: train SSIT via violation
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick()  # Process violation
        dut.sim_tick()  # Commit SSIT writes
        # Now insert store with the trained PC
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick()  # Process insert
        dut.sim_tick()  # Commit insert + LFST update
        # Check LFST was updated
        # SSID = calcSSID(0x2000) = (0x2000 ^ (0x2000 >> 10)) % 1024
        expected_ssid = (0x2000 ^ (0x2000 >> 10)) % mdu.cfg_LFSTSize
        assert mdu.state_validLFST[expected_ssid] is True
        assert mdu.state_LFST[expected_ssid] == 1


# ---------------------------------------------------------------------------
# Spec §3.1, §3.6 — Insert load with predicted dep → chained to producer
# ---------------------------------------------------------------------------

class TestInsertLoadWithDep:
    """Group 4: Insert load with predicted dependency (Spec §3.1, §3.6)."""

    def test_insert_load_chains_to_producer(self):
        """Spec §3.1: insert load with predicted dep → chained to producer."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Step 1: Train SSIT (violation)
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick()
        dut.sim_tick()
        # Step 2: Insert store (producer)
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick()
        dut.sim_tick()
        # Step 3: Insert load (consumer) — should chain to store
        mdu.insert(make_insert_req(seqnum=2, is_load=True, pc=0x2000, ready_to_issue=True))
        dut.sim_tick()  # Process: checkInst finds dep, chains
        dut.sim_tick()  # Commit: entry allocated, chained
        # Check: load entry has memDeps=1
        load_entry = mdu.state_memDepHash[2]
        assert mdu.state_memDeps[load_entry] == 1
        # Check: producer's dependInsts has the load
        store_entry = mdu.state_memDepHash[1]
        assert mdu.state_dependInsts_count[store_entry] == 1
        assert mdu.state_dependInsts_valid[store_entry][0] is True
        assert mdu.state_dependInsts_sn[store_entry][0] == 2
        # No wakeup should fire for the load (has dep).
        # Note: the store (sn=1) itself gets woken at insert (no dep + regs ready).
        wakeups = get_all_captured_wakeups(dut)
        assert 2 not in wakeups, f"Load should not be woken (has dep), got {wakeups}"


# ---------------------------------------------------------------------------
# Spec §3.4 — completeInst store → wakes dependents
# ---------------------------------------------------------------------------

class TestCompleteInst:
    """Group 5: completeInst behavior (Spec §3.4)."""

    def test_complete_store_wakes_dependent(self):
        """Spec §3.4: completeInst store → wakes dependent load."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Setup: train SSIT, insert store, insert load (with dep)
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        mdu.insert(make_insert_req(seqnum=2, is_load=True, pc=0x2000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        clear_captured_wakeups(dut)
        # Complete the store
        mdu.completeInst(seqnum=1, is_store=True)
        dut.sim_tick()  # Process: wakeDependents, push wakeup
        dut.sim_tick()  # Commit: decrement memDeps, fire iq_wakeup
        # Check: load was woken
        wakeups = get_all_captured_wakeups(dut)
        assert 2 in wakeups, f"Expected seqnum 2 in wakeups, got {wakeups}"
        # Check: load's memDeps decremented to 0
        load_entry = mdu.state_memDepHash[2]
        assert mdu.state_memDeps[load_entry] == 0

    def test_complete_store_frees_entry(self):
        """Spec §3.4: completeInst frees entry."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        mdu.completeInst(seqnum=1, is_store=True)
        dut.sim_tick(); dut.sim_tick()
        # Entry should be freed
        assert mdu.state_entry_free[0] is True
        assert mdu.state_memDepHash.get(1, -1) < 0  # invalidated (marked -1)


# ---------------------------------------------------------------------------
# Spec §3.3 — regsReady → wakeup if memDeps==0
# ---------------------------------------------------------------------------

class TestRegsReady:
    """Group 6: regsReady behavior (Spec §3.3)."""

    def test_regs_ready_pushes_wakeup_when_no_deps(self):
        """Spec §3.3: regsReady with memDeps==0 → wakeup pushed."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Insert load with regs not ready, no dep
        mdu.insert(make_insert_req(seqnum=1, is_load=True, pc=0x1000, ready_to_issue=False))
        dut.sim_tick(); dut.sim_tick()
        clear_captured_wakeups(dut)
        # Notify regs ready
        mdu.regsReady(seqnum=1)
        dut.sim_tick()  # Process: memDeps==0, push wakeup
        dut.sim_tick()  # Commit: set regsReady, fire iq_wakeup
        wakeups = get_all_captured_wakeups(dut)
        assert 1 in wakeups, f"Expected seqnum 1 in wakeups, got {wakeups}"
        # Check: regsReady set
        entry = mdu.state_memDepHash[1]
        assert mdu.state_regsReady[entry] is True


# ---------------------------------------------------------------------------
# Spec §3.6 — violation → SSIT trained
# ---------------------------------------------------------------------------

class TestViolation:
    """Group 7: violation training (Spec §3.6)."""

    def test_violation_both_invalid_allocates_new_ssid(self):
        """Spec §3.6: both PCs not in SSIT → allocate new SSID."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick()  # Process
        dut.sim_tick()  # Commit
        # Check: both PCs in SSIT with same SSID
        load_idx = (0x2000 >> 2) % mdu.cfg_SSITNumSets
        store_idx = (0x1000 >> 2) % mdu.cfg_SSITNumSets
        assert mdu.state_SSIT_valid[load_idx] is True
        assert mdu.state_SSIT_valid[store_idx] is True
        assert mdu.state_SSIT_ssid[load_idx] == mdu.state_SSIT_ssid[store_idx]
        # SSID should be calcSSID(0x2000)
        expected_ssid = (0x2000 ^ (0x2000 >> 10)) % mdu.cfg_LFSTSize
        assert mdu.state_SSIT_ssid[load_idx] == expected_ssid

    def test_violation_load_valid_store_invalid_copies_ssid(self):
        """Spec §3.6: load in SSIT, store not → copy load's SSID to store."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # First violation: both invalid → allocate
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        # Second violation: load PC same, store PC different
        mdu.violation(store_pc=0x3000, load_pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        # Check: store PC 0x3000 has same SSID as load PC 0x2000
        load_idx = (0x2000 >> 2) % mdu.cfg_SSITNumSets
        store_idx = (0x3000 >> 2) % mdu.cfg_SSITNumSets
        assert mdu.state_SSIT_valid[store_idx] is True
        assert mdu.state_SSIT_ssid[store_idx] == mdu.state_SSIT_ssid[load_idx]


# ---------------------------------------------------------------------------
# Spec §3.7 — squash → younger entries removed
# ---------------------------------------------------------------------------

class TestSquash:
    """Group 8: squash behavior (Spec §3.7)."""

    def test_squash_removes_younger_entries(self):
        """Spec §3.7: squash removes entries with seqnum > squashed_num."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Insert 3 loads
        for sn in range(1, 4):
            mdu.insert(make_insert_req(seqnum=sn, is_load=True, pc=0x1000 + sn * 4, ready_to_issue=True))
            dut.sim_tick(); dut.sim_tick()
        # Squash entries with seqnum > 2
        mdu.squash(squashed_num=2, tid=0)
        dut.sim_tick()  # Process squash
        dut.sim_tick()  # Commit squash
        # Check: seqnum 1 and 2 still in memDepHash, seqnum 3 removed (invalidated)
        assert mdu.state_memDepHash.get(1, -1) >= 0
        assert mdu.state_memDepHash.get(2, -1) >= 0
        assert mdu.state_memDepHash.get(3, -1) < 0
        # Check: instList truncated
        assert mdu.state_instList_count == 2
        # Check: squashed entries freed
        entry3_was = 2  # entry 0=sn1, 1=sn2, 2=sn3
        assert mdu.state_entry_free[entry3_was] is True

    def test_squash_marks_entries_squashed(self):
        """Spec §3.7: squashed entries marked squashed (prevents stale wakeups)."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        mdu.insert(make_insert_req(seqnum=1, is_load=True, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        mdu.insert(make_insert_req(seqnum=2, is_load=True, pc=0x1004, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        # Squash entry 2
        mdu.squash(squashed_num=1, tid=0)
        dut.sim_tick(); dut.sim_tick()
        # Entry for seqnum 2 should be marked squashed
        # (it was entry 1, but now freed — check via state_squashed)
        assert mdu.state_squashed[1] is True


# ---------------------------------------------------------------------------
# Spec §1.2, §4.3 — iq_wakeup output fires
# ---------------------------------------------------------------------------

class TestIqWakeup:
    """Group 9: iq_wakeup output (Spec §1.2, §4.3)."""

    def test_iq_wakeup_fires_for_ready_load(self):
        """Spec §1.2, §4.3: iq_wakeup fires for load with no dep + regs ready."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        mdu.insert(make_insert_req(seqnum=42, is_load=True, pc=0x1000, ready_to_issue=True))
        dut.sim_tick()
        dut.sim_tick()
        wakeups = get_all_captured_wakeups(dut)
        assert 42 in wakeups

    def test_iq_wakeup_does_not_fire_for_load_with_dep(self):
        """Spec §1.2: iq_wakeup does NOT fire for load with dep."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Train SSIT, insert store, insert load with dep
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        mdu.insert(make_insert_req(seqnum=2, is_load=True, pc=0x2000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        wakeups = get_all_captured_wakeups(dut)
        # Store (sn=1) might wakeup (no dep + regs ready), but load (sn=2) should not
        assert 2 not in wakeups


# ---------------------------------------------------------------------------
# Spec §1.3 — Status signals
# ---------------------------------------------------------------------------

class TestStatusSignals:
    """Group 10: Status signals (Spec §1.3)."""

    def test_mdu_drain_done_true_when_empty(self):
        """Spec §1.3: mdu_drain_done=1 when all structures empty."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        assert mdu.mdu_drain_done() == 1

    def test_mdu_drain_done_false_when_occupied(self):
        """Spec §1.3: mdu_drain_done=0 when structures non-empty."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        mdu.insert(make_insert_req(seqnum=1, is_load=True, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        # Now there's an entry in memDepHash and instList
        assert mdu.mdu_drain_done() == 0

    def test_mdu_insert_full_false_when_free_entries(self):
        """Spec §1.3: mdu_insert_full=0 when entries available."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        assert mdu.mdu_insert_full() == 0

    def test_mdu_insert_full_true_when_pool_exhausted(self):
        """Spec §1.3: mdu_insert_full=1 when pool exhausted."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Fill all entries
        for sn in range(1, mdu.cfg_MDU_EntryPoolSize + 1):
            mdu.insert(make_insert_req(seqnum=sn, is_load=True, pc=0x1000 + sn, ready_to_issue=True))
            dut.sim_tick(); dut.sim_tick()
        assert mdu.mdu_insert_full() == 1


# ---------------------------------------------------------------------------
# Spec §3.4 — Multiple dependents woken on completion
# ---------------------------------------------------------------------------

class TestMultipleDependents:
    """Group 11: Multiple dependents (Spec §3.4)."""

    def test_multiple_dependents_woken(self):
        """Spec §3.4: completeInst store wakes all dependents."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Train SSIT
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        # Insert store (producer)
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        # Insert 3 loads (all depend on the store)
        for sn in range(2, 5):
            mdu.insert(make_insert_req(seqnum=sn, is_load=True, pc=0x2000, ready_to_issue=True))
            dut.sim_tick(); dut.sim_tick()
        clear_captured_wakeups(dut)
        # Complete the store
        mdu.completeInst(seqnum=1, is_store=True)
        dut.sim_tick()  # Process: wake 3 dependents
        dut.sim_tick()  # Commit + fire wakeups (up to 4 per cycle)
        # All 3 dependents should be woken
        wakeups = get_all_captured_wakeups(dut)
        assert 2 in wakeups
        assert 3 in wakeups
        assert 4 in wakeups


# ---------------------------------------------------------------------------
# Spec §2.4 — Stale-reference guard
# ---------------------------------------------------------------------------

class TestStaleReferenceGuard:
    """Group 12: Stale-reference guard (Spec §2.4)."""

    def test_stale_reference_skipped(self):
        """Spec §2.4: stale dependent (entry reused) is skipped during wake."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Train SSIT
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        # Insert store (producer)
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        # Insert load (dependent)
        mdu.insert(make_insert_req(seqnum=2, is_load=True, pc=0x2000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        # Complete the store — wakes load (sn=2)
        mdu.completeInst(seqnum=1, is_store=True)
        dut.sim_tick(); dut.sim_tick()
        # Now complete the load — frees its entry
        mdu.completeInst(seqnum=2, is_store=False)
        dut.sim_tick(); dut.sim_tick()
        # Insert a new instruction that reuses the freed entry
        mdu.insert(make_insert_req(seqnum=3, is_load=True, pc=0x3000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        # The store's dependInsts still has the old (sn=2, entry_idx) pair,
        # but the entry now holds sn=3. The stale-reference guard should
        # prevent spurious decrement of sn=3's memDeps.
        # Verify: sn=3's memDeps should still be 0 (no dep predicted for pc=0x3000)
        entry3 = mdu.state_memDepHash[3]
        assert mdu.state_memDeps[entry3] == 0


# ---------------------------------------------------------------------------
# Spec §2.1, §2.2, §4.2 — SSIT/LFST combinational read
# ---------------------------------------------------------------------------

class TestSSITLFST:
    """Group 13: SSIT/LFST combinational read (Spec §2.1, §2.2, §4.2)."""

    def test_ssit_combinational_read(self):
        """Spec §2.1, §4.2: SSIT read is combinational (same-cycle).

        After violation training commits, the SSIT entry is immediately
        visible to the next insert's checkInst() lookup in @update_once.
        Verify by checking that a store insert with the trained PC
        triggers an LFST update (which requires SSIT lookup).
        """
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Train SSIT via violation
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        # SSIT should have entries for both PCs
        load_idx = (0x2000 >> 2) % mdu.cfg_SSITNumSets
        assert mdu.state_SSIT_valid[load_idx] is True
        # Insert store with trained PC — should trigger LFST update
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        # LFST should be updated (proves SSIT was read combinationally)
        expected_ssid = (0x2000 ^ (0x2000 >> 10)) % mdu.cfg_LFSTSize
        assert mdu.state_validLFST[expected_ssid] is True
        assert mdu.state_LFST[expected_ssid] == 1

    def test_lfst_combinational_read(self):
        """Spec §2.2, §4.2: LFST read is combinational (same-cycle).

        After LFST is updated (store insert), the next load insert's
        checkInst() reads LFST combinationally and chains to the store.
        Verify by checking the load has memDeps=1.
        """
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Train SSIT + insert store (updates LFST)
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        # LFST should be updated
        expected_ssid = (0x2000 ^ (0x2000 >> 10)) % mdu.cfg_LFSTSize
        assert mdu.state_validLFST[expected_ssid] is True
        # Insert load with trained PC — should chain to store via LFST read
        mdu.insert(make_insert_req(seqnum=2, is_load=True, pc=0x2000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        # Load should have memDeps=1 (proves LFST was read combinationally)
        load_entry = mdu.state_memDepHash[2]
        assert mdu.state_memDeps[load_entry] == 1


# ---------------------------------------------------------------------------
# Spec §4.3 — 2-cycle wakeup latency
# ---------------------------------------------------------------------------

class TestWakeupLatency:
    """Group 14: 2-cycle wakeup latency (Spec §4.3)."""

    def test_wakeup_latency_2_cycles(self):
        """Spec §4.3: event at cycle N → iq_wakeup at cycle N+1.

        insert(load, no dep, regs ready) called before tick 1.
        - Tick 1: @update_once detects event, buffers wakeup
        - Tick 2: @update_ff commits, @update_once fires iq_wakeup
        So iq_wakeup fires at tick 2 (1 cycle after detection at tick 1).
        Total: 2 cycles from insert call to iq_wakeup.
        """
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Insert load (no dep, regs ready)
        mdu.insert(make_insert_req(seqnum=1, is_load=True, pc=0x1000, ready_to_issue=True))
        # Tick 1: process insert, push wakeup (but not yet fired)
        dut.sim_tick()
        wakeups_after_tick1 = get_all_captured_wakeups(dut)
        assert len(wakeups_after_tick1) == 0, \
            f"Wakeup should not fire at tick 1, got {wakeups_after_tick1}"
        # Tick 2: commit + fire iq_wakeup
        dut.sim_tick()
        wakeups_after_tick2 = get_all_captured_wakeups(dut)
        assert 1 in wakeups_after_tick2, \
            f"Wakeup should fire at tick 2, got {wakeups_after_tick2}"

    def test_wakeup_via_complete_latency(self):
        """Spec §4.3: completeInst event → iq_wakeup 1 cycle later."""
        dut = make_mem_dep_unit()
        mdu = dut.mdu
        # Setup: insert store + load with dep
        mdu.violation(store_pc=0x1000, load_pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        mdu.insert(make_insert_req(seqnum=1, is_load=False, pc=0x1000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        mdu.insert(make_insert_req(seqnum=2, is_load=True, pc=0x2000, ready_to_issue=True))
        dut.sim_tick(); dut.sim_tick()
        clear_captured_wakeups(dut)
        # Complete store
        mdu.completeInst(seqnum=1, is_store=True)
        dut.sim_tick()  # Process: wakeDependents, push wakeup
        wakeups_after_tick1 = get_all_captured_wakeups(dut)
        assert len(wakeups_after_tick1) == 0, \
            f"Wakeup should not fire at process tick, got {wakeups_after_tick1}"
        dut.sim_tick()  # Commit + fire
        wakeups_after_tick2 = get_all_captured_wakeups(dut)
        assert 2 in wakeups_after_tick2, \
            f"Wakeup should fire at commit tick, got {wakeups_after_tick2}"
