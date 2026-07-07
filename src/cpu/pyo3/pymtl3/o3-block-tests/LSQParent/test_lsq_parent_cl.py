"""LSQParentCL tests."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent

class TestReset:
    def test_after_reset_no_pending(self):
        dut = make_lsq_parent()
        assert dut.pending_exec_load is False
        assert dut.pending_exec_store is False

    def test_after_reset_alloc_zero(self):
        dut = make_lsq_parent()
        assert dut.state_lq_alloc[0] == 0
        assert dut.state_sq_alloc[0] == 0

class TestExecuteLoad:
    def test_exec_load_sets_pending(self):
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        assert dut.pending_exec_load is True
        assert dut.pending_exec_load_seqnum == 1

    def test_exec_load_processed_after_tick(self):
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        assert dut.pending_exec_load_processed is True

class TestExecuteStore:
    def test_exec_store_sets_pending(self):
        dut = make_lsq_parent()
        dut.execute_store(seqnum=1, vaddr=0x2000, size=4, data=0xDEAD, tid=0)
        assert dut.pending_exec_store is True
        assert dut.pending_exec_store_data == 0xDEAD

class TestStoreCommit:
    def test_commit_stores_forwards_to_sq_store(self):
        """C6: commit_stores CalleeIfcCL direct-forwards to sq_store.commit_stores
        (replaces old store_commit(idx) → store_writeback path)."""
        dut = make_lsq_parent()
        # Direct-forward: calling parent.commit_stores immediately sets
        # sq_store.pending_commit_stores (no tick needed).
        dut.commit_stores(tid=0, youngest_seqnum=1)
        assert dut.sq_store.pending_commit_stores is True
        assert dut.sq_store.pending_commit_stores_youngest == 1
        assert dut.sq_store.pending_commit_stores_tid == 0


class TestCommitLoads:
    """C2: commit_loads CalleeIfcCL at parent level — forwards to LQCoreCL."""

    def test_commit_loads_callee_ifc_exists(self):
        """LSQParentCL exposes commit_loads CalleeIfcCL (Spec §1.3, C2)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "commit_loads")

    def test_commit_loads_pops_lq_head_entries(self):
        """commit_loads(tid=0, youngest_seqnum=2) frees LQ entries with
        seqnum <= 2. End-to-end: execute_load x3 → commit_loads → verify."""
        dut = make_lsq_parent()
        # Insert 3 loads (seqnum=1, 2, 3) via execute_load.
        # Each insert takes 2 ticks (parent → LQCoreCL → @update_ff commit);
        # add a 3rd tick after the last insert to ensure count is committed.
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(seqnum=2, vaddr=0x2000, size=4, tid=0)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(seqnum=3, vaddr=0x3000, size=4, tid=0)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq_count[0] == 3
        # Commit loads up to seqnum=2
        dut.commit_loads(tid=0, youngest_seqnum=2)
        dut.sim_tick()
        # Entries 0 (seq=1) and 1 (seq=2) freed; entry 2 (seq=3) remains
        assert dut.lq_core.state_lq_count[0] == 1
        assert dut.lq_core.state_lq[2]["valid"] is True
        assert dut.lq_core.state_lq[2]["seqnum"] == 3

class TestSubBlocks:
    def test_dtlb_probe_exists(self):
        dut = make_lsq_parent()
        assert hasattr(dut, "dtlb_probe")

    def test_sq_store_exists(self):
        dut = make_lsq_parent()
        assert hasattr(dut, "sq_store")

    def test_lq_core_exists(self):
        dut = make_lsq_parent()
        assert hasattr(dut, "lq_core")

class TestTLBI:
    def test_tlbi_inv_callee_ifc_exists(self):
        """LSQParentCL has tlbi_inv CalleeIfcCL (Spec §1.9, ADR 0013)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "tlbi_inv")

    def test_tlbi_sync_comp_caller_ifc_exists(self):
        """LSQParentCL has tlbi_sync_comp CallerIfcCL (Spec §1.9, ADR 0013)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "tlbi_sync_comp")


class TestSplitAccess:
    def test_split_field_exists_on_lq(self):
        """LQ entry has split field (ADR 0005)."""
        dut = make_lsq_parent()
        assert "split" in dut.lq_core.state_lq[0]

    def test_split_field_exists_on_sq(self):
        """SQ entry has split field (ADR 0005)."""
        dut = make_lsq_parent()
        assert "split" in dut.sq_store.state_sq[0]


class TestSquashHandling:
    def test_ic_squash_callee_ifc_exists(self):
        """LSQParentCL has ic_squash CalleeIfcCL (Spec §1.3, §3.8)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "ic_squash")

    def test_squash_complete_caller_ifc_exists(self):
        """LSQParentCL has squash_complete CallerIfcCL (Spec §1.4, §3.8)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "squash_complete")

    def test_squash_invalidates_lq_entries(self):
        """Squash invalidates LQ entries with seqnum > squashed_num."""
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.lq_core.state_lq[0]["valid"] is True
        dut.ic_squash(squashed_num=0, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.lq_core.state_lq[0]["valid"] is False

    def test_squash_complete_pulses(self):
        """squash_complete fires when squash walk finishes."""
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.ic_squash(squashed_num=0, tid=0)
        dut.sim_tick()  # squash walk runs, pulse set
        assert dut.state_squash_complete is True


class TestFuOrLsqDoneIdx:
    def test_fu_or_lsq_done_idx_caller_ifc_exists(self):
        """LSQParentCL has fu_or_lsq_done_idx CallerIfcCL (Spec §1.10)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "fu_or_lsq_done_idx")


class TestLoadRetry:
    def test_load_retry_caller_ifc_exists(self):
        """LSQParentCL has load_retry CallerIfcCL (Spec §1.4)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "load_retry")

    def test_load_block_caller_ifc_exists(self):
        """LSQParentCL has load_block CallerIfcCL (Spec §1.4)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "load_block")

    def test_cache_unblocked_caller_ifc_exists(self):
        """LSQParentCL has cache_unblocked CallerIfcCL (Spec §1.4)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "cache_unblocked")


class TestDrainStatus:
    def test_drain_done_exists(self):
        """LSQParentCL has drain_done output (Spec §1.4)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "state_drain_done")

    def test_free_lq_entries_exists(self):
        """LSQParentCL has free_lq_entries output (Spec §1.4)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "state_free_lq_entries")

    def test_free_sq_entries_exists(self):
        """LSQParentCL has free_sq_entries output (Spec §1.4)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "state_free_sq_entries")

    def test_has_stores_to_wb_exists(self):
        """LSQParentCL has has_stores_to_wb output (Spec §1.4)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "state_has_stores_to_wb")

    def test_ic_drain_callee_ifc_exists(self):
        """LSQParentCL has ic_drain CalleeIfcCL (Spec §1.3)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "ic_drain")

    def test_drain_done_when_empty(self):
        """drain_done is True when LQ and SQ are empty."""
        dut = make_lsq_parent()
        assert dut.state_drain_done is True

    def test_free_lq_entries_when_empty(self):
        """free_lq_entries equals LQSize when empty."""
        dut = make_lsq_parent()
        assert dut.state_free_lq_entries[0] == dut.cfg_lq_size


class TestInterfaces:
    def test_external_callee_ports_exist(self):
        dut = make_lsq_parent()
        assert hasattr(dut, "execute_load")
        assert hasattr(dut, "execute_store")
        assert hasattr(dut, "commit_stores")  # C6: replaces store_commit
        assert hasattr(dut, "ic_squash")
        assert hasattr(dut, "ic_drain")

    def test_external_caller_ports_exist(self):
        dut = make_lsq_parent()
        assert hasattr(dut, "lsq_execute_resp")
        assert hasattr(dut, "violation_signal")
        assert hasattr(dut, "fu_or_lsq_done_idx")
        assert hasattr(dut, "load_retry")
        assert hasattr(dut, "load_block")
        assert hasattr(dut, "cache_unblocked")
        assert hasattr(dut, "squash_complete")


class TestMultiThread:
    """Spec §2.1: per-thread LQ/SQ allocation, free entries, and squash walk.
    Each thread allocates independently from its own partition."""

    def test_construct_accepts_max_threads_param(self):
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        assert dut.cfg_max_threads == 2

    def test_default_max_threads_is_one_backward_compat(self):
        dut = make_lsq_parent()
        assert dut.cfg_max_threads == 1

    def test_subblocks_get_max_threads(self):
        """Sub-blocks are instantiated with cfg_max_threads."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        assert dut.dtlb_probe.cfg_max_threads == 2
        assert dut.sq_store.cfg_max_threads == 2
        assert dut.lq_core.cfg_max_threads == 2

    def test_state_lq_alloc_is_per_thread_array(self):
        """state_lq_alloc is a per-thread array (Spec §2.1)."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        assert len(dut.state_lq_alloc) == 2
        assert dut.state_lq_alloc[0] == 0
        assert dut.state_lq_alloc[1] == 0

    def test_state_sq_alloc_is_per_thread_array(self):
        """state_sq_alloc is a per-thread array (Spec §2.1)."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        assert len(dut.state_sq_alloc) == 2
        assert dut.state_sq_alloc[0] == 0
        assert dut.state_sq_alloc[1] == 0

    def test_exec_load_tid0_allocates_in_partition0(self):
        """execute_load with tid=0 inserts at LQ[0] and uses tag 0."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # tid=0 partition base is 0; LQ[0] should be valid
        assert dut.lq_core.state_lq[0]["valid"] is True
        assert dut.lq_core.state_lq[0]["tid"] == 0
        # state_lq_alloc[0] advanced to 1
        assert dut.state_lq_alloc[0] == 1
        # state_lq_alloc[1] unchanged
        assert dut.state_lq_alloc[1] == 0

    def test_exec_load_tid1_allocates_in_partition1(self):
        """execute_load with tid=1 inserts at LQ[4] (partition base for tid=1)."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        dut.execute_load(seqnum=10, vaddr=0x2000, size=4, tid=1)
        dut.sim_tick()
        dut.sim_tick()
        # tid=1 partition base = 1 * (8/2) = 4; LQ[4] should be valid
        assert dut.lq_core.state_lq[4]["valid"] is True
        assert dut.lq_core.state_lq[4]["tid"] == 1
        # state_lq_alloc[1] advanced to 1 (local index)
        assert dut.state_lq_alloc[1] == 1
        # state_lq_alloc[0] unchanged
        assert dut.state_lq_alloc[0] == 0

    def test_free_lq_entries_per_thread(self):
        """state_free_lq_entries is per-thread."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        # Initially, each thread has 4 free entries (8 total / 2 threads)
        assert dut.state_free_lq_entries[0] == 4
        assert dut.state_free_lq_entries[1] == 4

    def test_free_sq_entries_per_thread(self):
        """state_free_sq_entries is per-thread."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        assert dut.state_free_sq_entries[0] == 4
        assert dut.state_free_sq_entries[1] == 4

    def test_squash_tid0_does_not_invalidate_tid1(self):
        """Squash walk only invalidates entries in the squashed thread's partition."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        # Insert load in tid=0
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # Insert load in tid=1
        dut.execute_load(seqnum=10, vaddr=0x2000, size=4, tid=1)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.lq_core.state_lq[0]["valid"] is True  # tid=0
        assert dut.lq_core.state_lq[4]["valid"] is True  # tid=1
        # Squash tid=0 only
        dut.ic_squash(squashed_num=0, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # tid=0 entry invalidated
        assert dut.lq_core.state_lq[0]["valid"] is False
        # tid=1 entry still valid
        assert dut.lq_core.state_lq[4]["valid"] is True


class TestSplitUnaligned:
    """ADR 0005: Full two-fragment split/unaligned support.
    Accesses crossing a page boundary (4KB) are split into two fragments,
    each translated separately. SplitState tracks fragment completion."""

    PAGE_SIZE = 0x1000  # 4KB

    def test_split_field_exists_on_lq_entry(self):
        """LQ entry has split field (already exists, verify structure)."""
        dut = make_lsq_parent()
        assert "split" in dut.lq_core.state_lq[0]

    def test_non_split_load_has_none_split(self):
        """Non-split load (within page) has split=None."""
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # Within-page access: split should remain None
        assert dut.lq_core.state_lq[0]["split"] is None

    def test_split_load_crossing_page_boundary(self):
        """Load crossing page boundary is detected as split (ADR 0005)."""
        dut = make_lsq_parent()
        # vaddr=0xFFE, size=4: spans bytes 0xFFE-0x1001, crosses 4KB boundary
        dut.execute_load(seqnum=1, vaddr=0xFFE, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        entry = dut.lq_core.state_lq[0]
        assert entry["split"] is not None
        # Fragment 0: vaddr=0xFFE, size=2 (bytes 0xFFE-0xFFF in page 0)
        assert entry["split"]["frag0_valid"] is False
        assert entry["split"]["frag0_size"] == 2
        # Fragment 1: vaddr=0x1000, size=2 (bytes 0x1000-0x1001 in page 1)
        assert entry["split"]["frag1_valid"] is False
        assert entry["split"]["frag1_size"] == 2

    def test_split_load_issues_two_dtlb_requests(self):
        """Split load issues two DTLB translate_reqs (one per fragment)."""
        dut = make_lsq_parent()
        # Track translate_req calls
        translate_calls = []
        def capture_translate(tag, vaddr, tid, is_load):
            translate_calls.append((tag, vaddr, tid, is_load))
        dut.parent_translate_req.method = capture_translate
        dut.execute_load(seqnum=1, vaddr=0xFFE, size=4, tid=0)
        dut.sim_tick()
        # Should issue two translate_reqs: one for frag0 (0xFFE), one for frag1 (0x1000)
        assert len(translate_calls) == 2
        # Fragment 0: vaddr=0xFFE
        assert translate_calls[0][1] == 0xFFE
        # Fragment 1: vaddr=0x1000
        assert translate_calls[1][1] == 0x1000

    def test_non_split_load_issues_single_dtlb_request(self):
        """Non-split load issues only one DTLB translate_req."""
        dut = make_lsq_parent()
        translate_calls = []
        def capture_translate(tag, vaddr, tid, is_load):
            translate_calls.append((tag, vaddr, tid, is_load))
        dut.parent_translate_req.method = capture_translate
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        assert len(translate_calls) == 1


class TestSplitFragmentCompletion:
    """ADR 0005: Fragment completion tracking for split loads.
    A split load is fully translated only when BOTH fragments return."""

    def test_frag0_translate_sets_frag0_valid_only(self):
        """After frag0 translate_result: frag0_valid=True, frag1_valid=False,
        eff_addr_valid still False (load not fully translated)."""
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0xFFE, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # Send frag0 translate_result (tag=0, the normal LQ tag)
        dut.translate_result(0, 0xFFE, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        entry = dut.lq_core.state_lq[0]
        assert entry["split"]["frag0_valid"] is True
        assert entry["split"]["frag1_valid"] is False
        assert entry["split"]["frag0_paddr"] == 0xFFE
        # Load NOT yet fully translated
        assert entry["eff_addr_valid"] is False

    def test_frag1_translate_sets_frag1_valid_only(self):
        """After frag1 translate_result (without frag0): frag1_valid=True,
        frag0_valid=False, eff_addr_valid still False."""
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0xFFE, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # Send frag1 translate_result first (ADR 0022: LQ frag1 tag = (1<<N))
        frag1_tag = (1 << dut.cfg_tag_n)
        dut.translate_result(frag1_tag, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        entry = dut.lq_core.state_lq[0]
        assert entry["split"]["frag0_valid"] is False
        assert entry["split"]["frag1_valid"] is True
        assert entry["split"]["frag1_paddr"] == 0x1000
        assert entry["eff_addr_valid"] is False

    def test_both_frags_complete_marks_eff_addr_valid(self):
        """When both fragments return, eff_addr_valid=True (load fully translated)."""
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0xFFE, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # frag0 first
        dut.translate_result(0, 0xFFE, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        # frag1 second (ADR 0022: LQ frag1 tag = (1<<N))
        frag1_tag = (1 << dut.cfg_tag_n)
        dut.translate_result(frag1_tag, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        entry = dut.lq_core.state_lq[0]
        assert entry["split"]["frag0_valid"] is True
        assert entry["split"]["frag1_valid"] is True
        assert entry["eff_addr_valid"] is True

    def test_frag1_then_frag0_also_completes(self):
        """Order independence: frag1 then frag0 also completes the load."""
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0xFFE, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # frag1 first (ADR 0022: LQ frag1 tag = (1<<N))
        frag1_tag = (1 << dut.cfg_tag_n)
        dut.translate_result(frag1_tag, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.lq_core.state_lq[0]["eff_addr_valid"] is False
        # frag0 second — should complete
        dut.translate_result(0, 0xFFE, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        entry = dut.lq_core.state_lq[0]
        assert entry["eff_addr_valid"] is True


class TestSplitStore:
    """ADR 0005: Split/unaligned support for stores.
    Stores crossing a page boundary are split into two fragments, each
    translated separately. SplitState in SQ entry tracks completion."""

    def test_split_store_crossing_page_boundary(self):
        """Store crossing page boundary is detected as split."""
        dut = make_lsq_parent()
        dut.execute_store(seqnum=1, vaddr=0xFFE, size=4, data=0xDEAD, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        entry = dut.sq_store.state_sq[0]
        assert entry["split"] is not None
        assert entry["split"]["frag0_valid"] is False
        assert entry["split"]["frag0_size"] == 2
        assert entry["split"]["frag1_valid"] is False
        assert entry["split"]["frag1_size"] == 2

    def test_non_split_store_has_none_split(self):
        """Non-split store (within page) has split=None."""
        dut = make_lsq_parent()
        dut.execute_store(seqnum=1, vaddr=0x1000, size=4, data=0xDEAD, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[0]["split"] is None

    def test_split_store_issues_two_dtlb_requests(self):
        """Split store issues two DTLB translate_reqs."""
        dut = make_lsq_parent()
        translate_calls = []
        def capture_translate(tag, vaddr, tid, is_load):
            translate_calls.append((tag, vaddr, tid, is_load))
        dut.parent_translate_req.method = capture_translate
        dut.execute_store(seqnum=1, vaddr=0xFFE, size=4, data=0xDEAD, tid=0)
        dut.sim_tick()
        assert len(translate_calls) == 2
        assert translate_calls[0][1] == 0xFFE  # frag0 vaddr
        assert translate_calls[1][1] == 0x1000  # frag1 vaddr
        # Both should be stores (is_load=False)
        assert translate_calls[0][3] is False
        assert translate_calls[1][3] is False

    def test_split_store_both_frags_complete(self):
        """When both store fragments return, eff_addr_valid=True."""
        dut = make_lsq_parent()
        dut.execute_store(seqnum=1, vaddr=0xFFE, size=4, data=0xDEAD, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # frag0 (ADR 0022: SQ frag0 tag = (1<<(N+1)))
        sq_frag0_tag = (1 << (dut.cfg_tag_n + 1))
        dut.translate_result(sq_frag0_tag, 0xFFE, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[0]["split"]["frag0_valid"] is True
        assert dut.sq_store.state_sq[0]["eff_addr_valid"] is False
        # frag1 (ADR 0022: SQ frag1 tag = (1<<(N+1))|(1<<N))
        sq_frag1_tag = (1 << (dut.cfg_tag_n + 1)) | (1 << dut.cfg_tag_n)
        dut.translate_result(sq_frag1_tag, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        entry = dut.sq_store.state_sq[0]
        assert entry["split"]["frag0_valid"] is True
        assert entry["split"]["frag1_valid"] is True
        assert entry["eff_addr_valid"] is True


class TestADR0017:
    """ADR 0017: Direct LSQ→MemDepUnit StoreSet training path.

    The LSQ calls MemDepUnit.violation(store_pc, load_pc) directly via a
    CallerIfcCL, bypassing IEW Control/IQ routing.  This eliminates training
    latency so the StoreSet predictor is updated before the squashed load is
    re-dispatched.

    The squash path (violation_signal → IEWControl) remains unchanged —
    training and squash are independent.
    """

    def test_mdu_violation_caller_ifc_exists(self):
        """LSQParentCL has mdu_violation CallerIfcCL (ADR 0017)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "mdu_violation")

    def test_mdu_violation_fires_on_violation_detection(self):
        """When LQCoreCL detects a memory-ordering violation, LSQParentCL
        fires mdu_violation(store_pc, load_pc) directly to MemDepUnit.
        """
        dut = make_lsq_parent()
        fired = []
        def capture(store_pc, load_pc):  # C9: separate args
            fired.append((store_pc, load_pc))
        dut.mdu_violation.method = capture
        # Set up a load in the LQ with phys_addr=0x1000
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()  # insert + DTLB translate_req
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB response
        dut.sim_tick()  # set phys_addr on LQ entry
        # Set the load's PC for verification
        dut.lq_core.state_lq[0]["pc"] = 0x5000
        # Simulate a store overlapping the load (triggers violation_check)
        dut.lq_core.violation_check(
            store_pa=0x1000, store_size=4, lq_head=0,
            store_seqnum=2, store_pc=0x8000, tid=0,
        )
        dut.sim_tick()  # LQCoreCL detects violation, LSQParent fires mdu_violation
        assert len(fired) == 1
        assert fired[0][0] == 0x8000  # store_pc
        assert fired[0][1] == 0x5000  # load_pc

    def test_violation_signal_still_fires(self):
        """The squash path (violation_signal → IEWControl) is unchanged —
        violation_signal still fires alongside mdu_violation (ADR 0017)."""
        dut = make_lsq_parent()
        vsignal_fired = []
        def capture_vs(store_seq, store_pc, load_seq, load_pc):  # C9: separate args
            vsignal_fired.append((store_seq, store_pc, load_seq, load_pc))
        dut.violation_signal.method = capture_vs
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.translate_result(0, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.lq_core.violation_check(
            store_pa=0x1000, store_size=4, lq_head=0,
            store_seqnum=2, store_pc=0x8000, tid=0,
        )
        dut.sim_tick()
        assert len(vsignal_fired) == 1  # squash path still fires


class TestWiringIntegration:
    """C9: //= wiring between parent CallerIfcCL and sub-block CalleeIfcCL
    must actually deliver calls. Previously, CallerIfcCL(Type=tuple) combined
    with calls using separate args caused TypeError that was silently
    swallowed by try/except (TypeError, AttributeError): pass. This class
    verifies end-to-end wiring by observing sub-block state changes."""

    def test_execute_load_activates_dtlb_probe_in_flight(self):
        """execute_load + tick must activate dtlb_probe.state_in_flight[tag].

        Exposes C9: parent_translate_req(Type=tuple) called with 4 separate
        args raises TypeError, swallowed by try/except, so the CalleeIfcCL
        method never fires and state_in_flight[tag].active stays False.
        """
        dut = make_lsq_parent()
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # If //= wiring works, DTLB probe received translate_req and marked
        # tag 0 (tid=0, alloc=0) as active.
        assert dut.dtlb_probe.state_in_flight[0]["active"] is True
        assert dut.dtlb_probe.state_in_flight[0]["vaddr"] == 0x1000

    def test_execute_store_activates_dtlb_probe_in_flight(self):
        """execute_store + tick must activate dtlb_probe.state_in_flight[tag].
        Same wiring path as load but for stores (is_load=False)."""
        dut = make_lsq_parent()
        dut.execute_store(seqnum=1, vaddr=0x2000, size=4, data=0xDEAD, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1))  # ADR 0022: SQ frag0 tag
        assert dut.dtlb_probe.state_in_flight[sq_tag]["active"] is True
        assert dut.dtlb_probe.state_in_flight[sq_tag]["vaddr"] == 0x2000
        assert dut.dtlb_probe.state_in_flight[sq_tag]["is_load"] is False

    def test_execute_load_inserts_into_lq_via_wiring(self):
        """execute_load + tick must insert entry into LQ via parent_lq_insert
        //= wiring (not just direct state mutation)."""
        dut = make_lsq_parent()
        dut.execute_load(seqnum=42, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # LQ entry at index 0 should be valid with seqnum=42
        assert dut.lq_core.state_lq[0]["valid"] is True
        assert dut.lq_core.state_lq[0]["seqnum"] == 42

    def test_execute_store_inserts_into_sq_via_wiring(self):
        """execute_store + tick must insert entry into SQ via parent_sq_insert
        //= wiring."""
        dut = make_lsq_parent()
        dut.execute_store(seqnum=99, vaddr=0x2000, size=4, data=0xDEAD, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[0]["valid"] is True
        assert dut.sq_store.state_sq[0]["seqnum"] == 99

    def test_lsq_execute_resp_delivered_with_separate_args(self):
        """C9: lsq_execute_resp must be called with separate args
        (seqnum, data, fault), NOT a single tuple.

        Currently the code does:
            s.lsq_execute_resp((seqnum, data, fault))  # tuple-wrapped
        When connected to a real CalleeIfcCL whose method expects 3 separate
        args, this raises TypeError (method gets 1 tuple, expects 3). The
        try/except swallows it, so the call is silently dropped.

        This test connects a separate-arg mock and verifies the call reaches
        it. Fails with current tuple-wrapped call.
        """
        dut = make_lsq_parent()
        fired = []
        def capture(seqnum, data, fault):  # separate args, like real CalleeIfcCL
            fired.append((seqnum, data, fault))
        dut.lq_core.lsq_execute_resp.method = capture
        # Drive a load to completion: execute -> DTLB -> D-Cache response
        dut.execute_load(seqnum=7, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()  # parent processes execute_load, issues translate_req
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB hit, paddr=0x1000
        dut.sim_tick()  # parent sets phys_addr on LQ entry
        # Trigger D-Cache response (tag=0, data=0xCAFE, fault=0)
        dut.lq_core.dcache_resp(0, 0xCAFE, 0)
        dut.sim_tick()  # LQCoreCL processes dcache_resp, fires lsq_execute_resp
        assert len(fired) == 1, f"lsq_execute_resp not delivered (fired={fired})"
        assert fired[0][0] == 7       # seqnum
        assert fired[0][1] == 0xCAFE  # data
        assert fired[0][2] == 0       # fault

    def test_mdu_violation_delivered_with_separate_args(self):
        """C9: mdu_violation must be called with separate args
        (store_pc, load_pc), NOT a single tuple."""
        dut = make_lsq_parent()
        fired = []
        def capture(store_pc, load_pc):  # separate args, like real CalleeIfcCL
            fired.append((store_pc, load_pc))
        dut.mdu_violation.method = capture
        # Set up a load and trigger a violation
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.translate_result(0, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.lq_core.state_lq[0]["pc"] = 0x5000
        dut.lq_core.violation_check(
            store_pa=0x1000, store_size=4, lq_head=0,
            store_seqnum=2, store_pc=0x8000, tid=0,
        )
        dut.sim_tick()
        assert len(fired) == 1, f"mdu_violation not delivered (fired={fired})"
        assert fired[0][0] == 0x8000  # store_pc
        assert fired[0][1] == 0x5000  # load_pc

    def test_violation_signal_delivered_with_separate_args(self):
        """C9: violation_signal must be called with separate args
        (store_seq, store_pc, load_seq, load_pc), NOT a single tuple."""
        dut = make_lsq_parent()
        fired = []
        def capture(store_seq, store_pc, load_seq, load_pc):
            fired.append((store_seq, store_pc, load_seq, load_pc))
        dut.violation_signal.method = capture
        dut.execute_load(seqnum=1, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.translate_result(0, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.lq_core.state_lq[0]["pc"] = 0x5000
        dut.lq_core.violation_check(
            store_pa=0x1000, store_size=4, lq_head=0,
            store_seqnum=2, store_pc=0x8000, tid=0,
        )
        dut.sim_tick()
        assert len(fired) == 1, f"violation_signal not delivered (fired={fired})"
        assert fired[0][0] == 2       # store_seqnum
        assert fired[0][1] == 0x8000  # store_pc
        assert fired[0][2] == 1       # load_seqnum
        assert fired[0][3] == 0x5000  # load_pc

    def test_violation_signal_aliased_to_lq_core(self):
        """C8: parent.violation_signal must be aliased to lq_core.violation_signal,
        not a separate CallerIfcCL.

        LQCoreCL is the violation detector (fires at lines 282-287 for
        store-on-load and 342-347 for load-on-load snoop). The parent
        previously declared its own separate violation_signal CallerIfcCL
        and re-fired from pending_violation_commit_* state, leaving
        lq_core.violation_signal orphaned (fired into void).

        Fix: alias parent.violation_signal = lq_core.violation_signal
        (matching C8 pattern for lsq_execute_resp/dcache_load_pa_req/
        dcache_store_pa_req) and remove parent's direct firing.
        """
        dut = make_lsq_parent()
        assert dut.violation_signal is dut.lq_core.violation_signal, (
            "parent.violation_signal must be aliased to lq_core.violation_signal "
            "(C8: eliminate orphaned sub-block output port)"
        )


class TestTranslationFault:
    """C5: Translation fault (fault != 0) from translate_result must not be
    dropped. The faulted entry must complete immediately with the fault value
    propagated to lsq_execute_resp (for loads), and must NOT proceed to
    D-Cache request."""

    def test_translation_fault_load_completes_with_fault(self):
        """When translate_result returns fault != 0 for a load, the LSQ must
        fire lsq_execute_resp(seqnum, data=0, fault) and mark the LQ entry
        complete. The load must NOT proceed to D-Cache."""
        dut = make_lsq_parent()
        resp_fired = []
        def capture_resp(seqnum, data, fault):
            resp_fired.append((seqnum, data, fault))
        dut.lq_core.lsq_execute_resp.method = capture_resp
        dcache_fired = []
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        # Drive a load: execute_load then DTLB translation fault
        dut.execute_load(seqnum=7, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()  # parent processes execute_load, issues translate_req
        # DTLB returns a translation fault (fault=1, paddr=0)
        dut.translate_result(0, 0, fault=1, l1_hit=False, l1_data=0)
        dut.sim_tick()  # parent processes translate_result (fault path)
        dut.sim_tick()  # allow up_once_load_translated to run (must skip)
        # lsq_execute_resp must fire with the fault
        assert len(resp_fired) == 1, (
            f"lsq_execute_resp not fired on fault (resp_fired={resp_fired})"
        )
        assert resp_fired[0][0] == 7   # seqnum
        assert resp_fired[0][1] == 0   # data (0 on fault)
        assert resp_fired[0][2] == 1   # fault
        # Entry must be completed
        assert dut.lq_core.state_lq[0]["completed"] is True
        assert dut.lq_core.state_lq[0]["fsm"] == "complete"

    def test_translation_fault_load_no_dcache_req(self):
        """When translate_result returns fault != 0, dcache_load_pa_req must
        NOT be fired (no D-Cache access for a faulted translation)."""
        dut = make_lsq_parent()
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dcache_fired = []
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        dut.execute_load(seqnum=7, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.translate_result(0, 0, fault=1, l1_hit=False, l1_data=0)
        dut.sim_tick()
        dut.sim_tick()
        assert len(dcache_fired) == 0, (
            f"dcache_load_pa_req must not fire on fault (fired={dcache_fired})"
        )

    def test_translation_fault_store_completes_with_fault(self):
        """When translate_result returns fault != 0 for a store, the SQ entry
        must be marked complete/committed and must NOT issue
        dcache_store_pa_req even when commit_stores is called (ADR 0021 C6)."""
        dut = make_lsq_parent()
        dcache_store_fired = []
        dut.dcache_store_pa_req.method = lambda *a, **k: dcache_store_fired.append(a)
        dut.execute_store(seqnum=5, vaddr=0x2000, size=4, data=0xDEAD, tid=0)
        dut.sim_tick()  # parent processes execute_store, issues translate_req
        sq_tag = (1 << (dut.cfg_tag_n + 1))  # ADR 0022: SQ frag0 tag
        dut.translate_result(sq_tag, 0, fault=1, l1_hit=False, l1_data=0)
        dut.sim_tick()  # parent processes translate_result (fault path)
        dut.sim_tick()  # allow sub-block update blocks to run
        # Store entry must be completed (faulted translation = store complete)
        assert dut.sq_store.state_sq[0]["completed"] is True
        assert dut.sq_store.state_sq[0]["fsm"] == "complete"
        # Even after commit_stores, no dcache_store_pa_req should fire
        # (store was inserted with seqnum=5, so youngest_seqnum=5 commits it)
        dut.commit_stores(tid=0, youngest_seqnum=5)
        dut.sim_tick()
        dut.sim_tick()
        assert len(dcache_store_fired) == 0, (
            f"dcache_store_pa_req must not fire on faulted store "
            f"(fired={dcache_store_fired})"
        )

    def test_no_fault_load_proceeds_normally(self):
        """When translate_result returns fault == 0, the load proceeds
        normally through D-Cache request (regression guard for existing
        behavior)."""
        dut = make_lsq_parent()
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dcache_fired = []
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        dut.execute_load(seqnum=7, vaddr=0x1000, size=4, tid=0)
        dut.sim_tick()
        dut.translate_result(0, 0x1000, fault=0, l1_hit=False, l1_data=0)
        dut.sim_tick()
        dut.sim_tick()
        # dcache_load_pa_req must fire (normal flow, no fault)
        assert len(dcache_fired) == 1, (
            f"dcache_load_pa_req should fire on normal translation "
            f"(fired={dcache_fired})"
        )


class TestTwoStageStoreWriteback:
    """C6: Two-stage store writeback wiring fix (ADR 0021 C6, Spec §3.5/§3.6).

    The parent must wire commit_stores → sq_store.commit_stores (NOT
    store_writeback).  commit_stores is the entry point for the two-stage
    pipeline: stage 1 sets canWB on committed entries; stage 2
    (up_once_writeback_stores) autonomously sends canWB stores to D-Cache
    in strict SQ program order, serialized by storeInFlight under TSO.

    The prior wiring (parent_sq_commit //= sq_store.store_writeback)
    bypassed the canWB gate and TSO serialization, producing out-of-order
    D-Cache writes.
    """

    def _setup_store(self, dut, seqnum=1, vaddr=0x2000, data=0xDEAD):
        """Helper: execute_store + DTLB translation → SQ entry ready for commit."""
        dut.execute_store(seqnum=seqnum, vaddr=vaddr, size=4, data=data, tid=0)
        dut.sim_tick(); dut.sim_tick()  # insert + DTLB translate_req
        sq_tag = (1 << (dut.cfg_tag_n + 1))  # ADR 0022: SQ frag0 tag
        dut.translate_result(sq_tag, vaddr, 0, False, 0)  # DTLB hit, paddr=vaddr
        dut.sim_tick(); dut.sim_tick()  # set phys_addr + up_once_store_translated

    def test_parent_sq_commit_wired_to_commit_stores(self):
        """C6: parent.commit_stores wires to sq_store.commit_stores (NOT
        store_writeback).

        Direct-forward pattern (matching commit_loads): calling
        parent.commit_stores must immediately set sq_store.pending_commit_stores
        (Stage 1 buffer), NOT sq_store.pending_writeback.
        """
        dut = make_lsq_parent()
        self._setup_store(dut)
        # Before commit: neither pending flag should be set
        assert dut.sq_store.pending_commit_stores is False
        assert dut.sq_store.pending_writeback is False
        # Call parent's commit_stores (direct-forward to sq_store.commit_stores)
        dut.commit_stores(tid=0, youngest_seqnum=1)
        # commit_stores must reach sq_store.commit_stores (pending_commit_stores)
        assert dut.sq_store.pending_commit_stores is True, (
            "parent.commit_stores must wire to sq_store.commit_stores "
            "(pending_commit_stores should be True immediately after call)"
        )
        # store_writeback must NOT be called (pending_writeback stays False)
        assert dut.sq_store.pending_writeback is False, (
            "parent.commit_stores must NOT wire to sq_store.store_writeback "
            "(pending_writeback should be False — bypasses canWB/TSO gate)"
        )

    def test_commit_stores_sets_canwb(self):
        """C6: commit_stores sets canWB on SQ entries (Spec §3.6, Stage 1).

        After commit_stores(tid=0, youngest_seqnum=1), the SQ entry with
        seqnum=1 should have canWB=True (two-stage pipeline stage 1).
        """
        dut = make_lsq_parent()
        self._setup_store(dut, seqnum=1)
        # Before commit: canWB is False
        assert dut.sq_store.state_sq[0]["canWB"] is False
        # Stage 1: commit_stores → canWB=True
        dut.commit_stores(tid=0, youngest_seqnum=1)
        dut.sim_tick(); dut.sim_tick()  # @update_ff processes pending_commit_stores
        assert dut.sq_store.state_sq[0]["canWB"] is True, (
            "commit_stores must set canWB=True on entries with seqnum <= youngest"
        )

    def test_store_writeback_not_directly_called(self):
        """C6: parent's commit path does NOT call sq_store.store_writeback.

        store_writeback bypasses the canWB gate and TSO serialization
        (storeInFlight).  Only commit_stores should be called — the
        autonomous up_once_writeback_stores @update_once block handles
        D-Cache writes (Spec §3.5, ADR 0021 C6).
        """
        dut = make_lsq_parent()
        self._setup_store(dut, seqnum=1)
        # Call commit_stores and run the full pipeline
        dut.commit_stores(tid=0, youngest_seqnum=1)
        dut.sim_tick(); dut.sim_tick()  # full two-stage pipeline
        # pending_writeback must NEVER have been set (store_writeback not called)
        assert dut.sq_store.pending_writeback is False, (
            "store_writeback must NOT be called by parent's commit path "
            "(pending_writeback should be False throughout the pipeline)"
        )

    def test_two_stage_pipeline_commit_then_writeback(self):
        """C6: two-stage pipeline — commit_stores sets canWB (stage 1), then
        up_once_writeback_stores fires dcache_store_pa_req (stage 2).

        Spec §3.6 (commit_stores) + §3.10 (up_once_writeback_stores):
        Stage 1: commit_stores sets canWB=True for entries with seqnum <= youngest.
        Stage 2: up_once_writeback_stores autonomously sends canWB stores to
        D-Cache in strict SQ program order, serialized by storeInFlight (TSO).
        """
        dut = make_lsq_parent()
        store_fired = []
        dut.dcache_store_pa_req.method = lambda *a, **k: store_fired.append(a)
        self._setup_store(dut, seqnum=1, vaddr=0x2000, data=0xDEAD)
        # Set store_data manually (CL insert doesn't propagate data field)
        dut.sq_store.state_sq[0]["store_data"] = 0xDEAD
        # Before commit: no D-Cache request, canWB is False
        assert len(store_fired) == 0
        assert dut.sq_store.state_sq[0]["canWB"] is False
        # Stage 1: commit_stores → canWB=True
        dut.commit_stores(tid=0, youngest_seqnum=1)
        dut.sim_tick(); dut.sim_tick()  # process commit + writeback
        # Stage 1 result: canWB is set
        assert dut.sq_store.state_sq[0]["canWB"] is True, (
            "Stage 1: commit_stores must set canWB=True"
        )
        # Stage 2 result: up_once_writeback_stores fired dcache_store_pa_req
        assert len(store_fired) == 1, (
            f"Stage 2: up_once_writeback_stores must fire dcache_store_pa_req "
            f"after canWB is set (fired {len(store_fired)} times)"
        )
        # Verify the D-Cache request carries the store's PA + data
        # dcache_store_pa_req(pa, size, store_data, cbo_type)
        fired_args = store_fired[0]
        assert fired_args[0] == 0x2000  # phys_addr
        assert fired_args[2] == 0xDEAD  # store_data (3rd positional arg)


class TestVaddrPropagation:
    """G1: Parent must pass vaddr to LQ/SQ insert (ADR 0021 C3 prerequisite).

    Without vaddr, TLBI re-translation translates address 0 (wrong).
    """

    def test_execute_load_passes_vaddr_to_lq_insert(self):
        """execute_load(seqnum, vaddr, size, tid) must propagate vaddr to
        lq_core.insert(vaddr=...) so the LQ entry stores the original VA
        for TLBI re-translation."""
        dut = make_lsq_parent()
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.lq_core.forward_query.method = lambda *a, **k: (False, False, 0, 0)
        dut.execute_load(seqnum=1, vaddr=0xDEAD, size=4, tid=0)
        dut.sim_tick(); dut.sim_tick()  # insert processed
        # LQ entry must have vaddr = 0xDEAD (not 0)
        assert dut.lq_core.state_lq[0]["vaddr"] == 0xDEAD, (
            f"vaddr not propagated: got {dut.lq_core.state_lq[0]['vaddr']}"
        )

    def test_execute_store_passes_vaddr_to_sq_insert(self):
        """execute_store(seqnum, vaddr, size, data, tid) must propagate vaddr
        to sq_store.insert(vaddr=...) so the SQ entry stores the original VA
        for TLBI re-translation."""
        dut = make_lsq_parent()
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        dut.execute_store(seqnum=1, vaddr=0xCAFE, size=4, data=0, tid=0)
        dut.sim_tick(); dut.sim_tick()  # insert processed
        # SQ entry must have vaddr = 0xCAFE (not 0)
        assert dut.sq_store.state_sq[0]["vaddr"] == 0xCAFE, (
            f"vaddr not propagated: got {dut.sq_store.state_sq[0]['vaddr']}"
        )


class TestTLBISyncComp:
    """G7 (partial): Parent must assert tlbi_sync_comp when both sub-blocks
    report has_stale(tid)==False (Spec §1.9, ADR 0021 C3)."""

    def test_tlbi_sync_comp_fires_after_tlbi_inv_resolves(self):
        """tlbi_inv(tid=0) → forward to lq_core → mark stale → re-translate
        → D-Cache resp clears stale → parent polls has_stale(0)==False →
        assert tlbi_sync_comp(0)."""
        dut = make_lsq_parent()
        sync_fired = []
        dut.tlbi_sync_comp.method = lambda *a, **k: sync_fired.append(a)
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.lq_core.forward_query.method = lambda *a, **k: (False, False, 0, 0)
        dut.lq_core.translate_req.method = lambda *a, **k: None
        # Insert a load, translate it, then TLBI invalidate
        dut.execute_load(seqnum=1, vaddr=0x2000, size=4, tid=0)
        dut.sim_tick(); dut.sim_tick()  # insert + DTLB req
        dut.sim_tick(); dut.sim_tick()  # DTLB resp -> set_phys_addr
        # TLBI invalidate tid=0
        dut.tlbi_inv(tid=0)
        dut.sim_tick(); dut.sim_tick()  # mark stale + re-translate
        # Simulate re-translation completing
        dut.translate_result(tag=0, paddr=0x1500, fault=0, l1_hit=False, l1_data=0)
        dut.sim_tick(); dut.sim_tick()  # set_phys_addr -> translated
        # D-Cache response clears stale
        dut.lq_core.dcache_resp(tag=0, data=0xBEEF, fault=0)
        dut.sim_tick(); dut.sim_tick()
        # Now has_stale(0) should be False -> parent fires tlbi_sync_comp
        assert len(sync_fired) >= 1, "tlbi_sync_comp never fired"
        assert sync_fired[0][0] == 0  # tid=0


class TestLLSCWiring:
    """G4: LL/SC reservation clear must be wired (lq_core -> sq_store)."""

    def test_clear_reservation_callee_ifc_exists_on_sq_store(self):
        """SQStoreCL has clear_reservation CalleeIfcCL (Spec §3.7, ADR 0021 C4)."""
        dut = make_lsq_parent()
        assert hasattr(dut.sq_store, "clear_reservation"), (
            "SQStoreCL must have clear_reservation CalleeIfcCL"
        )

    def test_ll_sc_clear_reservation_wired_in_parent(self):
        """Parent wires lq_core.ll_sc_clear_reservation to sq_store.clear_reservation."""
        dut = make_lsq_parent()
        # Insert an LR load (is_lr=True), snoop it, verify reservation cleared
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.lq_core.forward_query.method = lambda *a, **k: (False, False, 0, 0)
        dut.execute_load(seqnum=1, vaddr=0x2000, size=4, tid=0, is_lr=True)
        dut.sim_tick(); dut.sim_tick()
        # Set phys_addr directly (bypass DTLB which is mocked to no-op)
        dut.lq_core.set_phys_addr(idx=0, phys_addr=0x1000)
        dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq[0]["is_lr"] is True
        assert dut.lq_core.state_lq[0]["eff_addr_valid"] is True
        # Set reservation (simulating LR execution)
        dut.sq_store.set_reservation(addr=0x1000, tid=0)
        dut.sim_tick(); dut.sim_tick()
        assert dut.sq_store.state_reservation_valid[0] is True
        # Snoop should clear reservation via ll_sc_clear_reservation
        dut.lq_core.snoop_inv(addr=0x1000)
        dut.sim_tick(); dut.sim_tick()
        assert dut.sq_store.state_reservation_valid[0] is False, (
            "LL/SC reservation not cleared on snoop (wiring missing)"
        )


class TestParentDcacheResp:
    """G6: ADR 0023 — parent-level dcache_resp CalleeIfcCL routes D-Cache
    responses to LQ (loads) or SQ (stores) by decoding the bit-field tag
    [is_sq:1][is_frag1:1][idx:N] (ADR 0022).

    For LQ tags (is_sq=0): forward (tag, data, fault) to lq_core.dcache_resp.
    For SQ tags (is_sq=1): call sq_store.store_complete(tid, sq_idx=idx,
    is_frag1) — tid is read from sq_store.state_sq[idx]["tid"].  Data/fault
    are ignored for stores (stores don't return data).
    """

    def test_parent_dcache_resp_callee_ifc_exists(self):
        """LSQParentCL exposes dcache_resp CalleeIfcCL."""
        dut = make_lsq_parent()
        assert hasattr(dut, "dcache_resp"), (
            "LSQParentCL must expose dcache_resp CalleeIfcCL for D-Cache "
            "response routing (ADR 0023)"
        )

    def test_dcache_resp_lq_tag_forwards_to_lq_core(self):
        """dcache_resp with LQ tag (is_sq=0) forwards (tag, data, fault)
        to lq_core.dcache_resp unchanged."""
        dut = make_lsq_parent()
        received = []
        dut.lq_core.dcache_resp.method = lambda tag, data, fault: received.append(
            (tag, data, fault)
        )
        # LQ frag0 tag: is_sq=0, is_frag1=0, idx=0 → tag=0
        dut.dcache_resp(0, 0xCAFE, 0)
        assert len(received) == 1, (
            "LQ-tagged dcache_resp must forward to lq_core.dcache_resp"
        )
        assert received[0] == (0, 0xCAFE, 0)

    def test_dcache_resp_sq_frag0_tag_calls_store_complete(self):
        """dcache_resp with SQ frag0 tag (is_sq=1, is_frag1=0) calls
        sq_store.store_complete(tid, sq_idx, is_frag1=False)."""
        dut = make_lsq_parent()
        # Set up a store at SQ index 0 so store_complete has a valid entry
        # to act on.  tid=0 by default.
        dut.execute_store(seqnum=1, vaddr=0x2000, size=4, data=0xDEAD, tid=0)
        dut.sim_tick(); dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1))  # ADR 0022: SQ frag0 tag, idx=0
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        # SQ entry at idx=0 is valid with tid=0
        assert dut.sq_store.state_sq[0]["valid"] is True
        assert dut.sq_store.state_sq[0]["tid"] == 0
        # Issue dcache_resp with SQ frag0 tag — must route to store_complete
        # (completed flag set in store_complete handler, ADR 0023).
        assert dut.sq_store.state_sq[0]["completed"] is False
        dut.dcache_resp(sq_tag, 0, 0)  # data/fault ignored for stores
        assert dut.sq_store.state_sq[0]["completed"] is True, (
            "SQ-tagged dcache_resp must route to store_complete, which sets "
            "completed=True (ADR 0023)"
        )

    def test_dcache_resp_sq_frag1_tag_calls_store_complete_is_frag1(self):
        """dcache_resp with SQ frag1 tag (is_sq=1, is_frag1=1) calls
        sq_store.store_complete(tid, sq_idx, is_frag1=True)."""
        dut = make_lsq_parent()
        # Set up a split store at SQ index 0 (crosses page boundary)
        dut.execute_store(seqnum=1, vaddr=0xFFE, size=4, data=0xDEAD, tid=0)
        dut.sim_tick(); dut.sim_tick()
        # Both fragments translated
        sq_frag0_tag = (1 << (dut.cfg_tag_n + 1))
        sq_frag1_tag = sq_frag0_tag | (1 << dut.cfg_tag_n)
        dut.translate_result(sq_frag0_tag, 0xFFE, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        dut.translate_result(sq_frag1_tag, 0x1000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        assert dut.sq_store.state_sq[0]["split"] is not None
        # Frag0 ack first — completed must NOT be set (split needs both)
        dut.dcache_resp(sq_frag0_tag, 0, 0)
        assert dut.sq_store.state_sq[0]["completed"] is False, (
            "split store must not complete after only frag0 ack"
        )
        assert dut.sq_store.state_sq[0]["split"]["frag0_done"] is True
        # Frag1 ack — completed must now be True
        dut.dcache_resp(sq_frag1_tag, 0, 0)
        assert dut.sq_store.state_sq[0]["completed"] is True, (
            "split store must complete after BOTH frag acks (ADR 0023)"
        )
        assert dut.sq_store.state_sq[0]["split"]["frag1_done"] is True

    def test_dcache_resp_sq_tag_reads_tid_from_sq_entry(self):
        """dcache_resp with SQ tag reads tid from sq_store.state_sq[idx]["tid"]
        when calling store_complete (so multi-threaded routing works)."""
        dut = make_lsq_parent(cfg_max_threads=2)
        # Insert a store on tid=1 (partition starts at index cfg_sq_per_thread)
        dut.execute_store(seqnum=1, vaddr=0x2000, size=4, data=0xDEAD, tid=1)
        dut.sim_tick(); dut.sim_tick()
        # SQ entry for tid=1 is at global index cfg_sq_per_thread
        sq_idx = dut.cfg_sq_per_thread
        assert dut.sq_store.state_sq[sq_idx]["valid"] is True
        assert dut.sq_store.state_sq[sq_idx]["tid"] == 1
        # Build the SQ frag0 tag for this index (ADR 0022)
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        # Issue dcache_resp — must route to store_complete with tid=1
        # (read from state_sq[sq_idx]["tid"]).
        dut.dcache_resp(sq_tag, 0, 0)
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True, (
            "dcache_resp must route to store_complete with correct sq_idx "
            "decoded from the bit-field tag"
        )
        # The pending_store_complete_tid must be 1 (read from entry's tid)
        assert dut.sq_store.pending_store_complete_tid == 1, (
            "store_complete tid must be read from state_sq[idx][\"tid\"] "
            "(multi-threaded routing)"
        )

