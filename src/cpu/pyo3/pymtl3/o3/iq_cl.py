"""IQCL — Issue Queue parent (ADR 0033: Global IQ ID + consumer_mask).

Composes 5 per-cluster IQ sub-components:
  IntIQCL, FloatIQCL, BranchIQCL, VectorIQCL, MemIQCL.

ADR 0033 changes (supersedes ADR 0028):
- wb_wake_destreg REMOVED → replaced by fu_real_complete + broadcast_wakeup fanout
- iq_dispatch_default REMOVED → batched iq_dispatch(reqs) routes by op_class
- pending_overflow / up_drain_overflow REMOVED → batched dispatch handles backpressure
- New CalleeIfcCL inputs:
  - iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]   (batched, G5 pattern)
  - fu_real_complete(cluster_id, iq_local_id)              (FU/LSQ → IQ deallocate)
  - fu_early_complete(cluster_id, iq_local_id)             (speculative ack)
  - fu_nack(cluster_id, iq_local_id)                       (undo speculative ack)
  - iq_set_dependency(producer_global_id, consumer_global_id)  (Dispatch → IQ)
- Internal fanout: each cluster's broadcast_wakeup (CallerIfcCL) is wired to
  parent _wb_wakeup_agg (CalleeIfcCL); @update_once fans out to all 5 clusters'
  wb_wakeup. Same pattern for broadcast_nack → wb_nack.
- cfg_cluster_base set on each cluster per ADR 0033 §1:
  Int=0, Mem=24, Branch=36, Float=44, Vector=56
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .branch_iq_cl import BranchIQCL
from .float_iq_cl import FloatIQCL
from .int_iq_cl import IntIQCL
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .mem_iq_cl import MemIQCL
from .params import O3Params as P
from .vector_iq_cl import VectorIQCL

# ADR 0033 §1: cluster bases are sourced from O3Params.Cluster_Base_*
# (single source of truth, shared with dispatch_cl.py).


class IQCL(Component):
    """Issue Queue parent — composes 5 per-cluster IQs (ADR 0033)."""

    def construct(
        s,
        cfg_iq_size_int=P.IQSize_Int,
        cfg_iq_size_float=P.IQSize_Float,
        cfg_iq_size_branch=P.IQSize_Branch,
        cfg_iq_size_vector=P.IQSize_Vector,
        cfg_iq_size_mem=P.IQSize_Mem,
        cfg_max_threads=P.MaxThreads,
        cfg_num_sres=4,
    ):
        s.cfg_max_threads = cfg_max_threads
        s.cfg_iq_size_int = cfg_iq_size_int
        s.cfg_iq_size_float = cfg_iq_size_float
        s.cfg_iq_size_branch = cfg_iq_size_branch
        s.cfg_iq_size_vector = cfg_iq_size_vector
        s.cfg_iq_size_mem = cfg_iq_size_mem
        s.cfg_num_sres = cfg_num_sres

        # -------------------------------------------------------------------
        # ADR 0034: SRE (Squash Range Entry) state — per-thread list of SRE
        # dicts maintained in the IQ parent. Each SRE tracks one speculation
        # epoch. The parent distributes a read-only shadow {state, boundary}
        # to each cluster IQ for the dynamic issue-time squash check.
        #
        # SRE fields: state(0=IDLE,1=DISPATCHING,2=SQUASHING), oldest,
        # youngest, boundary(0=INVALID), counter(entries still in all clusters)
        # -------------------------------------------------------------------
        def _make_sre():
            return {
                "state": 0,  # 0=IDLE, 1=DISPATCHING, 2=SQUASHING
                "oldest": 0,  # seqnum of first instruction dispatched
                "youngest": 0,  # seqnum of last instruction dispatched
                "boundary": 0,  # squash boundary; 0 = INVALID (not squashing)
                "counter": 0,  # entries from this SRE still in all clusters
            }

        s._make_sre = _make_sre

        # cl_check: const_func — per-thread SRE list
        def _make_sre_list():
            result = [None] * s.cfg_max_threads
            for t in range(s.cfg_max_threads):
                row = [None] * s.cfg_num_sres
                for sid in range(s.cfg_num_sres):
                    row[sid] = _make_sre()
                result[t] = row
            return result

        s.state_sre_list = _make_sre_list()
        s.state_dispatching_sre_id = [-1] * s.cfg_max_threads
        # Pending buffers (Layer 1 writes, @update_ff applies, @update_once
        # reads pending_squash_updates for same-cycle shadow computation).
        s.pending_squash_updates = []  # list of (tid, seqnum)
        s.pending_sre_increments = []  # list of (tid, sre_id, seqnum)
        s.pending_sre_decrements = []  # list of (tid, sre_id)
        s.pending_sre_allocations = []  # list of (tid, sre_id, seqnum)

        # -------------------------------------------------------------------
        # 5 cluster IQ sub-components with cfg_cluster_base (ADR 0033 §1)
        # -------------------------------------------------------------------
        s.int_iq = IntIQCL(  # cl_check: allow=R30
            cfg_iq_size=cfg_iq_size_int,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Int,
            cfg_cluster_base=P.Cluster_Base_Int,
        )
        s.float_iq = FloatIQCL(
            cfg_iq_size=cfg_iq_size_float,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Float,
            cfg_cluster_base=P.Cluster_Base_Float,
        )
        s.branch_iq = BranchIQCL(
            cfg_iq_size=cfg_iq_size_branch,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Branch,
            cfg_cluster_base=P.Cluster_Base_Branch,
        )
        s.vector_iq = VectorIQCL(
            cfg_iq_size=cfg_iq_size_vector,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Vector,
            cfg_cluster_base=P.Cluster_Base_Vector,
        )
        s.mem_iq = MemIQCL(  # cl_check: allow=R30
            cfg_iq_size=cfg_iq_size_mem,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Mem,
            cfg_cluster_base=P.Cluster_Base_Mem,
        )

        # -------------------------------------------------------------------
        # Routing helpers
        # -------------------------------------------------------------------
        # cl_check: const_func
        def _get_cluster_iq(cluster_id):
            if cluster_id == P.Cluster_Float:
                return s.float_iq
            elif cluster_id == P.Cluster_Branch:
                return s.branch_iq
            elif cluster_id == P.Cluster_Vector:
                return s.vector_iq
            elif cluster_id == P.Cluster_Mem:
                return s.mem_iq
            else:
                return s.int_iq

        # cl_check: const_func
        def _resolve_producer_cluster(global_id):
            """ADR 0033 §1: resolve producer_global_id to (cluster_iq, local_idx).

            Global ID ranges:
              Int    0..23   (base 0)
              Mem    24..35  (base 24)
              Branch 36..43  (base 36)
              Float  44..55  (base 44)
              Vector 56..63  (base 56)
            """
            if P.Cluster_Base_Int <= global_id < P.Cluster_Base_Mem:
                return s.int_iq, global_id - P.Cluster_Base_Int
            elif P.Cluster_Base_Mem <= global_id < P.Cluster_Base_Branch:
                return s.mem_iq, global_id - P.Cluster_Base_Mem
            elif P.Cluster_Base_Branch <= global_id < P.Cluster_Base_Float:
                return s.branch_iq, global_id - P.Cluster_Base_Branch
            elif P.Cluster_Base_Float <= global_id < P.Cluster_Base_Vector:
                return s.float_iq, global_id - P.Cluster_Base_Float
            elif P.Cluster_Base_Vector <= global_id < 64:
                return s.vector_iq, global_id - P.Cluster_Base_Vector
            else:
                return None, -1  # out of range

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL (ADR 0033 §2 — batched)
        # Signature: iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]
        #
        # Groups reqs by target cluster (via op_class → cluster_id), issues
        # one batched call per non-empty cluster, concatenates results in
        # original req order. Returns one local index per req (STA index for
        # stores). Caller (Dispatch) computes global_id = cluster_base + idx.
        # -------------------------------------------------------------------
        def _dispatch_method(reqs):
            # Group req indices by target cluster_id.
            # HW-friendly bucketing (CL_MODELING_CHECKLIST R24 + "Iteration
            # order is intentional"): replaces a Python dict with two
            # parallel ordered lists + a small-CAM membership scan. The
            # distinct-cluster list is in deterministic first-seen order,
            # which matches Python 3.7+ dict insertion order, so behavior
            # is identical to the prior dict-based version. (The results
            # array is indexed by orig_idx, so cluster iteration order
            # does not affect the output regardless.)
            distinct_clusters = []  # first-seen cluster_ids (CAM keys)
            buckets = []  # parallel: list of (orig_idx, req) per cluster
            for orig_idx in range(len(reqs)):
                req = reqs[orig_idx]
                op_class = req.inst.op_class if req.inst else ""
                cluster_id = P.get_cluster_for_opclass(op_class)
                # Small-CAM lookup (NumClusters is tiny, ≤5).
                b_idx = -1
                for k in range(len(distinct_clusters)):
                    if distinct_clusters[k] == cluster_id:
                        b_idx = k
                        break
                if b_idx >= 0:
                    buckets[b_idx].append((orig_idx, req))
                else:
                    distinct_clusters.append(cluster_id)
                    buckets.append([(orig_idx, req)])

            # Result array, one local index per req (default -1 = not allocated)
            results = [-1] * len(reqs)

            # ADR 0034: SRE ID assignment — tag each req with the current
            # DISPATCHING SRE ID for its thread. If no DISPATCHING SRE exists,
            # allocate an IDLE one (buffered to pending_sre_allocations, applied
            # in @update_ff). If no IDLE SRE available, sre_id=-1 (SRE tracking
            # inactive for this entry — old boundary mechanism still protects).
            # work_dispatching_sre_id is a per-thread working copy that tracks
            # same-cycle allocations (not yet committed to state).
            work_dispatching_sre_id = list(s.state_dispatching_sre_id)
            for orig_idx in range(len(reqs)):
                req = reqs[orig_idx]
                if req.inst is None:
                    req.sre_id = -1
                    continue
                tid = req.inst.tid if hasattr(req.inst, "tid") else 0
                if not (0 <= tid < s.cfg_max_threads):
                    req.sre_id = -1
                    continue
                sre_id = work_dispatching_sre_id[tid]
                if sre_id < 0:
                    # No DISPATCHING SRE — scan for an IDLE one
                    for sid in range(s.cfg_num_sres):
                        if s.state_sre_list[tid][sid]["state"] == 0:
                            sre_id = sid
                            work_dispatching_sre_id[tid] = sid
                            s.pending_sre_allocations.append(
                                (tid, sid, req.inst.seqnum)
                            )
                            break
                if sre_id < 0:
                    # No IDLE SRE available — SRE tracking inactive
                    req.sre_id = -1
                    continue
                req.sre_id = sre_id
                # Buffer counter increment + youngest update (applied @update_ff)
                s.pending_sre_increments.append((tid, sre_id, req.inst.seqnum))

            # One batched iq_dispatch call per non-empty cluster, in
            # deterministic first-seen order.
            for b_idx in range(len(distinct_clusters)):
                cluster_id = distinct_clusters[b_idx]
                items = buckets[b_idx]
                cluster_reqs = [req for _orig, req in items]
                target_iq = _get_cluster_iq(cluster_id)
                cluster_indices = target_iq.iq_dispatch(cluster_reqs)
                # Place returned indices back in original-order results array
                for i in range(len(cluster_indices)):
                    orig_idx = items[i][0]
                    results[orig_idx] = cluster_indices[i]
            return results

        def _dispatch_rdy():
            # ADR 0033 §2: rdy if at least one cluster has space.
            # Dispatch checks returned index count for partial fulfillment.
            return (
                s.int_iq.iq_dispatch.rdy()
                or s.float_iq.iq_dispatch.rdy()
                or s.branch_iq.iq_dispatch.rdy()
                or s.vector_iq.iq_dispatch.rdy()
                or s.mem_iq.iq_dispatch.rdy()
            )

        s.iq_dispatch = CalleeIfcCL(
            method=_dispatch_method,
            rdy=_dispatch_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fu_real_complete CalleeIfcCL (ADR 0033 §10)
        # Signature: fu_real_complete(cluster_id, iq_local_id) -> None
        # Routes to producing cluster's fu_real_complete(iq_local_id).
        #
        # ADR 0033 §9 (Q12/Q13): TWO CalleeIfcCLs are exposed because
        # pymtl3 //= is one-to-one and BOTH FUPool AND LSQ must call this:
        #   - s.fu_real_complete          ← wired to FUPool (non-LDA uops)
        #   - s.fu_real_complete_from_lsq ← wired to LSQ (LDA uops only)
        # Both route to the same internal _fu_real_complete_method; the
        # split is purely a wiring convenience for the one-to-one //= limit.
        # -------------------------------------------------------------------
        def _fu_real_complete_method(cluster_id, iq_local_id):
            if os.environ.get("BGE_DEBUG"):
                print(
                    f"[IQP_RTC] cluster={cluster_id} iq_local_id={iq_local_id}",
                    flush=True,
                )
            target_iq = _get_cluster_iq(cluster_id)
            target_iq.fu_real_complete(iq_local_id)

        def _fu_real_complete_rdy():
            return True

        s.fu_real_complete = CalleeIfcCL(
            method=_fu_real_complete_method,
            rdy=_fu_real_complete_rdy,
        )

        # ADR 0033 §9 Q13: second CalleeIfcCL for LSQ-owned LDA completion.
        # Same routing logic as above; the split is for //= one-to-one wiring.
        s.fu_real_complete_from_lsq = CalleeIfcCL(
            method=_fu_real_complete_method,
            rdy=_fu_real_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fu_early_complete CalleeIfcCL (ADR 0033 §12)
        # Signature: fu_early_complete(cluster_id, iq_local_id) -> None
        # Routes to producing cluster's fu_early_complete(iq_local_id).
        #
        # ADR 0033 §12 (mirrors §9 Q12/Q13 fu_real_complete split): TWO
        # CalleeIfcCLs are exposed because pymtl3 //= is one-to-one and
        # BOTH FUPool AND LSQ must call this:
        #   - s.fu_early_complete          ← wired to FUPool (non-LDA uops)
        #   - s.fu_early_complete_from_lsq ← wired to LSQ (LDA uops only)
        # Both route to the same internal _fu_early_complete_method; the
        # split is purely a wiring convenience for the one-to-one //= limit.
        # -------------------------------------------------------------------
        def _fu_early_complete_method(cluster_id, iq_local_id):
            if os.environ.get("BGE_DEBUG"):
                print(
                    f"[IQP_EAC] cluster={cluster_id} iq_local_id={iq_local_id}",
                    flush=True,
                )
            target_iq = _get_cluster_iq(cluster_id)
            target_iq.fu_early_complete(iq_local_id)

        def _fu_early_complete_rdy():
            return True

        s.fu_early_complete = CalleeIfcCL(
            method=_fu_early_complete_method,
            rdy=_fu_early_complete_rdy,
        )
        # ADR 0033 §12: second CalleeIfcCL for LSQ-owned LDA early-ack.
        # Same routing logic as above; the split is for //= one-to-one wiring.
        s.fu_early_complete_from_lsq = CalleeIfcCL(
            method=_fu_early_complete_method,
            rdy=_fu_early_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fu_nack CalleeIfcCL (ADR 0033 §12)
        # Signature: fu_nack(cluster_id, iq_local_id) -> None
        # Routes to producing cluster's fu_nack(iq_local_id).
        # -------------------------------------------------------------------
        def _fu_nack_method(cluster_id, iq_local_id):
            target_iq = _get_cluster_iq(cluster_id)
            target_iq.fu_nack(iq_local_id)

        def _fu_nack_rdy():
            return True

        s.fu_nack = CalleeIfcCL(
            method=_fu_nack_method,
            rdy=_fu_nack_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: iq_set_dependency CalleeIfcCL (ADR 0033 §3, §4, §11)
        # Signature: iq_set_dependency(producer_global_id, consumer_global_id) -> None
        # Resolves producer's cluster from global_id range, computes local_idx,
        # routes to cluster's add_consumer(producer_local_idx, consumer_global_id).
        # ALSO resolves consumer's cluster from global_id range, computes
        # consumer_local_idx, routes to cluster's increment_src_count. This
        # counter increment is required because Dispatch cannot know the
        # consumer's local index until iq_dispatch returns it (chicken-and-egg
        # with same-cycle shadow producers). The counter is initialized to 0
        # on the IQDispatchReq and incremented here for each distinct producer.
        #
        # Seqnum-based stale-wakeup filtering: the producer's seqnum is looked
        # up from the producer cluster's state (state_entries if committed, or
        # pending_inserts if same-cycle dispatch). This seqnum is passed to
        # increment_src_count so the consumer can filter stale wakeups from
        # recycled producer slots (same gid, different instruction).
        # -------------------------------------------------------------------
        def _iq_set_dependency_method(producer_global_id, consumer_global_id):
            # Producer: set bit in consumer_mask
            producer_cluster, producer_local_idx = _resolve_producer_cluster(
                producer_global_id
            )
            producer_seqnum = 0
            if (
                producer_cluster is not None
                and 0 <= producer_local_idx < producer_cluster.cfg_iq_size
            ):
                producer_cluster.add_consumer(
                    producer_local_idx, consumer_global_id
                )
                # Look up producer's seqnum for stale-wakeup filtering.
                # The entry is either committed (state_entries) or in
                # pending_inserts (same-cycle dispatch, not yet committed).
                p_entry = producer_cluster.state_entries[producer_local_idx]
                if p_entry["valid"]:
                    producer_seqnum = p_entry["seqnum"]
                else:
                    # Check pending_inserts (same-cycle dispatch).
                    # IntIQ format: list of (idx, req)
                    # MemIQ format: list of (primary_idx, secondary_idx, req)
                    for pit in producer_cluster.pending_inserts:
                        pidx = pit[0]
                        if pidx == producer_local_idx:
                            preq = pit[-1]  # req is last element
                            if preq.inst is not None and hasattr(
                                preq.inst, "seqnum"
                            ):
                                producer_seqnum = preq.inst.seqnum
                            break
            # Consumer: increment pending_src_count AND set producer_mask bit
            # AND record producer_seqnum for stale-wakeup filtering.
            consumer_cluster, consumer_local_idx = _resolve_producer_cluster(
                consumer_global_id
            )
            if (
                consumer_cluster is not None
                and 0 <= consumer_local_idx < consumer_cluster.cfg_iq_size
            ):
                consumer_cluster.increment_src_count(
                    consumer_local_idx, producer_global_id, producer_seqnum
                )

        def _iq_set_dependency_rdy():
            return True

        s.iq_set_dependency = CalleeIfcCL(
            method=_iq_set_dependency_method,
            rdy=_iq_set_dependency_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: internal wakeup/nack aggregation
        #
        # Each cluster's broadcast_wakeup/broadcast_nack CallerIfcCL is wired
        # via //= to a parent-level CalleeIfcCL (wb_wakeup_agg/wb_nack_agg).
        # The aggregator stores masks into pending lists. The parent's
        # @update_once fanout blocks then call all 5 clusters' wb_wakeup/
        # wb_nack CalleeIfcCL.
        #
        # NOTE: The aggregator CalleeIfcCLs MUST NOT have a leading-underscore
        # name. NamedObject.__setattr_for_elaborate__ filters private vars
        # (name[0] == '_'), which prevents elaborate_top from being set on
        # the CalleeIfcCL, causing //= to fail with
        # "AttributeError: 'DSLMetadata' object has no attribute 'elaborate_top'".
        # -------------------------------------------------------------------
        s.pending_broadcasts = []  # list of wakeup masks to fan out
        s.pending_nack_broadcasts = []  # list of nack masks to fan out

        def _wakeup_agg_method(producer_gid, producer_seqnum, mask):
            if os.environ.get("BGE_DEBUG") and (mask & (1 << 37)):
                print(
                    f"[IQP_WAGG] pgid={producer_gid} pseq={producer_seqnum} mask=0x{mask:x} bit37(br gid=37) SET",
                    flush=True,
                )
            s.pending_broadcasts.append((producer_gid, producer_seqnum, mask))

        def _wakeup_agg_rdy():
            return True

        def _nack_agg_method(producer_gid, producer_seqnum, mask):
            s.pending_nack_broadcasts.append(
                (producer_gid, producer_seqnum, mask)
            )

        def _nack_agg_rdy():
            return True

        # Parent-level CalleeIfcCLs (no leading underscore — see NOTE above).
        s.wb_wakeup_agg = CalleeIfcCL(
            method=_wakeup_agg_method,
            rdy=_wakeup_agg_rdy,
        )
        s.wb_nack_agg = CalleeIfcCL(
            method=_nack_agg_method,
            rdy=_nack_agg_rdy,
        )

        # Wire each cluster's broadcast_wakeup/broadcast_nack CallerIfcCL
        # to the parent-level aggregator CalleeIfcCL via //=.
        for cluster_iq in (
            s.int_iq,
            s.float_iq,
            s.branch_iq,
            s.vector_iq,
            s.mem_iq,
        ):
            cluster_iq.broadcast_wakeup //= s.wb_wakeup_agg
            cluster_iq.broadcast_nack //= s.wb_nack_agg

        # -------------------------------------------------------------------
        # Layer 4: @update_once — fan out broadcast_wakeup to all clusters
        # Reads pending_broadcasts (set by _wb_wakeup_agg), calls each
        # cluster's wb_wakeup(mask), clears the buffer.
        # -------------------------------------------------------------------
        @update_once
        def up_fanout_wakeup():
            for bi in range(len(s.pending_broadcasts)):
                p_gid, p_seq, mask = s.pending_broadcasts[bi]
                s.int_iq.wb_wakeup(p_gid, p_seq, mask)
                s.float_iq.wb_wakeup(p_gid, p_seq, mask)
                s.branch_iq.wb_wakeup(p_gid, p_seq, mask)
                s.vector_iq.wb_wakeup(p_gid, p_seq, mask)
                s.mem_iq.wb_wakeup(p_gid, p_seq, mask)
            s.pending_broadcasts.clear()

        s.up_fanout_wakeup = up_fanout_wakeup

        # -------------------------------------------------------------------
        # Layer 4: @update_once — fan out broadcast_nack to all clusters
        # -------------------------------------------------------------------
        @update_once
        def up_fanout_nack():
            for ni in range(len(s.pending_nack_broadcasts)):
                p_gid, p_seq, mask = s.pending_nack_broadcasts[ni]
                s.int_iq.wb_nack(p_gid, p_seq, mask)
                s.float_iq.wb_nack(p_gid, p_seq, mask)
                s.branch_iq.wb_nack(p_gid, p_seq, mask)
                s.vector_iq.wb_nack(p_gid, p_seq, mask)
                s.mem_iq.wb_nack(p_gid, p_seq, mask)
            s.pending_nack_broadcasts.clear()

        s.up_fanout_nack = up_fanout_nack

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL (broadcast to ALL clusters)
        # ADR 0034: Buffers (tid, seqnum) to pending_squash_updates for
        # the SRE state machine. The broadcast to clusters is kept as a
        # no-op (clusters' ic_squash is a no-op; squash detection is via
        # SRE shadow distributed by up_distribute_sre_shadow).
        # -------------------------------------------------------------------
        def _squash_method(seqnum, tid):
            s.pending_squash_updates.append((tid, seqnum))
            _clusters = (
                s.int_iq,
                s.float_iq,
                s.branch_iq,
                s.vector_iq,
                s.mem_iq,
            )
            for ci in range(5):
                _clusters[ci].ic_squash(seqnum, tid)

        def _squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method,
            rdy=_squash_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: sre_decrement CalleeIfcCL (ADR 0034)
        # Called by cluster IQs on entry deallocation. Decrements the SRE
        # counter; when counter reaches 0 and SRE is SQUASHING, it goes IDLE.
        # Buffered to pending_sre_decrements, applied in @update_ff.
        # -------------------------------------------------------------------
        def _sre_decrement_method(sre_id, tid):
            if 0 <= tid < s.cfg_max_threads and 0 <= sre_id < s.cfg_num_sres:
                s.pending_sre_decrements.append((tid, sre_id))

        def _sre_decrement_rdy():
            return True

        s.sre_decrement = CalleeIfcCL(
            method=_sre_decrement_method,
            rdy=_sre_decrement_rdy,
        )

        # ADR 0034: Wire each cluster's sre_decrement CallerIfcCL to the
        # parent's sre_decrement CalleeIfcCL via //= (placed here because
        # s.sre_decrement must exist before //=).
        for cluster_iq in (
            s.int_iq,
            s.float_iq,
            s.branch_iq,
            s.vector_iq,
            s.mem_iq,
        ):
            cluster_iq.sre_decrement //= s.sre_decrement

        # -------------------------------------------------------------------
        # Layer 4: @update_once — distribute SRE shadow to all clusters
        # ADR 0034: Computes the effected SRE state by applying
        # pending_squash_updates (written same-cycle by ic_squash) to the
        # committed state_sre_list, then pushes a read-only shadow
        # {state, boundary} to each cluster via set_sre_shadow.
        # Same-cycle visibility: M(ic_squash) < U(up_distribute_sre_shadow)
        # guarantees pending_squash_updates is written before this block reads
        # it. U(up_distribute_sre_shadow) < U(cluster.up_process) (added per
        # cluster) guarantees the shadow is visible before the cluster's
        # issue-time check.
        # -------------------------------------------------------------------
        @update_once
        def up_distribute_sre_shadow():
            for tid in range(s.cfg_max_threads):
                # Build a working copy of this thread's SRE list (full dicts)
                work = []
                for sid in range(s.cfg_num_sres):
                    sre = s.state_sre_list[tid][sid]
                    work.append(
                        {
                            "state": sre["state"],
                            "oldest": sre["oldest"],
                            "youngest": sre["youngest"],
                            "boundary": sre["boundary"],
                            "counter": sre["counter"],
                        }
                    )
                # Apply pending squash updates combinationally
                for si in range(len(s.pending_squash_updates)):
                    sq_tid, sq_seqnum = s.pending_squash_updates[si]
                    if sq_tid == tid:
                        _apply_squash_to_sres(work, sq_seqnum)
                # Extract shadow {state, boundary} and distribute to clusters
                shadow = [
                    {"state": w["state"], "boundary": w["boundary"]}
                    for w in work
                ]
                for cluster_iq in (
                    s.int_iq,
                    s.float_iq,
                    s.branch_iq,
                    s.vector_iq,
                    s.mem_iq,
                ):
                    cluster_iq.set_sre_shadow(shadow, tid)

        s.up_distribute_sre_shadow = up_distribute_sre_shadow

        # -------------------------------------------------------------------
        # CallerIfcCL outputs (aggregated from cluster IQs)
        # These will be wired to ReadOperand by the parent IEW block.
        # -------------------------------------------------------------------
        for name, cluster_iq in [
            ("iq_issue_int", s.int_iq),
            ("iq_issue_float", s.float_iq),
            ("iq_issue_branch", s.branch_iq),
            ("iq_issue_vector", s.vector_iq),
            ("iq_issue_mem", s.mem_iq),
        ]:
            setattr(s, name, cluster_iq.iq_issue)

        # -------------------------------------------------------------------
        # Layer 1: ic_drain CalleeIfcCL (Spec §1.6, §3.1)
        # IEW Control broadcasts per-thread drain request. Stored at IQCL
        # parent level. Actual issue gating in sub-clusters is NOT required
        # for this phase - just store the drain state.
        # -------------------------------------------------------------------
        s.pending_ic_drain_valid = [False] * s.cfg_max_threads
        s.pending_ic_drain_flag = [False] * s.cfg_max_threads
        s.state_ic_drain = [False] * s.cfg_max_threads

        def _ic_drain_method():
            def method(tid, drain_flag):
                if 0 <= tid < s.cfg_max_threads:
                    s.pending_ic_drain_valid[tid] = True
                    s.pending_ic_drain_flag[tid] = bool(drain_flag)

            return method

        s.ic_drain = CalleeIfcCL(
            method=_ic_drain_method(),
            rdy=lambda: True,
        )

        # -------------------------------------------------------------------
        # @update_ff: commit pending_ic_drain -> state_ic_drain
        # -------------------------------------------------------------------
        @update_ff
        def up_commit_drain():
            if s.reset:
                s.pending_ic_drain_valid = [False] * s.cfg_max_threads
                s.pending_ic_drain_flag = [False] * s.cfg_max_threads
                s.state_ic_drain = [False] * s.cfg_max_threads
                # R17: reset wakeup-aggregator pending buffers to match
                # construct init ([]).
                s.pending_broadcasts = []
                s.pending_nack_broadcasts = []
            else:
                for tid in range(s.cfg_max_threads):
                    if s.pending_ic_drain_valid[tid]:
                        s.state_ic_drain[tid] = s.pending_ic_drain_flag[tid]
                        s.pending_ic_drain_valid[tid] = False

        s.up_commit_drain = up_commit_drain

        # -------------------------------------------------------------------
        # @update_ff: commit SRE state machine (ADR 0034)
        # Applies pending_sre_allocations, pending_sre_increments,
        # pending_squash_updates, pending_sre_decrements to state_sre_list.
        # Drain detection: when counter reaches 0 and SRE is SQUASHING → IDLE.
        # -------------------------------------------------------------------
        @update_ff
        def up_commit_sre():
            if s.reset:
                s.state_sre_list = _make_sre_list()
                s.state_dispatching_sre_id = [-1] * s.cfg_max_threads
                s.pending_squash_updates = []
                s.pending_sre_increments = []
                s.pending_sre_decrements = []
                s.pending_sre_allocations = []
            else:
                # 1. Apply SRE allocations (IDLE → DISPATCHING)
                for ai in range(len(s.pending_sre_allocations)):
                    atid, asid, aseq = s.pending_sre_allocations[ai]
                    sre = s.state_sre_list[atid][asid]
                    sre["state"] = 1  # DISPATCHING
                    sre["oldest"] = aseq
                    sre["youngest"] = aseq
                    sre["boundary"] = 0
                    sre["counter"] = 0
                    s.state_dispatching_sre_id[atid] = asid
                s.pending_sre_allocations.clear()

                # 2. Apply counter increments + youngest updates
                for ii in range(len(s.pending_sre_increments)):
                    itid, isid, iseq = s.pending_sre_increments[ii]
                    sre = s.state_sre_list[itid][isid]
                    sre["counter"] += 1
                    if sre["state"] == 1:  # DISPATCHING
                        sre["youngest"] = iseq
                s.pending_sre_increments.clear()

                # 3. Apply squash updates (SRE state machine transitions)
                for si in range(len(s.pending_squash_updates)):
                    stid, sseq = s.pending_squash_updates[si]
                    _apply_squash_to_sres(s.state_sre_list[stid], sseq)
                    # Clear dispatching_sre_id if the DISPATCHING SRE went SQUASHING
                    for sid in range(s.cfg_num_sres):
                        if (
                            s.state_sre_list[stid][sid]["state"] == 2
                            and s.state_dispatching_sre_id[stid] == sid
                        ):
                            s.state_dispatching_sre_id[stid] = -1
                s.pending_squash_updates.clear()

                # 4. Apply counter decrements + drain detection (SQUASHING → IDLE)
                for di in range(len(s.pending_sre_decrements)):
                    dtid, dsid = s.pending_sre_decrements[di]
                    sre = s.state_sre_list[dtid][dsid]
                    if sre["counter"] > 0:
                        sre["counter"] -= 1
                        if sre["counter"] == 0 and sre["state"] == 2:
                            sre["state"] = 0  # IDLE
                            sre["boundary"] = 0
                            sre["oldest"] = 0
                            sre["youngest"] = 0
                s.pending_sre_decrements.clear()

        s.up_commit_sre = up_commit_sre

        # -------------------------------------------------------------------
        # Phase 3 (W4): Backward bus contribution.
        # Fires every cycle with IQ's contribution to the backward bus:
        #   bc_free_iq_entries[tid] - total free entries across all 5 clusters
        #   bc_used_iq[tid]         - True if any cluster has any valid entry
        # IQ clusters are NOT per-thread partitioned (flat state_entries),
        # so the aggregate free count is assigned to tid=0.
        # -------------------------------------------------------------------
        s.bc_contribution = CallerIfcCL(Type=BackwardCtrlBus)

        # R32: local helper wrapping external @dataclass constructor.
        # cl_check: const_func
        def _make_backward_bus():
            return BackwardCtrlBus()

        @update_once
        def up_bc_contribute():
            total_free = 0
            any_used = False
            # IntIQ
            used = 0
            for ei in range(s.cfg_iq_size_int):
                if s.int_iq.state_entries[ei]["valid"]:
                    used += 1
            total_free += s.cfg_iq_size_int - used
            if used > 0:
                any_used = True
            # FloatIQ
            used = 0
            for ei in range(s.cfg_iq_size_float):
                if s.float_iq.state_entries[ei]["valid"]:
                    used += 1
            total_free += s.cfg_iq_size_float - used
            if used > 0:
                any_used = True
            # BranchIQ
            used = 0
            for ei in range(s.cfg_iq_size_branch):
                if s.branch_iq.state_entries[ei]["valid"]:
                    used += 1
            total_free += s.cfg_iq_size_branch - used
            if used > 0:
                any_used = True
            # VectorIQ
            used = 0
            for ei in range(s.cfg_iq_size_vector):
                if s.vector_iq.state_entries[ei]["valid"]:
                    used += 1
            total_free += s.cfg_iq_size_vector - used
            if used > 0:
                any_used = True
            # MemIQ
            used = 0
            for ei in range(s.cfg_iq_size_mem):
                if s.mem_iq.state_entries[ei]["valid"]:
                    used += 1
            total_free += s.cfg_iq_size_mem - used
            if used > 0:
                any_used = True
            bus = _make_backward_bus()
            # Build lists of cfg_max_threads size (BackwardCtrlBus defaults
            # to P.MaxThreads which may be smaller than cfg_max_threads).
            free_list = [0] * s.cfg_max_threads
            free_list[0] = total_free
            used_list = [False] * s.cfg_max_threads
            used_list[0] = any_used
            bus.bc_free_iq_entries = free_list
            bus.bc_used_iq = used_list
            s.bc_contribution(bus)

        s.up_bc_contribute = up_bc_contribute

        # -------------------------------------------------------------------
        # Constraints (Pitfall 1)
        # -------------------------------------------------------------------
        # The aggregator CalleeIfcCLs (wb_wakeup_agg/wb_nack_agg) are called
        # by sub-clusters' broadcast_wakeup/broadcast_nack CallerIfcCLs during
        # the sub-clusters' @update_once blocks. The aggregator methods store
        # masks into pending_broadcasts/pending_nack_broadcasts. The parent's
        # fanout @update_once blocks read those pending lists. The M < U
        # constraints ensure the aggregator method runs (stores) before the
        # fanout reads. The pymtl3 scheduler derives the rest of the ordering
        # (sub-cluster @update_once that calls broadcast_wakeup → aggregator
        # method → parent @update_once fanout) from these constraints plus
        # the //= net connections.
        s.add_constraints(
            M(s.wb_wakeup_agg) < U(s.up_fanout_wakeup),
            M(s.wb_wakeup_agg.rdy) < U(s.up_fanout_wakeup),
            M(s.wb_nack_agg) < U(s.up_fanout_nack),
            M(s.wb_nack_agg.rdy) < U(s.up_fanout_nack),
            # ADR 0034: ic_squash writes pending_squash_updates before
            # up_distribute_sre_shadow reads it (same-cycle visibility).
            M(s.ic_squash) < U(s.up_distribute_sre_shadow),
            M(s.ic_squash.rdy) < U(s.up_distribute_sre_shadow),
            # ADR 0034: up_distribute_sre_shadow distributes the shadow to
            # each cluster before the cluster's up_process reads it.
            U(s.up_distribute_sre_shadow) < U(s.int_iq.up_process),
            U(s.up_distribute_sre_shadow) < U(s.float_iq.up_process),
            U(s.up_distribute_sre_shadow) < U(s.branch_iq.up_process),
            U(s.up_distribute_sre_shadow) < U(s.vector_iq.up_process),
            U(s.up_distribute_sre_shadow) < U(s.mem_iq.up_process),
        )


# =========================================================================
# ADR 0034: SRE squash processing helper (module-level, pure function)
# =========================================================================


def _apply_squash_to_sres(sre_list, seqnum):
    """Apply a squash event to a list of SRE dicts (in-place).

    Implements the ADR 0034 §3 squash processing:
    1. Find containing SRE-k: sre_k.oldest <= seqnum AND (k is last active
       SRE OR seqnum < sre_{k+1}.oldest).
    2. SRE-k: DISPATCHING → SQUASHING (set boundary=seqnum); already
       SQUASHING → boundary = min(boundary, seqnum).
    3. All SRE-j where j > k (in active order): → SQUASHING, boundary=seqnum
       (< their oldest, so all entries squashed).
    4. If no match (all active SREs have oldest > seqnum): all fully squashed.

    Called from up_distribute_sre_shadow (@update_once, on a working copy)
    and up_commit_sre (@update_ff, on state_sre_list).
    """
    # Collect active SRE IDs (state != IDLE) in ID order
    active_ids = []
    for i in range(len(sre_list)):
        if sre_list[i]["state"] != 0:
            active_ids.append(i)
    if not active_ids:
        return
    # Insertion sort by "oldest" (stable, small N == cfg_num_sres).
    for a in range(1, len(active_ids)):
        key_id = active_ids[a]
        key_oldest = sre_list[key_id]["oldest"]
        b = a - 1
        while b >= 0 and sre_list[active_ids[b]]["oldest"] > key_oldest:
            active_ids[b + 1] = active_ids[b]
            b -= 1
        active_ids[b + 1] = key_id

    # Find containing SRE-k
    k_pos = -1
    for idx_pos in range(len(active_ids)):
        sre_id = active_ids[idx_pos]
        sre = sre_list[sre_id]
        if sre["oldest"] <= seqnum:
            if idx_pos == len(active_ids) - 1:
                k_pos = idx_pos
                break
            next_sre = sre_list[active_ids[idx_pos + 1]]
            if seqnum < next_sre["oldest"]:
                k_pos = idx_pos
                break

    if k_pos >= 0:
        # SRE-k: partial squash
        sre_k = sre_list[active_ids[k_pos]]
        if sre_k["state"] == 1:  # DISPATCHING → SQUASHING
            sre_k["state"] = 2
            sre_k["boundary"] = seqnum
        elif sre_k["state"] == 2:  # already SQUASHING → lower boundary
            if sre_k["boundary"] == 0 or seqnum < sre_k["boundary"]:
                sre_k["boundary"] = seqnum
        # All SRE-j where j > k (in active order): full squash
        for idx_pos in range(k_pos + 1, len(active_ids)):
            sre_j = sre_list[active_ids[idx_pos]]
            sre_j["state"] = 2
            sre_j["boundary"] = seqnum
    else:
        # No match: all active SREs have oldest > seqnum → all fully squashed
        for sre_id in active_ids:
            sre = sre_list[sre_id]
            sre["state"] = 2
            sre["boundary"] = seqnum
