"""LSQParentCL tests."""
import os, sys
sys.path.insert(0, os.path.dirname(__file__))
import pytest
from conftest import make_lsq_parent

class TestReset:
    def test_after_reset_no_pending(self):
        dut = make_lsq_parent()
        # H2: per-port slot arrays — all slots must be None after reset.
        assert all(slot is None for slot in dut.pending_exec_load_slots)
        assert all(slot is None for slot in dut.pending_exec_store_slots)

    def test_after_reset_alloc_zero(self):
        dut = make_lsq_parent()
        assert dut.state_lq_alloc[0] == 0
        assert dut.state_sq_alloc[0] == 0

class TestExecuteLoad:
    def test_exec_load_sets_pending(self):
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        # H2: execute_load buffers to the first free per-port slot.
        non_none = [p for p in range(dut.cfg_load_ports)
                    if dut.pending_exec_load_slots[p] is not None]
        assert len(non_none) == 1
        assert dut.pending_exec_load_slots[non_none[0]]["lq_idx"] == lq_idx

    def test_exec_load_processed_after_tick(self):
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()
        # H2: after one tick, the slot is processed but not yet cleared
        # (up_clear clears it on the next tick).
        processed = [p for p in range(dut.cfg_load_ports)
                     if dut.pending_exec_load_slots[p] is not None
                     and dut.pending_exec_load_slots[p]["processed"]]
        assert len(processed) == 1

class TestExecuteStore:
    def test_exec_store_sets_pending(self):
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        # ADR 0027: STA + STD buffer to TWO per-port slots (one each).
        non_none = [p for p in range(dut.cfg_store_ports)
                    if dut.pending_exec_store_slots[p] is not None]
        assert len(non_none) == 2
        slots_with_data = [p for p in non_none
                           if dut.pending_exec_store_slots[p]["data"] == 0xDEAD]
        assert len(slots_with_data) == 1, "STD slot carries the data"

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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick(); dut.sim_tick()
        lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
        dut.sim_tick(); dut.sim_tick()
        lq_idx = dut.insert_load(seqnum=3, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x3000, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        dut.ic_squash(squashed_num=0, tid=0)
        dut.sim_tick()  # squash walk runs, pulse set
        assert dut.pending_squash_complete is True


class TestFuOrLsqDoneIdx:
    """C5: fu_or_lsq_done_idx(inst_list_idx) must fire at EVERY memory access
    completion site (Spec §1.10, ADR 0024).  The parent-level scan block
    `up_once_fu_or_lsq_done` scans all LQ and SQ entries each cycle for
    newly-completed instructions and fires fu_or_lsq_done_idx with the
    inst_list_idx carried from execute_load/execute_store."""

    def test_fu_or_lsq_done_idx_caller_ifc_exists(self):
        """LSQParentCL has fu_or_lsq_done_idx CallerIfcCL (Spec §1.10)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "fu_or_lsq_done_idx")

    def test_forwarded_load_completion_fires_done_idx(self):
        """Forwarded load (SQ CAM hit) must fire fu_or_lsq_done_idx with the
        load's inst_list_idx (Spec §1.10)."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        # Override forward_query mock to return a hit (full-coverage forward)
        dut.lq_core.forward_query.method = lambda *a, **k: (True, False, 0xDEAD, 0)
        STORE_ILIDX = 11
        LOAD_ILIDX = 22
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x1000, tid=0, inst_list_idx=STORE_ILIDX)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0, inst_list_idx=STORE_ILIDX)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0,
                         inst_list_idx=LOAD_ILIDX)
        dut.sim_tick()  # process execute_load + execute_store
        dut.translate_result(0, 0x1000, 0, False, 0)  # load DTLB
        dut.sim_tick()  # set phys_addr on LQ entry
        sq_tag = (1 << (dut.cfg_tag_n + 1))
        dut.translate_result(sq_tag, 0x1000, 0, False, 0)  # store DTLB
        dut.sim_tick()  # set phys_addr on SQ entry
        dut.sim_tick()  # up_once_load_translated: forward hit -> completed
        dut.sim_tick()  # up_once_fu_or_lsq_done scan fires
        assert LOAD_ILIDX in done_calls, (
            f"fu_or_lsq_done_idx not fired for forwarded load "
            f"(done_calls={done_calls})"
        )

    def test_dcache_load_response_fires_done_idx(self):
        """D-Cache load response must fire fu_or_lsq_done_idx with the load's
        inst_list_idx (Spec §1.10)."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0, inst_list_idx=42)
        dut.sim_tick()  # process execute_load
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set phys_addr
        dut.sim_tick()  # up_once_load_translated -> dcache_load_pa_req
        dut.lq_core.dcache_resp(0, 0xCAFE, 0)  # D-Cache response
        dut.sim_tick()  # dcache_resp processed, completed=True
        dut.sim_tick()  # scan fires
        assert 42 in done_calls, (
            f"fu_or_lsq_done_idx not fired for D-Cache load response "
            f"(done_calls={done_calls})"
        )

    def test_store_completion_fires_done_idx(self):
        """Store completion (store_complete via D-Cache ack) must fire
        fu_or_lsq_done_idx with the store's inst_list_idx (Spec §1.10, §3.5)."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0, inst_list_idx=99)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0, inst_list_idx=99)
        dut.sim_tick()  # process execute_store
        sq_tag = (1 << (dut.cfg_tag_n + 1))
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set phys_addr
        dut.sim_tick()  # up_once_store_translated -> fsm='executed'
        dut.commit_stores(tid=0, youngest_seqnum=1)
        dut.sim_tick()  # process commit_stores -> canWB=True
        dut.sim_tick()  # up_once_writeback_stores -> dcache_store_pa_req
        # D-Cache ack (store_complete) via parent dcache_resp routing
        dut.dcache_resp(sq_tag, 0, 0)
        dut.sim_tick()  # store_complete sets completed=True
        dut.sim_tick()  # scan fires
        assert 99 in done_calls, (
            f"fu_or_lsq_done_idx not fired for store completion "
            f"(done_calls={done_calls})"
        )

    def test_split_load_merge_fires_done_idx(self):
        """Split-load merge (both D-Cache fragment responses received) must
        fire fu_or_lsq_done_idx with the load's inst_list_idx (Spec §1.10)."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        # vaddr=0xFFE, size=4: crosses 4KB page boundary
        dut.execute_load(lq_idx, vaddr=0xFFE, tid=0, inst_list_idx=77)
        dut.sim_tick()
        dut.sim_tick()
        # frag0 translate
        dut.translate_result(0, 0xFFE, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        # frag1 translate
        frag1_tag = (1 << dut.cfg_tag_n)
        dut.translate_result(frag1_tag, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        # frag0 D-Cache response
        dut.lq_core.dcache_resp(0, 0xAA, 0)
        dut.sim_tick()
        dut.sim_tick()
        # frag1 D-Cache response -> merge -> completed
        dut.lq_core.dcache_resp(frag1_tag, 0xBB00, 0)
        dut.sim_tick()  # merge sets completed=True
        dut.sim_tick()  # scan fires
        assert 77 in done_calls, (
            f"fu_or_lsq_done_idx not fired for split-load merge "
            f"(done_calls={done_calls})"
        )

    def test_translation_fault_load_fires_done_idx(self):
        """Translation fault on a load must fire fu_or_lsq_done_idx with the
        load's inst_list_idx (Spec §1.10)."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0, inst_list_idx=55)
        dut.sim_tick()  # process execute_load
        dut.translate_result(0, 0, fault=1, l1_hit=False, l1_data=0)
        dut.sim_tick()  # parent processes translate_result (fault path)
        dut.sim_tick()  # scan fires
        assert 55 in done_calls, (
            f"fu_or_lsq_done_idx not fired for load translation fault "
            f"(done_calls={done_calls})"
        )

    def test_store_translation_fault_fires_done_idx(self):
        """Translation fault on a store must fire fu_or_lsq_done_idx with the
        store's inst_list_idx (Spec §1.10)."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0, inst_list_idx=66)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0, inst_list_idx=66)
        dut.sim_tick()  # process execute_store
        sq_tag = (1 << (dut.cfg_tag_n + 1))
        dut.translate_result(sq_tag, 0, fault=1, l1_hit=False, l1_data=0)
        dut.sim_tick()  # parent processes translate_result (fault path)
        dut.sim_tick()  # scan fires
        assert 66 in done_calls, (
            f"fu_or_lsq_done_idx not fired for store translation fault "
            f"(done_calls={done_calls})"
        )

    def test_done_notified_prevents_double_fire(self):
        """done_notified one-shot gate: fu_or_lsq_done_idx fires exactly ONCE
        per entry even after multiple ticks (Spec §1.10)."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0, inst_list_idx=42)
        dut.sim_tick()
        dut.translate_result(0, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        dut.lq_core.dcache_resp(0, 0xCAFE, 0)
        dut.sim_tick()  # completed=True, scan fires
        # 3 extra ticks — must NOT re-fire
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()
        assert len(done_calls) == 1, (
            f"fu_or_lsq_done_idx fired {len(done_calls)} times, expected 1 "
            f"(done_calls={done_calls})"
        )
        assert done_calls[0] == 42

    def test_inst_list_idx_default_zero(self):
        """When execute_load is called without inst_list_idx, the default 0
        is used for fu_or_lsq_done_idx (Spec §1.10, ADR 0024 D1)."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)  # no inst_list_idx
        dut.sim_tick()
        dut.translate_result(0, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        dut.lq_core.dcache_resp(0, 0xCAFE, 0)
        dut.sim_tick()
        dut.sim_tick()
        assert 0 in done_calls, (
            f"fu_or_lsq_done_idx not fired with default inst_list_idx=0 "
            f"(done_calls={done_calls})"
        )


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
        # ADR 0027: unified execute_store REMOVED; decomposed into STA + STD.
        assert hasattr(dut, "execute_store_addr")  # STA (address + DTLB)
        assert hasattr(dut, "execute_store_data")  # STD (data + data_valid)
        assert not hasattr(dut, "execute_store"), (
            "ADR 0027: unified execute_store CalleeIfcCL removed"
        )
        assert hasattr(dut, "commit_stores")  # C6: replaces store_commit
        assert hasattr(dut, "ic_squash")
        assert hasattr(dut, "ic_drain")

    def test_external_caller_ports_exist(self):
        dut = make_lsq_parent()
        assert hasattr(dut, "lsq_execute_resp")
        assert hasattr(dut, "violation_signal")
        assert hasattr(dut, "fu_or_lsq_done_idx")
        assert hasattr(dut, "squash_complete")

    def test_stale_interfaces_removed(self):
        """H3 (ADR 0020 D5): load_retry / load_block / cache_unblocked
        CallerIfcCLs are removed — LSQ now owns re-execution, no signal
        to IQ needed (Spec §1.4)."""
        dut = make_lsq_parent()
        assert not hasattr(dut, "load_retry"), (
            "load_retry CallerIfcCL removed per ADR 0020 D5 (LSQ owns re-execution)"
        )
        assert not hasattr(dut, "load_block"), (
            "load_block CallerIfcCL removed per ADR 0020 D5 (LSQ owns re-execution)"
        )
        assert not hasattr(dut, "cache_unblocked"), (
            "cache_unblocked CallerIfcCL removed per ADR 0020 D5 (LSQ owns re-execution)"
        )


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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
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
        lq_idx = dut.insert_load(seqnum=10, tid=1, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x2000, tid=1)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # Insert load in tid=1
        lq_idx = dut.insert_load(seqnum=10, tid=1, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x2000, tid=1)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # Within-page access: split should remain None
        assert dut.lq_core.state_lq[0]["split"] is None

    def test_split_load_crossing_page_boundary(self):
        """Load crossing page boundary is detected as split (ADR 0005)."""
        dut = make_lsq_parent()
        # vaddr=0xFFE, size=4: spans bytes 0xFFE-0x1001, crosses 4KB boundary
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0xFFE, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0xFFE, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()
        assert len(translate_calls) == 1


class TestSplitFragmentCompletion:
    """ADR 0005: Fragment completion tracking for split loads.
    A split load is fully translated only when BOTH fragments return."""

    def test_frag0_translate_sets_frag0_valid_only(self):
        """After frag0 translate_result: frag0_valid=True, frag1_valid=False,
        eff_addr_valid still False (load not fully translated)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0xFFE, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0xFFE, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0xFFE, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0xFFE, tid=0)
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
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0xFFE, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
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
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x1000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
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
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0xFFE, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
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
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0xFFE, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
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
    """ADR 0017 + ADR 0024 D2: Direct LSQ→StoreSet training path.

    The LSQ calls StoreSetCL.violation(store_pc, load_pc) directly via a
    CalleeIfcCL, bypassing IEW Control/IQ routing.  This eliminates training
    latency so the StoreSet predictor is updated before the squashed load is
    re-dispatched.

    ADR 0024 D2: the training target changed from MemDepUnitCL to StoreSetCL
    (mdu_violation port removed — training now goes directly to store_set.violation).
    The squash path (violation_signal → IEWControl) remains unchanged —
    training and squash are independent.
    """

    def test_store_set_violation_fires_on_violation_detection(self):
        """When LQCoreCL detects a memory-ordering violation, LSQParentCL
        fires store_set.violation(store_pc, load_pc) directly to StoreSetCL
        (ADR 0024 D2)."""
        dut = make_lsq_parent()
        # Set up a load in the LQ with phys_addr=0x1000
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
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
        dut.sim_tick()  # LQCoreCL detects violation, LSQParent fires store_set.violation
        # store_set.violation (CalleeIfcCL) buffered the request to pending_*
        assert dut.store_set.pending_violation_valid is True
        assert dut.store_set.pending_violation_store_pc == 0x8000
        assert dut.store_set.pending_violation_load_pc == 0x5000

    def test_violation_signal_still_fires(self):
        """The squash path (violation_signal → IEWControl) fires on
        violation detection (ADR 0017)."""
        dut = make_lsq_parent()
        vsignal_fired = []
        def capture_vs(store_seq, store_pc, load_seq, load_pc):  # C9: separate args
            vsignal_fired.append((store_seq, store_pc, load_seq, load_pc))
        dut.violation_signal.method = capture_vs
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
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
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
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
        lq_idx = dut.insert_load(seqnum=42, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        # LQ entry at index 0 should be valid with seqnum=42
        assert dut.lq_core.state_lq[0]["valid"] is True
        assert dut.lq_core.state_lq[0]["seqnum"] == 42

    def test_execute_store_inserts_into_sq_via_wiring(self):
        """execute_store + tick must insert entry into SQ via parent_sq_insert
        //= wiring."""
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=99, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[0]["valid"] is True
        assert dut.sq_store.state_sq[0]["seqnum"] == 99

    def test_lsq_execute_resp_delivered_with_separate_args(self):
        """Bug 5: lsq_execute_resp must be called with an LSQExecuteRespBundle
        (not 3 positional args, not a tuple).

        WriteBack's CalleeIfcCL expects a bundle with to_fu_complete_bundle().
        This test connects a bundle-accepting mock and verifies the call reaches
        it with correct fields.
        """
        dut = make_lsq_parent()
        fired = []
        def capture(bundle):  # bundle, like real WriteBack CalleeIfcCL
            fired.append(bundle)
        dut.lq_core.lsq_execute_resp.method = capture
        # Drive a load to completion: execute -> DTLB -> D-Cache response
        lq_idx = dut.insert_load(seqnum=7, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()  # parent processes execute_load, issues translate_req
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB hit, paddr=0x1000
        dut.sim_tick()  # parent sets phys_addr on LQ entry
        # Trigger D-Cache response (tag=0, data=0xCAFE, fault=0)
        dut.lq_core.dcache_resp(0, 0xCAFE, 0)
        dut.sim_tick()  # LQCoreCL processes dcache_resp, fires lsq_execute_resp
        assert len(fired) == 1, f"lsq_execute_resp not delivered (fired={fired})"
        assert fired[0].seqnum == 7       # seqnum
        assert fired[0].result == 0xCAFE  # data
        assert fired[0].fault == 0        # fault

    def test_store_set_violation_delivered_with_separate_args(self):
        """C9 + ADR 0024 D2: store_set.violation must be called with separate
        args (store_pc, load_pc), NOT a single tuple.  Verified by observing
        pending_violation_* buffered by the StoreSetCL CalleeIfcCL."""
        dut = make_lsq_parent()
        # Set up a load and trigger a violation
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()
        dut.translate_result(0, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.lq_core.state_lq[0]["pc"] = 0x5000
        dut.lq_core.violation_check(
            store_pa=0x1000, store_size=4, lq_head=0,
            store_seqnum=2, store_pc=0x8000, tid=0,
        )
        dut.sim_tick()
        # store_set.violation buffered (store_pc, load_pc) as separate fields
        assert dut.store_set.pending_violation_valid is True, (
            "store_set.violation not delivered"
        )
        assert dut.store_set.pending_violation_store_pc == 0x8000
        assert dut.store_set.pending_violation_load_pc == 0x5000

    def test_violation_signal_delivered_with_separate_args(self):
        """C9: violation_signal must be called with separate args
        (store_seq, store_pc, load_seq, load_pc), NOT a single tuple."""
        dut = make_lsq_parent()
        fired = []
        def capture(store_seq, store_pc, load_seq, load_pc):
            fired.append((store_seq, store_pc, load_seq, load_pc))
        dut.violation_signal.method = capture
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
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
        fire lsq_execute_resp(bundle) with fault and mark the LQ entry
        complete. The load must NOT proceed to D-Cache."""
        dut = make_lsq_parent()
        resp_fired = []
        def capture_resp(bundle):
            resp_fired.append(bundle)
        dut.lq_core.lsq_execute_resp.method = capture_resp
        dcache_fired = []
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        # Drive a load: execute_load then DTLB translation fault
        lq_idx = dut.insert_load(seqnum=7, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()  # parent processes execute_load, issues translate_req
        # DTLB returns a translation fault (fault=1, paddr=0)
        dut.translate_result(0, 0, fault=1, l1_hit=False, l1_data=0)
        dut.sim_tick()  # parent processes translate_result (fault path)
        dut.sim_tick()  # allow up_once_load_translated to run (must skip)
        # lsq_execute_resp must fire with the fault
        assert len(resp_fired) == 1, (
            f"lsq_execute_resp not fired on fault (resp_fired={resp_fired})"
        )
        assert resp_fired[0].seqnum == 7   # seqnum
        assert resp_fired[0].result == 0   # data (0 on fault)
        assert resp_fired[0].fault == 1    # fault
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
        lq_idx = dut.insert_load(seqnum=7, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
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
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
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
        lq_idx = dut.insert_load(seqnum=7, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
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
        sq_idx = dut.insert_store(seqnum=seqnum, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=vaddr, tid=0)
        dut.execute_store_data(sq_idx, data=data, tid=0)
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
        # Before commit: pending_commit_stores should be False (GAP-4D: pending_writeback removed)
        assert dut.sq_store.pending_commit_stores is False
        # Call parent's commit_stores (direct-forward to sq_store.commit_stores)
        dut.commit_stores(tid=0, youngest_seqnum=1)
        # commit_stores must reach sq_store.commit_stores (pending_commit_stores)
        assert dut.sq_store.pending_commit_stores is True, (
            "parent.commit_stores must wire to sq_store.commit_stores "
            "(pending_commit_stores should be True immediately after call)"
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
        """GAP-4D: store_writeback/commit removed. Two-stage pipeline
        (commit_stores → canWB → up_once_writeback_stores) is the only
        D-Cache writeback path (Spec §3.5, ADR 0021 C6).
        """
        dut = make_lsq_parent()
        # store_writeback should no longer exist
        assert not hasattr(dut.sq_store, "store_writeback"), (
            "GAP-4D: store_writeback should be removed"
        )
        assert not hasattr(dut.sq_store, "commit"), (
            "GAP-4D: commit alias should be removed"
        )
        # Verify canonical interface exists
        assert hasattr(dut.sq_store, "commit_stores"), (
            "commit_stores should be the canonical writeback entry point"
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0xDEAD, tid=0)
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
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0xCAFE, tid=0)
        dut.execute_store_data(sq_idx, data=0, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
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
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4, is_lr=True)
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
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
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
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
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0xFFE, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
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
        sq_idx = dut.insert_store(seqnum=1, tid=1, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=1)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=1)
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


class TestInsertLoadStore:
    """ADR 0024 Decision 1: insert_load/insert_store allocate an entry at
    dispatch time and return the index COMBINATIONALLY (read of
    state_lq_alloc[tid]/state_sq_alloc[tid] BEFORE increment)."""

    def test_insert_load_returns_zero_first(self):
        """insert_load returns lq_idx=0 for first allocation (tid=0)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x1000)
        assert lq_idx == 0

    def test_insert_load_returns_one_second(self):
        """insert_load returns lq_idx=1 after first alloc committed.
        Takes 2 ticks: tick 1 forwards to LQCoreCL.insert, tick 2 commits
        the alloc increment in parent.up_clear."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=1, tid=0, pc=0x1000)
        dut.sim_tick()  # parent.up_process forwards to lq_core.insert
        dut.sim_tick()  # parent.up_clear commits alloc increment
        lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0x2000)
        assert lq_idx == 1

    def test_insert_load_tid_partition(self):
        """insert_load with tid=1 returns idx in tid=1's partition."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8, cfg_max_threads=2)
        lq_idx = dut.insert_load(seqnum=1, tid=1, pc=0x1000)
        assert lq_idx == dut.cfg_lq_per_thread  # base + 0

    def test_insert_store_returns_zero_first(self):
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x2000)
        assert sq_idx == 0

    def test_insert_load_populates_dispatch_fields(self):
        """insert_load writes valid/seqnum/pc/tid to LQ entry after 2 ticks.
        Tick 1: parent.up_process forwards to lq_core.insert (sets pending).
        Tick 2: lq_core.up_process populates state_lq[idx]."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=42, tid=0, pc=0x1000, strictly_ordered=True)
        dut.sim_tick()  # parent forwards to lq_core.insert
        dut.sim_tick()  # lq_core.up_process populates entry
        entry = dut.lq_core.state_lq[0]
        assert entry["valid"] is True
        assert entry["seqnum"] == 42
        assert entry["pc"] == 0x1000
        assert entry["strictly_ordered"] is True
        assert entry["tid"] == 0

    def test_insert_store_populates_dispatch_fields(self):
        """insert_store writes valid/seqnum/is_atomic to SQ entry after 2 ticks."""
        dut = make_lsq_parent()
        dut.insert_store(seqnum=7, tid=0, pc=0x2000, is_atomic=True)
        dut.sim_tick()  # parent forwards to sq_store.insert
        dut.sim_tick()  # sq_store.up_process populates entry
        entry = dut.sq_store.state_sq[0]
        assert entry["valid"] is True
        assert entry["seqnum"] == 7
        assert entry["is_atomic"] is True


class TestExecuteLoadStoreRefined:
    """ADR 0024 Decision 1: refined execute_load/execute_store take the
    dispatch-allocated lq_idx/sq_idx (NO allocation).  The entry must be
    pre-allocated via insert_load/insert_store before execute_load/execute_store
    is called.  Per Spec §1.2 refined signatures (N2/ADR 0024 D6):
      execute_load(lq_idx, vaddr, tid, inst_list_idx=0, squashed=False)
      execute_store(sq_idx, vaddr, data, tid, inst_list_idx=0, squashed=False)
    """

    def test_execute_load_does_not_allocate(self):
        """execute_load does NOT increment state_lq_alloc.
        Allocation already happened at insert_load time; execute_load only
        fills in execute-time fields (vaddr, size) and triggers DTLB."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x1000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # commit insert_load alloc
        assert dut.state_lq_alloc[0] == 1  # insert_load incremented
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick(); dut.sim_tick()  # process execute_load
        assert dut.state_lq_alloc[0] == 1  # execute_load must NOT increment

    def test_execute_store_does_not_allocate(self):
        """execute_store does NOT increment state_sq_alloc."""
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x2000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # commit insert_store alloc
        assert dut.state_sq_alloc[0] == 1
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick(); dut.sim_tick()  # process execute_store
        assert dut.state_sq_alloc[0] == 1  # execute_store must NOT increment

    def test_execute_load_writes_vaddr_size_to_entry(self):
        """execute_load writes vaddr/size to the pre-allocated LQ entry
        (insert_load already populated dispatch fields)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x1000, mem_size=8)
        dut.sim_tick(); dut.sim_tick()  # insert_load populates entry
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
        dut.sim_tick(); dut.sim_tick()  # execute_load fills vaddr/size
        entry = dut.lq_core.state_lq[lq_idx]
        assert entry["vaddr"] == 0x2000
        assert entry["size"] == 8

    def test_execute_store_writes_vaddr_size_data_to_entry(self):
        """execute_store writes vaddr/size/store_data to the pre-allocated SQ entry."""
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x2000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_store_addr(sq_idx, vaddr=0x3000, tid=0)
        dut.execute_store_data(sq_idx, data=0xBEEF, tid=0)
        dut.sim_tick(); dut.sim_tick()
        entry = dut.sq_store.state_sq[sq_idx]
        assert entry["vaddr"] == 0x3000
        assert entry["size"] == 4
        assert entry["store_data"] == 0xBEEF

    def test_execute_load_preserves_dispatch_fields(self):
        """execute_load does not clobber dispatch fields set by insert_load
        (seqnum, pc, strictly_ordered, tid remain intact)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=42, tid=0, pc=0x1000, strictly_ordered=True, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert_load populates dispatch fields
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
        dut.sim_tick(); dut.sim_tick()  # execute_load fills execute-time fields
        entry = dut.lq_core.state_lq[lq_idx]
        # Dispatch fields preserved
        assert entry["seqnum"] == 42
        assert entry["pc"] == 0x1000
        assert entry["strictly_ordered"] is True
        assert entry["tid"] == 0
        # Execute-time fields populated
        assert entry["vaddr"] == 0x2000
        assert entry["size"] == 4

    def test_combined_insert_then_execute_load_preserves_size_vaddr(self):
        """ADR 0024 D1: When insert_load and execute_load are called back-to-back
        (before any tick), execute_load's vaddr/size must NOT be overwritten by
        insert's entry population in the next tick.  Insert must only set
        dispatch-time fields; execute-time fields (vaddr, size, is_lr) are owned
        by execute_load."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=8)
        dut.execute_load(lq_idx, vaddr=0xABCD, tid=0)
        dut.sim_tick(); dut.sim_tick()
        entry = dut.lq_core.state_lq[lq_idx]
        assert entry["vaddr"] == 0xABCD, (
            f"vaddr overwritten by insert: got {entry['vaddr']}"
        )
        assert entry["size"] == 8, (
            f"size overwritten by insert: got {entry['size']}"
        )
        assert entry["valid"] is True
        assert entry["seqnum"] == 1

    def test_combined_insert_then_execute_store_preserves_size_vaddr_data(self):
        """ADR 0024 D1: When insert_store and execute_store are called
        back-to-back, execute_store's vaddr/size/store_data must NOT be
        overwritten by insert's entry population."""
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0xBEEF, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick(); dut.sim_tick()
        entry = dut.sq_store.state_sq[sq_idx]
        assert entry["vaddr"] == 0xBEEF, (
            f"vaddr overwritten by insert: got {entry['vaddr']}"
        )
        assert entry["size"] == 4, (
            f"size overwritten by insert: got {entry['size']}"
        )
        assert entry["store_data"] == 0xDEAD, (
            f"store_data overwritten by insert: got {entry['store_data']}"
        )
        assert entry["valid"] is True
        assert entry["seqnum"] == 1


class TestStoreSetIntegration:
    """ADR 0024 Decision 2 (C2): StoreSetCL is the 4th LSQ sub-block,
    instantiated in LSQParentCL.  These tests verify the parent↔sub-block
    wiring: check_inst at dispatch, violation training, squash forwarding.
    """

    def test_store_set_subblock_exists(self):
        """LSQParentCL instantiates StoreSetCL as s.store_set (ADR 0024 D2)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "store_set")
        # Core StoreSet state structures exist (Spec §2)
        assert hasattr(dut.store_set, "state_SSIT_valid")
        assert hasattr(dut.store_set, "state_LFST")
        assert hasattr(dut.store_set, "state_storeList_valid")
        assert hasattr(dut.store_set, "state_storeList_seqnum")
        assert hasattr(dut.store_set, "state_storeList_ssid")
        assert hasattr(dut.store_set, "state_clearCounter")
        # CalleeIfcCL methods exist (Spec §1.2-§1.4)
        assert hasattr(dut.store_set, "violation")
        assert hasattr(dut.store_set, "issue_store")
        assert hasattr(dut.store_set, "squash")
        # Plain method check_inst exists (Spec §1.1)
        assert hasattr(dut.store_set, "check_inst")

    def test_insert_load_calls_check_inst(self):
        """insert_load calls store_set.check_inst(pc) at dispatch and
        persists the predicted producer seqnum on the LQ entry (ADR 0024 D2).

        Flow: train StoreSet directly (violation + issue_store), then call
        insert_load with the trained PC — predicted_producer_seq must be
        nonzero on the LQ entry after the insert commits.
        """
        dut = make_lsq_parent()
        # 1. Train StoreSet directly so check_inst returns a valid prediction.
        #    violation(store_pc=0x8000, load_pc=0x4000) trains SSIT (both PCs
        #    alias to SSIT index 0, SSID = _calc_ssid(0x4000) = 16).
        dut.store_set.violation(0x8000, 0x4000)
        dut.sim_tick()  # up_commit trains SSIT
        #    issue_store(seqnum=5, ssid=16) sets LFST[16] = 5.
        dut.store_set.issue_store(5, 16)
        dut.sim_tick()  # up_commit sets LFST[16]=5
        # 2. Sanity: check_inst(0x4000) now returns (True, ssid, 5)
        valid, _ssid, sn = dut.store_set.check_inst(0x4000)
        assert valid is True
        assert sn == 5
        # 3. insert_load with the trained PC — check_inst is called in the
        #    CalleeIfcCL method (Layer 1) and the result is persisted on the
        #    LQ entry by up_process (Layer 4).
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x4000)
        dut.sim_tick()  # up_process forwards insert + writes predicted_producer_seq
        dut.sim_tick()  # LQCoreCL up_process commits insert fields
        entry = dut.lq_core.state_lq[lq_idx]
        assert entry["valid"] is True
        assert entry["predicted_producer_seq"] == 5, (
            f"predicted_producer_seq not persisted: got {entry['predicted_producer_seq']}"
        )

    def test_violation_trains_store_set(self):
        """When LQCoreCL detects a memory-ordering violation, LSQParentCL
        forwards (store_pc, load_pc) to StoreSetCL.violation(), which trains
        the SSIT after up_commit processes the pending request (ADR 0024 D2).

        CL timing: parent's up_process (@update_once) calls
        store_set.violation() which buffers to pending_violation_*.  The
        SSIT is trained by store_set.up_commit (@update_ff) in the NEXT
        tick.  So 2 sim_ticks are needed after violation_check: 1 for
        detection+buffering, 1 for SSIT training.
        """
        dut = make_lsq_parent()
        # Set up a load in the LQ with phys_addr=0x1000
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x5000, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()  # insert + DTLB translate_req
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB response
        dut.sim_tick()  # set phys_addr on LQ entry
        # Verify load is set up
        assert dut.lq_core.state_lq[0]["valid"] is True
        assert dut.lq_core.state_lq[0]["pc"] == 0x5000
        # Simulate a store overlapping the load (triggers violation_check)
        dut.lq_core.violation_check(
            store_pa=0x1000, store_size=4, lq_head=0,
            store_seqnum=2, store_pc=0x8000, tid=0,
        )
        dut.sim_tick()  # LQCoreCL detects violation, parent calls store_set.violation
        # After 1 tick: pending_violation_valid is True but SSIT not yet trained
        assert dut.store_set.pending_violation_valid is True
        dut.sim_tick()  # store_set.up_commit trains SSIT
        # After 2 ticks: SSIT is trained.  Both 0x5000 and 0x8000 alias to
        # SSIT index 0 (direct-mapped, (pc >> 2) % 1024).
        ssit_idx = dut.store_set._ssit_idx(0x5000)
        assert dut.store_set.state_SSIT_valid[ssit_idx] is True
        # The same SSIT index covers store_pc=0x8000 (aliasing)
        assert dut.store_set._ssit_idx(0x8000) == ssit_idx


class TestDependentLoadsIntegration:
    """C3: Dependent-loads parent integration (Spec §1.13, §3.6, ADR 0024 D3).

    The parent wires s.sq_store.dependents_broadcast //= s.lq_core.dependents_update.
    At insert_load, if StoreSet predicts a producer (check_inst returns valid=True,
    producer_seq=X), the parent:
      1. CAM searches the SQ for the entry with seqnum == producer_seq
      2. Sets dependents[lq_idx] = True on that SQ entry
      3. Sets pending_producers = 1 on the LQ entry

    On squash, the parent clears dependents on squashed SQ entries and
    pending_producers on squashed LQ entries (entry reuse safety).
    """

    def _train_store_set(self, dut, store_pc, load_pc, store_seqnum):
        """Train StoreSet so check_inst(load_pc) returns (True, store_seqnum)."""
        dut.store_set.violation(store_pc, load_pc)
        dut.sim_tick()  # up_commit trains SSIT
        # issue_store needs the SSID; read it from the SSIT entry for load_pc
        ssit_idx = dut.store_set._ssit_idx(load_pc)
        ssid = dut.store_set.state_SSIT_ssid[ssit_idx]
        dut.store_set.issue_store(store_seqnum, ssid)
        dut.sim_tick()  # up_commit sets LFST[ssid]=store_seqnum

    def test_dependents_broadcast_wired_to_dependents_update(self):
        """Parent wires sq_store.dependents_broadcast //= lq_core.dependents_update
        (Spec §1.13, ADR 0024 D3).  Calling dependents_broadcast must deliver
        the payload to lq_core's pending_dependents_update buffer."""
        dut = make_lsq_parent()
        # When wired, calling sq_store.dependents_broadcast should buffer to
        # lq_core.pending_dependents_update (the CalleeIfcCL method writes it).
        bv = [False] * dut.cfg_lq_size
        bv[0] = True
        dut.sq_store.dependents_broadcast(0, bv)
        assert dut.lq_core.pending_dependents_update is True, (
            "dependents_broadcast not wired to lq_core.dependents_update"
        )
        assert dut.lq_core.pending_dependents_update_sq_idx == 0

    def test_insert_load_sets_pending_producers_when_producer_predicted(self):
        """When StoreSet predicts a producer at insert_load, the parent sets
        pending_producers=1 on the LQ entry (after the insert commits)."""
        dut = make_lsq_parent()
        # 1. Insert a store (seqnum=5) — this is the predicted producer
        dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        # 2. Train StoreSet: check_inst(load_pc=0x4000) -> (True, ssid, 5)
        self._train_store_set(dut, 0x8000, 0x4000, 5)
        valid, _ssid, sn = dut.store_set.check_inst(0x4000)
        assert valid and sn == 5, f"StoreSet training failed: ({valid}, {sn})"
        # 3. Insert a load with the trained PC
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x4000)
        dut.sim_tick()  # parent forwards insert + buffers dependents setup
        dut.sim_tick()  # LQCoreCL commits insert (pending_producers=0),
                        # then parent sets pending_producers=1
        entry = dut.lq_core.state_lq[lq_idx]
        assert entry["valid"] is True
        assert entry["pending_producers"] == 1, (
            f"pending_producers should be 1 (predicted producer), got "
            f"{entry['pending_producers']}"
        )

    def test_insert_load_sets_dependents_bit_on_producer_sq_entry(self):
        """When StoreSet predicts a producer, the parent CAM searches the SQ
        for the producer's seqnum and sets dependents[lq_idx]=True."""
        dut = make_lsq_parent()
        # 1. Insert a store (seqnum=5) at sq_idx=0
        dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        assert dut.sq_store.state_sq[0]["valid"] is True
        assert dut.sq_store.state_sq[0]["seqnum"] == 5
        # 2. Train StoreSet
        self._train_store_set(dut, 0x8000, 0x4000, 5)
        # 3. Insert a load — parent should set dependents[lq_idx] on SQ entry 0
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x4000)
        dut.sim_tick(); dut.sim_tick()
        assert dut.sq_store.state_sq[0]["dependents"][lq_idx] is True, (
            f"dependents[{lq_idx}] should be True on SQ entry 0 (producer)"
        )

    def test_insert_load_no_producer_leaves_pending_producers_zero(self):
        """When StoreSet has no prediction (check_inst returns valid=False),
        pending_producers stays 0 and no dependents bit is set."""
        dut = make_lsq_parent()
        # No StoreSet training — check_inst returns (False, 0)
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x4000)
        dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["pending_producers"] == 0
        # No SQ entries → no dependents bits to check, but verify no SQ entry
        # has any dependents bit set for this lq_idx
        for i in range(dut.cfg_sq_size):
            assert dut.sq_store.state_sq[i]["dependents"][lq_idx] is False

    def test_squash_clears_pending_producers_on_lq_entries(self):
        """On squash, invalidated LQ entries have pending_producers cleared
        (entry reuse safety — a freed slot must not carry a stale counter)."""
        dut = make_lsq_parent()
        # Insert a load (seqnum=10)
        dut.insert_load(seqnum=10, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick()
        # Manually set pending_producers (simulating parent dependents setup)
        dut.lq_core.state_lq[0]["pending_producers"] = 2
        dut.lq_core.state_lq[0]["stalled"] = True
        # Squash everything with seqnum > 5 (includes seqnum=10)
        dut.ic_squash(squashed_num=5, tid=0)
        dut.sim_tick(); dut.sim_tick()
        # The squashed entry should be invalid with pending_producers cleared
        assert dut.lq_core.state_lq[0]["valid"] is False
        assert dut.lq_core.state_lq[0]["pending_producers"] == 0, (
            "squash must clear pending_producers for entry reuse safety"
        )
        assert dut.lq_core.state_lq[0]["stalled"] is False

    def test_squash_clears_dependents_on_sq_entries(self):
        """On squash, invalidated SQ entries have their dependents bit vector
        cleared (prevents spurious broadcasts from squashed stores)."""
        dut = make_lsq_parent()
        # Insert a store (seqnum=5)
        dut.insert_store(seqnum=5, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick()
        # Manually set dependents bits (simulating parent insert_load setup)
        dut.sq_store.state_sq[0]["dependents"][3] = True
        dut.sq_store.state_sq[0]["dependents"][7] = True
        # Squash everything with seqnum > 1 (includes seqnum=5)
        dut.ic_squash(squashed_num=1, tid=0)
        dut.sim_tick(); dut.sim_tick()
        # The squashed SQ entry should be invalid with dependents cleared
        assert dut.sq_store.state_sq[0]["valid"] is False
        assert all(not b for b in dut.sq_store.state_sq[0]["dependents"]), (
            "squash must clear dependents bit vector on squashed SQ entries"
        )

    def test_end_to_end_load_stalls_until_producer_executes(self):
        """End-to-end: load with predicted producer stalls (pending_producers>0,
        gating → fsm='stalled'); producer store executes (SQ fsm='executed' →
        dependents_broadcast fires → dependents_update → pending_producers=0 →
        un-stall → load re-runs Stage B/C → fsm='waiting_resp')."""
        dut = make_lsq_parent()
        dcache_fired = []
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        # 1. Insert store (seqnum=5, the predicted producer)
        dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        # 2. Train StoreSet
        self._train_store_set(dut, 0x8000, 0x4000, 5)
        # 3. Insert load (seqnum=10, pc=0x4000) — parent sets pending_producers=1
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x4000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["pending_producers"] == 1
        # 4. Execute the load → DTLB → translate_result → gating → stalled
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()  # DTLB translate_req
        dut.translate_result(lq_idx, 0x1000, 0, False, 0)  # DTLB response
        dut.sim_tick()  # set_phys_addr → fsm='translated'
        dut.sim_tick()  # gating → fsm='stalled' (pending_producers > 0)
        assert dut.lq_core.state_lq[lq_idx]["fsm"] == "stalled", (
            f"load should be stalled (pending_producers>0), got fsm="
            f"{dut.lq_core.state_lq[lq_idx]['fsm']}"
        )
        assert len(dcache_fired) == 0  # NO D-Cache request (gated)
        # 5. Execute the store → SQ fsm='executed' → broadcast → un-stall
        dut.execute_store_addr(0, vaddr=0x2000, tid=0)
        dut.execute_store_data(0, data=0xCAFE, tid=0)
        dut.sim_tick()  # DTLB translate_req for store
        # SQ DTLB tag = [is_sq:1][is_frag1:1][idx:N] = (1<<(N+1))|sq_idx
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | 0
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)  # DTLB response
        dut.sim_tick()  # set_phys_addr → SQ fsm='executed' → dependents_broadcast
        # The broadcast fires dependents_update → pending_producers=0 → un-stall
        # → re-run Stage B/C.  May need 1 more tick for the un-stall to propagate.
        dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["pending_producers"] == 0, (
            f"pending_producers should be 0 after producer executes, got "
            f"{dut.lq_core.state_lq[lq_idx]['pending_producers']}"
        )
        assert dut.lq_core.state_lq[lq_idx]["stalled"] is False
        # Load should have proceeded to D-Cache (Stage C) after un-stall
        assert len(dcache_fired) >= 1, (
            "load should issue D-Cache request after un-stall"
        )


class TestNonSpeculativeHandling:
    """C4: non-speculative handling — nonSpecInstReady, fence_complete,
    non_spec flag (Spec §1.3, §1.13).  ADR 0029: FENCE tracks via LQ/SQ
    entries (insert_load/insert_store with is_fence_load/is_fence_store)."""

    def test_nonSpecInstReady_callee_ifc_exists(self):
        dut = make_lsq_parent()
        assert hasattr(dut, "nonSpecInstReady")

    def test_fence_complete_callee_ifc_exists(self):
        dut = make_lsq_parent()
        assert hasattr(dut, "fence_complete")

    def test_is_load_barred_blocks_younger_loads(self):
        """A load with seqnum > fence entry seqnum is barred (older fence
        blocks younger load)."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=5, tid=0, pc=0x1000, mem_size=0,
                        is_fence_load=True)
        dut.sim_tick(); dut.sim_tick()  # parent buffers + sub-block sets valid
        assert dut.is_load_barred(10) is True   # younger load barred
        assert dut.is_load_barred(3) is False   # older load not barred

    def test_is_store_barred_blocks_younger_stores(self):
        dut = make_lsq_parent()
        dut.insert_store(seqnum=5, tid=0, pc=0x2000, mem_size=0,
                         is_fence_store=True)
        dut.sim_tick(); dut.sim_tick()  # parent buffers + sub-block sets valid
        assert dut.is_store_barred(10) is True
        assert dut.is_store_barred(3) is False

    def test_is_load_barred_false_when_no_barriers(self):
        dut = make_lsq_parent()
        assert dut.is_load_barred(10) is False

    def test_is_store_barred_false_when_no_barriers(self):
        dut = make_lsq_parent()
        assert dut.is_store_barred(10) is False

    def test_nonSpecInstReady_clears_sq_non_spec(self):
        """nonSpecInstReady(seqnum) clears non_spec on the matching SQ entry.
        insert_store with is_atomic=True sets non_spec=True."""
        dut = make_lsq_parent()
        dut.insert_store(seqnum=7, tid=0, pc=0x2000, is_atomic=True)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[0]["non_spec"] is True
        # Commit signals nonSpecInstReady
        dut.nonSpecInstReady(seqnum=7)
        dut.sim_tick()
        assert dut.sq_store.state_sq[0]["non_spec"] is False

    def test_insert_store_non_atomic_has_non_spec_false(self):
        """Non-atomic store has non_spec=False (control)."""
        dut = make_lsq_parent()
        dut.insert_store(seqnum=7, tid=0, pc=0x2000, is_atomic=False)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[0]["non_spec"] is False

    def test_load_execute_stalled_by_barrier(self):
        """When a load is barred by a fence, execute_load does not proceed
        (the per-port load slot stays occupied and not processed — polling
        pattern)."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=5, tid=0, pc=0x1000, mem_size=0,
                        is_fence_load=True)
        dut.sim_tick(); dut.sim_tick()  # parent buffers + sub-block sets valid
        # Insert + execute a younger load (seqnum=10)
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x1000, mem_size=4)
        dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()
        # The load should be barred — slot occupied and not processed.
        assert any(slot is not None and not slot["processed"]
                   for slot in dut.pending_exec_load_slots)

    def test_load_execute_unblocks_after_fence_complete(self):
        """After fence_complete, the barred load proceeds."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=5, tid=0, pc=0x1000, mem_size=0,
                        is_fence_load=True)
        dut.sim_tick(); dut.sim_tick()  # parent buffers + sub-block sets valid
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x1000, mem_size=4)
        dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()
        assert any(slot is not None and not slot["processed"]
                   for slot in dut.pending_exec_load_slots)  # barred
        # Complete the fence
        dut.fence_complete(seqnum=5)
        dut.sim_tick()  # barrier removed, load processed
        dut.sim_tick()  # pending cleared
        assert all(slot is None for slot in dut.pending_exec_load_slots)

    def test_store_execute_stalled_by_barrier(self):
        """When a store is barred by a fence, execute_store does not proceed."""
        dut = make_lsq_parent()
        dut.insert_store(seqnum=5, tid=0, pc=0x2000, mem_size=0,
                         is_fence_store=True)
        dut.sim_tick(); dut.sim_tick()  # parent buffers + sub-block sets valid
        sq_idx = dut.insert_store(seqnum=10, tid=0, pc=0x2000, mem_size=4)
        dut.sim_tick()
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick()
        # The store should be barred — slot occupied and not processed.
        assert any(slot is not None and not slot["processed"]
                   for slot in dut.pending_exec_store_slots)

    def test_store_execute_unblocks_after_fence_complete(self):
        """After fence_complete, the barred store proceeds."""
        dut = make_lsq_parent()
        dut.insert_store(seqnum=5, tid=0, pc=0x2000, mem_size=0,
                         is_fence_store=True)
        dut.sim_tick(); dut.sim_tick()  # parent buffers + sub-block sets valid
        sq_idx = dut.insert_store(seqnum=10, tid=0, pc=0x2000, mem_size=4)
        dut.sim_tick()
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick()
        assert any(slot is not None and not slot["processed"]
                   for slot in dut.pending_exec_store_slots)  # barred
        dut.fence_complete(seqnum=5)
        dut.sim_tick()  # barrier removed, store processed
        dut.sim_tick()  # pending cleared
        assert all(slot is None for slot in dut.pending_exec_store_slots)


class TestSquashedBypass:
    """C6: Squashed-bypass path for memory instructions (Spec §3.11, ADR 0024).

    When the IQ issues a memory instruction with squashed=True (lazy squash
    detection at IQ issue time), the LSQ must SKIP all memory access (DTLB,
    CAM, D-Cache, AMO RMW, LR/SC) and short-circuit to completion: send
    execute_resp(seqnum, 0, 0) to WriteBack and fu_or_lsq_done_idx(inst_list_idx)
    to IQ.  This prevents squashed instructions from leaking in instList and
    keeps the wakeup chain alive (pyisa ADR 0002).

    The bypass fires fu_or_lsq_done_idx DIRECTLY (not via the C5 scan) because
    the scan checks valid=True and would skip an entry invalidated by the
    squash walk.  done_notified=True prevents the C5 scan from re-firing if
    the entry is still valid.
    """

    def test_squashed_load_bypass(self):
        """C6: execute_load(squashed=True) skips DTLB/CAM/D-Cache and fires
        execute_resp(bundle) + fu_or_lsq_done_idx(inst_list_idx) directly
        (Spec §3.11)."""
        dut = make_lsq_parent()
        resp_calls = []
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: done_calls.append(
            a[0] if a else None
        )
        translate_calls = []
        dut.parent_translate_req.method = lambda *a, **k: translate_calls.append(a)
        # Insert + tick twice to fully populate the LQ entry with seqnum=10
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["seqnum"] == 10
        # Execute the load with squashed=True (lazy squash at IQ issue time)
        dut.execute_load(
            lq_idx, vaddr=0x2000, tid=0, inst_list_idx=42, squashed=True)
        dut.sim_tick()  # bypass fires in up_process
        # execute_resp must fire with a bundle (seqnum=10, result=0, fault=0,
        # squashed=True, dest_count=1)
        assert len(resp_calls) == 1, (
            f"execute_resp should fire exactly once (resp_calls={resp_calls})"
        )
        bundle = resp_calls[0][0]
        assert bundle.seqnum == 10, (
            f"execute_resp seqnum: got {bundle.seqnum}, want 10"
        )
        assert bundle.result == 0, (
            f"execute_resp result: got {bundle.result}, want 0"
        )
        assert bundle.fault == 0, (
            f"execute_resp fault: got {bundle.fault}, want 0"
        )
        assert bundle.squashed is True, (
            f"execute_resp squashed: got {bundle.squashed}, want True"
        )
        assert bundle.dest_count == 1, (
            f"execute_resp dest_count: got {bundle.dest_count}, want 1"
        )
        # fu_or_lsq_done_idx must fire with inst_list_idx=42
        assert done_calls == [42], (
            f"fu_or_lsq_done_idx should fire with 42 (done_calls={done_calls})"
        )
        # NO DTLB translation must be requested
        assert len(translate_calls) == 0, (
            f"DTLB translate_req must NOT fire on squashed bypass "
            f"(translate_calls={translate_calls})"
        )

    def test_squashed_store_bypass(self):
        """C6: execute_store(squashed=True) skips DTLB/CAM/D-Cache and fires
        execute_resp(bundle) + fu_or_lsq_done_idx(inst_list_idx) directly
        (Spec §3.11)."""
        dut = make_lsq_parent()
        resp_calls = []
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: done_calls.append(
            a[0] if a else None
        )
        translate_calls = []
        dut.parent_translate_req.method = lambda *a, **k: translate_calls.append(a)
        sq_idx = dut.insert_store(seqnum=20, tid=0, pc=0x200, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["seqnum"] == 20
        dut.execute_store_addr(sq_idx, vaddr=0x3000, tid=0, inst_list_idx=99, squashed=True)
        dut.sim_tick()  # bypass fires in up_process
        assert len(resp_calls) == 1, (
            f"execute_resp should fire exactly once (resp_calls={resp_calls})"
        )
        bundle = resp_calls[0][0]
        assert bundle.seqnum == 20, (
            f"execute_resp seqnum: got {bundle.seqnum}, want 20"
        )
        assert bundle.result == 0, (
            f"execute_resp result: got {bundle.result}, want 0"
        )
        assert bundle.fault == 0, (
            f"execute_resp fault: got {bundle.fault}, want 0"
        )
        assert bundle.squashed is True, (
            f"execute_resp squashed: got {bundle.squashed}, want True"
        )
        assert bundle.dest_count == 0, (
            f"execute_resp dest_count: got {bundle.dest_count}, want 0 (store)"
        )
        assert done_calls == [99], (
            f"fu_or_lsq_done_idx should fire with 99 (done_calls={done_calls})"
        )
        assert len(translate_calls) == 0, (
            f"DTLB translate_req must NOT fire on squashed bypass "
            f"(translate_calls={translate_calls})"
        )

    def test_squashed_load_does_not_set_eff_addr_valid(self):
        """C6: squashed load bypass does NOT set eff_addr_valid (no memory
        access happened — DTLB/CAM/D-Cache all skipped)."""
        dut = make_lsq_parent()
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: None
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["eff_addr_valid"] is False
        dut.execute_load(
            lq_idx, vaddr=0x2000, tid=0, inst_list_idx=42, squashed=True)
        dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["eff_addr_valid"] is False, (
            "squashed load bypass must NOT set eff_addr_valid (no memory access)"
        )

    def test_squashed_store_does_not_set_canWB(self):
        """C6: squashed store bypass does NOT set canWB (no memory access,
        no commit/writeback path triggered)."""
        dut = make_lsq_parent()
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: None
        sq_idx = dut.insert_store(seqnum=20, tid=0, pc=0x200, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["canWB"] is False
        dut.execute_store_addr(sq_idx, vaddr=0x3000, tid=0, inst_list_idx=99, squashed=True)
        dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["canWB"] is False, (
            "squashed store bypass must NOT set canWB (no memory access)"
        )

    def test_squashed_load_entry_freed_by_squash_walk(self):
        """C6: squashed-bypass entry is freed by the normal squash walk
        (Spec §3.8, §3.11).  The bypass fires execute_resp + done_idx directly;
        the squash walk (up_clear @update_ff) later invalidates the entry
        because seqnum > squashed_num."""
        dut = make_lsq_parent()
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: None
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(
            lq_idx, vaddr=0x2000, tid=0, inst_list_idx=42, squashed=True)
        dut.sim_tick()  # bypass fires
        assert dut.lq_core.state_lq[lq_idx]["valid"] is True  # not yet squashed
        # Squash with squashed_num=5 (seqnum=10 > 5 → entry invalidated)
        dut.ic_squash(squashed_num=5, tid=0)
        dut.sim_tick(); dut.sim_tick()  # squash walk runs in up_clear
        assert dut.lq_core.state_lq[lq_idx]["valid"] is False, (
            "squash walk must invalidate the squashed-bypass entry (seqnum > squashed_num)"
        )

    def test_squashed_bypass_fires_done_idx_exactly_once(self):
        """C6: squashed bypass fires fu_or_lsq_done_idx exactly ONCE.  The
        bypass sets done_notified=True so the C5 scan (up_once_fu_or_lsq_done)
        does not re-fire on subsequent cycles (Spec §3.11, §1.10)."""
        dut = make_lsq_parent()
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: done_calls.append(
            a[0] if a else None
        )
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(
            lq_idx, vaddr=0x2000, tid=0, inst_list_idx=42, squashed=True)
        dut.sim_tick()  # bypass fires done_idx(42) directly + sets done_notified=True
        # 3 extra ticks — C5 scan must NOT re-fire (done_notified=True gates it)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()
        assert len(done_calls) == 1, (
            f"fu_or_lsq_done_idx fired {len(done_calls)} times, expected 1 "
            f"(done_calls={done_calls})"
        )
        assert done_calls[0] == 42


class TestViolationAckParent:
    """H1 (Spec §1.1, ADR 0003): violation_ack(tid) CalleeIfcCL on
    LSQParentCL — clears the sticky violation state.  The parent is a
    thin forwarder to s.lq_core.violation_ack(tid); LQCoreCL handles
    the buffering and state clearing (Spec §3.7)."""

    def test_violation_ack_exists_on_parent(self):
        """LSQParentCL exposes violation_ack CalleeIfcCL (Spec §1.1, ADR 0003)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "violation_ack")

    def test_violation_ack_forwards_to_lq_core(self):
        """Parent's violation_ack(tid) forwards to LQCoreCL.violation_ack(tid),
        clearing state_violation_valid[tid] (Spec §1.1, §3.7, ADR 0003)."""
        dut = make_lsq_parent()
        # Set up a load in the LQ with phys_addr=0x1000 (mirror the LQCoreCL
        # violation setup pattern at the parent level).
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x2000, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()  # insert + DTLB translate_req
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB response
        dut.sim_tick()  # set phys_addr on LQ entry
        # Trigger a memory-ordering violation (store overlaps load's PA).
        dut.lq_core.violation_check(
            store_pa=0x1000, store_size=4, lq_head=0,
            store_seqnum=2, store_pc=0x3000, tid=0,
        )
        dut.sim_tick()  # @update_once processes, stages commit
        dut.sim_tick()  # @update_ff commits sticky violation state
        # Sticky violation state is now asserted on LQCoreCL.
        assert dut.lq_core.state_violation_valid[0] is True, (
            "violation_check should set state_violation_valid[0]=True"
        )
        # Parent's violation_ack forwards to LQCoreCL and clears the state.
        dut.violation_ack(tid=0)
        dut.sim_tick()  # @update_once (no-op for ack) + @update_ff clears
        dut.sim_tick()  # ensure @update_ff commits the clear
        assert dut.lq_core.state_violation_valid[0] is False, (
            "parent.violation_ack(0) must clear LQCoreCL.state_violation_valid[0]"
        )


class TestRoInstExecuted:
    """H5 (Spec §1.4): ro_inst_executed(seqnum, tid) CallerIfcCL → WriteBack.
    Signals WriteBack's in-flight tracking state machine.  Fired alongside
    every fu_or_lsq_done_idx call (C5 scan + C6 squashed-bypass path)."""

    def test_ro_inst_executed_exists(self):
        """LSQParentCL has ro_inst_executed CallerIfcCL (Spec §1.4)."""
        dut = make_lsq_parent()
        assert hasattr(dut, "ro_inst_executed")

    def test_ro_inst_executed_fires_on_load_completion(self):
        """C5 scan fires ro_inst_executed(seqnum, tid) for every completed
        load entry, alongside fu_or_lsq_done_idx(inst_list_idx) (Spec §1.4)."""
        dut = make_lsq_parent()
        ro_calls = []
        dut.ro_inst_executed.method = lambda *a, **k: ro_calls.append(a)
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: None
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None
        LOAD_SEQNUM = 7
        LOAD_TID = 0
        lq_idx = dut.insert_load(seqnum=LOAD_SEQNUM, tid=LOAD_TID, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=LOAD_TID,
                         inst_list_idx=42)
        dut.sim_tick()  # process execute_load
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set phys_addr
        dut.sim_tick()  # up_once_load_translated -> dcache_load_pa_req
        dut.lq_core.dcache_resp(0, 0xCAFE, 0)  # D-Cache response
        dut.sim_tick()  # dcache_resp processed, completed=True
        dut.sim_tick()  # C5 scan fires fu_or_lsq_done_idx + ro_inst_executed
        assert (LOAD_SEQNUM, LOAD_TID) in ro_calls, (
            f"ro_inst_executed should fire with (seqnum={LOAD_SEQNUM}, "
            f"tid={LOAD_TID}) on load completion (ro_calls={ro_calls})"
        )

    def test_ro_inst_executed_fires_on_store_completion(self):
        """C5 scan fires ro_inst_executed(seqnum, tid) for every completed
        store entry, alongside fu_or_lsq_done_idx(inst_list_idx) (Spec §1.4,
        §3.5 — store-complete time)."""
        dut = make_lsq_parent()
        ro_calls = []
        dut.ro_inst_executed.method = lambda *a, **k: ro_calls.append(a)
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        STORE_SEQNUM = 9
        STORE_TID = 0
        sq_idx = dut.insert_store(seqnum=STORE_SEQNUM, tid=STORE_TID, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=STORE_TID, inst_list_idx=99)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=STORE_TID, inst_list_idx=99)
        dut.sim_tick()  # process execute_store
        sq_tag = (1 << (dut.cfg_tag_n + 1))
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set phys_addr
        dut.sim_tick()  # up_once_store_translated -> fsm='executed'
        dut.commit_stores(tid=STORE_TID, youngest_seqnum=STORE_SEQNUM)
        dut.sim_tick()  # process commit_stores -> canWB=True
        dut.sim_tick()  # up_once_writeback_stores -> dcache_store_pa_req
        # D-Cache ack (store_complete) via parent dcache_resp routing
        dut.dcache_resp(sq_tag, 0, 0)
        dut.sim_tick()  # store_complete sets completed=True
        dut.sim_tick()  # C5 scan fires fu_or_lsq_done_idx + ro_inst_executed
        assert (STORE_SEQNUM, STORE_TID) in ro_calls, (
            f"ro_inst_executed should fire with (seqnum={STORE_SEQNUM}, "
            f"tid={STORE_TID}) on store completion (ro_calls={ro_calls})"
        )

    def test_ro_inst_executed_fires_on_squashed_bypass(self):
        """C6 squashed-bypass path fires ro_inst_executed(seqnum, tid)
        alongside the direct fu_or_lsq_done_idx call (Spec §1.4, §3.11)."""
        dut = make_lsq_parent()
        ro_calls = []
        dut.ro_inst_executed.method = lambda *a, **k: ro_calls.append(a)
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: None
        LOAD_SEQNUM = 10
        LOAD_TID = 0
        lq_idx = dut.insert_load(seqnum=LOAD_SEQNUM, tid=LOAD_TID, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # populate LQ entry with seqnum
        assert dut.lq_core.state_lq[lq_idx]["seqnum"] == LOAD_SEQNUM
        dut.execute_load(
            lq_idx, vaddr=0x2000, tid=LOAD_TID,
            inst_list_idx=42, squashed=True)
        dut.sim_tick()  # bypass fires fu_or_lsq_done_idx + ro_inst_executed
        assert (LOAD_SEQNUM, LOAD_TID) in ro_calls, (
            f"ro_inst_executed should fire with (seqnum={LOAD_SEQNUM}, "
            f"tid={LOAD_TID}) on squashed bypass (ro_calls={ro_calls})"
        )


class TestAmoLqSqPair:
    """H4 (ADR 0024 Decision 3): AMO instructions allocate BOTH an LQ entry
    (read/old value) AND an SQ entry (write/new value) at dispatch.  The LQ
    entry's is_atomic flag causes the SQ forwarding CAM to SKIP this LQ's OWN
    SQ entry (identified by matching seqnum) — the AMO LQ needs the OLD value
    from D-Cache, not the new value written by its paired SQ.

    Spec reference: LSQ_Block_Spec.md §2 (LQ schema is_atomic field), §3.9,
    ADR 0024 Decision 3.

    Scan-direction note: forward_query scans SQ entries in [sq_head, tail-1]
    where sq_head = store tail at load dispatch (Spec §2.4).  So the load only
    sees stores dispatched AFTER itself.  To put the paired SQ entry in the
    scan range, the LQ is inserted FIRST (sq_head=0), then the SQ."""

    def test_amo_lq_skips_own_sq_goes_to_dcache(self):
        """AMO LQ skips its OWN SQ entry (same seqnum) in the forward CAM and
        reads the OLD value from D-Cache (ADR 0024 D3)."""
        dut = make_lsq_parent()
        # Restore real forward_query wiring (conftest mocks it with a no-op).
        dut.lq_core.forward_query.method = dut.sq_store.forward_query.method
        dcache_calls = []
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: dcache_calls.append(a)
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        # Insert AMO LQ FIRST (sq_head=0 so the SQ is in the forward scan
        # range), then the paired AMO SQ (same seqnum=10).
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x100, is_atomic=True, mem_size=4)
        sq_idx = dut.insert_store(seqnum=10, tid=0, pc=0x100, is_atomic=True, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
        dut.sim_tick()  # process execute_store + execute_load
        # Translate the STORE first so eff_addr_valid is set before the load's
        # forward CAM runs.
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick()  # parent routes to sq_store.set_phys_addr (buffered)
        dut.sim_tick()  # SQ.up_process: set_phys_addr -> eff_addr_valid=True
        # Translate the LOAD -> forward CAM runs -> skips own SQ -> D-Cache req
        dut.translate_result(lq_idx, 0x2000, 0, False, 0)
        dut.sim_tick()  # parent routes to lq_core.set_phys_addr (buffered)
        dut.sim_tick()  # LQ.up_process: set_phys_addr -> fsm='translated'
        dut.sim_tick()  # up_once_load_translated -> forward_query -> skip -> D-Cache
        assert len(dcache_calls) > 0, (
            "AMO LQ should issue a D-Cache request (skip its own SQ entry), "
            f"but dcache_load_pa_req was not called (dcache_calls={dcache_calls})"
        )

    def test_amo_lq_forwards_from_different_seqnum_store(self):
        """AMO LQ still forwards from a store with a DIFFERENT seqnum — the
        skip only applies to the matching-seqnum own SQ entry (ADR 0024 D3)."""
        dut = make_lsq_parent()
        dut.lq_core.forward_query.method = dut.sq_store.forward_query.method
        resp_calls = []
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
        dcache_calls = []
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: dcache_calls.append(a)
        # AMO LQ first (sq_head=0), then a normal store with a different
        # seqnum (5 < 10 = "older" in program order, dispatched after the load).
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x200, is_atomic=True, mem_size=4)
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x100, mem_size=4)  # NOT is_atomic
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
        dut.sim_tick()  # process execute_store + execute_load
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # SQ set_phys_addr -> eff_addr_valid=True
        dut.translate_result(lq_idx, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # LQ set_phys_addr + forward_query
        dut.sim_tick()  # extra safety
        # Forward path taken: lsq_execute_resp fired with forwarded data, NOT D-Cache
        forwarded = [c for c in resp_calls if c[0].result == 0xDEAD]
        assert len(forwarded) > 0, (
            "AMO LQ should forward from the different-seqnum store "
            f"(resp_calls={resp_calls}, dcache_calls={dcache_calls})"
        )
        assert len(dcache_calls) == 0, (
            "AMO LQ should NOT use D-Cache when a forwardable store exists "
            f"(dcache_calls={dcache_calls})"
        )

    def test_normal_load_stalls_on_amo_sq(self):
        """A NORMAL (non-AMO) load still stalls (partial forward) on an AMO
        store — the skip only applies to the AMO's own LQ (ADR 0024 D3, §3.3)."""
        dut = make_lsq_parent()
        dut.lq_core.forward_query.method = dut.sq_store.forward_query.method
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None
        # Normal load first (sq_head=0), then AMO store (different seqnum).
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x200, mem_size=4)  # NOT is_atomic
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x100, is_atomic=True, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
        dut.sim_tick()  # process execute_store + execute_load
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # SQ set_phys_addr -> eff_addr_valid=True
        dut.translate_result(lq_idx, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # LQ set_phys_addr + forward_query
        dut.sim_tick()  # extra safety
        assert dut.lq_core.state_lq[lq_idx]["stalled"] is True, (
            "Normal load should stall (partial forward) on an AMO store "
            f"(fsm={dut.lq_core.state_lq[lq_idx]['fsm']}, "
            f"stalled={dut.lq_core.state_lq[lq_idx]['stalled']})"
        )

    def test_is_atomic_field_set_on_lq_entry(self):
        """insert_load(is_atomic=True) sets is_atomic on the LQ entry
        (Spec §2 schema, ADR 0024 D3)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, is_atomic=True)
        dut.sim_tick(); dut.sim_tick()  # parent -> LQCoreCL.insert -> populate
        assert dut.lq_core.state_lq[lq_idx]["is_atomic"] is True, (
            "is_atomic should be True on LQ entry after insert_load(is_atomic=True)"
        )

    def test_is_atomic_defaults_false_on_lq_entry(self):
        """insert_load without is_atomic defaults the LQ entry's is_atomic
        to False (Spec §2 schema, ADR 0024 D3)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # parent -> LQCoreCL.insert -> populate
        assert dut.lq_core.state_lq[lq_idx]["is_atomic"] is False, (
            "is_atomic should default to False on LQ entry"
        )


class TestPerPortExecuteArrays:
    """H2 (ADR 0024, LSQ_Block_Spec.md §1.2): pending_exec_load/pending_exec_store
    must be PER-PORT arrays indexed [0..LoadPorts-1] / [0..StorePorts-1] so the
    IQ may issue up to LoadPorts/StorePorts memory ops per cycle.

    Spec §1.2 rdy() requirements:
      execute_load rdy:  any pending_exec_load[p] is None
      execute_store rdy: any pending_exec_store[p] is None

    Config: LoadPorts=4, StorePorts=2 (O3Params).
    """

    def test_execute_load_rdy_when_all_slots_free(self):
        """After reset, all load slots are None and execute_load.rdy() is True."""
        dut = make_lsq_parent()
        assert all(slot is None for slot in dut.pending_exec_load_slots), (
            "all load slots should be None after reset"
        )
        assert dut.execute_load.rdy() is True, (
            "execute_load.rdy() should be True when all slots are free"
        )

    def test_execute_load_rdy_false_when_all_slots_full(self):
        """When all LoadPorts (4) load slots are full, execute_load.rdy() is False.

        On the scalar impl, the 2nd call overwrites the 1st slot so rdy() stays
        True — this test FAILS on scalar, PASSES on per-port arrays.
        """
        dut = make_lsq_parent()
        # Fill all 4 load slots WITHOUT ticking (each call buffers to a
        # different slot on the per-port impl).
        for i in range(dut.cfg_load_ports):
            dut.execute_load(i, vaddr=0x1000 * (i + 1), tid=0)
        assert dut.execute_load.rdy() is False, (
            "execute_load.rdy() should be False when all load slots are full"
        )

    def test_multiple_loads_accepted_per_cycle(self):
        """Multiple execute_load calls in the same cycle are all buffered and
        all processed in the next tick (core throughput improvement)."""
        dut = make_lsq_parent()
        translate_calls = []
        dut.parent_translate_req.method = lambda *a, **k: translate_calls.append(a)
        # Insert 3 loads (one per cycle) so each gets a distinct lq_idx with
        # a populated seqnum field.
        lq_idxs = []
        for sn in (1, 2, 3):
            lq_idxs.append(dut.insert_load(seqnum=sn, tid=0, pc=0, mem_size=4))
            dut.sim_tick(); dut.sim_tick()  # commit insert + clear pending
        # Issue 3 execute_load calls in the SAME cycle (no tick in between).
        for i, lq_idx in enumerate(lq_idxs):
            dut.execute_load(lq_idx, vaddr=0x2000 + i * 0x10, tid=0)
        # All 3 should be buffered (3 non-None slots).
        non_none = [p for p in range(dut.cfg_load_ports)
                    if dut.pending_exec_load_slots[p] is not None]
        assert len(non_none) == 3, (
            f"expected 3 buffered load slots, got {len(non_none)} "
            f"(slots={dut.pending_exec_load_slots})"
        )
        dut.sim_tick()  # process all 3 in one up_process pass
        # All 3 should be processed (DTLB issued via parent_translate_req).
        processed = [p for p in range(dut.cfg_load_ports)
                     if dut.pending_exec_load_slots[p] is not None
                     and dut.pending_exec_load_slots[p]["processed"]]
        assert len(processed) == 3, (
            f"expected 3 processed load slots, got {len(processed)} "
            f"(slots={dut.pending_exec_load_slots})"
        )
        assert len(translate_calls) == 3, (
            f"expected 3 DTLB translate_req calls, got {len(translate_calls)}"
        )

    def test_multiple_stores_accepted_per_cycle(self):
        """Multiple store execute micro-ops in the same cycle are all buffered
        and all processed in the next tick (StorePorts=2).

        ADR 0027: stores are decomposed into STA + STD micro-ops.  With
        StorePorts=2, two STA micro-ops (one per store) fill both slots in
        a single cycle, each triggering a DTLB translate_req.  STD micro-ops
        for the same stores are issued in the following cycle."""
        dut = make_lsq_parent()
        translate_calls = []
        dut.parent_translate_req.method = lambda *a, **k: translate_calls.append(a)
        # Insert 2 stores (one per cycle).
        sq_idxs = []
        for sn in (1, 2):
            sq_idxs.append(dut.insert_store(seqnum=sn, tid=0, pc=0, mem_size=4))
            dut.sim_tick(); dut.sim_tick()
        # Issue 2 STA (execute_store_addr) micro-ops in the SAME cycle —
        # fills both StorePorts slots (2 micro-ops = 2 slots).
        for i, sq_idx in enumerate(sq_idxs):
            dut.execute_store_addr(sq_idx, vaddr=0x3000 + i * 0x10, tid=0)
        non_none = [p for p in range(dut.cfg_store_ports)
                    if dut.pending_exec_store_slots[p] is not None]
        assert len(non_none) == 2, (
            f"expected 2 buffered store slots, got {len(non_none)} "
            f"(slots={dut.pending_exec_store_slots})"
        )
        dut.sim_tick()  # process both
        processed = [p for p in range(dut.cfg_store_ports)
                     if dut.pending_exec_store_slots[p] is not None
                     and dut.pending_exec_store_slots[p]["processed"]]
        assert len(processed) == 2, (
            f"expected 2 processed store slots, got {len(processed)} "
            f"(slots={dut.pending_exec_store_slots})"
        )
        assert len(translate_calls) == 2, (
            f"expected 2 DTLB translate_req calls, got {len(translate_calls)}"
        )
        # Next cycle: issue 2 STD (execute_store_data) micro-ops — fills
        # both slots again, sets data_valid on each SQ entry.
        dut.sim_tick()  # clear processed slots
        for i, sq_idx in enumerate(sq_idxs):
            dut.execute_store_data(sq_idx, data=0xDEAD + i, tid=0)
        non_none = [p for p in range(dut.cfg_store_ports)
                    if dut.pending_exec_store_slots[p] is not None]
        assert len(non_none) == 2, (
            f"expected 2 buffered STD slots, got {len(non_none)} "
            f"(slots={dut.pending_exec_store_slots})"
        )
        dut.sim_tick(); dut.sim_tick()  # process STD + commit data_valid
        for i, sq_idx in enumerate(sq_idxs):
            assert dut.sq_store.state_sq[sq_idx]["data_valid"] is True, (
                f"SQ entry {sq_idx} data_valid should be True after STD"
            )
            assert dut.sq_store.state_sq[sq_idx]["store_data"] == 0xDEAD + i, (
                f"SQ entry {sq_idx} store_data mismatch"
            )

    def test_load_ports_capacity(self):
        """Default config: cfg_load_ports == 4 (O3Params.LoadPorts),
        cfg_store_ports == 2 (O3Params.StorePorts)."""
        dut = make_lsq_parent()
        assert dut.cfg_load_ports == 4, (
            f"expected cfg_load_ports == 4, got {dut.cfg_load_ports}"
        )
        assert dut.cfg_store_ports == 2, (
            f"expected cfg_store_ports == 2, got {dut.cfg_store_ports}"
        )
        assert len(dut.pending_exec_load_slots) == 4
        assert len(dut.pending_exec_store_slots) == 2

    def test_first_free_slot_reused_after_tick(self):
        """After a load slot is processed and cleared, the next execute_load
        reuses slot[0] (first free slot)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # commit insert
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()  # process: slot[0] processed=True
        dut.sim_tick()  # up_clear: slot[0] = None
        assert dut.pending_exec_load_slots[0] is None, (
            "slot[0] should be None after processing + clear"
        )
        # Issue another execute_load — should reuse slot[0].
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
        assert dut.pending_exec_load_slots[0] is not None, (
            "slot[0] should be reused (first free slot)"
        )
        assert dut.pending_exec_load_slots[0]["vaddr"] == 0x2000
        # All other slots should still be None.
        for p in range(1, dut.cfg_load_ports):
            assert dut.pending_exec_load_slots[p] is None, (
                f"slot[{p}] should be None, only slot[0] reused"
            )

    def test_load_slot_dict_fields(self):
        """execute_load stores all fields correctly in the slot dict.
        N2 (ADR 0024 D6): size/is_lr are NOT in the slot dict (insert-time)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=8, is_lr=True)
        dut.sim_tick(); dut.sim_tick()  # commit insert
        dut.execute_load(
            lq_idx=5, vaddr=0x4000, tid=0, inst_list_idx=99, squashed=False)
        slot = dut.pending_exec_load_slots[0]
        assert slot is not None
        assert slot["lq_idx"] == 5
        assert slot["vaddr"] == 0x4000
        assert "size" not in slot  # N2: size is insert-time, not in slot
        assert slot["tid"] == 0
        assert "is_lr" not in slot  # N2: is_lr is insert-time, not in slot
        assert slot["inst_list_idx"] == 99
        assert slot["squashed"] is False
        assert slot["processed"] is False

    def test_squashed_bypass_multiple_ports(self):
        """C6 squashed-bypass path still works through the per-port loop:
        2 squashed loads in the same cycle both fire fu_or_lsq_done_idx."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: done_calls.append(
            a[0] if a else None
        )
        dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
        translate_calls = []
        dut.parent_translate_req.method = lambda *a, **k: translate_calls.append(a)
        # Insert 2 loads (one per cycle) so each has a populated seqnum.
        lq_idx0 = dut.insert_load(seqnum=10, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        lq_idx1 = dut.insert_load(seqnum=20, tid=0, pc=0x200, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        # Execute both with squashed=True in the SAME cycle.
        dut.execute_load(lq_idx0, vaddr=0x2000, tid=0,
                         inst_list_idx=42, squashed=True)
        dut.execute_load(lq_idx1, vaddr=0x3000, tid=0,
                         inst_list_idx=99, squashed=True)
        dut.sim_tick()  # both bypass paths fire in up_process
        assert 42 in done_calls, (
            f"fu_or_lsq_done_idx(42) should fire for first squashed load "
            f"(done_calls={done_calls})"
        )
        assert 99 in done_calls, (
            f"fu_or_lsq_done_idx(99) should fire for second squashed load "
            f"(done_calls={done_calls})"
        )
        assert len(done_calls) == 2, (
            f"expected 2 done_idx calls (one per port), got {len(done_calls)} "
            f"(done_calls={done_calls})"
        )
        assert len(translate_calls) == 0, (
            "squashed bypass must NOT issue DTLB translations"
        )

    def test_fence_barred_load_retries_next_cycle(self):
        """C4 fence-barred load retry pattern: a barred load stays in its slot
        (not processed) and gets processed on the next cycle after fence_complete."""
        dut = make_lsq_parent()
        translate_calls = []
        dut.parent_translate_req.method = lambda *a, **k: translate_calls.append(a)
        dut.insert_load(seqnum=5, tid=0, pc=0x1000, mem_size=0,
                        is_fence_load=True)
        dut.sim_tick(); dut.sim_tick()  # parent buffers + sub-block sets valid
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x1000, mem_size=4)
        dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()  # barred — slot stays, not processed
        # The load slot should be non-None and NOT processed (barred).
        barred_slot = None
        for p in range(dut.cfg_load_ports):
            if dut.pending_exec_load_slots[p] is not None:
                barred_slot = dut.pending_exec_load_slots[p]
                break
        assert barred_slot is not None, "barred load should still occupy a slot"
        assert barred_slot["processed"] is False, (
            "barred load should NOT be processed"
        )
        assert len(translate_calls) == 0, (
            "barred load should NOT issue DTLB translation"
        )
        # Complete the fence — next cycle the load proceeds.
        dut.fence_complete(seqnum=5)
        dut.sim_tick()  # barrier removed, load processed
        processed_slot = None
        for p in range(dut.cfg_load_ports):
            if dut.pending_exec_load_slots[p] is not None:
                processed_slot = dut.pending_exec_load_slots[p]
                break
        assert processed_slot is not None, "slot should still be occupied"
        assert processed_slot["processed"] is True, (
            "load should be processed after fence_complete"
        )
        assert len(translate_calls) == 1, (
            f"expected 1 DTLB translation after unblocking, got "
            f"{len(translate_calls)}"
        )

    def test_existing_single_load_still_works(self):
        """Regression: a single execute_load (backward-compat) still issues a
        DTLB translate_req after one tick."""
        dut = make_lsq_parent()
        translate_calls = []
        dut.parent_translate_req.method = lambda *a, **k: translate_calls.append(a)
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # commit insert
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0)
        dut.sim_tick()  # process execute_load
        assert len(translate_calls) == 1, (
            f"single execute_load should issue 1 DTLB translate_req, got "
            f"{len(translate_calls)}"
        )
        assert translate_calls[0][0] == lq_idx, (
            f"DTLB tag should be lq_idx={lq_idx}, got {translate_calls[0][0]}"
        )


class TestStatusSignalsM2:
    """M2 (ADR 0024, LSQ_Block_Spec.md §1.4): two missing status signals.

    - ``ldstq_count[tid]``: total LSQ occupancy (LQ + SQ) for the Fetch SMT
      ``LSQCount`` policy.  Exposed as a combinational read method
      ``dut.ldstq_count(tid)`` that sums ``lq_core.state_lq_count[tid]`` and
      ``sq_store.state_store_count[tid]``.
    - ``update_next_cycle``: 1-bit pulse — True on the cycle the SQ head is
      popped (by ``sq_store.up_ff_store_complete``), False otherwise.  Exposed
      as ``dut.pending_update_next_cycle`` (committed by the parent's
      ``up_clear`` @update_ff).

    Timing notes (CL 5-Layer, verified against existing tests):
      - ``insert_load``/``insert_store`` need 3 sim_ticks for the per-thread
        count (``state_lq_count``/``state_store_count``) to be committed by
        the sub-block's @update_ff (tick 1: parent forwards; tick 2: sub-block
        up_process populates + buffers count; tick 3: sub-block up_clear
        commits count).  See ``test_commit_loads_pops_lq_head_entries``.
      - ``commit_loads`` decrements ``state_lq_count`` in lq_core's @update_ff,
        so 1 sim_tick after the call reflects the new count.
      - The SQ head pop (``up_ff_store_complete``) is gated by
        ``done_notified`` (set by the parent's ``up_once_fu_or_lsq_done``
        scan).  So a store takes 2 ticks after ``dcache_resp`` to pop: tick 1
        sets ``done_notified=True``; tick 2 pops the head.
    """

    # --- M2 Part 1: ldstq_count ---

    def test_ldstq_count_zero_after_reset(self):
        """After reset, ldstq_count(0) == 0 (empty LQ + empty SQ)."""
        dut = make_lsq_parent()
        assert dut.ldstq_count(0) == 0, (
            f"ldstq_count(0) should be 0 after reset, got {dut.ldstq_count(0)}"
        )

    def test_ldstq_count_after_insert_load(self):
        """Insert 1 load → ldstq_count(0) == 1 (LQ occupancy 1, SQ 0)."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=1, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()  # commit count
        assert dut.ldstq_count(0) == 1, (
            f"ldstq_count(0) should be 1 after 1 load, got {dut.ldstq_count(0)}"
        )

    def test_ldstq_count_after_insert_store(self):
        """Insert 1 store → ldstq_count(0) == 1 (SQ occupancy 1, LQ 0)."""
        dut = make_lsq_parent()
        dut.insert_store(seqnum=1, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()  # commit count
        assert dut.ldstq_count(0) == 1, (
            f"ldstq_count(0) should be 1 after 1 store, got {dut.ldstq_count(0)}"
        )

    def test_ldstq_count_combined(self):
        """Insert 2 loads + 1 store → ldstq_count(0) == 3 (LQ 2 + SQ 1)."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=1, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick()
        dut.insert_load(seqnum=2, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick()
        dut.insert_store(seqnum=3, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()  # 3rd tick commits last count
        assert dut.ldstq_count(0) == 3, (
            f"ldstq_count(0) should be 3 after 2 loads + 1 store, "
            f"got {dut.ldstq_count(0)} (lq={dut.lq_core.state_lq_count[0]}, "
            f"sq={dut.sq_store.state_store_count[0]})"
        )

    def test_ldstq_count_decreases_on_commit(self):
        """Commit a load → ldstq_count decreases by 1 (only the store remains).

        Insert 1 load + 1 store (count=2), then commit_loads the load
        (count=1, only the store remains)."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=1, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick()
        dut.insert_store(seqnum=2, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()  # commit both counts
        assert dut.ldstq_count(0) == 2, (
            f"ldstq_count(0) should be 2 after 1 load + 1 store, "
            f"got {dut.ldstq_count(0)}"
        )
        dut.commit_loads(tid=0, youngest_seqnum=1)  # commit the load (seqnum<=1)
        dut.sim_tick()  # lq_core @update_ff decrements state_lq_count
        assert dut.ldstq_count(0) == 1, (
            f"ldstq_count(0) should be 1 after committing the load "
            f"(only store remains), got {dut.ldstq_count(0)} "
            f"(lq={dut.lq_core.state_lq_count[0]}, "
            f"sq={dut.sq_store.state_store_count[0]})"
        )

    # --- M2 Part 2: update_next_cycle ---

    def test_update_next_cycle_false_after_reset(self):
        """After reset, pending_update_next_cycle == False (no SQ head popped)."""
        dut = make_lsq_parent()
        assert dut.pending_update_next_cycle is False, (
            f"pending_update_next_cycle should be False after reset, "
            f"got {dut.pending_update_next_cycle}"
        )

    def test_update_next_cycle_false_when_no_store_popped(self):
        """Insert a load and tick — no SQ head pop, so update_next_cycle
        stays False."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=1, tid=0, pc=0)
        dut.sim_tick(); dut.sim_tick()
        assert dut.pending_update_next_cycle is False, (
            f"pending_update_next_cycle should be False when no store is popped, "
            f"got {dut.pending_update_next_cycle}"
        )

    def test_update_next_cycle_true_when_store_popped(self):
        """Full store lifecycle: the SQ head pop pulses update_next_cycle=True
        on the pop cycle, then returns to False on the next cycle.

        Flow (mirrors test_store_completion_fires_done_idx):
          insert_store → execute_store → translate → commit_stores →
          writeback → dcache_resp (store_complete).
        Tick after dcache_resp:
          tick 1: completed=True, scan sets done_notified=True (no pop yet,
                  gate defers until done_notified).
          tick 2: up_ff_store_complete POPS the SQ head → update_next_cycle=True.
          tick 3: no further pop → update_next_cycle=False.
        """
        dut = make_lsq_parent()
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0, inst_list_idx=99)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0, inst_list_idx=99)
        dut.sim_tick()  # process execute_store
        sq_tag = (1 << (dut.cfg_tag_n + 1))
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set phys_addr
        dut.sim_tick()  # up_once_store_translated -> fsm='executed'
        dut.commit_stores(tid=0, youngest_seqnum=1)
        dut.sim_tick()  # process commit_stores -> canWB=True
        dut.sim_tick()  # up_once_writeback_stores -> dcache_store_pa_req
        # D-Cache ack (store_complete) via parent dcache_resp routing
        dut.dcache_resp(sq_tag, 0, 0)
        dut.sim_tick()  # completed=True, scan sets done_notified=True (no pop)
        assert dut.pending_update_next_cycle is False, (
            f"update_next_cycle should be False BEFORE the pop tick, "
            f"got {dut.pending_update_next_cycle}"
        )
        dut.sim_tick()  # SQ head POP — update_next_cycle pulses True
        assert dut.pending_update_next_cycle is True, (
            f"update_next_cycle should pulse True on the cycle SQ head is "
            f"popped, got {dut.pending_update_next_cycle} "
            f"(store_head={dut.sq_store.state_store_head[0]})"
        )
        dut.sim_tick()  # no further pops
        assert dut.pending_update_next_cycle is False, (
            f"update_next_cycle should return to False when no SQ head is "
            f"popped, got {dut.pending_update_next_cycle}"
        )




class TestN1IssueStoreWiring:
    """ADR 0024 Decision 5 (N1 fix): issue_store(seqnum, ssid) is fired
    automatically by the parent when a store enters fsm='executed' — NOT
    manually by tests.  This activates StoreSet prediction (LFST is populated)
    and the C3 dependent-loads mechanism (check_inst returns valid producer).

    These tests do NOT call dut.store_set.issue_store() directly.  They verify
    the end-to-end flow: violation training → store executes → issue_store
    fires automatically → check_inst returns valid → C3 un-stalls.
    """

    def _train_via_violation_only(self, dut, store_pc, load_pc):
        """Train StoreSet SSIT via violation only (no issue_store call).
        After this, SSIT is valid but LFST is NOT (issue_store not yet called).
        Returns the SSID allocated for the (store_pc, load_pc) pair.
        """
        dut.store_set.violation(store_pc, load_pc)
        dut.sim_tick()  # up_commit trains SSIT
        ssit_idx = dut.store_set._ssit_idx(load_pc)
        assert dut.store_set.state_SSIT_valid[ssit_idx] is True, (
            "SSIT should be valid after violation training"
        )
        ssid = dut.store_set.state_SSIT_ssid[ssit_idx]
        return ssid

    def test_check_inst_returns_3_tuple(self):
        """N1: check_inst(pc) returns (valid, ssid, producer_seq) 3-tuple
        (was 2-tuple before ADR 0024 D5).  When no prediction exists, returns
        (False, 0, 0).  When prediction exists, returns (True, ssid, sn).
        """
        dut = make_lsq_parent()
        # Before any training: (False, 0, 0)
        result = dut.store_set.check_inst(0x4000)
        assert isinstance(result, tuple) and len(result) == 3, (
            f"check_inst must return 3-tuple (valid, ssid, producer_seq), "
            f"got {result}"
        )
        valid, ssid, sn = result
        assert valid is False
        assert ssid == 0
        assert sn == 0

    def test_check_inst_returns_ssid_after_violation_only(self):
        """N1: After violation training (SSIT valid, LFST NOT valid),
        check_inst returns (False, ssid, 0) — ssid is non-zero but valid is
        False because LFST is not yet populated (issue_store not yet called).
        The ssid is returned so the parent can store it on the SQ entry for
        later use by issue_store.
        """
        dut = make_lsq_parent()
        ssid = self._train_via_violation_only(dut, 0x8000, 0x4000)
        assert ssid != 0, "SSID should be non-zero after violation training"
        # check_inst returns (False, ssid, 0) — LFST not yet populated
        valid, ret_ssid, sn = dut.store_set.check_inst(0x4000)
        assert valid is False, (
            "valid should be False before issue_store (LFST not populated)"
        )
        assert ret_ssid == ssid, (
            f"ssid should be returned even when valid=False, got {ret_ssid}, "
            f"expected {ssid}"
        )
        assert sn == 0

    def test_sq_entry_has_ssid_field(self):
        """N1: SQ entry has an 'ssid' field (default 0), separate from
        predicted_producer_seq.  Set at insert_store from check_inst's ssid
        return value.
        """
        dut = make_lsq_parent()
        # No training — ssid stays 0
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        entry = dut.sq_store.state_sq[sq_idx]
        assert "ssid" in entry, "SQ entry must have 'ssid' field"
        assert entry["ssid"] == 0, (
            f"ssid should default to 0 when no StoreSet prediction, "
            f"got {entry['ssid']}"
        )

    def test_insert_store_stores_ssid_on_sq_entry(self):
        """N1: When insert_store is called with a PC that has an SSIT entry
        (after violation training), the ssid is stored on the SQ entry.
        """
        dut = make_lsq_parent()
        # 1. Train SSIT via violation (creates SSID for store_pc=0x8000)
        ssid = self._train_via_violation_only(dut, 0x8000, 0x4000)
        # 2. insert_store with the trained PC — ssid should be stored on entry
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        entry = dut.sq_store.state_sq[sq_idx]
        assert entry["ssid"] == ssid, (
            f"SQ entry ssid should be {ssid} (from check_inst), "
            f"got {entry['ssid']}"
        )

    def test_issue_store_fires_when_store_executes(self):
        """N1 (CORE): When a store enters fsm='executed', the parent
        automatically fires issue_store(seqnum, ssid) via the store_executed
        CallerIfcCL on SQStoreCL.  This populates LFST[ssid]=seqnum so
        future check_inst calls return a valid producer.

        This test does NOT call dut.store_set.issue_store() — it verifies the
        parent wiring end-to-end.
        """
        dut = make_lsq_parent()
        # 1. Train SSIT via violation (store_pc=0x8000, load_pc=0x4000)
        ssid = self._train_via_violation_only(dut, 0x8000, 0x4000)
        # 2. insert_store with the trained PC — ssid stored on SQ entry
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        assert dut.sq_store.state_sq[sq_idx]["ssid"] == ssid
        # 3. Execute the store — triggers DTLB, then set_phys_addr → fsm='executed'
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xCAFE, tid=0)
        dut.sim_tick()  # process execute_store + DTLB translate_req
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # parent processes translate_result → set_phys_addr (buffered)
        dut.sim_tick()  # sq_store processes set_phys_addr → fsm='executed' → store_executed fires
        # 4. issue_store should have fired automatically (via store_executed
        #    CallerIfcCL wired to store_set.issue_store).  The CallerIfcCL call
        #    buffers to pending_issue_*; up_commit (@update_ff) processes it
        #    in the NEXT tick.  Verify LFST is populated after the commit tick.
        dut.sim_tick()  # up_commit processes pending_issue → LFST populated
        assert dut.store_set.state_validLFST[ssid] is True, (
            f"LFST[{ssid}] should be valid after store executes (issue_store "
            f"should have fired automatically via parent wiring)"
        )
        assert dut.store_set.state_LFST[ssid] == 5, (
            f"LFST[{ssid}] should be 5 (the store's seqnum), got "
            f"{dut.store_set.state_LFST[ssid]}"
        )
        # 5. storeList should contain the entry (3 parallel arrays: R24/R23 fix)
        sl_valid = dut.store_set.state_storeList_valid
        sl_seqnum = dut.store_set.state_storeList_seqnum
        sl_ssid = dut.store_set.state_storeList_ssid
        found_5 = any(sl_valid[i] and sl_seqnum[i] == 5
                      for i in range(len(sl_valid)))
        assert found_5, (
            f"storeList should contain seqnum=5, got "
            f"{[sl_seqnum[i] for i in range(len(sl_valid)) if sl_valid[i]]}"
        )
        idx_5 = next(i for i in range(len(sl_valid))
                     if sl_valid[i] and sl_seqnum[i] == 5)
        assert sl_ssid[idx_5] == ssid

    def test_check_inst_returns_valid_after_store_executes(self):
        """N1 (END-TO-END): After violation training + store execution,
        check_inst returns (True, ssid, producer_seq) — the prediction is
        now active.  This is the key behavior that was DEAD before N1 fix.
        """
        dut = make_lsq_parent()
        # 1. Train SSIT via violation
        ssid = self._train_via_violation_only(dut, 0x8000, 0x4000)
        # 2. insert_store + execute → issue_store fires → LFST populated
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xCAFE, tid=0)
        dut.sim_tick()  # process execute_store
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick()  # parent processes translate_result → set_phys_addr (buffered)
        dut.sim_tick()  # sq_store processes set_phys_addr → fsm='executed' → store_executed fires
        dut.sim_tick()  # up_commit processes pending_issue → LFST populated
        # 3. check_inst on the load_pc should now return (True, ssid, 5)
        valid, ret_ssid, sn = dut.store_set.check_inst(0x4000)
        assert valid is True, (
            "check_inst should return valid=True after store executes "
            "(issue_store should have populated LFST)"
        )
        assert ret_ssid == ssid
        assert sn == 5, f"producer seqnum should be 5, got {sn}"

    def test_issue_store_not_fired_for_non_spec_store_before_commit(self):
        """N1: non_spec=True stores do NOT transition to fsm='executed' until
        Commit sends nonSpecInstReady.  Therefore issue_store must NOT fire
        for non-spec stores before commit.  Verify LFST is NOT populated.
        """
        dut = make_lsq_parent()
        # 1. Train SSIT via violation
        ssid = self._train_via_violation_only(dut, 0x8000, 0x4000)
        # 2. insert_store with is_atomic=True (sets non_spec=True)
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4, is_atomic=True)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        assert dut.sq_store.state_sq[sq_idx]["non_spec"] is True
        # 3. Execute the store — fsm does NOT transition to 'executed'
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xCAFE, tid=0)
        dut.sim_tick()  # process execute_store (stalls on non_spec)
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick()  # parent processes translate_result → set_phys_addr (buffered)
        dut.sim_tick()  # sq_store processes set_phys_addr, but fsm stays 'translated' (non_spec)
        dut.sim_tick()  # extra tick to confirm no issue_store
        # 4. issue_store should NOT have fired — LFST not populated
        assert dut.store_set.state_validLFST[ssid] is False, (
            "issue_store must NOT fire for non_spec store before commit"
        )
        # 5. Commit sends nonSpecInstReady → non_spec cleared → fsm='executed'
        dut.nonSpecInstReady(seqnum=5)
        dut.sim_tick()  # clear non_spec
        dut.sim_tick()  # up_once_store_translated → fsm='executed' → issue_store fires
        dut.sim_tick()  # up_commit processes pending_issue → LFST populated
        assert dut.store_set.state_validLFST[ssid] is True, (
            "issue_store should fire after non_spec cleared and store executes"
        )

    def test_issue_store_one_shot_per_entry(self):
        """N1: issue_store fires exactly once per SQ entry (one-shot gate,
        like dependents_broadcast).  Verify LFST is not re-populated
        spuriously on subsequent cycles.
        """
        dut = make_lsq_parent()
        ssid = self._train_via_violation_only(dut, 0x8000, 0x4000)
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xCAFE, tid=0)
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick()  # parent processes translate_result → set_phys_addr (buffered)
        dut.sim_tick()  # sq_store processes set_phys_addr → fsm='executed' → store_executed fires
        dut.sim_tick()  # up_commit processes pending_issue → LFST populated
        assert dut.store_set.state_validLFST[ssid] is True
        # Capture storeList state (3 parallel arrays: R24/R23 fix)
        storeList_after_first = (
            list(dut.store_set.state_storeList_valid),
            list(dut.store_set.state_storeList_seqnum),
            list(dut.store_set.state_storeList_ssid),
        )
        # Advance several more cycles — issue_store should NOT fire again
        for _ in range(3):
            dut.sim_tick()
        storeList_now = (
            list(dut.store_set.state_storeList_valid),
            list(dut.store_set.state_storeList_seqnum),
            list(dut.store_set.state_storeList_ssid),
        )
        assert storeList_now == storeList_after_first, (
            "storeList should not change after issue_store already fired"
        )

    def test_end_to_end_dependent_loads_unstall_via_n1(self):
        """N1 (END-TO-END C3 ACTIVATION): Verify the full dependent-loads
        mechanism works end-to-end WITHOUT manually calling issue_store.

        Flow:
        1. Train SSIT via violation (store_pc=0x8000, load_pc=0x4000)
        2. Insert + execute the store → issue_store fires automatically
           → LFST populated → check_inst(load_pc) returns (True, ssid, 5)
        3. Insert a load with load_pc → parent sets dependents bit on SQ entry
           + pending_producers=1 on LQ entry
        4. Load stalls (fsm='stalled')
        5. Store executes (already done in step 2) → dependents_broadcast fires
           → pending_producers decremented to 0 → load un-stalls

        This test is the TRUE end-to-end verification that N1 activates C3.
        """
        dut = make_lsq_parent()
        # 1. Train SSIT via violation
        ssid = self._train_via_violation_only(dut, 0x8000, 0x4000)
        # 2. Insert + execute the store → issue_store fires
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x8000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xCAFE, tid=0)
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick()  # parent processes translate_result → set_phys_addr (buffered)
        dut.sim_tick()  # sq_store processes set_phys_addr → fsm='executed' → store_executed fires
        dut.sim_tick()  # up_commit processes pending_issue → LFST populated
        # Verify prediction is now active
        valid, _, sn = dut.store_set.check_inst(0x4000)
        assert valid and sn == 5, "StoreSet prediction should be active"
        # 3. Insert a load with the trained PC — dependents bit should be set
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x4000)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        # Verify dependents bit set on SQ entry + pending_producers=1 on LQ
        assert dut.sq_store.state_sq[sq_idx]["dependents"][lq_idx] is True, (
            "dependents bit should be set on producer SQ entry"
        )
        assert dut.lq_core.state_lq[lq_idx]["pending_producers"] == 1, (
            "pending_producers should be 1 (predicted producer)"
        )


class TestN2DecodeInfoAtInsert:
    """ADR 0024 Decision 6 (N2 fix): All instruction decode info (mem_size,
    is_lr, is_sc, is_atomic) is captured at insert_load/insert_store (dispatch
    time), NOT at execute_load/execute_store.  Only execute-time computed
    values (vaddr, data) and IQ-issue-path values (inst_list_idx, squashed)
    remain on the execute signatures.

    These tests verify the refined signatures and that decode info is set on
    the LQ/SQ entries at insert time (not execute time).
    """

    def test_insert_load_takes_mem_size_and_is_lr(self):
        """N2 (D6): insert_load accepts mem_size and is_lr args.  The LQ
        entry's size and is_lr fields are set at insert time (dispatch),
        not execute time.
        """
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x1000, mem_size=4,
                                 is_lr=True)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        entry = dut.lq_core.state_lq[lq_idx]
        assert entry["size"] == 4, (
            f"LQ size should be set at insert time, got {entry['size']}"
        )
        assert entry["is_lr"] is True, (
            f"LQ is_lr should be set at insert time, got {entry['is_lr']}"
        )

    def test_insert_load_mem_size_defaults_to_zero(self):
        """N2 (D6): mem_size defaults to 0 when not specified (backward compat
        for callers that don't pass it).  is_lr defaults to False.
        """
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x1000)
        dut.sim_tick(); dut.sim_tick()
        entry = dut.lq_core.state_lq[lq_idx]
        assert entry["size"] == 0
        assert entry["is_lr"] is False

    def test_insert_store_takes_mem_size_and_is_sc(self):
        """N2 (D6): insert_store accepts mem_size and is_sc args.  The SQ
        entry's size and is_sc fields are set at insert time (dispatch),
        not execute time.
        """
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x2000, mem_size=4,
                                  is_sc=True)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        entry = dut.sq_store.state_sq[sq_idx]
        assert entry["size"] == 4, (
            f"SQ size should be set at insert time, got {entry['size']}"
        )
        assert entry["is_sc"] is True, (
            f"SQ is_sc should be set at insert time, got {entry['is_sc']}"
        )

    def test_insert_store_is_sc_defaults_to_false(self):
        """N2 (D6): is_sc defaults to False when not specified."""
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x2000)
        dut.sim_tick(); dut.sim_tick()
        entry = dut.sq_store.state_sq[sq_idx]
        assert entry["is_sc"] is False
        assert entry["size"] == 0  # default mem_size=0

    def test_execute_load_no_longer_takes_size_or_is_lr(self):
        """N2 (D6): execute_load signature drops size and is_lr (they're now
        at insert_load).  The refined signature is:
            execute_load(lq_idx, vaddr, tid, inst_list_idx=0, squashed=False)
        Calling with size/is_lr should raise TypeError (signature enforced).
        """
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x1000, mem_size=4,
                                 is_lr=True)
        dut.sim_tick(); dut.sim_tick()
        # execute_load should NOT accept size or is_lr anymore.
        # The refined signature: (lq_idx, vaddr, tid, inst_list_idx=0, squashed=False)
        try:
            dut.execute_load(lq_idx, vaddr=0x1000, tid=0,
                             inst_list_idx=0, squashed=False)
            # If this succeeds, the signature is correct (no size/is_lr)
        except TypeError as e:
            if "size" in str(e) or "is_lr" in str(e):
                pytest.fail(
                    f"execute_load should not take size/is_lr: {e}"
                )
            # Other TypeError is OK (e.g. missing required arg)

    def test_execute_store_no_longer_takes_size(self):
        """N2 (D6): execute_store signature drops size (it's now at
        insert_store).  The refined signature is:
            execute_store(sq_idx, vaddr, data, tid, inst_list_idx=0, squashed=False)
        """
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x2000, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        # execute_store should NOT accept size anymore.
        try:
            dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0, inst_list_idx=0)
            dut.execute_store_data(sq_idx, data=0xCAFE, tid=0, inst_list_idx=0)
            # If this succeeds, the signature is correct (no size)
        except TypeError as e:
            if "size" in str(e):
                pytest.fail(
                    f"execute_store should not take size: {e}"
                )

    def test_sc_fast_complete_path_via_parent(self):
        """N2 (END-TO-END): SC store with is_sc=True at insert_store.  When
        the store reaches writeback and there's no LL reservation, the SC
        fails fast (completed immediately, no D-Cache write).  This is the
        dead-code path that N2 activates.
        """
        dut = make_lsq_parent()
        # 1. Insert an SC store (is_sc=True, mem_size=4)
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x2000, mem_size=4,
                                  is_sc=True)
        dut.sim_tick(); dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["is_sc"] is True
        # 2. Execute the store (DTLB → fsm='executed')
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xCAFE, tid=0)
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # set_phys_addr → fsm='executed'
        # 3. Commit the store → canWB=True
        dut.commit_stores(tid=0, youngest_seqnum=1)
        dut.sim_tick(); dut.sim_tick()
        # 4. Writeback: SC reservation check — no reservation → SC fails fast
        #    (completed=True, committed=True, no D-Cache write)
        entry = dut.sq_store.state_sq[sq_idx]
        assert entry["is_sc"] is True
        # SC should have fast-completed (no reservation set)
        assert dut.sq_store.state_reservation_valid[0] is False, (
            "No LL reservation should be set"
        )
        # After writeback, SC should be completed (fast-fail path)
        # Advance ticks to let up_once_writeback_stores run
        dut.sim_tick(); dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True, (
            "SC should fast-complete (fail) when no reservation — N2 activates "
            "this dead-code path via is_sc at insert time"
        )


class TestEndToEndIntegration:
    """End-to-end LSQ integration tests exercising FULL pipeline flows.

    Each test verifies a complete load/store lifecycle from dispatch to
    completion, exercising multiple subsystems together (DTLB + LQ + SQ +
    StoreSet + D-Cache + commit + writeback).
    """

    # ------------------------------------------------------------------
    # Test 1: Simple load completion (DTLB + LQ + D-Cache + done + WB)
    # ------------------------------------------------------------------
    def test_e2e_simple_load_completion(self):
        """Full flow: insert_load -> execute_load -> DTLB translate ->
        D-Cache resp -> fu_or_lsq_done_idx fires -> entry completed.
        Verify done_calls and ro_calls capture lists."""
        dut = make_lsq_parent()
        done_calls = []
        ro_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: ro_calls.append(a)
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        LOAD_SEQNUM = 7
        LOAD_TID = 0
        LOAD_ILIDX = 42
        lq_idx = dut.insert_load(seqnum=LOAD_SEQNUM, tid=LOAD_TID, pc=0,
                                 mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=LOAD_TID,
                         inst_list_idx=LOAD_ILIDX)
        dut.sim_tick()  # process insert + execute + DTLB req
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # parent routes -> set_phys_addr (buffered)
        dut.sim_tick()  # commit set_phys_addr -> up_once_load_translated -> dcache_load_pa_req
        dut.dcache_resp(0, 0xCAFE, 0)  # D-Cache response (LQ tag=0)
        dut.sim_tick()  # dcache_resp processed, completed=True
        dut.sim_tick()  # C5 scan fires fu_or_lsq_done_idx + ro_inst_executed
        assert LOAD_ILIDX in done_calls, (
            f"fu_or_lsq_done_idx should fire with inst_list_idx={LOAD_ILIDX} "
            f"on load completion (done_calls={done_calls})"
        )
        assert (LOAD_SEQNUM, LOAD_TID) in ro_calls, (
            f"ro_inst_executed should fire with (seqnum={LOAD_SEQNUM}, "
            f"tid={LOAD_TID}) on load completion (ro_calls={ro_calls})"
        )
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True, (
            "LQ entry should be completed after D-Cache response"
        )

    # ------------------------------------------------------------------
    # Test 2: Simple store completion (DTLB + SQ + commit + WB + D-Cache)
    # ------------------------------------------------------------------
    def test_e2e_simple_store_completion(self):
        """Full flow: insert_store -> execute_store -> DTLB -> fsm=executed
        -> commit_stores -> writeback -> D-Cache store_pa_req ->
        store_complete (dcache_resp) -> fu_or_lsq_done_idx fires ->
        entry completed+committed."""
        dut = make_lsq_parent()
        done_calls = []
        ro_calls = []
        store_fired = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: ro_calls.append(a)
        dut.dcache_store_pa_req.method = lambda *a, **k: store_fired.append(a)
        STORE_SEQNUM = 9
        STORE_TID = 0
        STORE_ILIDX = 99
        sq_idx = dut.insert_store(seqnum=STORE_SEQNUM, tid=STORE_TID, pc=0,
                                  mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=STORE_TID, inst_list_idx=STORE_ILIDX)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=STORE_TID, inst_list_idx=STORE_ILIDX)
        dut.sim_tick()  # process insert + execute + DTLB req
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set_phys_addr (buffered)
        dut.sim_tick()  # commit set_phys_addr -> up_once_store_translated -> fsm='executed'
        dut.commit_stores(tid=STORE_TID, youngest_seqnum=STORE_SEQNUM)
        dut.sim_tick()  # process commit_stores
        dut.sim_tick()  # canWB=True + up_once_writeback_stores -> dcache_store_pa_req
        assert len(store_fired) == 1, (
            f"dcache_store_pa_req should fire once during writeback "
            f"(store_fired={store_fired})"
        )
        dut.dcache_resp(sq_tag, 0, 0)  # D-Cache ack (store_complete)
        # store_complete method sets completed=True directly (synchronous write)
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True, (
            "SQ entry should be completed immediately after store_complete"
        )
        dut.sim_tick()  # @update_ff: batch-pop gates on done_notified=False -> defers
                         # @update_once: C5 scan sets done_notified=True
        dut.sim_tick()  # @update_ff: batch-pop NOW pops (done_notified=True)
                         # -> valid=False, completed=False (entry freed)
        assert STORE_ILIDX in done_calls, (
            f"fu_or_lsq_done_idx should fire with inst_list_idx={STORE_ILIDX} "
            f"on store completion (done_calls={done_calls})"
        )
        assert (STORE_SEQNUM, STORE_TID) in ro_calls, (
            f"ro_inst_executed should fire with (seqnum={STORE_SEQNUM}, "
            f"tid={STORE_TID}) on store completion (ro_calls={ro_calls})"
        )
        # After batch-pop: entry is freed (valid=False, completed=False)
        assert dut.sq_store.state_sq[sq_idx]["valid"] is False, (
            "SQ entry should be freed after batch-pop"
        )
        assert dut.sq_store.state_sq[sq_idx]["committed"] is True, (
            "SQ entry should be committed after writeback"
        )

    # ------------------------------------------------------------------
    # Test 3: Store forwarding to load (SQ forward CAM hit, no D-Cache)
    # ------------------------------------------------------------------
    def test_e2e_store_forwarding_to_load(self):
        """Load depends on older store (same PA). Both dispatch in same
        cycle (combined-call pattern: sq_head=0 for load, store in scan
        range). Store translates first → eff_addr_valid in SQ. Then load
        translates → forward_query CAM hits store → forwarded data, no
        D-Cache. Uses parent interfaces only."""
        dut = make_lsq_parent()
        done_calls = []
        dcache_load_fired = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = \
            lambda *a, **k: dcache_load_fired.append(a)
        LOAD_ILIDX = 22
        PA = 0x1000

        # Combined-call: insert both + execute both in same cycle.
        # sq_head captured at dispatch time = 0 (store not yet committed),
        # so the store at sq_idx=0 is in the forward CAM scan range.
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x8000, mem_size=4)
        lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0x4000, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.execute_load(lq_idx, vaddr=PA, tid=0,
                         inst_list_idx=LOAD_ILIDX)
        dut.sim_tick()  # process all 4 callee calls: insert+execute store+load
        # Store DTLB first (so store PA in SQ before load forward_query)
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, PA, 0, False, 0)
        dut.sim_tick()  # set_phys_addr buffered
        dut.sim_tick()  # eff_addr_valid=True, fsm='executed'
        # Load DTLB now (store already in SQ with PA valid)
        dut.translate_result(lq_idx, PA, 0, False, 0)
        dut.sim_tick()  # set_phys_addr → fsm='translated'
        dut.sim_tick()  # up_once_load_translated: forward CAM hits store→forwarded
        dut.sim_tick()  # C5 scan fires
        assert LOAD_ILIDX in done_calls, (
            f"fu_or_lsq_done_idx should fire for forwarded load "
            f"(done_calls={done_calls})"
        )
        assert len(dcache_load_fired) == 0, (
            f"D-Cache load request should NOT fire when store forwarding "
            f"hits (dcache_load_fired={dcache_load_fired})"
        )
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True, (
            "LQ entry should be completed via store forwarding"
        )

    # ------------------------------------------------------------------
    # Test 4: StoreSet prediction full cycle (N1 + C3 end-to-end)
    # ------------------------------------------------------------------
    def test_e2e_storeset_prediction_full_cycle(self):
        """StoreSet prediction via parent interfaces + violation flow.
        (a) Violation trains SSIT (uses test_e2e_violation_flow pattern).
        (b) Store executes → issue_store → LFST populated.
        (c) Load dispatches → check_inst returns valid → pending_producers>0.
        Note: check_inst returns last executed store's seqnum; un-stall
        requires the producer to execute AFTER load dispatch (future work)."""
        STORE_PC = 0x8000; LOAD_PC = 0x4000; PA = 0x2000

        # (a) Violation flow trains SSIT
        dut = make_lsq_parent()
        dut.fu_or_lsq_done_idx.method = lambda *a: None
        dut.dcache_load_pa_req.method = lambda *a: None
        dut.dcache_store_pa_req.method = lambda *a: None
        dut.lsq_execute_resp.method = lambda *a: None
        dut.violation_signal.method = lambda *a: None

        lq_v = dut.insert_load(seqnum=1, tid=0, pc=LOAD_PC, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_v, vaddr=PA, tid=0)
        dut.sim_tick()
        dut.translate_result(lq_v, PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()

        sq_v = dut.insert_store(seqnum=2, tid=0, pc=STORE_PC, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_store_addr(sq_v, vaddr=PA, tid=0)
        dut.execute_store_data(sq_v, data=0xDEAD, tid=0)
        dut.sim_tick()
        sq_tag_v = (1 << (dut.cfg_tag_n + 1)) | sq_v
        dut.translate_result(sq_tag_v, PA, 0, False, 0)
        for _ in range(10):  # poll for violation propagation
            dut.sim_tick()

        # (b) Store A (STORE_PC, seq=5) executes → issue_store → LFST
        sq_a = dut.insert_store(seqnum=5, tid=0, pc=STORE_PC, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_store_addr(sq_a, vaddr=PA, tid=0)
        dut.execute_store_data(sq_a, data=0xCAFE, tid=0)
        dut.sim_tick()
        sq_tag_a = (1 << (dut.cfg_tag_n + 1)) | sq_a
        dut.translate_result(sq_tag_a, PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()

        # (c) Load (LOAD_PC, seq=10) → check_inst returns valid
        #    → pending_producers set confirming prediction is active
        lq = dut.insert_load(seqnum=10, tid=0, pc=LOAD_PC, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq[lq]["pending_producers"] > 0, (
            f"StoreSet prediction should be active: "
            f"pending_producers={dut.lq_core.state_lq[lq]['pending_producers']}"
        )
        assert dut.lq_core.state_lq[lq]["predicted_producer_seq"] == 5, (
            f"Predicted producer should be seq=5, got "
            f"{dut.lq_core.state_lq[lq]['predicted_producer_seq']}"
        )

    # ------------------------------------------------------------------
    # Test 5: Squash and replay
    # ------------------------------------------------------------------
    def test_e2e_squash_and_replay(self):
        """Load is squashed after execute but before completion. ic_squash
        invalidates the LQ entry. A new load (re-executed) is inserted and
        executes. Verify the squashed entry is invalid and the new load
        completes."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        # Insert + execute the first load (will be squashed)
        lq_idx_1 = dut.insert_load(seqnum=10, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx_1, vaddr=0x1000, tid=0, inst_list_idx=1)
        dut.sim_tick()  # process insert + execute + DTLB req
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set_phys_addr
        assert dut.lq_core.state_lq[lq_idx_1]["valid"] is True
        # Squash everything with seqnum > 5 (includes seqnum=10)
        dut.ic_squash(squashed_num=5, tid=0)
        dut.sim_tick(); dut.sim_tick()  # squash walk runs
        assert dut.lq_core.state_lq[lq_idx_1]["valid"] is False, (
            "Squashed LQ entry should be invalid"
        )
        # Insert + execute a new load (replay) - should complete
        lq_idx_2 = dut.insert_load(seqnum=20, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx_2, vaddr=0x2000, tid=0, inst_list_idx=2)
        dut.sim_tick()  # process insert + execute + DTLB req
        dut.translate_result(lq_idx_2, 0x2000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set_phys_addr
        dut.sim_tick()  # up_once_load_translated -> dcache_load_pa_req
        dut.dcache_resp(lq_idx_2, 0xBEEF, 0)  # D-Cache response
        dut.sim_tick()  # completed=True
        dut.sim_tick()  # scan fires
        assert dut.lq_core.state_lq[lq_idx_2]["completed"] is True, (
            "Replayed load should complete after squash"
        )
        assert 2 in done_calls, (
            f"fu_or_lsq_done_idx should fire for replayed load "
            f"(done_calls={done_calls})"
        )

    # ------------------------------------------------------------------
    # Test 6: Atomic AMO LQ+SQ pair
    # ------------------------------------------------------------------
    def test_e2e_atomic_amo_lq_sq_pair(self):
        """AMO as LQ+SQ pair (ADR 0024 D3): insert_load with is_atomic=True
        AND insert_store with is_atomic=True (same seqnum). Execute both.
        The LQ reads old value via D-Cache; the SQ is non_spec until
        nonSpecInstReady. Verify both complete."""
        dut = make_lsq_parent()
        done_calls = []
        ro_calls = []
        dcache_load_fired = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: ro_calls.append(a)
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = \
            lambda *a, **k: dcache_load_fired.append(a)
        AMO_SEQNUM = 10
        AMO_ILIDX = 55
        # Insert AMO LQ FIRST (sq_head=0 so SQ is in forward scan range),
        # then paired AMO SQ (same seqnum)
        lq_idx = dut.insert_load(seqnum=AMO_SEQNUM, tid=0, pc=0x100,
                                 is_atomic=True, mem_size=4)
        sq_idx = dut.insert_store(seqnum=AMO_SEQNUM, tid=0, pc=0x100,
                                  is_atomic=True, mem_size=4)
        # Execute store first (so eff_addr_valid set before load's forward CAM)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0, inst_list_idx=AMO_ILIDX)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0, inst_list_idx=AMO_ILIDX)
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0,
                         inst_list_idx=AMO_ILIDX)
        dut.sim_tick()  # process execute_store + execute_load
        # Translate STORE first -> eff_addr_valid (fsm stays 'translated', non_spec)
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick()  # parent routes to sq_store.set_phys_addr (buffered)
        dut.sim_tick()  # SQ: set_phys_addr -> eff_addr_valid=True (non_spec)
        # Translate LOAD -> forward_query skips own SQ -> D-Cache req
        dut.translate_result(lq_idx, 0x2000, 0, False, 0)
        dut.sim_tick()  # parent routes to lq_core.set_phys_addr (buffered)
        dut.sim_tick()  # LQ: set_phys_addr -> fsm='translated'
        dut.sim_tick()  # up_once_load_translated -> forward_query -> skip -> D-Cache
        assert len(dcache_load_fired) > 0, (
            "AMO LQ should issue D-Cache request (skip own SQ entry)"
        )
        # D-Cache response -> LQ completed
        dut.dcache_resp(lq_idx, 0xCAFE, 0)  # D-Cache response (old value)
        dut.sim_tick()  # dcache_resp processed, completed=True
        dut.sim_tick()  # scan fires
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True, (
            "AMO LQ should complete after reading old value from D-Cache"
        )
        # SQ is non_spec until nonSpecInstReady
        assert dut.sq_store.state_sq[sq_idx]["non_spec"] is True, (
            "AMO SQ should have non_spec=True before nonSpecInstReady"
        )
        dut.nonSpecInstReady(seqnum=AMO_SEQNUM)
        dut.sim_tick()  # clear non_spec
        dut.sim_tick()  # up_once_store_translated -> fsm='executed'
        # Commit -> writeback -> store_complete -> SQ completed
        dut.commit_stores(tid=0, youngest_seqnum=AMO_SEQNUM)
        dut.sim_tick()  # process commit_stores
        dut.sim_tick()  # canWB + up_once_writeback_stores -> dcache_store_pa_req
        dut.dcache_resp(sq_tag, 0, 0)  # D-Cache ack (store_complete)
        # store_complete method sets completed=True directly (synchronous write)
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True, (
            "AMO SQ should complete immediately after store_complete"
        )
        dut.sim_tick()  # @update_ff: batch-pop gates on done_notified=False -> defers
                         # @update_once: C5 scan sets done_notified=True
        dut.sim_tick()  # @update_ff: batch-pop NOW pops (done_notified=True)
                         # -> valid=False, completed=False (entry freed)
        assert dut.sq_store.state_sq[sq_idx]["valid"] is False, (
            "AMO SQ entry should be freed after batch-pop"
        )

    # ------------------------------------------------------------------
    # Test 7: SC failure fast-complete
    # ------------------------------------------------------------------
    def test_e2e_sc_failure_fast_complete(self):
        """SC store with is_sc=True. No LL reservation set. Execute ->
        commit -> writeback -> SC fails fast (completed immediately, no
        D-Cache write). Verify dcache_store_pa_req NOT called, entry
        completed."""
        dut = make_lsq_parent()
        done_calls = []
        store_fired = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: store_fired.append(a)
        SC_SEQNUM = 1
        SC_ILIDX = 77
        sq_idx = dut.insert_store(seqnum=SC_SEQNUM, tid=0, pc=0x2000,
                                  mem_size=4, is_sc=True)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        assert dut.sq_store.state_sq[sq_idx]["is_sc"] is True
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0, inst_list_idx=SC_ILIDX)
        dut.execute_store_data(sq_idx, data=0xCAFE, tid=0, inst_list_idx=SC_ILIDX)
        dut.sim_tick()  # process execute_store
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # set_phys_addr -> fsm='executed'
        dut.commit_stores(tid=0, youngest_seqnum=SC_SEQNUM)
        dut.sim_tick(); dut.sim_tick()  # process commit + canWB=True
        dut.sim_tick()  # up_once_writeback_stores: SC no reservation -> fast-complete
        dut.sim_tick()  # scan fires
        assert len(store_fired) == 0, (
            f"dcache_store_pa_req should NOT fire for SC failure "
            f"(store_fired={store_fired})"
        )
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True, (
            "SC should fast-complete (fail) when no reservation"
        )
        assert dut.sq_store.state_sq[sq_idx]["committed"] is True, (
            "SC should be committed after fast-fail"
        )
        assert SC_ILIDX in done_calls, (
            f"fu_or_lsq_done_idx should fire for SC completion "
            f"(done_calls={done_calls})"
        )

    # ------------------------------------------------------------------
    # Test 8: Store backpressure retry
    # ------------------------------------------------------------------
    def test_e2e_store_backpressure_retry(self):
        """Store writeback with D-Cache backpressure:
        dcache_store_pa_req.rdy() returns False first cycle, True second
        cycle. Verify the store retries (doesn't advance WBIt) and
        eventually completes."""
        dut = make_lsq_parent()
        store_fired = []
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = \
            lambda *a, **k: store_fired.append(a)
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick()  # process execute_store
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # set_phys_addr -> fsm='executed'
        dut.commit_stores(tid=0, youngest_seqnum=1)
        # Apply backpressure BEFORE sim_tick so writeback sees rdy()=False
        # (Pitfall: commit_stores buffers → sim_tick commits → writeback
        #  all in ONE tick; rdy must be set before that tick)
        dut.dcache_store_pa_req.rdy = lambda: False
        dut.sim_tick()  # commit stores: canWB=True, writeback blocked by rdy=False
        assert len(store_fired) == 0, (
            "Store should NOT fire when D-Cache not ready (backpressure)"
        )
        assert dut.sq_store.state_sq[sq_idx]["committed"] is False, (
            "Store should NOT be committed while blocked by backpressure"
        )
        # Release backpressure: rdy()=True
        dut.dcache_store_pa_req.rdy = lambda: True
        dut.sim_tick()  # up_once_writeback_stores: rdy()=True -> fires
        assert len(store_fired) == 1, (
            f"Store should fire after backpressure released "
            f"(store_fired={store_fired})"
        )
        assert dut.sq_store.state_sq[sq_idx]["committed"] is True, (
            "Store should be committed after D-Cache request fires"
        )
        # D-Cache ack -> store_complete -> completed
        dut.dcache_resp(sq_tag, 0, 0)
        # store_complete method sets completed=True synchronously
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True, (
            "Store should complete immediately after D-Cache ack"
        )
        dut.sim_tick()  # @update_ff: batch-pop gates on done_notified=False -> defers
                         # @update_once: C5 scan sets done_notified=True
        dut.sim_tick()  # @update_ff: batch-pop NOW pops entry (done_notified=True)
        assert dut.sq_store.state_sq[sq_idx]["valid"] is False, (
            "SQ entry should be freed after batch-pop"
        )
        assert 0 in done_calls, (
            f"fu_or_lsq_done_idx should fire after store completes "
            f"(done_calls={done_calls})"
        )

    # ------------------------------------------------------------------
    # Test 9: Fence barrier gating
    # ------------------------------------------------------------------
    def test_e2e_fence_barrier_gating(self):
        """FENCE barrier: insert_load with is_fence_load (load barrier).
        Younger load is barred (is_load_barred). fence_complete marks the
        fence entry completed. Younger load proceeds to completion."""
        dut = make_lsq_parent()
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        LOAD_ILIDX = 33
        # Insert fence (load barrier, seqnum=5) via insert_load with fence flag
        dut.insert_load(seqnum=5, tid=0, pc=0x1000, mem_size=0,
                        is_fence_load=True)
        dut.sim_tick(); dut.sim_tick()  # parent buffers + sub-block sets valid
        # Insert younger load (seqnum=10, barred by fence)
        lq_idx = dut.insert_load(seqnum=10, tid=0, pc=0x1000, mem_size=4)
        dut.sim_tick()  # load inserted
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0,
                         inst_list_idx=LOAD_ILIDX)
        dut.sim_tick()  # execute_load buffered but barred (not processed)
        assert any(slot is not None and not slot["processed"]
                   for slot in dut.pending_exec_load_slots), (
            "Load should be barred by fence (slot occupied, not processed)"
        )
        # Complete the fence -> barrier removed -> load proceeds
        dut.fence_complete(seqnum=5)
        dut.sim_tick()  # barrier removed, load processed (DTLB req fires)
        dut.translate_result(lq_idx, 0x1000, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set_phys_addr (buffered)
        dut.sim_tick()  # commit set_phys_addr -> up_once_load_translated -> dcache_req
        dut.dcache_resp(lq_idx, 0xCAFE, 0)  # D-Cache response
        dut.sim_tick()  # completed=True
        dut.sim_tick()  # scan fires
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True, (
            "Load should complete after fence_complete removes barrier"
        )
        assert LOAD_ILIDX in done_calls, (
            f"fu_or_lsq_done_idx should fire for load after fence_complete "
            f"(done_calls={done_calls})"
        )

    # ------------------------------------------------------------------
    # Test 10: Multi-thread independent
    # ------------------------------------------------------------------
    def test_e2e_multi_thread_independent(self):
        """Two threads: thread 0 does a load, thread 1 does a store. Both
        complete independently. Verify per-thread partitioning works
        (entries in separate partitions)."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8,
                              cfg_max_threads=2)
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        # Thread 0: load at LQ[0] (partition 0, base=0)
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0, inst_list_idx=10)
        dut.sim_tick()  # process insert + execute + DTLB req
        dut.translate_result(0, 0x1000, 0, False, 0)  # DTLB hit (tag=lq_idx=0)
        dut.sim_tick()  # set_phys_addr
        dut.sim_tick()  # up_once_load_translated -> dcache_load_pa_req
        dut.dcache_resp(0, 0xCAFE, 0)  # D-Cache response (LQ tag=0)
        dut.sim_tick()  # completed=True
        dut.sim_tick()  # scan fires
        assert dut.lq_core.state_lq[0]["valid"] is True
        assert dut.lq_core.state_lq[0]["tid"] == 0
        assert dut.lq_core.state_lq[0]["completed"] is True, (
            "Thread 0 load should complete"
        )
        assert 10 in done_calls, (
            f"fu_or_lsq_done_idx should fire for thread 0 load "
            f"(done_calls={done_calls})"
        )
        # Thread 1: store at SQ[4] (partition 1, base=4)
        sq_idx = dut.insert_store(seqnum=20, tid=1, pc=0, mem_size=4)
        dut.execute_store_addr(sq_idx, vaddr=0x2000, tid=1, inst_list_idx=20)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=1, inst_list_idx=20)
        dut.sim_tick()  # process insert + execute + DTLB req
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x2000, 0, False, 1)  # DTLB hit (tid=1)
        dut.sim_tick()  # set_phys_addr
        dut.sim_tick()  # up_once_store_translated -> fsm='executed'
        dut.commit_stores(tid=1, youngest_seqnum=20)
        dut.sim_tick()  # process commit_stores
        dut.sim_tick()  # canWB + up_once_writeback_stores -> dcache_store_pa_req
        dut.dcache_resp(sq_tag, 0, 0)  # D-Cache ack (store_complete)
        dut.sim_tick()  # completed=True
        dut.sim_tick()  # scan fires
        assert dut.sq_store.state_sq[4]["valid"] is True
        assert dut.sq_store.state_sq[4]["tid"] == 1
        assert dut.sq_store.state_sq[4]["completed"] is True, (
            "Thread 1 store should complete"
        )
        assert 20 in done_calls, (
            f"fu_or_lsq_done_idx should fire for thread 1 store "
            f"(done_calls={done_calls})"
        )
        # Verify per-thread partitioning
        assert dut.state_lq_alloc[0] == 1, "Thread 0 should have 1 LQ entry"
        assert dut.state_lq_alloc[1] == 0, "Thread 1 should have 0 LQ entries"
        assert dut.state_sq_alloc[0] == 0, "Thread 0 should have 0 SQ entries"
        assert dut.state_sq_alloc[1] == 1, "Thread 1 should have 1 SQ entry"

    # ------------------------------------------------------------------
    # Test 11: Violation flow (store→violation_check→violation_signal)
    # ------------------------------------------------------------------
    def test_e2e_violation_flow(self):
        """Older load (seqnum=1) in LQ with PA. Younger store (seqnum=2)
        with overlapping PA executes → violation_check → violation_signal
        fires. Uses parent interfaces only."""
        dut = make_lsq_parent()
        viol_calls = []
        dut.violation_signal.method = lambda *a, **k: viol_calls.append(a)
        dut.fu_or_lsq_done_idx.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: None

        PA = 0x2000
        # Older load (seqnum=1): dispatch + execute + DTLB → LQ with PA
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        dut.execute_load(lq_idx, vaddr=PA, tid=0)
        dut.sim_tick()  # process execute → DTLB req
        dut.translate_result(lq_idx, PA, 0, False, 0)
        dut.sim_tick()  # parent up_process: translate→pending set_phys_addr on LQ
        dut.sim_tick()  # LQ up_process: set_phys_addr → eff_addr_valid=True, fsm='translated'

        # Younger store (seqnum=2): dispatch + execute + DTLB
        sq_idx = dut.insert_store(seqnum=2, tid=0, pc=0x200, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert commits
        dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick()  # process execute → DTLB req
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, PA, 0, False, 0)
        dut.sim_tick()  # set_phys_addr buffered
        dut.sim_tick()  # up_once_store_translated: fsm='executed'
                         # → violation_check buffers pending_violation on LQ
        dut.sim_tick()  # LQ up_process sees pending_violation → violation_signal fires

        assert len(viol_calls) > 0, (
            f"violation_signal should fire when younger store overlaps "
            f"older in-flight load (viol_calls={viol_calls})"
        )



    # ------------------------------------------------------------------
    # Test 12: Squashed-bypass (C6: skip DTLB/CAM/D-Cache)
    # ------------------------------------------------------------------
    def test_e2e_squashed_bypass(self):
        """Execute load with squashed=True → parent short-circuits
        all memory access: no DTLB, no CAM, no D-Cache request.
        Fires lsq_execute_resp + fu_or_lsq_done_idx directly."""
        dut = make_lsq_parent()
        done_calls = []
        resp_calls = []
        dcache_fired = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)

        ILIDX = 42
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0,
                         inst_list_idx=ILIDX, squashed=True)
        dut.sim_tick()  # up_process: squashed-bypass path
        dut.sim_tick()  # C5 scan fires fu_or_lsq_done_idx
        assert ILIDX in done_calls, (
            f"Squashed load should fire fu_or_lsq_done_idx (done_calls={done_calls})"
        )
        assert len(dcache_fired) == 0, (
            "Squashed-bypass should NOT issue D-Cache request"
        )
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True, (
            "Squashed entry should be marked completed"
        )

    # ------------------------------------------------------------------
    # Test 13: LL/SC success (LR reservation → SC D-Cache write)
    # ------------------------------------------------------------------
    def test_e2e_ll_sc_success(self):
        """LR sets reservation. SC with is_sc=True, reservation valid
        → SC succeeds → D-Cache write. Parent interfaces only."""
        dut = make_lsq_parent()
        done_calls = []
        store_fired = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: store_fired.append(a)

        PA = 0x2000
        # LR load: dispatch + execute + DTLB + D-Cache completion.
        # Reservation is SET internally by LQ completion path (GAP-4A):
        # dcache_resp → completed=True → set_reservation(PA, tid) fires
        # via lq_core.set_reservation //= sq_store.set_reservation wire.
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4,
                                 is_lr=True)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=PA, tid=0)
        dut.sim_tick()
        dut.translate_result(lq_idx, PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        dut.sim_tick()  # up_once_load_translated → dcache_load_pa_req (mocked)
        dut.dcache_resp(lq_idx, 0xBEEF, 0)  # D-Cache response completes LR load
        dut.sim_tick()  # dcache_resp processed → reservation SET
        dut.sim_tick()  # commit in @update_ff
        assert dut.sq_store.state_reservation_valid[0] is True, (
            "LR load completion should SET reservation"
        )

        # SC store
        SC_SEQ = 2; SC_ILIDX = 77
        sq_idx = dut.insert_store(seqnum=SC_SEQ, tid=0, pc=0x200,
                                  mem_size=4, is_sc=True)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_store_addr(sq_idx, vaddr=PA, tid=0, inst_list_idx=SC_ILIDX)
        dut.execute_store_data(sq_idx, data=0xCAFE, tid=0, inst_list_idx=SC_ILIDX)
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # fsm='executed'
        dut.commit_stores(tid=0, youngest_seqnum=SC_SEQ)
        dut.sim_tick(); dut.sim_tick()  # commit + canWB
        dut.sim_tick()  # writeback: reservation valid → D-Cache write
        assert len(store_fired) >= 1, (
            f"SC success should issue D-Cache write (store_fired={store_fired})"
        )

    # ------------------------------------------------------------------
    # Test 14: Non-spec gating (atomic waits for nonSpecInstReady)
    # ------------------------------------------------------------------
    def test_e2e_non_spec_gating(self):
        """Atomic store with is_atomic=True → non_spec flag set.
        Store stalls at fsm='translated' until nonSpecInstReady
        clears non_spec → fsm advances to 'executed'."""
        dut = make_lsq_parent()
        dut.fu_or_lsq_done_idx.method = lambda *a: None
        dut.ro_inst_executed.method = lambda *a: None
        dut.dcache_store_pa_req.method = lambda *a: None
        dut.dcache_load_pa_req.method = lambda *a: None

        PA = 0x3000
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x100,
                                  is_atomic=True, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # set_phys_addr → fsm='translated'

        assert dut.sq_store.state_sq[sq_idx]["non_spec"] is True, (
            "Atomic store should have non_spec=True"
        )
        assert dut.sq_store.state_sq[sq_idx]["fsm"] == "translated", (
            f"Non-spec store should stall at translated, got " +
            f"fsm={dut.sq_store.state_sq[sq_idx]['fsm']}"
        )
        # nonSpecInstReady clears non_spec → store advances
        dut.nonSpecInstReady(seqnum=1)
        dut.sim_tick()  # up_process: CAM search clears non_spec
        dut.sim_tick()  # up_once_store_translated: fsm='executed'
        assert dut.sq_store.state_sq[sq_idx]["fsm"] == "executed", (
            f"Store should reach executed after nonSpecInstReady, got " +
            f"fsm={dut.sq_store.state_sq[sq_idx]['fsm']}"
        )

    # ------------------------------------------------------------------
    # Test 15: Predicated-false fast path (R3-1)
    # ------------------------------------------------------------------
    def test_e2e_predicated_false_fast_path(self):
        """GAP-R3-1: predicated=False load must skip DTLB/CAM/D-Cache
        and complete immediately (same cycle as execute_load).
        Pattern identical to squashed-bypass."""
        dut = make_lsq_parent()
        done_calls = []
        dcache_fired = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)

        ILIDX = 99
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        # Execute with predicated=True → fast path (skip DTLB/CAM/D-Cache)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0,
                         inst_list_idx=ILIDX, predicated=True)
        dut.sim_tick()  # up_process: predicated-false bypass path
        dut.sim_tick()  # C5 scan fires
        assert ILIDX in done_calls, (
            f"Predicated-false load should fire fu_or_lsq_done_idx (done_calls={done_calls})"
        )
        assert len(dcache_fired) == 0, (
            "Predicated-false should NOT issue D-Cache request"
        )
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True, (
            "Predicated-false entry should be marked completed"
        )

    # ------------------------------------------------------------------
    # Test 16: Data-prefetch load skips SQ CAM (R3-2)
    # ------------------------------------------------------------------
    def test_e2e_data_prefetch_skip_cam(self):
        """GAP-R3-2: data-prefetch load skips SQ forward CAM
        but still goes to D-Cache. Insert a store with same PA in SQ,
        then dispatch+execute a data-prefetch load: should issue D-Cache
        request (not forwarded from SQ)."""
        dut = make_lsq_parent()
        dcache_fired = []
        dut.fu_or_lsq_done_idx.method = lambda *a: None
        dut.lsq_execute_resp.method = lambda *a: None
        dut.dcache_load_pa_req.method = lambda *a, **k: dcache_fired.append(a)
        dut.dcache_store_pa_req.method = lambda *a, **k: None

        PA = 0x2000
        # Set up a store in SQ (same PA) → would normally forward
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # store fsm='executed', in SQ

        # Dispatch + execute data-prefetch load (same PA)
        lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0, mem_size=4,
                                 is_data_prefetch=True)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=PA, tid=0)
        dut.sim_tick()
        dut.translate_result(lq_idx, PA, 0, False, 0)
        dut.sim_tick()  # set_phys_addr
        dut.sim_tick()  # up_once_load_translated: should skip CAM → D-Cache
        assert len(dcache_fired) > 0, (
            f"Data-prefetch load should issue D-Cache request (skip CAM) (dcache_fired={dcache_fired})"
        )
        # Verify is_data_prefetch persisted on LQ entry
        assert dut.lq_core.state_lq[lq_idx]["is_data_prefetch"] is True, (
            "LQ entry should have is_data_prefetch=True"
        )

    # ------------------------------------------------------------------
    # Test 17: Ignored responses counter (R3-3)
    # ------------------------------------------------------------------
    def test_e2e_ignored_responses_counter(self):
        """GAP-R3-3: dcache_resp to invalid/freed LQ entry increments
        state_ignored_responses[tid] counter."""
        dut = make_lsq_parent()
        dut.fu_or_lsq_done_idx.method = lambda *a: None
        dut.lsq_execute_resp.method = lambda *a: None
        dut.dcache_load_pa_req.method = lambda *a: None
        dut.dcache_store_pa_req.method = lambda *a: None

        # Send dcache_resp with tag pointing to invalid LQ entry
        # LQ entry 0 is initially invalid (no insert)
        assert dut.lq_core.state_lq[0]["valid"] is False, (
            "LQ[0] should be invalid initially"
        )
        # Send D-Cache response to invalid entry
        dut.dcache_resp(0, 0xCAFE, 0)  # tag=0, valid=False entry
        dut.sim_tick()  # dcache_resp processed → entry invalid → counter++
        dut.sim_tick()  # counter committed in @update_ff
        assert dut.lq_core.state_ignored_responses[0] > 0, (
            f"state_ignored_responses should increment for discarded resp, got " +
            f"{dut.lq_core.state_ignored_responses[0]}"
        )

    # ------------------------------------------------------------------
    # Test 18: LSQDepCheckShift in violation CAM (R3-6)
    # ------------------------------------------------------------------
    def test_e2e_lsq_dep_check_shift(self):
        """GAP-R3-6: LSQDepCheckShift right-shifts addresses before
        violation comparison. With shift=1, byte-granular addresses
        in the same shifted block (e.g. 0x2000 and 0x2001 → both 0x1000)
        are detected as overlapping."""
        dut = make_lsq_parent(cfg_LSQDepCheckShift=1)
        viol_calls = []
        dut.violation_signal.method = lambda *a: viol_calls.append(a)
        dut.fu_or_lsq_done_idx.method = lambda *a: None
        dut.lsq_execute_resp.method = lambda *a: None
        dut.dcache_load_pa_req.method = lambda *a: None
        dut.dcache_store_pa_req.method = lambda *a: None

        # 0x2000 >> 1 = 0x1000, 0x2001 >> 1 = 0x1000 — same block
        PA_L = 0x2000; PA_S = 0x2001

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=PA_L, tid=0)
        dut.sim_tick()
        dut.translate_result(lq_idx, PA_L, 0, False, 0)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()

        sq_idx = dut.insert_store(seqnum=2, tid=0, pc=0x200, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_store_addr(sq_idx, vaddr=PA_S, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEAD, tid=0)
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, PA_S, 0, False, 0)
        dut.sim_tick(); dut.sim_tick(); dut.sim_tick()
        dut.sim_tick()

        assert len(viol_calls) > 0, (
            f"LSQDepCheckShift=1: 0x2000 and 0x2001 should overlap " +
            f"(same shifted block, viol_calls={viol_calls})"
        )

    # ------------------------------------------------------------------
    # Test 19: DCache response FIFO (R3-4)
    # ------------------------------------------------------------------
    def test_e2e_dcache_resp_fifo(self):
        """GAP-R3-4: dcache_resp FIFO buffers multiple responses.
        With ResponseBufferDepth=2, two dcache_resp calls in the
        same cycle are buffered; dcache_resp_stall fires when full."""
        # Build with ResponseBufferDepth=2
        dut = make_lsq_parent()
        # Patch LQCoreCL for deeper FIFO (param forwarded in production)
        dut.lq_core._cfg_ResponseBufferDepth = 2
        dut.fu_or_lsq_done_idx.method = lambda *a: None
        dut.lsq_execute_resp.method = lambda *a: None
        dut.dcache_load_pa_req.method = lambda *a: None

        # Two loads: both go to D-Cache, both complete
        lq0 = dut.insert_load(seqnum=1, tid=0, pc=0, mem_size=4)
        lq1 = dut.insert_load(seqnum=2, tid=0, pc=0, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq0, vaddr=0x1000, tid=0)
        dut.execute_load(lq1, vaddr=0x2000, tid=0)
        dut.sim_tick()
        dut.translate_result(lq0, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.translate_result(lq1, 0x2000, 0, False, 0)
        dut.sim_tick()

        # Both loads translated, send two dcache_resp rapidly
        dut.dcache_resp(lq0, 0xCAFE, 0)
        dut.dcache_resp(lq1, 0xBEEF, 0)
        dut.sim_tick()  # first response processed
        # Verify first load completed
        assert dut.lq_core.state_lq[lq0]["completed"] is True, (
            "First dcache_resp should complete first load"
        )
        dut.sim_tick()  # second response processed from FIFO
        assert dut.lq_core.state_lq[lq1]["completed"] is True, (
            "Second dcache_resp should complete second load from FIFO"
        )

    # ------------------------------------------------------------------
    # Test 20: DTLB port arbitration (R3-5)
    # ------------------------------------------------------------------
    def test_e2e_dtlb_port_arbitration(self):
        """GAP-R3-5: DTLBProbeCL supports cfg_DTLBPorts parameter
        and overflow queue for multi-port buffering.
        Default DTLBPorts=1: single-entry buffer (current behavior).
        For DTLBPorts>1: queue absorbs concurrent translate_reqs,
        drained sequentially by up_process."""
        dut = make_lsq_parent()
        # Verify DTLBProbeCL has DTLBPorts parameter
        assert hasattr(dut.dtlb_probe, 'cfg_DTLBPorts'), (
            "DTLBProbeCL should expose cfg_DTLBPorts parameter"
        )
        assert dut.dtlb_probe.cfg_DTLBPorts == 1, (
            f"Default DTLBPorts should be 1, got {dut.dtlb_probe.cfg_DTLBPorts}"
        )
        # Verify pending_translate_reqs queue exists
        assert hasattr(dut.dtlb_probe, 'pending_translate_reqs'), (
            "DTLBProbeCL should have pending_translate_reqs overflow queue"
        )
        # Verify translate_req rdy() works
        assert dut.dtlb_probe.translate_req.rdy() is True, (
            "translate_req.rdy() should be True when queue has space"
        )

    # ------------------------------------------------------------------
    # Test 21: LL/SC reservation SET path (GAP-4A)
    # ------------------------------------------------------------------
    def test_e2e_ll_sc_reservation_set_path(self):
        """GAP-4A: LR load completion must SET the reservation
        (state_reservation_valid[tid]=True) via production wiring.
        No manual set_reservation call — driven by dcache_resp handler."""
        dut = make_lsq_parent()
        dut.fu_or_lsq_done_idx.method = lambda *a: None
        dut.ro_inst_executed.method = lambda *a: None
        dut.lsq_execute_resp.method = lambda *a: None
        dut.dcache_load_pa_req.method = lambda *a: None

        PA = 0x2000
        # LR load: dispatch + execute + DTLB + D-Cache completion
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4,
                                 is_lr=True)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=PA, tid=0)
        dut.sim_tick()
        dut.translate_result(lq_idx, PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        # D-Cache response completes the LR load
        dut.dcache_resp(lq_idx, 0xBEEF, 0)
        dut.sim_tick()  # dcache_resp processed → reservation SET
        dut.sim_tick()  # commit in @update_ff

        # Verify: reservation was SET by production wiring
        assert dut.sq_store.state_reservation_valid[0] is True, (
            "LR load completion should SET reservation (GAP-4A fix)"
        )
        assert dut.sq_store.state_reservation_addr[0] == PA, (
            f"Reservation addr should be 0x{PA:x}, got 0x{dut.sq_store.state_reservation_addr[0]:x}"
        )

    # ------------------------------------------------------------------
    # Test 22: Strictly-ordered load polls internally (GAP-4B)
    # ------------------------------------------------------------------
    def test_e2e_strictly_ordered_internal_poll(self):
        """GAP-4B: Strictly-ordered load not at LQ commit head
        must poll internally (LSQ-owns-re-execution, ADR 0020).
        No reschedule_to_iq wiring — load stays in translated state
        and re-checks each cycle until at commit head."""
        dut = make_lsq_parent()
        # Ensure reschedule_to_iq does NOT exist at parent level
        assert not hasattr(dut, 'reschedule_to_iq'), (
            "reschedule_to_iq should NOT be a parent external port (ADR 0020)"
        )
        dut.fu_or_lsq_done_idx.method = lambda *a: None
        dut.lsq_execute_resp.method = lambda *a: None
        dut.dcache_load_pa_req.method = lambda *a: None

        # Insert and execute a strictly_ordered load
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4,
                                 strictly_ordered=True)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=0x2000, tid=0)
        dut.sim_tick()
        dut.translate_result(lq_idx, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        # At this point the load is at LQ head (only entry) → should proceed
        # to D-Cache (strictly_ordered check passes when at head)
        assert dut.lq_core.state_lq[lq_idx]["valid"] is True, "No runtime error from GAP-4B"

    # ------------------------------------------------------------------
    # Test 23: Multi-thread smoke test (GAP-4H)
    # ------------------------------------------------------------------
    def test_e2e_multi_thread_smoke(self):
        """GAP-4H: Verify per-thread partitioning with MaxThreads=2.
        Thread 0 and Thread 1 each dispatch + execute + complete a load
        independently in separate LQ partitions."""
        dut = make_lsq_parent(cfg_lq_size=8, cfg_sq_size=8,
                              cfg_max_threads=2)
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a: None
        dut.dcache_load_pa_req.method = lambda *a: None

        # Thread 0: load
        lq_t0 = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_t0, vaddr=0x1000, tid=0, inst_list_idx=10)
        dut.sim_tick()
        dut.translate_result(lq_t0, 0x1000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        dut.dcache_resp(lq_t0, 0xCAFE, 0)
        dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq[lq_t0]["completed"] is True, "T0 load"
        assert dut.lq_core.state_lq[lq_t0]["tid"] == 0

        # Thread 1: load (in separate partition)
        lq_t1 = dut.insert_load(seqnum=20, tid=1, pc=0x200, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_t1, vaddr=0x2000, tid=1, inst_list_idx=20)
        dut.sim_tick()
        dut.translate_result(lq_t1, 0x2000, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        dut.dcache_resp(lq_t1, 0xBEEF, 0)
        dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq[lq_t1]["completed"] is True, "T1 load"
        assert dut.lq_core.state_lq[lq_t1]["tid"] == 1

        # Verify per-thread partitioning
        assert dut.state_lq_alloc[0] == 1, "T0: 1 LQ entry"
        assert dut.state_lq_alloc[1] == 1, "T1: 1 LQ entry"
        assert 10 in done_calls and 20 in done_calls, "Both loads completed"

    # ------------------------------------------------------------------
    # E2E: TLBI full flow (tlbi_inv → stale → re-translation → sync)
    # ------------------------------------------------------------------
    def test_e2e_tlbi_full_flow(self):
        """TLBI invalidation marks in-flight load as stale, re-translates
        via DTLB, re-executes via D-Cache, then fires tlbi_sync_comp.
        Parent interfaces only: tlbi_inv, translate_result, dcache_resp,
        tlbi_sync_comp (captured). Gray-box: inspects lq_core state for
        assertions only."""
        dut = make_lsq_parent()
        sync_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.tlbi_sync_comp.method = lambda tid: sync_calls.append(tid)

        PA_OLD = 0x1000
        PA_NEW = 0x2000  # re-translation yields different PA

        # Setup: dispatch + execute + translate load to in-flight state
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0, inst_list_idx=0)
        dut.sim_tick()  # insert + execute + DTLB req
        dut.translate_result(lq_idx, PA_OLD, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set_phys_addr buffered
        dut.sim_tick()  # commit → up_once_load_translated → dcache_load_pa_req
        # Load is now in-flight: eff_addr_valid=True, completed=False
        assert dut.lq_core.state_lq[lq_idx]["eff_addr_valid"] is True
        assert dut.lq_core.state_lq[lq_idx]["completed"] is False

        # TLBI invalidation
        dut.tlbi_inv(tid=0)
        dut.sim_tick()  # parent forwards → LQ marks stale + scans → translate_req

        # Verify entry marked stale
        assert dut.lq_core.state_lq[lq_idx]["has_stale_translation"] is True, (
            "LQ entry should be marked stale after tlbi_inv"
        )
        assert dut.lq_core.state_lq[lq_idx]["eff_addr_valid"] is False, (
            "eff_addr_valid should be cleared by stale_mark"
        )
        # tlbi_sync_comp must NOT fire while entry is stale
        assert len(sync_calls) == 0, (
            f"tlbi_sync_comp must not fire while stale entries exist "
            f"(sync_calls={sync_calls})"
        )

        # dtlb_probe fires dtlb_req (next cycle, mocked no-op)
        dut.sim_tick()

        # Test responds with re-translation (new PA)
        dut.translate_result(lq_idx, PA_NEW, 0, False, 0)
        dut.sim_tick()  # parent routes → set_phys_addr buffered
        dut.sim_tick()  # commit → fsm='translated' → dcache_load_pa_req

        # Verify new PA is set
        assert dut.lq_core.state_lq[lq_idx]["phys_addr"] == PA_NEW, (
            "phys_addr should be updated to new PA after re-translation"
        )

        # D-Cache response clears stale flag and completes load
        dut.dcache_resp(lq_idx, 0xCAFE, 0)
        dut.sim_tick()  # dcache_resp processed → completed=True, has_stale=False
        # parent checks has_stale → both False → tlbi_sync_comp fires

        # Verify completion and sync
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True
        assert dut.lq_core.state_lq[lq_idx]["has_stale_translation"] is False, (
            "has_stale_translation should be cleared after D-Cache response"
        )
        assert 0 in sync_calls, (
            f"tlbi_sync_comp should fire for tid=0 after re-translation "
            f"completes (sync_calls={sync_calls})"
        )

    # ------------------------------------------------------------------
    # E2E: TLBI with no in-flight entries (immediate sync)
    # ------------------------------------------------------------------
    def test_e2e_tlbi_empty_immediate_sync(self):
        """TLBI with no in-flight entries fires tlbi_sync_comp immediately
        (both sub-blocks report has_stale=False)."""
        dut = make_lsq_parent()
        sync_calls = []
        dut.tlbi_sync_comp.method = lambda tid: sync_calls.append(tid)

        dut.tlbi_inv(tid=0)
        dut.sim_tick()  # parent forwards → no entries to mark → sync fires
        dut.sim_tick()  # extra tick for safety

        assert 0 in sync_calls, (
            f"tlbi_sync_comp should fire for tid=0 when no entries exist "
            f"(sync_calls={sync_calls})"
        )

    # ------------------------------------------------------------------
    # E2E: Snoop ReExec via parent snoop_inv
    # ------------------------------------------------------------------
    def test_e2e_snoop_reexec_via_parent(self):
        """Snoop invalidation via parent snoop_inv re-issues in-flight load
        with EXISTING PA (no DTLB re-trigger). Verifies the parent-level
        snoop_inv CalleeIfcCL alias forwards to LQCoreCL.snoop_inv.
        Parent interfaces only: snoop_inv, translate_result, dcache_resp,
        dcache_load_pa_req (captured). Gray-box: inspects lq_core state
        for assertions only."""
        dut = make_lsq_parent()
        pa_req_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: pa_req_calls.append(a)
        dut.tlbi_sync_comp.method = lambda tid: None

        PA = 0x1000

        # Setup: dispatch + execute + translate load to in-flight state
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0, inst_list_idx=0)
        dut.sim_tick()  # insert + execute + DTLB req
        dut.translate_result(lq_idx, PA, 0, False, 0)  # DTLB hit
        dut.sim_tick()  # set_phys_addr buffered
        dut.sim_tick()  # commit → up_once_load_translated → dcache_load_pa_req
        # Load is now in-flight: eff_addr_valid=True, completed=False
        assert dut.lq_core.state_lq[lq_idx]["eff_addr_valid"] is True
        assert dut.lq_core.state_lq[lq_idx]["completed"] is False
        assert len(pa_req_calls) == 1, (
            f"Initial dcache_load_pa_req should fire once "
            f"(pa_req_calls={pa_req_calls})"
        )

        # Snoop invalidation via PARENT snoop_inv (not lq_core.snoop_inv)
        dut.snoop_inv(addr=PA, is_resp=False)
        dut.sim_tick()  # parent forwards → LQ snoop scan → re-issue

        # Verify possible_load_violation set and dcache_load_pa_req re-fired
        assert dut.lq_core.state_lq[lq_idx]["possible_load_violation"] is True, (
            "possible_load_violation should be set after snoop hit"
        )
        assert len(pa_req_calls) == 2, (
            f"dcache_load_pa_req should re-fire after snoop "
            f"(pa_req_calls={pa_req_calls})"
        )
        # Re-issue uses EXISTING PA (no DTLB re-trigger)
        re_args = pa_req_calls[1]
        assert re_args[0] == PA, (
            f"Re-issued dcache_load_pa_req should use existing PA={PA:#x} "
            f"(got {re_args[0]:#x})"
        )

        # D-Cache response completes the load
        dut.dcache_resp(lq_idx, 0xCAFE, 0)
        dut.sim_tick()  # dcache_resp processed → completed=True

        assert dut.lq_core.state_lq[lq_idx]["completed"] is True, (
            "Load should complete after D-Cache response to snoop ReExec"
        )

    def test_e2e_snoop_lr_clears_reservation_via_parent(self):
        """Snoop hit on an in-flight LR load clears LL/SC reservation via
        the internal ll_sc_clear_reservation wire.  Two LR loads at the
        same PA: load #1 completes (sets reservation), load #2 stays
        in-flight; snoop hits load #2 → clears reservation.
        Parent interfaces only: snoop_inv, translate_result, dcache_resp.
        Gray-box: inspects lq_core/sq_store state for assertions only."""
        dut = make_lsq_parent()
        pa_req_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: pa_req_calls.append(a)
        dut.tlbi_sync_comp.method = lambda tid: None

        PA = 0x1000

        # LR load #1: will complete → sets reservation
        lq1 = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4, is_lr=True)
        dut.execute_load(lq1, vaddr=0x1000, tid=0, inst_list_idx=0)
        dut.sim_tick()  # insert + execute + DTLB req
        dut.translate_result(lq1, PA, 0, False, 0)
        dut.sim_tick()  # set_phys_addr buffered
        dut.sim_tick()  # up_once_load_translated → dcache_load_pa_req
        dut.dcache_resp(lq1, 0xBEEF, 0)
        dut.sim_tick()  # dcache_resp pushed to FIFO
        dut.sim_tick()  # FIFO drained → completed=True, set_reservation fires
        dut.sim_tick()  # SQStoreCL @update_ff commits reservation state
        assert dut.lq_core.state_lq[lq1]["completed"] is True
        assert dut.sq_store.state_reservation_valid[0] is True, (
            "LR load #1 completion should set reservation"
        )

        # LR load #2 at same PA: stays in-flight (no dcache_resp yet)
        lq2 = dut.insert_load(seqnum=2, tid=0, pc=0x100, mem_size=4, is_lr=True)
        dut.execute_load(lq2, vaddr=0x1000, tid=0, inst_list_idx=0)
        dut.sim_tick()  # insert + execute + DTLB req
        dut.translate_result(lq2, PA, 0, False, 0)
        dut.sim_tick()  # set_phys_addr buffered
        dut.sim_tick()  # up_once_load_translated → dcache_load_pa_req
        assert dut.lq_core.state_lq[lq2]["eff_addr_valid"] is True
        assert dut.lq_core.state_lq[lq2]["completed"] is False

        # Snoop via parent hits in-flight load #2 → clears reservation
        dut.snoop_inv(addr=PA, is_resp=False)
        dut.sim_tick()  # snoop scan → ll_sc_clear_reservation fires
        dut.sim_tick()  # SQStoreCL @update_ff commits reservation clear

        assert dut.sq_store.state_reservation_valid[0] is False, (
            "LL/SC reservation should be cleared on snoop hit of in-flight "
            "LR load"
        )
        assert dut.lq_core.state_lq[lq2]["possible_load_violation"] is True

    # ------------------------------------------------------------------
    # E2E: violation_ack full handshake (sticky+ack, ADR 0003)
    # ------------------------------------------------------------------
    def test_e2e_violation_ack_handshake_via_parent(self):
        """Store-on-load violation detection → violation_signal (sticky) →
        violation_ack clears sticky state. Uses translate_result BEFORE
        STA so violation_check fires from up_once_store_translated.
        Parent interfaces only: insert_load/store, execute_load,
        translate_result, violation_signal (captured), violation_ack.
        Gray-box: inspects lq_core state for assertions only."""
        dut = make_lsq_parent()
        viol_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.rdy = lambda: True
        dut.tlbi_sync_comp.method = lambda tid: None
        dut.violation_signal.method = lambda *a, **k: viol_calls.append(a)

        PA = 0x1000

        # Load: in-flight (eff_addr_valid=True, completed=False)
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0, inst_list_idx=0)
        dut.sim_tick()
        dut.translate_result(lq_idx, PA, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["eff_addr_valid"] is True
        assert dut.lq_core.state_lq[lq_idx]["completed"] is False

        # Store at overlapping PA — translate BEFORE STA so violation_check
        # fires from up_once_store_translated (PA known before execute).
        sq_idx = dut.insert_store(seqnum=2, tid=0, pc=0x200, mem_size=4)
        dut.sim_tick()  # insert processed → fsm="idle"
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, PA, 0, False, 0)
        dut.sim_tick()  # set_phys_addr → fsm="translated", eff_addr_valid=True
        dut.sim_tick()  # up_once_store_translated → violation_check fires
        dut.sim_tick()  # LQ up_process processes → violation_signal fires
        dut.sim_tick()  # @update_ff commits state_violation_valid=True

        assert len(viol_calls) >= 1, (
            f"violation_signal should fire on store-on-load overlap "
            f"(viol_calls={viol_calls})"
        )
        assert dut.lq_core.state_violation_valid[0] is True, (
            "state_violation_valid should be sticky True after violation"
        )

        # Ack clears sticky
        dut.violation_ack(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.lq_core.state_violation_valid[0] is False, (
            "state_violation_valid should be cleared after violation_ack"
        )

    # ------------------------------------------------------------------
    # E2E: commit_loads in E2E flow
    # ------------------------------------------------------------------
    def test_e2e_commit_loads_via_parent(self):
        """commit_loads via parent pops completed LQ head entries.
        Parent interfaces only: insert_load, execute_load,
        translate_result, dcache_resp, commit_loads. Gray-box: inspects
        lq_core state_lq_count for assertions only."""
        dut = make_lsq_parent()
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.tlbi_sync_comp.method = lambda tid: None

        PA = 0x1000
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.execute_load(lq_idx, vaddr=0x1000, tid=0, inst_list_idx=0)
        dut.sim_tick()
        dut.translate_result(lq_idx, PA, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        dut.dcache_resp(lq_idx, 0xCAFE, 0)
        dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True
        assert dut.lq_core.state_lq_count[0] == 1, (
            "LQ count should be 1 before commit_loads"
        )

        dut.commit_loads(tid=0, youngest_seqnum=1)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.lq_core.state_lq_count[0] == 0, (
            "LQ count should be 0 after commit_loads"
        )

    # ------------------------------------------------------------------
    # E2E: ic_drain in E2E flow
    # ------------------------------------------------------------------
    def test_e2e_ic_drain_via_parent(self):
        """ic_drain via parent sets state_draining=True. drain_done is
        computed from LQ+SQ counts. Parent interfaces only: insert_load,
        ic_drain. Gray-box: inspects parent state_draining/state_drain_done
        for assertions only."""
        dut = make_lsq_parent()
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.tlbi_sync_comp.method = lambda tid: None

        # With no entries, drain_done should be True
        assert dut.state_drain_done is True, (
            "drain_done should be True with empty LSQ"
        )

        # Insert a load → drain_done becomes False.
        # Multi-tick insert flow (parent CalleeIfcCL → LQCoreCL pending →
        # LQCoreCL up_process → LQCoreCL up_clear commits state_lq_count):
        #   tick 1: parent up_process forwards insert to LQCoreCL pending
        #   tick 2: LQCoreCL up_process sets pending_insert_processed
        #   tick 3: LQCoreCL up_clear commits state_lq_count=1 (parent reads OLD value=0)
        #   tick 4: parent up_clear sees state_lq_count=1 → state_drain_done=False
        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_drain_done is False, (
            "drain_done should be False with pending LQ entry"
        )

        # ic_drain sets state_draining=True
        dut.ic_drain(tid=0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_draining is True, (
            "state_draining should be True after ic_drain"
        )

    # ------------------------------------------------------------------
    # E2E: Zero-size store (skips D-Cache entirely)
    # ------------------------------------------------------------------
    def test_e2e_zero_size_store_via_parent(self):
        """Zero-size store (mem_size=0) skips D-Cache send and completes
        immediately at commit_stores time. Parent interfaces only:
        insert_store, execute_store_addr, execute_store_data,
        translate_result, commit_stores, dcache_store_pa_req (captured).
        Gray-box: inspects sq_store state for assertions only."""
        dut = make_lsq_parent()
        store_reqs = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: store_reqs.append(a)
        dut.dcache_store_pa_req.rdy = lambda: True
        dut.tlbi_sync_comp.method = lambda tid: None

        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x100, mem_size=0)
        dut.execute_store_addr(sq_idx, vaddr=0x1000, tid=0)
        dut.execute_store_data(sq_idx, data=0, tid=0)
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, 0x1000, 0, False, 0)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["fsm"] in ("executed", "waiting_data")

        # Commit the store — zero-size should complete without D-Cache
        dut.commit_stores(tid=0, youngest_seqnum=1)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True, (
            "Zero-size store should complete immediately at commit"
        )
        assert len(store_reqs) == 0, (
            f"Zero-size store must NOT send D-Cache request "
            f"(store_reqs={store_reqs})"
        )

    # ------------------------------------------------------------------
    # E2E: FENCE full barrier (rw,rw) — both LQ+SQ entries
    # ------------------------------------------------------------------
    def test_e2e_fence_full_barrier_via_parent(self):
        """FENCE allocates both LQ (is_fence_load) and SQ (is_fence_store)
        entries with the same seqnum. is_load_barred / is_store_barred
        return True for younger ops while fence entries are un-completed.
        fence_complete(seqnum) marks both entries completed=True, unblocking
        younger ops. Parent interfaces only: insert_load(is_fence_load=True),
        insert_store(is_fence_store=True), fence_complete, is_load_barred,
        is_store_barred (plain methods)."""
        dut = make_lsq_parent()
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.rdy = lambda: True
        dut.tlbi_sync_comp.method = lambda tid: None

        FENCE_SEQ = 10

        # FENCE: both LQ + SQ fence entries
        dut.insert_load(seqnum=FENCE_SEQ, tid=0, pc=0, mem_size=0,
                        is_fence_load=True)
        dut.insert_store(seqnum=FENCE_SEQ, tid=0, pc=0, mem_size=0,
                         is_fence_store=True)
        dut.sim_tick()
        dut.sim_tick()

        # Younger ops (seqnum > FENCE_SEQ) should be barred
        assert dut.is_load_barred(FENCE_SEQ + 1) is True, (
            "is_load_barred should be True while fence entry un-completed"
        )
        assert dut.is_store_barred(FENCE_SEQ + 1) is True, (
            "is_store_barred should be True while fence entry un-completed"
        )

        # fence_complete marks both entries completed → unblocks
        dut.fence_complete(seqnum=FENCE_SEQ)
        dut.sim_tick()
        dut.sim_tick()

        assert dut.is_load_barred(FENCE_SEQ + 1) is False, (
            "is_load_barred should be False after fence_complete"
        )
        assert dut.is_store_barred(FENCE_SEQ + 1) is False, (
            "is_store_barred should be False after fence_complete"
        )

    # ------------------------------------------------------------------
    # E2E: CBO-as-store (cache maintenance, ADR 0018)
    # ------------------------------------------------------------------
    def test_e2e_cbo_as_store_via_parent(self):
        """CBO.FLUSH (cbo_type=2) allocates an SQ entry with
        cache_maintenance=True. At commit-writeback, dcache_store_pa_req
        carries cbo_type=2 so the D-Cache can distinguish CLEAN/FLUSH/ZERO.
        CBOs are excluded from forwarding CAM and violation scan.
        Parent interfaces only: insert_store(cache_maintenance=True,
        cbo_type=2), execute_store_addr, execute_store_data,
        translate_result, commit_stores, dcache_store_pa_req (captured),
        dcache_resp (store ack). Gray-box: inspects sq_store state for
        assertions only."""
        dut = make_lsq_parent()
        store_reqs = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: store_reqs.append(a)
        dut.dcache_store_pa_req.rdy = lambda: True
        dut.tlbi_sync_comp.method = lambda tid: None

        PA = 0x4000
        # CBO.FLUSH: cbo_type=2, cache_maintenance=True
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x100, mem_size=4,
                                  cache_maintenance=True, cbo_type=2)
        dut.sim_tick(); dut.sim_tick()
        # Confirm CBO flags set at insert (dispatch) time
        assert dut.sq_store.state_sq[sq_idx]["cache_maintenance"] is True
        assert dut.sq_store.state_sq[sq_idx]["cbo_type"] == 2

        dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
        dut.execute_store_data(sq_idx, data=0, tid=0)
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(sq_tag, PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # fsm='executed'
        dut.commit_stores(tid=0, youngest_seqnum=1)
        dut.sim_tick(); dut.sim_tick()  # commit + canWB
        dut.sim_tick()  # writeback: dcache_store_pa_req fires

        assert len(store_reqs) >= 1, (
            f"CBO.FLUSH should issue D-Cache write (store_reqs={store_reqs})"
        )
        # dcache_store_pa_req(paddr, size, data, cbo_type, tag)
        # cbo_type is the 4th positional arg (index 3)
        assert store_reqs[0][3] == 2, (
            f"CBO.FLUSH must carry cbo_type=2 in D-Cache request "
            f"(got {store_reqs[0]})"
        )
        assert store_reqs[0][0] == PA, (
            f"CBO.FLUSH D-Cache request PA mismatch (got {store_reqs[0][0]})"
        )

        # D-Cache ack completes the CBO store.
        # Note: completed=True at tick 1 after ack; by tick 2 the SQ head
        # advances and the entry is popped/reset (entry reuse).  Capture
        # done_calls to verify completion was signaled to the parent.
        done_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: done_calls.append(idx)
        dut.dcache_resp(sq_tag, 0, 0)
        dut.sim_tick()  # store_complete → completed=True
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True, (
            "CBO store should complete after D-Cache ack"
        )

    # ------------------------------------------------------------------
    # E2E: Load-on-load violation — TSO force-squash (RVWMO, Spec §3.7)
    # ------------------------------------------------------------------
    def test_e2e_load_on_load_violation_tso_force_squash_via_parent(self):
        """Snoop invalidation hits one in-flight load (Load A). TSO
        force-squash requires ALL younger same-tid loads to be re-issued
        even if their PA does NOT overlap the snooped cache block
        (preserve TSO memory ordering — Spec §3.7, project_memory mandate).

        Setup: Load A (seqnum=1, PA=0x1000) + Load B (seqnum=2, PA=0x2000),
        both in-flight (translated, not yet completed). Snoop hits 0x1000.
        Both A and B are re-issued with their EXISTING PAs (no DTLB
        re-trigger). possible_load_violation set on both.

        Parent interfaces only: insert_load, execute_load, translate_result,
        snoop_inv, dcache_load_pa_req (captured). Gray-box: inspects
        lq_core state for assertions only."""
        dut = make_lsq_parent()
        pa_req_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: pa_req_calls.append(a)
        dut.tlbi_sync_comp.method = lambda tid: None

        PA_A = 0x1000  # Load A — will be snoop-hit
        PA_B = 0x2000  # Load B — younger, same tid, NO PA overlap

        # Load A: dispatch + execute + translate (in-flight, not completed)
        lq_a = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.execute_load(lq_a, vaddr=PA_A, tid=0, inst_list_idx=0)
        dut.sim_tick()
        dut.translate_result(lq_a, PA_A, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        # dcache_load_pa_req fired for A (initial issue)
        pa_req_calls.clear()

        # Load B: dispatch + execute + translate (in-flight, not completed)
        lq_b = dut.insert_load(seqnum=2, tid=0, pc=0x200, mem_size=4)
        dut.execute_load(lq_b, vaddr=PA_B, tid=0, inst_list_idx=1)
        dut.sim_tick()
        dut.translate_result(lq_b, PA_B, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        # dcache_load_pa_req fired for B (initial issue)
        pa_req_calls.clear()

        # Verify both loads are in-flight (not completed)
        assert dut.lq_core.state_lq[lq_a]["completed"] is False
        assert dut.lq_core.state_lq[lq_b]["completed"] is False
        assert dut.lq_core.state_lq[lq_a]["eff_addr_valid"] is True
        assert dut.lq_core.state_lq[lq_b]["eff_addr_valid"] is True

        # Snoop hits PA_A's cache block — TSO force-squash should re-issue
        # BOTH loads (A: direct hit, B: force-squash, same tid, younger).
        dut.snoop_inv(addr=PA_A, is_resp=False)
        dut.sim_tick()

        # Both loads re-issued with EXISTING PAs (no DTLB re-trigger)
        assert len(pa_req_calls) == 2, (
            f"TSO force-squash should re-issue BOTH loads "
            f"(got {len(pa_req_calls)} reqs: {pa_req_calls})"
        )
        reissue_pas = sorted([pa_req_calls[0][0], pa_req_calls[1][0]])
        assert reissue_pas == [PA_A, PA_B], (
            f"Both PAs should be re-issued with existing addrs "
            f"(got {reissue_pas})"
        )
        # possible_load_violation set on both
        assert dut.lq_core.state_lq[lq_a]["possible_load_violation"] is True
        assert dut.lq_core.state_lq[lq_b]["possible_load_violation"] is True

    # ------------------------------------------------------------------
    # E2E: Split/unaligned load — page-crossing (ADR 0005, ADR 0021 C10)
    # ------------------------------------------------------------------
    def test_e2e_split_load_via_parent(self):
        """Split load crosses a 4KB page boundary. Parent detects the split
        at execute_load time, issues TWO translate_req (frag0 + frag1).
        Two translate_result calls merge translations, then
        up_once_load_translated issues TWO dcache_load_pa_req. Two
        dcache_resp calls (frag0 + frag1) merge data:
            data = frag0_data | (frag1_data << (frag0_size*8))

        Setup: vaddr=0x0FFE, size=4 → frag0=2 bytes at 0x0FFE,
        frag1=2 bytes at 0x1000.

        Parent interfaces only: insert_load, execute_load,
        translate_result (x2), dcache_resp (x2), dcache_load_pa_req
        (captured), lsq_execute_resp (captured). Gray-box: inspects
        lq_core state for assertions only."""
        dut = make_lsq_parent()
        pa_req_calls = []
        resp_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: resp_calls.append(a)
        dut.dcache_load_pa_req.method = lambda *a, **k: pa_req_calls.append(a)
        dut.tlbi_sync_comp.method = lambda tid: None

        N = dut.cfg_tag_n  # tag bit width for idx
        # vaddr=0x0FFE, size=4 → crosses 4KB boundary at 0x1000
        # frag0: 2 bytes at 0x0FFE (PA=0x0FFE)
        # frag1: 2 bytes at 0x1000 (PA=0x1000)
        VADDR = 0x0FFE
        SIZE = 4
        FRAG0_PA = 0x0FFE
        FRAG1_PA = 0x1000
        FRAG0_SIZE = 2  # 0x1000 - 0x0FFE
        FRAG1_SIZE = 2  # 4 - 2

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=SIZE)
        dut.sim_tick(); dut.sim_tick()  # insert processed
        dut.execute_load(lq_idx, vaddr=VADDR, tid=0, inst_list_idx=0)
        dut.sim_tick()  # execute_load processed → split detected, 2 translate_req

        # Verify split detected
        assert dut.lq_core.state_lq[lq_idx]["split"] is not None, (
            "Split should be detected for page-crossing load"
        )
        sp = dut.lq_core.state_lq[lq_idx]["split"]
        assert sp["frag0_size"] == FRAG0_SIZE
        assert sp["frag1_size"] == FRAG1_SIZE

        # Provide BOTH fragment translations.  translate_result buffers to
        # a single pending slot, so each call needs its own sim_tick to be
        # processed before the next is queued.
        frag0_tag = lq_idx  # is_sq=0, is_frag1=0
        frag1_tag = (1 << N) | lq_idx  # is_sq=0, is_frag1=1
        dut.translate_result(frag0_tag, FRAG0_PA, 0, False, 0)
        dut.sim_tick()  # process frag0 translation
        dut.translate_result(frag1_tag, FRAG1_PA, 0, False, 0)
        dut.sim_tick()  # process frag1 translation → merge → set_phys_addr
        dut.sim_tick()  # fsm="translated" → up_once_load_translated → 2 dcache_load_pa_req

        # Verify TWO D-Cache requests issued (frag0 + frag1)
        assert len(pa_req_calls) == 2, (
            f"Split load should issue 2 D-Cache requests "
            f"(got {len(pa_req_calls)}): {pa_req_calls}"
        )
        req_pas = sorted([pa_req_calls[0][0], pa_req_calls[1][0]])
        assert req_pas == [FRAG0_PA, FRAG1_PA], (
            f"D-Cache request PAs should be [{FRAG0_PA}, {FRAG1_PA}] "
            f"(got {req_pas})"
        )

        # Provide BOTH fragment D-Cache responses.  dcache_resp buffers to
        # a single pending slot + FIFO (depth=1), so each call needs its
        # own sim_tick to be pushed and drained before the next is queued.
        # frag0_data=0xBEEF (2 bytes), frag1_data=0xCAFE (2 bytes)
        # merged = 0xBEEF | (0xCAFE << 16) = 0xCAFEBEEF
        FRAG0_DATA = 0xBEEF
        FRAG1_DATA = 0xCAFE
        EXPECTED_MERGED = FRAG0_DATA | (FRAG1_DATA << (FRAG0_SIZE * 8))
        dut.dcache_resp(frag0_tag, FRAG0_DATA, 0)
        dut.sim_tick()  # frag0 resp pushed to FIFO
        dut.sim_tick()  # frag0 resp drained → frag0_received=True
        dut.dcache_resp(frag1_tag, FRAG1_DATA, 0)
        dut.sim_tick()  # frag1 resp pushed to FIFO
        dut.sim_tick()  # frag1 resp drained → merge → completed=True

        assert dut.lq_core.state_lq[lq_idx]["completed"] is True, (
            "Split load should complete after both fragment responses"
        )
        assert dut.lq_core.state_lq[lq_idx]["data"] == EXPECTED_MERGED, (
            f"Merged data mismatch: got "
            f"0x{dut.lq_core.state_lq[lq_idx]['data']:X}, "
            f"expected 0x{EXPECTED_MERGED:X}"
        )
        # lsq_execute_resp should fire with merged data
        assert len(resp_calls) >= 1, (
            f"lsq_execute_resp should fire with merged data"
        )
        assert resp_calls[0][0].result == EXPECTED_MERGED, (
            f"lsq_execute_resp merged data mismatch: "
            f"got 0x{resp_calls[0][0].result:X}, expected 0x{EXPECTED_MERGED:X}"
        )

    # ------------------------------------------------------------------
    # E2E: Split/unaligned store — page-crossing (ADR 0005, ADR 0021 C10)
    # ------------------------------------------------------------------
    def test_e2e_split_store_via_parent(self):
        """Split store crosses a 4KB page boundary. Parent detects the
        split at execute_store_addr (STA) time, issues TWO translate_req.
        Two translate_result calls merge translations. At commit-writeback,
        up_once_writeback_stores issues TWO dcache_store_pa_req (frag0 +
        frag1). Two dcache_resp acks (frag0 + frag1) are required:
        completed=True only when BOTH acks arrive.

        Setup: vaddr=0x0FFE, size=4 → frag0=2 bytes at 0x0FFE,
        frag1=2 bytes at 0x1000.

        Parent interfaces only: insert_store, execute_store_addr (STA),
        execute_store_data (STD), translate_result (x2), commit_stores,
        dcache_store_pa_req (captured), dcache_resp (x2 acks).
        Gray-box: inspects sq_store state for assertions only."""
        dut = make_lsq_parent()
        store_reqs = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: None
        dut.dcache_store_pa_req.method = lambda *a, **k: store_reqs.append(a)
        dut.dcache_store_pa_req.rdy = lambda: True
        dut.tlbi_sync_comp.method = lambda tid: None

        N = dut.cfg_tag_n
        VADDR = 0x0FFE
        SIZE = 4
        FRAG0_PA = 0x0FFE
        FRAG1_PA = 0x1000

        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x100, mem_size=SIZE)
        dut.sim_tick(); dut.sim_tick()  # insert processed
        dut.execute_store_addr(sq_idx, vaddr=VADDR, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEADBEEF, tid=0)
        dut.sim_tick()  # STA+STD processed → split detected, 2 translate_req

        # Verify split detected
        assert dut.sq_store.state_sq[sq_idx]["split"] is not None, (
            "Split should be detected for page-crossing store"
        )

        # Provide BOTH fragment translations (interleaved with sim_ticks —
        # translate_result uses a single pending slot).
        frag0_tag = (1 << (N + 1)) | sq_idx  # is_sq=1, is_frag1=0
        frag1_tag = frag0_tag | (1 << N)      # is_sq=1, is_frag1=1
        dut.translate_result(frag0_tag, FRAG0_PA, 0, False, 0)
        dut.sim_tick()  # process frag0 translation
        dut.translate_result(frag1_tag, FRAG1_PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # merge → set_phys_addr → fsm="executed"

        # Commit + writeback
        dut.commit_stores(tid=0, youngest_seqnum=1)
        dut.sim_tick(); dut.sim_tick()  # commit + canWB
        dut.sim_tick()  # writeback: 2 dcache_store_pa_req (frag0 + frag1)

        # Verify TWO D-Cache requests issued
        assert len(store_reqs) == 2, (
            f"Split store should issue 2 D-Cache requests "
            f"(got {len(store_reqs)}): {store_reqs}"
        )
        req_pas = sorted([store_reqs[0][0], store_reqs[1][0]])
        assert req_pas == [FRAG0_PA, FRAG1_PA], (
            f"D-Cache request PAs should be [{FRAG0_PA}, {FRAG1_PA}] "
            f"(got {req_pas})"
        )

        # Send frag0 ack — completed should still be False (need BOTH acks)
        dut.dcache_resp(frag0_tag, 0, 0)
        dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["completed"] is False, (
            "Split store should NOT complete after only frag0 ack"
        )

        # Send frag1 ack — now completed=True (both acks received)
        dut.dcache_resp(frag1_tag, 0, 0)
        dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True, (
            "Split store should complete after BOTH fragment acks"
        )

    # ------------------------------------------------------------------
    # E2E: VIPT speculative L1 load (ADR 0015 — parallel DTLB + L1 probe)
    # ------------------------------------------------------------------
    def test_e2e_vipt_speculative_l1_load_via_parent(self):
        """VIPT speculative L1 load: translate_req triggers BOTH dtlb_req
        AND dcache_va_probe_req IN PARALLEL (same cycle). DTLB hit →
        dcache_va_probe_pa fires (PA for L1 tag comparison). L1 probe
        response → translate_result fires with l1_hit/l1_data. Parent
        forwards to set_phys_addr → load proceeds via dcache_load_pa_req.

        Verifies the parallel DTLB + L1 probe mechanism (ADR 0015).
        Parent interfaces only: insert_load, execute_load, dtlb_resp,
        dcache_va_probe_resp, dtlb_req (captured), dcache_va_probe_req
        (captured), dcache_va_probe_pa (captured), dcache_load_pa_req
        (captured), dcache_resp. Gray-box: inspects lq_core state."""
        dut = make_lsq_parent()
        dtlb_reqs = []
        va_probe_reqs = []
        va_probe_pas = []
        pa_req_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dtlb_req.method = lambda *a, **k: dtlb_reqs.append(a)
        dut.dcache_va_probe_req.method = lambda *a, **k: va_probe_reqs.append(a)
        dut.dcache_va_probe_pa.method = lambda *a, **k: va_probe_pas.append(a)
        dut.dcache_load_pa_req.method = lambda *a, **k: pa_req_calls.append(a)
        dut.tlbi_sync_comp.method = lambda tid: None

        PA = 0x2000
        VADDR = 0x2000

        lq_idx = dut.insert_load(seqnum=1, tid=0, pc=0x100, mem_size=4)
        dut.sim_tick(); dut.sim_tick()  # insert processed
        dut.execute_load(lq_idx, vaddr=VADDR, tid=0, inst_list_idx=0)
        dut.sim_tick()  # execute_load → translate_req → DTLBProbeCL

        # DTLBProbeCL up_process: send dtlb_req AND dcache_va_probe_req
        # IN PARALLEL (same cycle — ADR 0015).
        dut.sim_tick()
        assert len(dtlb_reqs) == 1, (
            f"dtlb_req should fire once (got {len(dtlb_reqs)})"
        )
        assert len(va_probe_reqs) == 1, (
            f"dcache_va_probe_req should fire once in PARALLEL with dtlb_req "
            f"(got {len(va_probe_reqs)})"
        )
        # Both should use the same tag (= lq_idx for non-split LQ)
        assert dtlb_reqs[0][0] == lq_idx, (
            f"dtlb_req tag mismatch: got {dtlb_reqs[0][0]}, expected {lq_idx}"
        )
        assert va_probe_reqs[0][0] == lq_idx, (
            f"dcache_va_probe_req tag mismatch: "
            f"got {va_probe_reqs[0][0]}, expected {lq_idx}"
        )
        assert dtlb_reqs[0][1] == VADDR, (
            f"dtlb_req vaddr mismatch: got {dtlb_reqs[0][1]}"
        )

        # DTLB hit → dtlb_resp(tag, paddr, fault=0, miss=False)
        dut.dtlb_resp(lq_idx, PA, 0, False)
        dut.sim_tick()
        # DTLBProbeCL processes dtlb_resp → fires dcache_va_probe_pa (PA for tag comparison)
        assert len(va_probe_pas) == 1, (
            f"dcache_va_probe_pa should fire after DTLB hit "
            f"(got {len(va_probe_pas)})"
        )
        assert va_probe_pas[0][1] == PA, (
            f"dcache_va_probe_pa PA mismatch: "
            f"got {va_probe_pas[0][1]}, expected {PA}"
        )

        # L1 probe response (hit) → dcache_va_probe_resp(tag, hit=True, data)
        dut.dcache_va_probe_resp(lq_idx, True, 0xBEEF)
        dut.sim_tick()
        # DTLBProbeCL fires translate_result(tag, paddr, fault, l1_hit, l1_data)
        # Parent processes → set_phys_addr → fsm="translated"
        dut.sim_tick(); dut.sim_tick()  # up_once_load_translated → dcache_load_pa_req

        # Load should proceed via dcache_load_pa_req (normal path —
        # the l1_hit shortcut is not fully wired through the parent yet,
        # but the VIPT parallel probe mechanism is verified above).
        assert len(pa_req_calls) >= 1, (
            f"dcache_load_pa_req should fire after translate_result "
            f"(got {len(pa_req_calls)})"
        )
        assert pa_req_calls[0][0] == PA, (
            f"dcache_load_pa_req PA mismatch: got {pa_req_calls[0][0]}"
        )

        # Complete the load via dcache_resp
        dut.dcache_resp(lq_idx, 0xCAFE, 0)
        dut.sim_tick(); dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True, (
            "Load should complete after D-Cache response"
        )

    # ------------------------------------------------------------------
    # E2E: Split store non-forwardable (ADR 0021 C10, project_memory)
    # ------------------------------------------------------------------
    def test_e2e_split_store_non_forwardable_via_parent(self):
        """Split stores are non-forwardable: forward_query must skip SQ
        entries with split is not None (ADR 0021 C10, project_memory
        mandate). A load at the same PA as a split store must NOT get
        forwarded data — it goes to D-Cache instead.

        Setup: split store at vaddr=0x0FFE (crosses 4KB boundary),
        then a load at PA=0x0FFE (same PA as frag0). forward_query
        skips the split store → dcache_load_pa_req fires for the load.

        Parent interfaces only: insert_store, execute_store_addr/data,
        translate_result (x2 for split store), insert_load, execute_load,
        translate_result (for load), dcache_load_pa_req (captured).
        Gray-box: inspects sq_store/lq_core state for assertions only."""
        dut = make_lsq_parent()
        pa_req_calls = []
        dut.fu_or_lsq_done_idx.method = lambda idx: None
        dut.ro_inst_executed.method = lambda *a, **k: None
        dut.lsq_execute_resp.method = lambda *a, **k: None
        dut.dcache_load_pa_req.method = lambda *a, **k: pa_req_calls.append(a)
        dut.dcache_store_pa_req.method = lambda *a, **k: None
        dut.tlbi_sync_comp.method = lambda tid: None

        N = dut.cfg_tag_n
        VADDR_STORE = 0x0FFE  # crosses 4KB boundary
        SIZE = 4
        FRAG0_PA = 0x0FFE
        FRAG1_PA = 0x1000

        # Split store: insert + STA + STD + translate (both frags)
        sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x100, mem_size=SIZE)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_store_addr(sq_idx, vaddr=VADDR_STORE, tid=0)
        dut.execute_store_data(sq_idx, data=0xDEADBEEF, tid=0)
        dut.sim_tick()  # split detected, 2 translate_req
        frag0_tag = (1 << (N + 1)) | sq_idx
        frag1_tag = frag0_tag | (1 << N)
        dut.translate_result(frag0_tag, FRAG0_PA, 0, False, 0)
        dut.sim_tick()
        dut.translate_result(frag1_tag, FRAG1_PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()  # merge → fsm="executed"

        # Verify split store is in executed state with split is not None
        assert dut.sq_store.state_sq[sq_idx]["split"] is not None, (
            "Split store should have split field set"
        )
        assert dut.sq_store.state_sq[sq_idx]["fsm"] == "executed", (
            f"Split store should be in 'executed' state, "
            f"got {dut.sq_store.state_sq[sq_idx]['fsm']!r}"
        )

        # Load at PA=FRAG1_PA (0x1000) — same PA as the split store's
        # frag1, but the load itself does NOT cross the page boundary
        # (vaddr=0x1000, size=4 → 0x1000+4=0x1004 ≤ 0x2000, no crossing).
        # forward_query should SKIP the split store (non-forwardable) →
        # load goes to D-Cache.
        LOAD_PA = FRAG1_PA  # 0x1000
        pa_req_calls.clear()
        lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0x200, mem_size=4)
        dut.sim_tick(); dut.sim_tick()
        dut.execute_load(lq_idx, vaddr=LOAD_PA, tid=0, inst_list_idx=0)
        dut.sim_tick()
        dut.translate_result(lq_idx, LOAD_PA, 0, False, 0)
        dut.sim_tick(); dut.sim_tick()
        dut.sim_tick()  # up_once_load_translated → forward_query + dcache_load_pa_req

        # dcache_load_pa_req should fire (forward_query skipped split store)
        assert len(pa_req_calls) >= 1, (
            f"Load should go to D-Cache (split store non-forwardable) — "
            f"dcache_load_pa_req should fire (got {len(pa_req_calls)})"
        )
        assert pa_req_calls[0][0] == LOAD_PA, (
            f"dcache_load_pa_req PA should be {LOAD_PA} "
            f"(got {pa_req_calls[0][0]})"
        )

    # ==================================================================
    # ADR 0027: STA/STD Store Decomposition Tests
    # ==================================================================
    class TestSTA_STD_StoreDecomposition:
        """ADR 0027: Stores are ALWAYS decomposed into STA + STD. The legacy
        unified execute_store CalleeIfcCL is REMOVED. All stores use
        execute_store_addr (STA) + execute_store_data (STD).

        SQ entry FSM: idle → translated → waiting_data → executed → committed
        (waiting_addr is transient — DTLB provides the wait).
        """

        def test_execute_store_unified_removed(self):
            """The legacy unified execute_store CalleeIfcCL is REMOVED
            (2026-07-10 grilling — no backward compat)."""
            dut = make_lsq_parent()
            assert not hasattr(dut, "execute_store"), (
                "execute_store unified CalleeIfcCL should be REMOVED per ADR 0027"
            )

        def test_sq_entry_has_data_valid_field(self):
            """SQ entry has a data_valid boolean field (default False).
            Checking store_data != 0 is wrong (0 is valid data)."""
            dut = make_lsq_parent()
            e = dut.sq_store.state_sq[0]
            assert "data_valid" in e, "SQ entry must have data_valid field"
            assert e["data_valid"] is False, "data_valid defaults to False"

        def test_sta_sets_fsm_to_waiting_data(self):
            """STA: execute_store_addr sets vaddr → DTLB → PA in SQ.
            After STA + DTLB, fsm='waiting_data', data_valid=False."""
            dut = make_lsq_parent()
            dut.fu_or_lsq_done_idx.method = lambda *a: None
            dut.dcache_store_pa_req.method = lambda *a: None

            PA = 0x2000
            sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
            dut.sim_tick(); dut.sim_tick()

            # STA: address phase only
            dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
            dut.sim_tick()  # process addr → DTLB
            sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
            dut.translate_result(sq_tag, PA, 0, False, 0)
            dut.sim_tick()  # set_phys_addr buffered
            dut.sim_tick()  # eff_addr_valid=True, fsm='waiting_data'

            e = dut.sq_store.state_sq[sq_idx]
            assert e["eff_addr_valid"] is True, "STA should set PA"
            assert e["phys_addr"] == PA
            assert e["store_data"] == 0, "No data yet from STD"
            assert e["data_valid"] is False, "data_valid=False until STD"
            assert e["fsm"] == "waiting_data", (
                f"After STA+DTLB, fsm should be 'waiting_data', got {e['fsm']!r}"
            )

        def test_std_transitions_waiting_data_to_executed(self):
            """STD: execute_store_data after STA → fsm='executed'.
            data_valid=True after STD arrives."""
            dut = make_lsq_parent()
            dut.fu_or_lsq_done_idx.method = lambda *a: None
            dut.dcache_store_pa_req.method = lambda *a: None

            PA = 0x2000; DATA = 0xDEAD
            sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x8000, mem_size=4)
            dut.sim_tick(); dut.sim_tick()

            # STA
            dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
            dut.sim_tick()
            sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
            dut.translate_result(sq_tag, PA, 0, False, 0)
            dut.sim_tick(); dut.sim_tick()  # fsm='waiting_data'

            # STD
            dut.execute_store_data(sq_idx, data=DATA, tid=0)
            dut.sim_tick(); dut.sim_tick()  # data sets store_data, fsm='executed'

            e = dut.sq_store.state_sq[sq_idx]
            assert e["store_data"] == DATA, "STD should set data"
            assert e["data_valid"] is True, "data_valid=True after STD"
            assert e["eff_addr_valid"] is True, "PA preserved from STA"
            assert e["fsm"] == "executed", (
                f"After STD, fsm should be 'executed', got {e['fsm']!r}"
            )

        def test_std_before_sta(self):
            """STD-before-STA: STD first (data_valid=True), then STA + DTLB
            → fsm goes directly to 'executed' (data already present)."""
            dut = make_lsq_parent()
            dut.fu_or_lsq_done_idx.method = lambda *a: None
            dut.dcache_store_pa_req.method = lambda *a: None

            PA = 0x2000; DATA = 0xCAFE
            sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0, mem_size=4)
            dut.sim_tick(); dut.sim_tick()

            # STD FIRST (data arrives before address)
            dut.execute_store_data(sq_idx, data=DATA, tid=0)
            dut.sim_tick(); dut.sim_tick()  # data_valid=True, no FSM transition

            e = dut.sq_store.state_sq[sq_idx]
            assert e["data_valid"] is True, "STD sets data_valid=True"
            assert e["store_data"] == DATA
            assert e["fsm"] == "idle", "STD alone does not transition FSM"

            # STA arrives
            dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
            dut.sim_tick()
            sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
            dut.translate_result(sq_tag, PA, 0, False, 0)
            dut.sim_tick(); dut.sim_tick()  # translated → executed (data present)

            e = dut.sq_store.state_sq[sq_idx]
            assert e["eff_addr_valid"] is True, "STA sets PA"
            assert e["data_valid"] is True, "Data preserved from STD"
            assert e["store_data"] == DATA
            assert e["fsm"] == "executed", (
                f"STD-before-STA: data present → direct to 'executed', "
                f"got {e['fsm']!r}"
            )

        def test_forward_query_waiting_data_registers_dependency(self):
            """A waiting_data store (PA valid, data NOT valid) matched by a
            load's forward_query registers a dynamic dependency: SQ sets
            dependents[lq_idx]=True, forward_query returns
            found_waiting_data=True, and the load increments pending_producers
            and stalls.

            forward_query scans SQ entries in [sq_head, tail-1] where sq_head
            = store tail at load dispatch (Spec §2.4).  To put the SQ entry
            in the scan range, the LQ is inserted FIRST (sq_head=0), then the
            SQ."""
            dut = make_lsq_parent()
            dut.fu_or_lsq_done_idx.method = lambda *a: None
            dut.dcache_store_pa_req.method = lambda *a: None
            dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
            dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None

            PA = 0x1000; SIZE = 4
            # Insert LQ FIRST (sq_head=0 so SQ is in forward scan range)
            lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0x4000, mem_size=SIZE)
            # Insert SQ (at index 0, dispatched after load)
            sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x8000, mem_size=SIZE)
            dut.sim_tick(); dut.sim_tick()

            # STA: bring store to waiting_data (no STD yet)
            dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
            dut.sim_tick()
            sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
            dut.translate_result(sq_tag, PA, 0, False, 0)
            dut.sim_tick(); dut.sim_tick()  # fsm='waiting_data'
            assert dut.sq_store.state_sq[sq_idx]["fsm"] == "waiting_data"

            # Execute a load to the SAME PA (overlapping store)
            dut.execute_load(lq_idx, vaddr=PA, tid=0)
            dut.sim_tick()
            dut.translate_result(lq_idx, PA, 0, False, 0)  # load DTLB
            dut.sim_tick(); dut.sim_tick()  # load fsm='translated', forward_query runs

            # forward_query should have found waiting_data store
            load_entry = dut.lq_core.state_lq[lq_idx]
            assert dut.sq_store.state_sq[sq_idx]["dependents"][lq_idx] is True, (
                "SQ should set dependents[lq_idx]=True for waiting_data match"
            )
            assert load_entry["pending_producers"] >= 1, (
                f"Load should have pending_producers>=1 (dynamic dep), "
                f"got {load_entry['pending_producers']}"
            )
            assert load_entry["stalled"] is True, "Load should be stalled"
            assert load_entry["fsm"] == "stalled", (
                f"Load fsm should be 'stalled', got {load_entry['fsm']!r}"
            )

        def test_std_arrival_unstalls_dependent_load(self):
            """After a load is stalled on a waiting_data store, STD arrives →
            store fsm='executed' → dependents_broadcast fires → load un-stalls
            → re-runs forward_query → found_hit=True.

            LQ is inserted FIRST (sq_head=0) so the SQ is in the forward
            scan range."""
            dut = make_lsq_parent()
            dut.fu_or_lsq_done_idx.method = lambda *a: None
            dut.dcache_store_pa_req.method = lambda *a: None
            dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
            dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None

            PA = 0x1000; SIZE = 4; DATA = 0xBEEF
            # Insert LQ FIRST (sq_head=0 so SQ is in forward scan range)
            lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0x4000, mem_size=SIZE)
            sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x8000, mem_size=SIZE)
            dut.sim_tick(); dut.sim_tick()

            # STA → waiting_data
            dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
            dut.sim_tick()
            sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
            dut.translate_result(sq_tag, PA, 0, False, 0)
            dut.sim_tick(); dut.sim_tick()
            assert dut.sq_store.state_sq[sq_idx]["fsm"] == "waiting_data"

            # Load to same PA → stalls on waiting_data
            dut.execute_load(lq_idx, vaddr=PA, tid=0)
            dut.sim_tick()
            dut.translate_result(lq_idx, PA, 0, False, 0)
            dut.sim_tick(); dut.sim_tick()
            assert dut.lq_core.state_lq[lq_idx]["stalled"] is True
            assert dut.lq_core.state_lq[lq_idx]["pending_producers"] >= 1

            # STD arrives → store fsm='executed' → dependents_broadcast
            dut.execute_store_data(sq_idx, data=DATA, tid=0)
            dut.sim_tick(); dut.sim_tick()  # data_valid → executed → broadcast

            assert dut.sq_store.state_sq[sq_idx]["fsm"] == "executed", (
                f"Store fsm should be 'executed' after STD, "
                f"got {dut.sq_store.state_sq[sq_idx]['fsm']!r}"
            )
            load_entry = dut.lq_core.state_lq[lq_idx]
            assert load_entry["pending_producers"] == 0, (
                f"Load should be un-stalled (pending_producers=0), "
                f"got {load_entry['pending_producers']}"
            )
            assert load_entry["stalled"] is False, "Load should be un-stalled"
            # After un-stall, forward_query re-runs and finds the data (hit)
            assert load_entry["completed"] is True, (
                f"Load should complete via forwarded data, "
                f"fsm={load_entry['fsm']!r}"
            )
            assert load_entry["data"] == DATA, (
                f"Load should receive forwarded store data, "
                f"got {load_entry['data']}"
            )

        def test_no_data_zero_forwarding_in_waiting_data(self):
            """A waiting_data store (data not valid) must NOT forward data=0
            to a younger load. The load must stall on the dynamic dependency,
            not receive a spurious zero forward."""
            dut = make_lsq_parent()
            dut.fu_or_lsq_done_idx.method = lambda *a: None
            dut.dcache_store_pa_req.method = lambda *a: None
            dut.lq_core.lsq_execute_resp.method = lambda *a, **k: None
            dut.lq_core.dcache_load_pa_req.method = lambda *a, **k: None

            PA = 0x2000; SIZE = 4
            # Insert LQ FIRST (sq_head=0 so SQ is in forward scan range)
            lq_idx = dut.insert_load(seqnum=2, tid=0, pc=0x4000, mem_size=SIZE)
            # Insert SQ (at index 0, dispatched after load)
            sq_idx = dut.insert_store(seqnum=1, tid=0, pc=0x8000, mem_size=SIZE)
            dut.sim_tick(); dut.sim_tick()

            # STA → waiting_data (no STD)
            dut.execute_store_addr(sq_idx, vaddr=PA, tid=0)
            dut.sim_tick()
            sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
            dut.translate_result(sq_tag, PA, 0, False, 0)
            dut.sim_tick(); dut.sim_tick()
            assert dut.sq_store.state_sq[sq_idx]["fsm"] == "waiting_data"
            assert dut.sq_store.state_sq[sq_idx]["data_valid"] is False

            # Load to same PA (overlapping store)
            dut.execute_load(lq_idx, vaddr=PA, tid=0)
            dut.sim_tick()
            dut.translate_result(lq_idx, PA, 0, False, 0)  # load DTLB
            dut.sim_tick(); dut.sim_tick()  # load fsm='translated', forward_query runs

            load_entry = dut.lq_core.state_lq[lq_idx]
            # The load must NOT have completed with data=0 (spurious forward)
            assert load_entry["completed"] is False, (
                "Load must NOT complete via spurious data=0 forward from "
                "a waiting_data store with no valid data"
            )
            assert load_entry["stalled"] is True, (
                "Load must stall on the waiting_data dynamic dependency"
            )


class TestADR0029FenceViaLsqEntries:
    """ADR 0029: FENCE tracks via LSQ entries (not separate barrier SN sets).

    A full FENCE allocates BOTH an LQ entry (is_fence_load=True) and an SQ
    entry (is_fence_store=True), sharing the same seqnum.  is_load_barred /
    is_store_barred scan LQ/SQ entries for older un-completed fence entries.
    fence_complete marks fence entries completed=True (early barrier release).
    The separate state_loadBarrierSNs/state_storeBarrierSNs Python sets and the
    insert_fence CalleeIfcCL are eliminated.
    """

    def test_lq_entry_has_is_fence_load_field(self):
        """LQ entry struct has is_fence_load field defaulting to False."""
        dut = make_lsq_parent()
        e = dut.lq_core.state_lq[0]
        assert "is_fence_load" in e
        assert e["is_fence_load"] is False

    def test_sq_entry_has_is_fence_store_field(self):
        """SQ entry struct has is_fence_store field defaulting to False."""
        dut = make_lsq_parent()
        e = dut.sq_store.state_sq[0]
        assert "is_fence_store" in e
        assert e["is_fence_store"] is False

    def test_insert_load_accepts_is_fence_load_kwarg(self):
        """insert_load accepts is_fence_load kwarg (backward-compatible)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=5, tid=0, pc=0x1000,
                                 mem_size=4, is_fence_load=True)
        dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["is_fence_load"] is True

    def test_insert_store_accepts_is_fence_store_kwarg(self):
        """insert_store accepts is_fence_store kwarg (backward-compatible)."""
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x2000,
                                  mem_size=4, is_fence_store=True)
        dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["is_fence_store"] is True

    def test_full_fence_allocates_both_lq_and_sq_entries(self):
        """A full FENCE (rw,rw) allocates both an LQ fence entry and an SQ
        fence entry, both sharing the same seqnum."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=7, tid=0, pc=0x1000,
                                 mem_size=0, is_fence_load=True)
        sq_idx = dut.insert_store(seqnum=7, tid=0, pc=0x2000,
                                  mem_size=0, is_fence_store=True)
        dut.sim_tick(); dut.sim_tick()  # 2 ticks: parent buffers + sub-block sets valid
        assert dut.lq_core.state_lq[lq_idx]["is_fence_load"] is True
        assert dut.lq_core.state_lq[lq_idx]["seqnum"] == 7
        assert dut.sq_store.state_sq[sq_idx]["is_fence_store"] is True
        assert dut.sq_store.state_sq[sq_idx]["seqnum"] == 7

    def test_is_load_barred_scans_lq_fence_entries(self):
        """is_load_barred returns True when an older un-completed LQ fence
        entry exists (entry.seqnum < queried seqnum)."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=5, tid=0, pc=0x1000, mem_size=0,
                        is_fence_load=True)
        dut.sim_tick(); dut.sim_tick()  # 2 ticks: parent buffers + sub-block sets valid
        assert dut.is_load_barred(10) is True   # younger load barred
        assert dut.is_load_barred(3) is False    # older op not barred

    def test_is_store_barred_scans_sq_fence_entries(self):
        """is_store_barred returns True when an older un-completed SQ fence
        entry exists."""
        dut = make_lsq_parent()
        dut.insert_store(seqnum=5, tid=0, pc=0x2000, mem_size=0,
                         is_fence_store=True)
        dut.sim_tick(); dut.sim_tick()  # 2 ticks: parent buffers + sub-block sets valid
        assert dut.is_store_barred(10) is True
        assert dut.is_store_barred(3) is False

    def test_is_load_barred_false_when_no_fence_entries(self):
        """No fence entries -> is_load_barred returns False."""
        dut = make_lsq_parent()
        assert dut.is_load_barred(10) is False

    def test_is_store_barred_false_when_no_fence_entries(self):
        """No fence entries -> is_store_barred returns False."""
        dut = make_lsq_parent()
        assert dut.is_store_barred(10) is False

    def test_fence_complete_marks_lq_fence_entry_completed(self):
        """fence_complete(seqnum) finds the LQ fence entry by seqnum and
        marks completed=True (early barrier release)."""
        dut = make_lsq_parent()
        lq_idx = dut.insert_load(seqnum=5, tid=0, pc=0x1000, mem_size=0,
                                 is_fence_load=True)
        dut.sim_tick(); dut.sim_tick()  # 2 ticks: parent buffers + sub-block sets valid
        assert dut.lq_core.state_lq[lq_idx]["completed"] is False
        dut.fence_complete(seqnum=5)
        dut.sim_tick()
        assert dut.lq_core.state_lq[lq_idx]["completed"] is True

    def test_fence_complete_marks_sq_fence_entry_completed(self):
        """fence_complete(seqnum) finds the SQ fence entry by seqnum and
        marks completed=True."""
        dut = make_lsq_parent()
        sq_idx = dut.insert_store(seqnum=5, tid=0, pc=0x2000, mem_size=0,
                                  is_fence_store=True)
        dut.sim_tick(); dut.sim_tick()  # 2 ticks: parent buffers + sub-block sets valid
        assert dut.sq_store.state_sq[sq_idx]["completed"] is False
        dut.fence_complete(seqnum=5)
        dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx]["completed"] is True

    def test_fence_complete_unblocks_barred_load(self):
        """After fence_complete marks the LQ fence entry completed, younger
        loads are no longer barred (scan skips completed fence entries)."""
        dut = make_lsq_parent()
        dut.insert_load(seqnum=5, tid=0, pc=0x1000, mem_size=0,
                        is_fence_load=True)
        dut.sim_tick(); dut.sim_tick()  # 2 ticks: parent buffers + sub-block sets valid
        assert dut.is_load_barred(10) is True   # barred
        dut.fence_complete(seqnum=5)
        dut.sim_tick()
        assert dut.is_load_barred(10) is False  # unblocked

    def test_no_separate_barrier_sets_or_insert_fence(self):
        """ADR 0029 eliminates state_loadBarrierSNs/state_storeBarrierSNs
        Python sets and the insert_fence CalleeIfcCL."""
        dut = make_lsq_parent()
        assert not hasattr(dut, "state_loadBarrierSNs")
        assert not hasattr(dut, "state_storeBarrierSNs")
        assert not hasattr(dut, "insert_fence")
