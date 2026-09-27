"""IntIQCL ADR 0033 tests: Global IQ ID, consumer_mask, counter-based wakeup.

These tests verify the NEW behavior specified by ADR 0033:
- Batched iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]
- Per-entry consumer_mask (64-bit bit-vector)
- Per-entry pending_src_count (counter-based wakeup)
- fu_real_complete (deallocate + wakeup broadcast)
- fu_early_complete / fu_nack (speculative wakeup)
- Issue-time squash detection (lazy squash, no eager invalidation)

Legacy code (state_depend_graph, wb_wake_destreg, eager squash) is removed.
"""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_int_iq
from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
from o3.interfaces.types import PhysRegId, REG_CLASS_INT


def _make_req(seqnum=42, tid=0, op_class='INT_ALU_RR',
              num_src=2, ready_src=None, src_regs=None,
              num_dest=1, dest_regs=None, pending_src_count=0):
    """Helper: build IQDispatchReq with mock inst for ADR 0033 tests."""
    if ready_src is None:
        ready_src = [True] * num_src
    if src_regs is None:
        src_regs = [PhysRegId(reg_class=REG_CLASS_INT, index=i+1, flat_index=i+1)
                    for i in range(num_src)]
    if dest_regs is None:
        dest_regs = [PhysRegId(reg_class=REG_CLASS_INT, index=i+10, flat_index=i+10)
                     for i in range(num_dest)]
    req = IQDispatchReq(
        num_src_regs=num_src, num_dest_regs=num_dest,
        phys_src_reg=src_regs, phys_dest_reg=dest_regs,
        ready_src_idx=ready_src,
    )
    req.inst = type('MockInst', (), {
        'seqnum': seqnum, 'tid': tid, 'op_class': op_class,
        'phys_src_reg': src_regs, 'phys_dest_reg': dest_regs,
        # P7: ROB identity keys. Fixture convention: identity mapping
        # (allocation position ≡ seqnum; the ROB slot is the position mod
        # the ROB size — tests use small rob_idx values).
        'rob_idx': seqnum, 'alloc_no': seqnum,
    })()
    return req


class TestBatchedDispatch:
    """ADR 0033 §2: iq_dispatch(reqs: List[IQDispatchReq]) -> List[int].

    Single CalleeIfcCL call per cluster per cycle. Returns local indices
    combinationally. Entries are marked valid in @update_ff.
    """

    def test_batched_dispatch_returns_local_indices(self):
        """Batched dispatch of 2 reqs returns 2 distinct local indices."""
        dut = make_int_iq(cfg_iq_size=8)
        req1 = _make_req(seqnum=1, ready_src=[True, True])
        req2 = _make_req(seqnum=2, ready_src=[True, True])

        indices = dut.iq_dispatch([req1, req2])

        assert isinstance(indices, list)
        assert len(indices) == 2
        assert indices[0] != indices[1]
        assert 0 <= indices[0] < 8
        assert 0 <= indices[1] < 8

    def test_batched_dispatch_entries_committed_after_tick(self):
        """Entries returned by iq_dispatch are valid after sim_tick()."""
        dut = make_int_iq(cfg_iq_size=8)
        req1 = _make_req(seqnum=1, ready_src=[True, True])
        req2 = _make_req(seqnum=2, ready_src=[True, True])

        indices = dut.iq_dispatch([req1, req2])
        dut.sim_tick()

        for idx in indices:
            assert dut.state_entries[idx]["valid"] is True

    def test_batched_dispatch_empty_list(self):
        """Empty batch returns empty list."""
        dut = make_int_iq(cfg_iq_size=8)
        indices = dut.iq_dispatch([])
        assert isinstance(indices, list)
        assert len(indices) == 0

    def test_batched_dispatch_rdy_checks_capacity(self):
        """When IQ is full, iq_dispatch returns fewer indices than reqs."""
        dut = make_int_iq(cfg_iq_size=2)
        # Fill both slots with not-ready entries (so they stay)
        req1 = _make_req(seqnum=1, num_src=1, ready_src=[False])
        req2 = _make_req(seqnum=2, num_src=1, ready_src=[False])
        dut.iq_dispatch([req1, req2])
        dut.sim_tick()
        # Both slots occupied — new batch of 2 returns 0 indices
        req3 = _make_req(seqnum=3, ready_src=[True, True])
        req4 = _make_req(seqnum=4, ready_src=[True, True])
        indices = dut.iq_dispatch([req3, req4])
        assert isinstance(indices, list)
        assert len(indices) == 0  # no free slots

    def test_batched_dispatch_rdy_true_when_enough_space(self):
        """rdy() returns True when cluster has at least 1 free slot."""
        dut = make_int_iq(cfg_iq_size=4)
        assert dut.iq_dispatch.rdy() is True


class TestEntryFields:
    """ADR 0033 §3, §4, §9: New entry fields — consumer_mask, pending_src_count,
    issued, acked_mask, last_ack_mask. Initialized at insert time.
    """

    def test_entry_has_adr0033_fields_after_dispatch(self):
        """After iq_dispatch + sim_tick, entry has new ADR 0033 fields."""
        dut = make_int_iq(cfg_iq_size=4)
        req = _make_req(seqnum=1, ready_src=[True, True])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()

        entry = dut.state_entries[indices[0]]
        assert "consumer_mask" in entry
        assert "pending_src_count" in entry
        assert "issued" in entry
        assert "acked_mask" in entry
        assert "last_ack_mask" in entry

    def test_entry_fields_initialized_to_zero(self):
        """New entry's ADR 0033 fields are initialized to 0/False."""
        dut = make_int_iq(cfg_iq_size=4)
        req = _make_req(seqnum=1, ready_src=[True, True])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()

        entry = dut.state_entries[indices[0]]
        assert entry["consumer_mask"] == 0
        assert entry["pending_src_count"] == 0
        assert entry["issued"] is False
        assert entry["acked_mask"] == 0
        assert entry["last_ack_mask"] == 0


class TestAddConsumer:
    """ADR 0033 §3: add_consumer(producer_local_idx, consumer_global_id) —
    set bit `consumer_global_id` in producer's consumer_mask.

    Note: The producer must stay in the IQ (not be issued) for add_consumer
    to take effect. Tests use unready sources to keep the producer pinned.
    """

    def test_add_consumer_sets_bit_in_consumer_mask(self):
        """add_consumer sets bit consumer_global_id in producer's consumer_mask."""
        dut = make_int_iq(cfg_iq_size=4)
        # Producer has unready source so it stays in IQ (not issued).
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        producer_local_idx = indices[0]

        dut.add_consumer(producer_local_idx, 7)
        dut.sim_tick()

        assert dut.state_entries[producer_local_idx]["consumer_mask"] == (1 << 7)

    def test_add_consumer_accumulates_bits(self):
        """Multiple add_consumer calls accumulate bits in consumer_mask."""
        dut = make_int_iq(cfg_iq_size=4)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        producer_local_idx = indices[0]

        dut.add_consumer(producer_local_idx, 5)
        dut.add_consumer(producer_local_idx, 10)
        dut.add_consumer(producer_local_idx, 63)  # highest bit
        dut.sim_tick()

        expected = (1 << 5) | (1 << 10) | (1 << 63)
        assert dut.state_entries[producer_local_idx]["consumer_mask"] == expected

    def test_add_consumer_idempotent_same_bit(self):
        """Setting the same bit twice is idempotent (bit already set)."""
        dut = make_int_iq(cfg_iq_size=4)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        producer_local_idx = indices[0]

        dut.add_consumer(producer_local_idx, 3)
        dut.add_consumer(producer_local_idx, 3)  # idempotent
        dut.sim_tick()

        assert dut.state_entries[producer_local_idx]["consumer_mask"] == (1 << 3)

    def test_add_consumer_rdy_when_producer_valid(self):
        """add_consumer.rdy() is True when producer entry is valid."""
        dut = make_int_iq(cfg_iq_size=4)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        producer_local_idx = indices[0]

        assert dut.add_consumer.rdy() is True


class TestFuRealComplete:
    """ADR 0033 §9, §10: fu_real_complete(local_idx) —
    read producer's consumer_mask, broadcast wakeup, deallocate entry.
    """

    def test_fu_real_complete_deallocates_entry(self):
        """fu_real_complete deallocates the producer's IQ entry."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        producer_local_idx = indices[0]

        dut.fu_real_complete(producer_local_idx)
        dut.sim_tick()

        entry = dut.state_entries[producer_local_idx]
        assert entry["valid"] is False
        assert entry["consumer_mask"] == 0
        assert entry["acked_mask"] == 0
        assert entry["last_ack_mask"] == 0

    def test_fu_real_complete_broadcasts_wakeup_mask(self):
        """fu_real_complete broadcasts consumer_mask & ~acked_mask."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        # Producer with unready source (stays in IQ)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        producer_local_idx = indices[0]

        # Set consumer_mask bits via add_consumer
        dut.add_consumer(producer_local_idx, 5)
        dut.add_consumer(producer_local_idx, 10)
        dut.sim_tick()

        # Capture broadcast_wakeup calls
        wakeup_calls = []
        dut.broadcast_wakeup.method = lambda *args: wakeup_calls.append(args[-1])

        dut.fu_real_complete(producer_local_idx)
        dut.sim_tick()

        expected_mask = (1 << 5) | (1 << 10)
        assert len(wakeup_calls) == 1
        assert wakeup_calls[0] == expected_mask

    def test_fu_real_complete_excludes_acked_mask(self):
        """fu_real_complete broadcasts consumer_mask & ~acked_mask."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        producer_local_idx = indices[0]

        dut.add_consumer(producer_local_idx, 5)
        dut.add_consumer(producer_local_idx, 10)
        dut.sim_tick()
        # Manually set acked_mask to exclude bit 5 from broadcast
        dut.state_entries[producer_local_idx]["acked_mask"] = (1 << 5)

        wakeup_calls = []
        dut.broadcast_wakeup.method = lambda *args: wakeup_calls.append(args[-1])

        dut.fu_real_complete(producer_local_idx)
        dut.sim_tick()

        # Only bit 10 should be in the wakeup (bit 5 was acked)
        assert len(wakeup_calls) == 1
        assert wakeup_calls[0] == (1 << 10)


class TestWbWakeup:
    """ADR 0033 §4, §10: wb_wakeup(wakeup_mask) —
    decrement pending_src_count for entries whose global ID bit is set.
    """

    def test_wb_wakeup_decrements_pending_src_count(self):
        """wb_wakeup decrements pending_src_count for matching entries."""
        dut = make_int_iq(cfg_iq_size=8, cfg_cluster_base=0)
        # Consumer at local index 0 → global ID 0
        # Set pending_src_count=2 (waiting for 2 producers)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        consumer_idx = indices[0]
        dut.state_entries[consumer_idx]["pending_src_count"] = 2
        dut.state_entries[consumer_idx]["producer_mask"] = 1 << 0
        dut.state_entries[consumer_idx]["producer_seqnums"] = {0: 1}

        # Wakeup bit 0 (consumer's global ID) — one producer completes
        dut.wb_wakeup(0, 1, 1 << 0)
        dut.sim_tick()

        assert dut.state_entries[consumer_idx]["pending_src_count"] == 1

    def test_wb_wakeup_sets_all_srcs_ready_when_count_reaches_zero(self):
        """When pending_src_count reaches 0, all_srcs_ready becomes True."""
        dut = make_int_iq(cfg_iq_size=8, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        consumer_idx = indices[0]
        dut.state_entries[consumer_idx]["pending_src_count"] = 1
        dut.state_entries[consumer_idx]["all_srcs_ready"] = False
        dut.state_entries[consumer_idx]["producer_mask"] = 1 << 0
        dut.state_entries[consumer_idx]["producer_seqnums"] = {0: 1}

        dut.wb_wakeup(0, 1, 1 << 0)
        dut.sim_tick()

        entry = dut.state_entries[consumer_idx]
        assert entry["pending_src_count"] == 0
        assert entry["all_srcs_ready"] is True

    def test_wb_wakeup_only_affects_matching_entries(self):
        """Entries whose bit is NOT set in wakeup_mask are unaffected."""
        dut = make_int_iq(cfg_iq_size=8, cfg_cluster_base=0)
        # Two consumers: local idx 0 (global 0), local idx 1 (global 1)
        req1 = _make_req(seqnum=1, num_src=1, ready_src=[False])
        req2 = _make_req(seqnum=2, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req1, req2])
        dut.sim_tick()
        c0_idx, c1_idx = indices[0], indices[1]
        dut.state_entries[c0_idx]["pending_src_count"] = 2
        dut.state_entries[c0_idx]["producer_mask"] = 1 << 0
        dut.state_entries[c0_idx]["producer_seqnums"] = {0: 1}
        dut.state_entries[c1_idx]["pending_src_count"] = 2

        # Wakeup only consumer 0
        dut.wb_wakeup(0, 1, 1 << 0)
        dut.sim_tick()

        assert dut.state_entries[c0_idx]["pending_src_count"] == 1  # decremented
        assert dut.state_entries[c1_idx]["pending_src_count"] == 2  # unchanged

    def test_wb_wakeup_no_match_leaves_unchanged(self):
        """Wakeup mask with no matching entries is a no-op."""
        dut = make_int_iq(cfg_iq_size=8, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        consumer_idx = indices[0]
        dut.state_entries[consumer_idx]["pending_src_count"] = 3

        # Wakeup bit 7 (no entry at global ID 7)
        dut.wb_wakeup(0, 1, 1 << 7)
        dut.sim_tick()

        assert dut.state_entries[consumer_idx]["pending_src_count"] == 3


class TestLazySquash:
    """ADR 0033 §15 + ADR 0034: Lazy squash (issue-time SRE dynamic check).

    Squashed entries are NOT eagerly invalidated. They stay in the IQ
    (valid=True) and issue as NOPs. Squash detection is via SRE (Squash
    Range Entry) dynamic check: if the entry's SRE is in SQUASHING state
    and entry.seqnum > sre.boundary, the entry is squashed.

    ADR 0034 removed state_squash_boundary, state_squash_max_seqnum, and
    the sticky per-entry squashed flag from cluster IQs. The SRE state
    machine lives in the IQ parent; clusters receive a read-only shadow
    via set_sre_shadow.
    """

    def test_squashed_unready_entry_stays_in_iq(self):
        """Squashed entry with unready source stays valid (NOT eagerly invalidated).

        Per ADR 0033 §14: squashed entries stay pinned in the IQ until their
        producers complete and wake them up. Eager invalidation would break
        the NACKed-entry-pinning argument.
        """
        dut = make_int_iq(cfg_iq_size=4)
        # Entry with unready source — cannot be selected for issue
        req = _make_req(seqnum=10, tid=0, num_src=1, ready_src=[False])
        req.sre_id = 0  # ADR 0034: assign SRE ID
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        entry_idx = indices[0]
        assert dut.state_entries[entry_idx]["valid"] is True

        # ADR 0034: Set SRE shadow to SQUASHING with boundary=5
        # Entry seqnum=10 > boundary=5 → squashed
        # P7: the shadow carries the per-thread position meta so the
        # issue-time check can derive the entry's allocation position.
        # Identity mapping (position ≡ seqnum): entry seqnum=10 → alloc_no
        # =10, so alloc_count=11 and tail_ptr=11 (large max_entries).
        sre_shadow = [
            {
                "state": 2, "oldest": 5, "youngest": 10, "boundary": 5,
                "counter": 1,
                "boundary_pos": 5, "max_entries": 4096,
                "alloc_count": 11, "tail_ptr": 11,
            },
        ]
        dut.set_sre_shadow(sre_shadow, 0)
        dut.sim_tick()

        # Lazy squash: entry MUST still be valid (not eagerly invalidated)
        assert dut.state_entries[entry_idx]["valid"] is True
        assert dut.state_entries[entry_idx]["inst"] is not None

    def test_sre_shadow_squashing_state_detected(self):
        """SRE shadow SQUASHING state with seqnum > boundary marks entry squashed."""
        dut = make_int_iq(cfg_iq_size=4)
        req = _make_req(seqnum=10, tid=0, num_src=1, ready_src=[True])
        req.sre_id = 0
        dut.iq_dispatch([req])
        dut.sim_tick()

        # Set SRE shadow to SQUASHING
        # P7: position meta (identity mapping, entry seqnum=10 → alloc_no=10).
        sre_shadow = [
            {
                "state": 2, "oldest": 5, "youngest": 10, "boundary": 5,
                "counter": 1,
                "boundary_pos": 5, "max_entries": 4096,
                "alloc_count": 11, "tail_ptr": 11,
            },
        ]
        dut.set_sre_shadow(sre_shadow, 0)
        # Tick to commit shadow to state_sre_shadow
        dut.sim_tick()

        # Entry should still be valid (lazy squash)
        assert dut.state_entries[0]["valid"] is True

    def test_sre_shadow_dispatching_state_not_squashed(self):
        """SRE shadow DISPATCHING state does NOT mark entry as squashed."""
        dut = make_int_iq(cfg_iq_size=4)
        req = _make_req(seqnum=10, tid=0, num_src=1, ready_src=[True])
        req.sre_id = 0
        dut.iq_dispatch([req])
        dut.sim_tick()

        # Set SRE shadow to DISPATCHING (not squashing)
        sre_shadow = [
            {"state": 1, "oldest": 5, "youngest": 10, "boundary": 0, "counter": 1},
        ]
        dut.set_sre_shadow(sre_shadow, 0)
        dut.sim_tick()

        # Entry should still be valid and NOT squashed
        assert dut.state_entries[0]["valid"] is True


class TestLegacyRemoved:
    """ADR 0033 §15: Legacy code is COMPLETELY removed.

    - wb_wake_destreg CalleeIfcCL (replaced by fu_real_complete + wb_wakeup)
    - pending_wakeup_dests buffer (replaced by pending_wakeups + counter-based wakeup)
    - state_depend_graph (replaced by per-entry consumer_mask)
    """

    def test_wb_wake_destreg_attribute_removed(self):
        """wb_wake_destreg CalleeIfcCL no longer exists on IntIQCL."""
        dut = make_int_iq(cfg_iq_size=4)
        assert not hasattr(dut, "wb_wake_destreg")

    def test_pending_wakeup_dests_attribute_removed(self):
        """pending_wakeup_dests buffer no longer exists on IntIQCL."""
        dut = make_int_iq(cfg_iq_size=4)
        assert not hasattr(dut, "pending_wakeup_dests")

    def test_state_depend_graph_attribute_removed(self):
        """state_depend_graph no longer exists on IntIQCL."""
        dut = make_int_iq(cfg_iq_size=4)
        assert not hasattr(dut, "state_depend_graph")


class TestIssuedField:
    """ADR 0033 §9: IQ entry lifecycle — don't dealloc at issue.

    When an entry is selected for issue, it is marked issued=True (NOT
    deallocated). The entry survives to retain consumer_mask for wakeup
    broadcast at fu_real_complete time. The select logic skips entries
    with issued=True. Issued entries do NOT block younger entries in
    age ordering.
    """

    def test_ready_entry_marked_issued_not_deallocated(self):
        """ADR 0033 §9: Ready entry marked issued=True, NOT deallocated at issue."""
        dut = make_int_iq(cfg_iq_size=4)
        req = _make_req(seqnum=1, ready_src=[True, True])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()  # insert + select + add to pending_issues
        dut.sim_tick()  # @update_ff section 1: mark issued=True
        entry_idx = indices[0]

        entry = dut.state_entries[entry_idx]
        assert entry["valid"] is True   # NOT deallocated
        assert entry["issued"] is True  # marked issued

    def test_select_skips_issued_entries(self):
        """Select logic skips entries with issued=True."""
        dut = make_int_iq(cfg_iq_size=4)
        # Entry 0: ready, will be issued
        req1 = _make_req(seqnum=1, ready_src=[True, True])
        # Entry 1: ready, younger (dispatched same cycle, higher index)
        req2 = _make_req(seqnum=2, ready_src=[True, True])
        indices = dut.iq_dispatch([req1, req2])
        dut.sim_tick()  # insert both + select entry 0 (oldest)
        dut.sim_tick()  # mark entry 0 issued=True

        # Entry 0 is issued, entry 1 should be selectable now
        # Capture issue calls
        issue_calls = []
        dut.iq_issue.method = lambda req: issue_calls.append(req)
        dut.sim_tick()  # select entry 1 (entry 0 skipped due to issued=True)

        assert dut.state_entries[indices[0]]["issued"] is True
        assert dut.state_entries[indices[1]]["issued"] is True  # now also issued

    def test_fu_real_complete_clears_issued_field(self):
        """fu_real_complete deallocates issued entry and clears issued field."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, ready_src=[True, True])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()  # insert + select
        dut.sim_tick()  # mark issued=True
        entry_idx = indices[0]
        assert dut.state_entries[entry_idx]["issued"] is True

        dut.fu_real_complete(entry_idx)
        dut.sim_tick()

        entry = dut.state_entries[entry_idx]
        assert entry["valid"] is False
        assert entry["issued"] is False  # cleared on dealloc

    def test_issued_entry_does_not_block_younger_entries(self):
        """Issued entries do NOT participate in age ordering (don't block younger)."""
        dut = make_int_iq(cfg_iq_size=4)
        # Entry 0: ready (oldest)
        req1 = _make_req(seqnum=1, ready_src=[True, True])
        indices = dut.iq_dispatch([req1])
        dut.sim_tick()  # insert + select entry 0
        dut.sim_tick()  # mark entry 0 issued=True
        assert dut.state_entries[indices[0]]["issued"] is True

        # Now dispatch a younger entry
        req2 = _make_req(seqnum=2, ready_src=[True, True])
        new_indices = dut.iq_dispatch([req2])
        dut.sim_tick()  # insert entry 1 + select (entry 0 is issued, should not block)

        # Entry 1 should be selected (entry 0 is issued, doesn't block)
        assert dut.state_entries[new_indices[0]]["valid"] is True
        # After tick, entry 1 should be in pending_issues (selected)
        # Tick again to mark it issued
        dut.sim_tick()
        assert dut.state_entries[new_indices[0]]["issued"] is True


class TestFuEarlyComplete:
    """ADR 0033 §12: fu_early_complete(local_idx) — speculative ack.

    Reads producer's consumer_mask, snapshots last_ack_mask, broadcasts
    decrement to consumers, sets acked_mask bits.
    """

    def test_fu_early_complete_broadcasts_consumer_mask(self):
        """fu_early_complete broadcasts consumer_mask (decrement to consumers)."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        p_idx = indices[0]
        dut.add_consumer(p_idx, 5)
        dut.add_consumer(p_idx, 10)
        dut.sim_tick()

        wakeup_calls = []
        dut.broadcast_wakeup.method = lambda *args: wakeup_calls.append(args[-1])

        dut.fu_early_complete(p_idx)
        dut.sim_tick()

        expected_mask = (1 << 5) | (1 << 10)
        assert len(wakeup_calls) == 1
        assert wakeup_calls[0] == expected_mask

    def test_fu_early_complete_sets_acked_mask(self):
        """fu_early_complete sets acked_mask bits for acked consumers."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        p_idx = indices[0]
        dut.add_consumer(p_idx, 5)
        dut.add_consumer(p_idx, 10)
        dut.sim_tick()

        dut.fu_early_complete(p_idx)
        dut.sim_tick()

        expected_acked = (1 << 5) | (1 << 10)
        assert dut.state_entries[p_idx]["acked_mask"] == expected_acked

    def test_fu_early_complete_snapshots_last_ack_mask(self):
        """fu_early_complete snapshots last_ack_mask = current consumer_mask."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        p_idx = indices[0]
        dut.add_consumer(p_idx, 5)
        dut.add_consumer(p_idx, 10)
        dut.sim_tick()

        dut.fu_early_complete(p_idx)
        dut.sim_tick()

        expected_mask = (1 << 5) | (1 << 10)
        assert dut.state_entries[p_idx]["last_ack_mask"] == expected_mask

    def test_fu_real_complete_after_early_complete_only_broadcasts_unacked(self):
        """After fu_early_complete, fu_real_complete only broadcasts unacked consumers."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        p_idx = indices[0]
        dut.add_consumer(p_idx, 5)
        dut.add_consumer(p_idx, 10)
        dut.sim_tick()

        # Early-complete acks both consumers
        dut.fu_early_complete(p_idx)
        dut.sim_tick()

        # Add a new consumer after early-complete
        dut.add_consumer(p_idx, 15)
        dut.sim_tick()

        # Real-complete should only broadcast the new consumer (bit 15)
        wakeup_calls = []
        dut.broadcast_wakeup.method = lambda *args: wakeup_calls.append(args[-1])

        dut.fu_real_complete(p_idx)
        dut.sim_tick()

        assert len(wakeup_calls) == 1
        assert wakeup_calls[0] == (1 << 15)


class TestFuNack:
    """ADR 0033 §12: fu_nack(local_idx) — undo speculative ack (loads only).

    Reads producer's last_ack_mask (snapshot at ack time), broadcasts
    increment to consumers, clears acked_mask bits.
    """

    def test_fu_nack_broadcasts_last_ack_mask(self):
        """fu_nack broadcasts last_ack_mask (increment to consumers)."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        p_idx = indices[0]
        dut.add_consumer(p_idx, 5)
        dut.add_consumer(p_idx, 10)
        dut.sim_tick()

        # Early-complete first (sets last_ack_mask)
        dut.fu_early_complete(p_idx)
        dut.sim_tick()

        # Capture broadcast_nack calls
        nack_calls = []
        dut.broadcast_nack.method = lambda *args: nack_calls.append(args[-1])

        dut.fu_nack(p_idx)
        dut.sim_tick()

        expected_mask = (1 << 5) | (1 << 10)
        assert len(nack_calls) == 1
        assert nack_calls[0] == expected_mask

    def test_fu_nack_clears_acked_mask(self):
        """fu_nack clears acked_mask bits (undo ack)."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        p_idx = indices[0]
        dut.add_consumer(p_idx, 5)
        dut.add_consumer(p_idx, 10)
        dut.sim_tick()

        dut.fu_early_complete(p_idx)
        dut.sim_tick()
        assert dut.state_entries[p_idx]["acked_mask"] != 0

        dut.fu_nack(p_idx)
        dut.sim_tick()

        assert dut.state_entries[p_idx]["acked_mask"] == 0

    def test_fu_nack_uses_last_ack_mask_not_current(self):
        """fu_nack uses last_ack_mask snapshot, NOT current consumer_mask."""
        dut = make_int_iq(cfg_iq_size=4, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        p_idx = indices[0]
        dut.add_consumer(p_idx, 5)
        dut.add_consumer(p_idx, 10)
        dut.sim_tick()

        # Early-complete (snapshots last_ack_mask = {5, 10})
        dut.fu_early_complete(p_idx)
        dut.sim_tick()

        # Add a new consumer AFTER early-complete
        dut.add_consumer(p_idx, 15)
        dut.sim_tick()

        # NACK should use last_ack_mask ({5, 10}), NOT current mask ({5, 10, 15})
        nack_calls = []
        dut.broadcast_nack.method = lambda *args: nack_calls.append(args[-1])

        dut.fu_nack(p_idx)
        dut.sim_tick()

        expected_mask = (1 << 5) | (1 << 10)  # last_ack_mask, not current
        assert len(nack_calls) == 1
        assert nack_calls[0] == expected_mask


class TestWbNack:
    """ADR 0033 §12: wb_nack(wakeup_mask) — increment pending_src_count.

    Receives NACK broadcast from IQ parent. Increments pending_src_count
    for entries whose global ID bit is set (undo speculative ack).
    """

    def test_wb_nack_increments_pending_src_count(self):
        """wb_nack increments pending_src_count for matching entries."""
        dut = make_int_iq(cfg_iq_size=8, cfg_cluster_base=0)
        req = _make_req(seqnum=1, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req])
        dut.sim_tick()
        consumer_idx = indices[0]
        dut.state_entries[consumer_idx]["pending_src_count"] = 1
        dut.state_entries[consumer_idx]["producer_mask"] = 1 << 0
        dut.state_entries[consumer_idx]["producer_seqnums"] = {0: 1}

        dut.wb_nack(0, 1, 1 << 0)
        dut.sim_tick()

        assert dut.state_entries[consumer_idx]["pending_src_count"] == 2

    def test_wb_nack_only_affects_matching_entries(self):
        """Entries whose bit is NOT set in nack_mask are unaffected."""
        dut = make_int_iq(cfg_iq_size=8, cfg_cluster_base=0)
        req1 = _make_req(seqnum=1, num_src=1, ready_src=[False])
        req2 = _make_req(seqnum=2, num_src=1, ready_src=[False])
        indices = dut.iq_dispatch([req1, req2])
        dut.sim_tick()
        c0_idx, c1_idx = indices[0], indices[1]
        dut.state_entries[c0_idx]["pending_src_count"] = 1
        dut.state_entries[c0_idx]["producer_mask"] = 1 << 0
        dut.state_entries[c0_idx]["producer_seqnums"] = {0: 1}
        dut.state_entries[c1_idx]["pending_src_count"] = 1

        dut.wb_nack(0, 1, 1 << 0)  # only consumer 0
        dut.sim_tick()

        assert dut.state_entries[c0_idx]["pending_src_count"] == 2  # incremented
        assert dut.state_entries[c1_idx]["pending_src_count"] == 1  # unchanged
