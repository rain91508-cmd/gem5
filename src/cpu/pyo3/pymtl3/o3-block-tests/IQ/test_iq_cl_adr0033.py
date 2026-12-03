"""IQCL parent ADR 0033 tests: Global IQ ID routing, broadcast fanout.

These tests verify the IQ parent (iq_cl.py) implements ADR 0033:
- Legacy code REMOVED (wb_wake_destreg, iq_dispatch_default, single-req dispatch)
- cfg_cluster_base set on each cluster (Int=0, Mem=24, Branch=36, Float=44, Vector=56)
- Batched iq_dispatch(reqs: List[IQDispatchReq]) -> List[int] routes by op_class
- fu_real_complete(cluster_id, iq_local_id) routes to producing cluster
- fu_early_complete(cluster_id, iq_local_id) routes to producing cluster
- fu_nack(cluster_id, iq_local_id) routes to producing cluster
- iq_set_dependency(producer_global_id, consumer_global_id) routes to producer's cluster
- broadcast_wakeup fanout: producing cluster → all 5 clusters' wb_wakeup
- broadcast_nack fanout: producing cluster → all 5 clusters' wb_nack
- ic_squash still broadcasts to all clusters
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_iq
from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
from o3.interfaces.inst_snapshot_ifc import InstSnapshot
from o3.interfaces.types import (
    REG_CLASS_INT,
    PhysRegId,
)
from o3.params import O3Params as P

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_req(
    seqnum=42,
    tid=0,
    op_class="IntAluOp",
    num_src=2,
    ready_src=None,
    src_regs=None,
    num_dest=1,
    dest_regs=None,
    is_load=False,
    is_store=False,
):
    """Build IQDispatchReq with mock inst for parent IQ tests.

    op_class must be a real OpClass string (e.g. 'IntAluOp', 'FloatAddOp',
    'CondBranchOp', 'SimdAddOp', 'MemReadOp') so get_cluster_for_opclass
    routes to the correct cluster.
    """
    if ready_src is None:
        ready_src = [True] * num_src
    if src_regs is None:
        src_regs = [
            PhysRegId(reg_class=REG_CLASS_INT, index=i + 1, flat_index=i + 1)
            for i in range(num_src)
        ]
    if dest_regs is None:
        dest_regs = [
            PhysRegId(reg_class=REG_CLASS_INT, index=i + 10, flat_index=i + 10)
            for i in range(num_dest)
        ]
    req = IQDispatchReq(
        num_src_regs=num_src,
        num_dest_regs=num_dest,
        phys_src_reg=src_regs,
        phys_dest_reg=dest_regs,
        ready_src_idx=ready_src,
        is_load=is_load,
        is_store=is_store,
    )
    # A real InstSnapshot, not a duck-typed MockInst bag: the IQ
    # install path reads declared snapshot fields directly (the
    # getattr() normalization removed the defaults that used to
    # mask the bag's missing fields). Unset fields take the
    # snapshot defaults, exactly the values those defaults gave.
    req.inst = InstSnapshot(
        seqnum=seqnum,
        tid=tid,
        op_class=op_class,
        phys_src_reg=src_regs,
        phys_dest_reg=dest_regs,
    )
    return req


# ---------------------------------------------------------------------------
# 1. Legacy code REMOVED
# ---------------------------------------------------------------------------


class TestLegacyRemoved:
    """ADR 0033 §15: legacy code removed from IQ parent."""

    def test_no_wb_wake_destreg_attribute(self):
        """wb_wake_destreg CalleeIfcCL removed from IQ parent."""
        dut = make_iq()
        assert not hasattr(
            dut, "wb_wake_destreg"
        ), "wb_wake_destreg should be removed per ADR 0033 §15"

    def test_no_iq_dispatch_default_attribute(self):
        """iq_dispatch_default CallerIfcCL removed (was for single-req routing)."""
        dut = make_iq()
        assert not hasattr(
            dut, "iq_dispatch_default"
        ), "iq_dispatch_default should be removed (batched dispatch replaces it)"

    def test_no_pending_overflow_attribute(self):
        """pending_overflow buffer removed (batched dispatch handles backpressure)."""
        dut = make_iq()
        assert not hasattr(
            dut, "pending_overflow"
        ), "pending_overflow should be removed (batched dispatch is permissive rdy)"

    def test_no_up_drain_overflow_attribute(self):
        """up_drain_overflow @update_ff block removed."""
        dut = make_iq()
        assert not hasattr(
            dut, "up_drain_overflow"
        ), "up_drain_overflow should be removed"


# ---------------------------------------------------------------------------
# 2. cfg_cluster_base set on each cluster
# ---------------------------------------------------------------------------


class TestClusterBase:
    """ADR 0033 §1: each cluster IQ has cfg_cluster_base set per the global ID table."""

    def test_int_iq_cluster_base_is_0(self):
        """Int cluster base = 0 (global IDs 0..23)."""
        dut = make_iq()
        assert dut.int_iq.cfg_cluster_base == 0

    def test_mem_iq_cluster_base_is_24(self):
        """Mem cluster base = 24 (global IDs 24..35)."""
        dut = make_iq()
        assert dut.mem_iq.cfg_cluster_base == 24

    def test_branch_iq_cluster_base_is_36(self):
        """Branch cluster base = 36 (global IDs 36..43)."""
        dut = make_iq()
        assert dut.branch_iq.cfg_cluster_base == 36

    def test_float_iq_cluster_base_is_44(self):
        """Float cluster base = 44 (global IDs 44..55)."""
        dut = make_iq()
        assert dut.float_iq.cfg_cluster_base == 44

    def test_vector_iq_cluster_base_is_56(self):
        """Vector cluster base = 56 (global IDs 56..63)."""
        dut = make_iq()
        assert dut.vector_iq.cfg_cluster_base == 56


# ---------------------------------------------------------------------------
# 3. Batched iq_dispatch routing
# ---------------------------------------------------------------------------


class TestBatchedDispatch:
    """ADR 0033 §2: parent iq_dispatch(reqs) routes by op_class, returns indices."""

    def test_batched_dispatch_routes_int_op_to_int_iq(self):
        """INT_ALU_RR op routes to int_iq; entry visible in int_iq after tick."""
        dut = make_iq()
        req = _make_req(seqnum=1, op_class="IntAluOp", ready_src=[True, True])
        indices = dut.iq_dispatch([req])

        assert isinstance(indices, list)
        assert len(indices) == 1
        dut.sim_tick()
        assert dut.int_iq.state_entries[indices[0]]["valid"] is True

    def test_batched_dispatch_routes_float_op_to_float_iq(self):
        """FLOAT_ALU op routes to float_iq."""
        dut = make_iq()
        req = _make_req(
            seqnum=1, op_class="FloatAddOp", ready_src=[True, True]
        )
        indices = dut.iq_dispatch([req])

        assert len(indices) == 1
        dut.sim_tick()
        assert dut.float_iq.state_entries[indices[0]]["valid"] is True

    def test_batched_dispatch_routes_branch_op_to_branch_iq(self):
        """COND_BRANCH op routes to branch_iq."""
        dut = make_iq()
        req = _make_req(
            seqnum=1, op_class="CondBranchOp", ready_src=[True, True]
        )
        indices = dut.iq_dispatch([req])

        assert len(indices) == 1
        dut.sim_tick()
        assert dut.branch_iq.state_entries[indices[0]]["valid"] is True

    def test_batched_dispatch_routes_vector_op_to_vector_iq(self):
        """VECTOR_ALU op routes to vector_iq."""
        dut = make_iq()
        req = _make_req(seqnum=1, op_class="SimdAddOp", ready_src=[True, True])
        indices = dut.iq_dispatch([req])

        assert len(indices) == 1
        dut.sim_tick()
        assert dut.vector_iq.state_entries[indices[0]]["valid"] is True

    def test_batched_dispatch_routes_mem_load_to_mem_iq(self):
        """MEM_READ op routes to mem_iq."""
        dut = make_iq()
        req = _make_req(
            seqnum=1,
            op_class="MemReadOp",
            ready_src=[True, True],
            is_load=True,
        )
        indices = dut.iq_dispatch([req])

        assert len(indices) == 1
        dut.sim_tick()
        assert dut.mem_iq.state_entries[indices[0]]["valid"] is True

    def test_batched_dispatch_mixed_ops_returns_indices_per_cluster(self):
        """Mixed batch of int + float reqs returns 2 indices, one in each cluster."""
        dut = make_iq()
        req_int = _make_req(
            seqnum=1, op_class="IntAluOp", ready_src=[True, True]
        )
        req_float = _make_req(
            seqnum=2, op_class="FloatAddOp", ready_src=[True, True]
        )
        indices = dut.iq_dispatch([req_int, req_float])

        assert len(indices) == 2
        dut.sim_tick()
        assert dut.int_iq.state_entries[indices[0]]["valid"] is True
        assert dut.float_iq.state_entries[indices[1]]["valid"] is True

    def test_batched_dispatch_multiple_int_reqs_one_cluster_call(self):
        """Two int reqs in same batch both go to int_iq; returns 2 distinct indices."""
        dut = make_iq()
        req1 = _make_req(seqnum=1, op_class="IntAluOp", ready_src=[True, True])
        req2 = _make_req(
            seqnum=2, op_class="IntMultOp", ready_src=[True, True]
        )
        indices = dut.iq_dispatch([req1, req2])

        assert len(indices) == 2
        assert indices[0] != indices[1]
        dut.sim_tick()
        assert dut.int_iq.state_entries[indices[0]]["valid"] is True
        assert dut.int_iq.state_entries[indices[1]]["valid"] is True

    def test_batched_dispatch_empty_list_returns_empty(self):
        """Empty batch returns empty list."""
        dut = make_iq()
        indices = dut.iq_dispatch([])
        assert isinstance(indices, list)
        assert len(indices) == 0


# ---------------------------------------------------------------------------
# 4. fu_real_complete routing
# ---------------------------------------------------------------------------


class TestFuRealCompleteRouting:
    """ADR 0033 §10: parent fu_real_complete(cluster_id, iq_local_id) routes
    to producing cluster's fu_real_complete(iq_local_id).
    """

    def test_fu_real_complete_routes_to_int_cluster(self):
        """fu_real_complete(Cluster_Int, 0) calls int_iq.fu_real_complete(0)."""
        dut = make_iq()
        # Dispatch a producer with unready src so it stays in IQ
        req = _make_req(
            seqnum=1, op_class="IntAluOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        # Fire fu_real_complete on cluster 0 (Int), local_idx 0
        dut.fu_real_complete(P.Cluster_Int, 0)
        dut.sim_tick()
        # Producer entry should be deallocated
        assert dut.int_iq.state_entries[0]["valid"] is False

    def test_fu_real_complete_routes_to_float_cluster(self):
        """fu_real_complete(Cluster_Float, 0) calls float_iq.fu_real_complete(0)."""
        dut = make_iq()
        req = _make_req(
            seqnum=1, op_class="FloatAddOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        dut.fu_real_complete(P.Cluster_Float, 0)
        dut.sim_tick()
        assert dut.float_iq.state_entries[0]["valid"] is False

    def test_fu_real_complete_routes_to_mem_cluster(self):
        """fu_real_complete(Cluster_Mem, 0) calls mem_iq.fu_real_complete(0)."""
        dut = make_iq()
        req = _make_req(
            seqnum=1,
            op_class="MemReadOp",
            num_src=1,
            ready_src=[False],
            is_load=True,
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        dut.fu_real_complete(P.Cluster_Mem, 0)
        dut.sim_tick()
        assert dut.mem_iq.state_entries[0]["valid"] is False

    def test_fu_real_complete_routes_to_branch_cluster(self):
        """fu_real_complete(Cluster_Branch, 0) calls branch_iq.fu_real_complete(0)."""
        dut = make_iq()
        req = _make_req(
            seqnum=1, op_class="CondBranchOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        dut.fu_real_complete(P.Cluster_Branch, 0)
        dut.sim_tick()
        assert dut.branch_iq.state_entries[0]["valid"] is False

    def test_fu_real_complete_routes_to_vector_cluster(self):
        """fu_real_complete(Cluster_Vector, 0) calls vector_iq.fu_real_complete(0)."""
        dut = make_iq()
        req = _make_req(
            seqnum=1, op_class="SimdAddOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        dut.fu_real_complete(P.Cluster_Vector, 0)
        dut.sim_tick()
        assert dut.vector_iq.state_entries[0]["valid"] is False


# ---------------------------------------------------------------------------
# 5. fu_early_complete + fu_nack routing
# ---------------------------------------------------------------------------


class TestFuEarlyCompleteNackRouting:
    """ADR 0033 §12: parent routes fu_early_complete and fu_nack to producing cluster."""

    def test_fu_early_complete_routes_to_int_cluster(self):
        """fu_early_complete(Cluster_Int, 0) sets acked_mask on int_iq entry 0."""
        dut = make_iq()
        req = _make_req(
            seqnum=1, op_class="IntAluOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        # Add a consumer so the early-complete has someone to ack
        dut.int_iq.add_consumer(0, 5)
        dut.sim_tick()
        dut.fu_early_complete(P.Cluster_Int, 0)
        dut.sim_tick()
        # acked_mask should have bit 5 set
        assert dut.int_iq.state_entries[0]["acked_mask"] == (1 << 5)

    def test_fu_nack_routes_to_int_cluster(self):
        """fu_nack(Cluster_Int, 0) clears acked_mask on int_iq entry 0."""
        dut = make_iq()
        req = _make_req(
            seqnum=1, op_class="IntAluOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        dut.int_iq.add_consumer(0, 5)
        dut.sim_tick()
        # Early-complete first (sets acked_mask + last_ack_mask)
        dut.fu_early_complete(P.Cluster_Int, 0)
        dut.sim_tick()
        assert dut.int_iq.state_entries[0]["acked_mask"] == (1 << 5)
        # Then nack (clears acked_mask)
        dut.fu_nack(P.Cluster_Int, 0)
        dut.sim_tick()
        assert dut.int_iq.state_entries[0]["acked_mask"] == 0

    def test_fu_early_complete_routes_to_mem_cluster(self):
        """fu_early_complete(Cluster_Mem, 0) sets acked_mask on mem_iq entry 0."""
        dut = make_iq()
        req = _make_req(
            seqnum=1,
            op_class="MemReadOp",
            num_src=1,
            ready_src=[False],
            is_load=True,
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        dut.mem_iq.add_consumer(0, 7)
        dut.sim_tick()
        dut.fu_early_complete(P.Cluster_Mem, 0)
        dut.sim_tick()
        assert dut.mem_iq.state_entries[0]["acked_mask"] == (1 << 7)


# ---------------------------------------------------------------------------
# 6. iq_set_dependency routing (add_consumer)
# ---------------------------------------------------------------------------


class TestIqSetDependency:
    """ADR 0033 §3, §11: parent iq_set_dependency(producer_global_id,
    consumer_global_id) routes to producer's cluster and sets bit in
    producer's consumer_mask.

    Global ID ranges (ADR 0033 §1):
      Int    0..23   (cluster_base=0)
      Mem    24..35  (cluster_base=24)
      Branch 36..43  (cluster_base=36)
      Float  44..55  (cluster_base=44)
      Vector 56..63  (cluster_base=56)
    """

    def test_iq_set_dependency_routes_to_int_cluster(self):
        """producer_global_id=5 (Int, local=5) + consumer_global_id=30 →
        int_iq entry 5's consumer_mask has bit 30 set."""
        dut = make_iq()
        # Allocate producer at int_iq local idx 5
        # Fill 0..4 first, then producer at 5
        for i in range(5):
            r = _make_req(
                seqnum=i + 1, op_class="IntAluOp", num_src=1, ready_src=[False]
            )
            dut.iq_dispatch([r])
            dut.sim_tick()
        req = _make_req(
            seqnum=10, op_class="IntAluOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        # Producer is at int_iq local idx 5; global id = 0 + 5 = 5
        dut.iq_set_dependency(producer_global_id=5, consumer_global_id=30)
        dut.sim_tick()
        assert dut.int_iq.state_entries[5]["consumer_mask"] == (1 << 30)

    def test_iq_set_dependency_routes_to_mem_cluster(self):
        """producer_global_id=30 (Mem, local=6) + consumer_global_id=10 →
        mem_iq entry 6's consumer_mask has bit 10 set."""
        dut = make_iq()
        # Allocate producer at mem_iq local idx 6 (global id 24+6=30)
        for i in range(6):
            r = _make_req(
                seqnum=i + 1,
                op_class="MemReadOp",
                num_src=1,
                ready_src=[False],
                is_load=True,
            )
            dut.iq_dispatch([r])
            dut.sim_tick()
        req = _make_req(
            seqnum=10,
            op_class="MemReadOp",
            num_src=1,
            ready_src=[False],
            is_load=True,
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        # Producer at mem_iq local idx 6; global id = 24 + 6 = 30
        dut.iq_set_dependency(producer_global_id=30, consumer_global_id=10)
        dut.sim_tick()
        assert dut.mem_iq.state_entries[6]["consumer_mask"] == (1 << 10)

    def test_iq_set_dependency_routes_to_float_cluster(self):
        """producer_global_id=50 (Float, local=6) + consumer_global_id=0 →
        float_iq entry 6's consumer_mask has bit 0 set."""
        dut = make_iq()
        # Allocate producer at float_iq local idx 6 (global id 44+6=50)
        for i in range(6):
            r = _make_req(
                seqnum=i + 1,
                op_class="FloatAddOp",
                num_src=1,
                ready_src=[False],
            )
            dut.iq_dispatch([r])
            dut.sim_tick()
        req = _make_req(
            seqnum=10, op_class="FloatAddOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([req])
        dut.sim_tick()
        dut.iq_set_dependency(producer_global_id=50, consumer_global_id=0)
        dut.sim_tick()
        assert dut.float_iq.state_entries[6]["consumer_mask"] == (1 << 0)


# ---------------------------------------------------------------------------
# 7. broadcast_wakeup fanout
# ---------------------------------------------------------------------------


class TestBroadcastWakeupFanout:
    """ADR 0033 §10: when a cluster fires broadcast_wakeup(mask), the mask
    is fanned out to ALL 5 clusters' wb_wakeup (including the producing
    cluster itself, since each cluster checks its own entries' bits).
    """

    def test_int_iq_fu_real_complete_broadcasts_to_all_clusters(self):
        """When int_iq producer with a MemIQ consumer completes:
        - int_iq fires broadcast_wakeup
        - mem_iq's consumer entry should have pending_src_count decremented.
        """
        dut = make_iq()
        # Producer in int_iq at local idx 0 (global id 0), unready src, stays in IQ
        p_req = _make_req(
            seqnum=1, op_class="IntAluOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([p_req])
        dut.sim_tick()
        # Consumer in mem_iq at local idx 0 (global id 24), depends on producer 0
        # Use num_src=1, ready_src=[False] to give it pending_src_count=1
        c_req = _make_req(
            seqnum=2,
            op_class="MemReadOp",
            num_src=1,
            ready_src=[False],
            is_load=True,
        )
        dut.iq_dispatch([c_req])
        dut.sim_tick()
        # Set dependency: producer global=0, consumer global=24
        dut.iq_set_dependency(producer_global_id=0, consumer_global_id=24)
        dut.sim_tick()
        # Verify consumer_mask set on int_iq producer
        assert dut.int_iq.state_entries[0]["consumer_mask"] == (1 << 24)
        # Verify consumer's pending_src_count = 1 (will be set at dispatch
        # time by Dispatch; we manually set it for this test since Dispatch
        # is not in the loop)
        # Note: pending_src_count is initialized by the IQ itself when
        # src_ready[i]=False — but the IQ only counts UNREADY sources that
        # have producers in the scoreboard. For this test, we manually set
        # pending_src_count=1 to simulate Dispatch having computed it.
        dut.mem_iq.state_entries[0]["pending_src_count"] = 1
        # Fire fu_real_complete on producer (int_iq, local 0)
        dut.fu_real_complete(P.Cluster_Int, 0)
        # Tick to allow broadcast_wakeup → wb_wakeup fanout
        dut.sim_tick()
        # Consumer's pending_src_count should be decremented to 0
        # The fu_real_complete on int_iq at tick N reads consumer_mask,
        # buffers (mask, 0) in pending_fu_real_completes.
        # @update_once fires broadcast_wakeup(mask) → parent aggregator
        # buffers into pending_broadcasts.
        # @update_ff (next tick) applies the dealloc on int_iq.
        # The parent's @update_once fanout calls mem_iq.wb_wakeup(mask).
        # mem_iq's @update_ff (next tick) decrements pending_src_count.
        # So we need an extra tick to see the decrement.
        dut.sim_tick()
        assert dut.mem_iq.state_entries[0]["pending_src_count"] == 0
        # Producer entry should be deallocated
        assert dut.int_iq.state_entries[0]["valid"] is False

    def test_broadcast_wakeup_fanout_calls_all_5_clusters(self):
        """Verify that broadcast_wakeup fans out to all 5 clusters' wb_wakeup
        by tracking wb_wakeup calls via instrumentation.
        """
        dut = make_iq()
        # Track wb_wakeup calls on each cluster. R26 (2026-08-11): the parent
        # now fans out through parent-level CallerIfcCL pass-throughs
        # (wb_wakeup_fanout[ci] //= cluster.wb_wakeup), so instrument the
        # CALLER side. NonBlockingIfc.__call__ resolves .method at call time,
        # so replacing the CallerIfcCL's .method intercepts the fanout.
        # Index maps cluster_id enum: 0=Int, 1=Float, 2=Branch, 3=Vector,
        # 4=Mem (P.Cluster_Int=0 ... P.Cluster_Mem=4).
        calls = {"int": [], "float": [], "branch": [], "vector": [], "mem": []}
        dut.wb_wakeup_fanout[0].method = lambda *args: calls["int"].append(
            args[-1]
        )
        dut.wb_wakeup_fanout[1].method = lambda *args: calls["float"].append(
            args[-1]
        )
        dut.wb_wakeup_fanout[2].method = lambda *args: calls["branch"].append(
            args[-1]
        )
        dut.wb_wakeup_fanout[3].method = lambda *args: calls["vector"].append(
            args[-1]
        )
        dut.wb_wakeup_fanout[4].method = lambda *args: calls["mem"].append(
            args[-1]
        )
        # Allocate a producer in int_iq at local 0 with unready src
        p_req = _make_req(
            seqnum=1, op_class="IntAluOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([p_req])
        dut.sim_tick()
        # Manually set consumer_mask to a known value (bit 30 set)
        dut.int_iq.state_entries[0]["consumer_mask"] = 1 << 30
        # Fire fu_real_complete
        dut.fu_real_complete(P.Cluster_Int, 0)
        dut.sim_tick()
        dut.sim_tick()  # extra tick for fanout
        # All 5 clusters should have received the wakeup mask
        expected_mask = 1 << 30
        assert calls["int"] == [expected_mask], f"int: {calls['int']}"
        assert calls["float"] == [expected_mask], f"float: {calls['float']}"
        assert calls["branch"] == [expected_mask], f"branch: {calls['branch']}"
        assert calls["vector"] == [expected_mask], f"vector: {calls['vector']}"
        assert calls["mem"] == [expected_mask], f"mem: {calls['mem']}"


# ---------------------------------------------------------------------------
# 8. broadcast_nack fanout
# ---------------------------------------------------------------------------


class TestBroadcastNackFanout:
    """ADR 0033 §12: when a cluster fires broadcast_nack(mask), the mask
    is fanned out to ALL 5 clusters' wb_nack.
    """

    def test_broadcast_nack_fanout_calls_all_5_clusters(self):
        """Verify broadcast_nack fans out to all 5 clusters' wb_nack."""
        dut = make_iq()
        # R26 (2026-08-11): instrument the parent-side CallerIfcCL fanout
        # (wb_nack_fanout[ci] //= cluster.wb_nack) instead of the cluster's
        # CalleeIfcCL.method (the //= net bypasses a post-elaboration
        # replacement of the callee port). Index: 0=Int,1=Float,2=Branch,
        # 3=Vector,4=Mem.
        calls = {"int": [], "float": [], "branch": [], "vector": [], "mem": []}
        dut.wb_nack_fanout[0].method = lambda *args: calls["int"].append(
            args[-1]
        )
        dut.wb_nack_fanout[1].method = lambda *args: calls["float"].append(
            args[-1]
        )
        dut.wb_nack_fanout[2].method = lambda *args: calls["branch"].append(
            args[-1]
        )
        dut.wb_nack_fanout[3].method = lambda *args: calls["vector"].append(
            args[-1]
        )
        dut.wb_nack_fanout[4].method = lambda *args: calls["mem"].append(
            args[-1]
        )
        # Allocate producer in int_iq at local 0
        p_req = _make_req(
            seqnum=1, op_class="IntAluOp", num_src=1, ready_src=[False]
        )
        dut.iq_dispatch([p_req])
        dut.sim_tick()
        # Manually set consumer_mask and last_ack_mask
        dut.int_iq.state_entries[0]["consumer_mask"] = 1 << 30
        dut.int_iq.state_entries[0]["last_ack_mask"] = 1 << 30
        # Early-complete first (snapshot last_ack_mask, set acked_mask)
        dut.fu_early_complete(P.Cluster_Int, 0)
        dut.sim_tick()
        dut.sim_tick()  # fanout
        # Now fire nack — should use last_ack_mask
        dut.fu_nack(P.Cluster_Int, 0)
        dut.sim_tick()
        dut.sim_tick()  # fanout
        # All 5 clusters should have received the nack mask = last_ack_mask
        expected_mask = 1 << 30
        # int cluster should have at least 1 nack call
        assert (
            calls["int"].count(expected_mask) >= 1
        ), f"int calls: {calls['int']}"
        assert (
            calls["float"].count(expected_mask) >= 1
        ), f"float calls: {calls['float']}"
        assert (
            calls["branch"].count(expected_mask) >= 1
        ), f"branch calls: {calls['branch']}"
        assert (
            calls["vector"].count(expected_mask) >= 1
        ), f"vector calls: {calls['vector']}"
        assert (
            calls["mem"].count(expected_mask) >= 1
        ), f"mem calls: {calls['mem']}"


# ---------------------------------------------------------------------------
# 9. ic_squash still broadcasts to all clusters
# ---------------------------------------------------------------------------


class TestIcSquashBroadcast:
    """ic_squash still broadcasts to all 5 clusters (unchanged from ADR 0028)."""

    def test_ic_squash_broadcasts_to_all_clusters(self):
        """Parent ic_squash(seqnum, tid) calls all 5 clusters' ic_squash."""
        dut = make_iq()
        # R26 (2026-08-11): instrument the parent-side CallerIfcCL fanout
        # (ic_squash_fanout[ci] //= cluster.ic_squash) instead of the
        # cluster's CalleeIfcCL.method. Index: 0=Int,1=Float,2=Branch,
        # 3=Vector,4=Mem.
        calls = {"int": [], "float": [], "branch": [], "vector": [], "mem": []}
        dut.ic_squash_fanout[0].method = lambda sn, tid: calls["int"].append(
            (sn, tid)
        )
        dut.ic_squash_fanout[1].method = lambda sn, tid: calls["float"].append(
            (sn, tid)
        )
        dut.ic_squash_fanout[2].method = lambda sn, tid: calls[
            "branch"
        ].append((sn, tid))
        dut.ic_squash_fanout[3].method = lambda sn, tid: calls[
            "vector"
        ].append((sn, tid))
        dut.ic_squash_fanout[4].method = lambda sn, tid: calls["mem"].append(
            (sn, tid)
        )
        dut.ic_squash(seqnum=99, tid=0)
        assert calls["int"] == [(99, 0)]
        assert calls["float"] == [(99, 0)]
        assert calls["branch"] == [(99, 0)]
        assert calls["vector"] == [(99, 0)]
        assert calls["mem"] == [(99, 0)]


# ---------------------------------------------------------------------------
# 10. iq_issue output ports still exported
# ---------------------------------------------------------------------------


class TestIqIssuePortsExported:
    """All 5 cluster iq_issue CallerIfcCL ports still exported on parent."""

    def test_iq_issue_int_port_exists(self):
        dut = make_iq()
        assert hasattr(dut, "iq_issue_int")

    def test_iq_issue_float_port_exists(self):
        dut = make_iq()
        assert hasattr(dut, "iq_issue_float")

    def test_iq_issue_branch_port_exists(self):
        dut = make_iq()
        assert hasattr(dut, "iq_issue_branch")

    def test_iq_issue_vector_port_exists(self):
        dut = make_iq()
        assert hasattr(dut, "iq_issue_vector")

    def test_iq_issue_mem_port_exists(self):
        dut = make_iq()
        assert hasattr(dut, "iq_issue_mem")
