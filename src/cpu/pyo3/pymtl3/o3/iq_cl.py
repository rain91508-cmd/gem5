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
        cfg_dispatch_width=P.RenameWidth,
        cfg_squash_width=P.SquashWidth,
        cfg_num_clusters=P.NumClusters,
        cfg_max_sre_allocations=P.MaxThreads,
        cfg_max_sre_increments=P.RenameWidth,
        cfg_max_completions=P.IQSize,
        cfg_max_broadcasts=P.IQSize,
    ):
        s.cfg_max_threads = cfg_max_threads
        s.cfg_iq_size_int = cfg_iq_size_int
        s.cfg_iq_size_float = cfg_iq_size_float
        s.cfg_iq_size_branch = cfg_iq_size_branch
        s.cfg_iq_size_vector = cfg_iq_size_vector
        s.cfg_iq_size_mem = cfg_iq_size_mem
        s.cfg_num_sres = cfg_num_sres
        s.cfg_dispatch_width = cfg_dispatch_width
        s.cfg_squash_width = cfg_squash_width
        s.cfg_num_clusters = cfg_num_clusters
        s.cfg_max_sre_allocations = cfg_max_sre_allocations
        s.cfg_max_sre_increments = cfg_max_sre_increments
        s.cfg_max_completions = cfg_max_completions
        s.cfg_max_broadcasts = cfg_max_broadcasts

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

        # -------------------------------------------------------------------
        # Pending buffers (Layer 1 writes, @update_ff applies, @update_once
        # reads pending_squash_updates for same-cycle shadow computation).
        # FV-friendly pattern: pre-allocated fixed-size array + count + guard.
        # The count is a pending_-prefix int; the array is a pending_-prefix
        # fixed-size list. Capacity is a cfg_ max sized to the per-cycle
        # production rate of each producer.
        # -------------------------------------------------------------------
        # ADR 0034: SRE pending buffers (written by CalleeIfcCL methods,
        # consumed by @update_ff up_commit_sre). Same-cycle reads of
        # pending_squash_updates by up_distribute_sre_shadow (@update_once).
        s.pending_squash_updates = [None] * s.cfg_squash_width
        s.pending_squash_updates_count = 0
        s.pending_sre_increments = [None] * s.cfg_max_sre_increments
        s.pending_sre_increments_count = 0
        s.pending_sre_decrements = [None] * s.cfg_max_completions
        s.pending_sre_decrements_count = 0
        s.pending_sre_allocations = [None] * s.cfg_max_sre_allocations
        s.pending_sre_allocations_count = 0

        # Wakeup/nack broadcast aggregation buffers (written by wb_wakeup_agg
        # / wb_nack_agg CalleeIfcCLs, consumed by @update_once fanout blocks).
        s.pending_broadcasts = [None] * s.cfg_max_broadcasts
        s.pending_broadcasts_count = 0
        s.pending_nack_broadcasts = [None] * s.cfg_max_broadcasts
        s.pending_nack_broadcasts_count = 0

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
        # Routing helpers (read-only, construct-local)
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

        # cl_check: const_func — index-ordered cluster accessor (R23: enables
        # range(cfg_num_clusters) iteration instead of tuple iteration).
        def _get_cluster_by_index(ci):
            if ci == 0:
                return s.int_iq
            elif ci == 1:
                return s.float_iq
            elif ci == 2:
                return s.branch_iq
            elif ci == 3:
                return s.vector_iq
            else:
                return s.mem_iq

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
        # ADR 0034 §3: SRE squash processing helper (construct-local, pure).
        # Applied to a working copy in @update_once (up_distribute_sre_shadow)
        # and to committed state in @update_ff (up_commit_sre). Mutates the
        # passed sre_list in place (parameter, not s.* — R_FV08 pure).
        # All loops use range(cfg_num_sres) with count guards (R_FV02).
        # -------------------------------------------------------------------
        def _apply_squash_to_sres(sre_list, seqnum):
            # Collect active SRE IDs (state != IDLE) in ID order
            active_ids = [-1] * s.cfg_num_sres
            active_ids_count = 0
            for i in range(s.cfg_num_sres):
                if sre_list[i]["state"] != 0:
                    active_ids[active_ids_count] = i
                    active_ids_count += 1
            if active_ids_count == 0:
                return

            # Find containing SRE-k
            k_pos = -1
            for idx_pos in range(s.cfg_num_sres):
                if idx_pos >= active_ids_count:
                    break
                sre_id = active_ids[idx_pos]
                sre = sre_list[sre_id]
                if sre["oldest"] <= seqnum:
                    if idx_pos == active_ids_count - 1:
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
                for idx_pos in range(s.cfg_num_sres):
                    if idx_pos <= k_pos:
                        continue
                    if idx_pos >= active_ids_count:
                        break
                    sre_j = sre_list[active_ids[idx_pos]]
                    sre_j["state"] = 2
                    sre_j["boundary"] = seqnum
            else:
                # No match: all active SREs have oldest > seqnum → all squashed
                for idx_pos in range(s.cfg_num_sres):
                    if idx_pos >= active_ids_count:
                        break
                    sre_id = active_ids[idx_pos]
                    sre = sre_list[sre_id]
                    sre["state"] = 2
                    sre["boundary"] = seqnum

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
            reqs_count = len(reqs)

            # ----------------------------------------------------------------
            # Phase 1: determine each req's target cluster_id.
            # HW-friendly: pre-allocated array indexed by orig_idx (R24/R_FV02).
            # ----------------------------------------------------------------
            req_cluster = [-1] * s.cfg_dispatch_width
            for orig_idx in range(s.cfg_dispatch_width):
                if orig_idx >= reqs_count:
                    break
                req = reqs[orig_idx]
                op_class = req.inst.op_class if req.inst else ""
                req_cluster[orig_idx] = P.get_cluster_for_opclass(op_class)

            # ----------------------------------------------------------------
            # Phase 2: SRE ID assignment (ADR 0034).
            # Tag each req with the current DISPATCHING SRE ID for its thread.
            # If no DISPATCHING SRE exists, allocate an IDLE one (buffered to
            # pending_sre_allocations, applied in @update_ff). If no IDLE SRE
            # available, sre_id=-1 (SRE tracking inactive — old boundary
            # mechanism still protects).
            # work_dispatching_sre_id is a per-thread working copy tracking
            # same-cycle allocations (not yet committed to state).
            # ----------------------------------------------------------------
            work_dispatching_sre_id = list(s.state_dispatching_sre_id)
            for orig_idx in range(s.cfg_dispatch_width):
                if orig_idx >= reqs_count:
                    break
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
                            if (
                                s.pending_sre_allocations_count
                                < s.cfg_max_sre_allocations
                            ):
                                s.pending_sre_allocations[
                                    s.pending_sre_allocations_count
                                ] = (tid, sid, req.inst.seqnum)
                                s.pending_sre_allocations_count += 1
                            break
                if sre_id < 0:
                    # No IDLE SRE available — SRE tracking inactive
                    req.sre_id = -1
                    continue
                req.sre_id = sre_id
                # Buffer counter increment + youngest update (applied @update_ff)
                if s.pending_sre_increments_count < s.cfg_max_sre_increments:
                    s.pending_sre_increments[
                        s.pending_sre_increments_count
                    ] = (tid, sre_id, req.inst.seqnum)
                    s.pending_sre_increments_count += 1

            # ----------------------------------------------------------------
            # Phase 3: build distinct_clusters in deterministic first-seen
            # order (replaces Python dict — HW-friendly small-CAM scan).
            # ----------------------------------------------------------------
            distinct_clusters = [0] * s.cfg_num_clusters
            distinct_clusters_count = 0
            for orig_idx in range(s.cfg_dispatch_width):
                if orig_idx >= reqs_count:
                    break
                cid = req_cluster[orig_idx]
                if cid < 0:
                    continue
                found = False
                for k in range(s.cfg_num_clusters):
                    if k >= distinct_clusters_count:
                        break
                    if distinct_clusters[k] == cid:
                        found = True
                        break
                if not found and distinct_clusters_count < s.cfg_num_clusters:
                    distinct_clusters[distinct_clusters_count] = cid
                    distinct_clusters_count += 1

            # ----------------------------------------------------------------
            # Phase 4: one batched iq_dispatch call per distinct cluster, in
            # first-seen order. Results placed back in original-order array.
            # ----------------------------------------------------------------
            results = [-1] * s.cfg_dispatch_width
            cluster_reqs_buf = [None] * s.cfg_dispatch_width
            cluster_orig_buf = [-1] * s.cfg_dispatch_width
            for b_idx in range(s.cfg_num_clusters):
                if b_idx >= distinct_clusters_count:
                    break
                cluster_id = distinct_clusters[b_idx]
                cluster_reqs_count = 0
                for orig_idx in range(s.cfg_dispatch_width):
                    if orig_idx >= reqs_count:
                        break
                    if req_cluster[orig_idx] == cluster_id:
                        cluster_reqs_buf[cluster_reqs_count] = reqs[orig_idx]
                        cluster_orig_buf[cluster_reqs_count] = orig_idx
                        cluster_reqs_count += 1
                if cluster_reqs_count == 0:
                    continue
                target_iq = _get_cluster_iq(cluster_id)
                # Pass a slice (correct-length Python list) to the cluster's
                # iq_dispatch method which iterates over the input list.
                cluster_reqs = cluster_reqs_buf[0:cluster_reqs_count]
                cluster_indices = target_iq.iq_dispatch(cluster_reqs)
                # Place returned indices back in original-order results array
                cluster_indices_count = len(cluster_indices)
                for i in range(s.cfg_dispatch_width):
                    if i >= cluster_reqs_count:
                        break
                    if i >= cluster_indices_count:
                        break
                    orig_idx = cluster_orig_buf[i]
                    results[orig_idx] = cluster_indices[i]
            return results[0:reqs_count]

        def _dispatch_rdy():
            # ADR 0033 §2: rdy if at least one cluster has space.
            # Dispatch checks returned index count for partial fulfillment.
            # R20: reference pending SRE buffers (array via len() + count).
            # Both buffers are sized to the per-cycle production rate of one
            # dispatch batch (ADR 0034 §2): pending_sre_allocations is sized to
            # cfg_max_sre_allocations = MaxThreads (at most one SRE allocation
            # per thread per batch — the first req allocating an SRE sets
            # work_dispatching_sre_id, so later same-thread reqs reuse it), and
            # pending_sre_increments is sized to cfg_max_sre_increments =
            # RenameWidth (at most one increment per dispatched req). Both
            # buffers are drained to count=0 by up_commit_sre (@update_ff) each
            # cycle, so the live capacity check is always True at rdy-eval time
            # (start of cycle, count==0). This is the memiq live-check pattern:
            # honest always-True-because-correctly-sized, not a tautology, so
            # dispatch is never blocked on SRE buffer availability.
            return (
                (
                    s.int_iq.iq_dispatch.rdy()
                    or s.float_iq.iq_dispatch.rdy()
                    or s.branch_iq.iq_dispatch.rdy()
                    or s.vector_iq.iq_dispatch.rdy()
                    or s.mem_iq.iq_dispatch.rdy()
                )
                and (
                    len(s.pending_sre_allocations)
                    > s.pending_sre_allocations_count
                )
                and (
                    len(s.pending_sre_increments)
                    > s.pending_sre_increments_count
                )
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
                    # pending_inserts is bounded by cfg_dispatch_width (one
                    # batched iq_dispatch call per cycle).
                    pit_count = len(producer_cluster.pending_inserts)
                    for pit_idx in range(s.cfg_dispatch_width):
                        if pit_idx >= pit_count:
                            break
                        pit = producer_cluster.pending_inserts[pit_idx]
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
        def _wakeup_agg_method(producer_gid, producer_seqnum, mask):
            if os.environ.get("BGE_DEBUG") and (mask & (1 << 37)):
                print(
                    f"[IQP_WAGG] pgid={producer_gid} pseq={producer_seqnum} mask=0x{mask:x} bit37(br gid=37) SET",
                    flush=True,
                )
            if s.pending_broadcasts_count < s.cfg_max_broadcasts:
                s.pending_broadcasts[s.pending_broadcasts_count] = (
                    producer_gid,
                    producer_seqnum,
                    mask,
                )
                s.pending_broadcasts_count += 1

        def _wakeup_agg_rdy():
            # R20: reference pending_broadcasts (array via len() + count).
            # ADR 0033 §9 + Open Q4: per-cycle wakeup broadcasts are bounded by
            # the completion width (num FUs + LSQ ports), and cfg_max_broadcasts
            # = IQSize (64) is far larger than that. The buffer is also drained
            # to count=0 by up_fanout_wakeup (@update_once) every cycle, so the
            # live capacity check is always True at rdy-eval time. This is the
            # memiq live-check pattern: honest always-True-because-correctly-
            # sized, so a wakeup broadcast is never dropped (dropping one would
            # deadlock waiting consumers — ADR 0033 §9).
            return len(s.pending_broadcasts) > s.pending_broadcasts_count

        def _nack_agg_method(producer_gid, producer_seqnum, mask):
            if s.pending_nack_broadcasts_count < s.cfg_max_broadcasts:
                s.pending_nack_broadcasts[s.pending_nack_broadcasts_count] = (
                    producer_gid,
                    producer_seqnum,
                    mask,
                )
                s.pending_nack_broadcasts_count += 1

        def _nack_agg_rdy():
            # R20: reference pending_nack_broadcasts (array via len() + count).
            # ADR 0033 §12: per-cycle nack broadcasts are bounded by the LSQ
            # nack rate (≤ completion width), and cfg_max_broadcasts = IQSize
            # (64) is far larger. The buffer is drained to count=0 by
            # up_fanout_nack (@update_once) every cycle, so the live capacity
            # check is always True at rdy-eval time. This is the memiq live-check
            # pattern: honest always-True-because-correctly-sized, so a nack
            # broadcast is never dropped (dropping one would break speculative-
            # ack undo — ADR 0033 §12).
            return (
                len(s.pending_nack_broadcasts)
                > s.pending_nack_broadcasts_count
            )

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
        # R26: CallerIfcCL fanout ports for wb_wakeup / wb_nack.
        # The parent's @update_once fanout blocks call these CallerIfcCL ports
        # (which are //= connected to each cluster's CalleeIfcCL) instead of
        # making direct s.sub.method() calls on sub-components.
        # -------------------------------------------------------------------
        s.fanout_wakeup_int = CallerIfcCL(Type=object)
        s.fanout_wakeup_int //= s.int_iq.wb_wakeup
        s.fanout_wakeup_float = CallerIfcCL(Type=object)
        s.fanout_wakeup_float //= s.float_iq.wb_wakeup
        s.fanout_wakeup_branch = CallerIfcCL(Type=object)
        s.fanout_wakeup_branch //= s.branch_iq.wb_wakeup
        s.fanout_wakeup_vector = CallerIfcCL(Type=object)
        s.fanout_wakeup_vector //= s.vector_iq.wb_wakeup
        s.fanout_wakeup_mem = CallerIfcCL(Type=object)
        s.fanout_wakeup_mem //= s.mem_iq.wb_wakeup

        s.fanout_nack_int = CallerIfcCL(Type=object)
        s.fanout_nack_int //= s.int_iq.wb_nack
        s.fanout_nack_float = CallerIfcCL(Type=object)
        s.fanout_nack_float //= s.float_iq.wb_nack
        s.fanout_nack_branch = CallerIfcCL(Type=object)
        s.fanout_nack_branch //= s.branch_iq.wb_nack
        s.fanout_nack_vector = CallerIfcCL(Type=object)
        s.fanout_nack_vector //= s.vector_iq.wb_nack
        s.fanout_nack_mem = CallerIfcCL(Type=object)
        s.fanout_nack_mem //= s.mem_iq.wb_nack

        # -------------------------------------------------------------------
        # Layer 4: @update_once — fan out broadcast_wakeup to all clusters
        # Reads pending_broadcasts (set by _wb_wakeup_agg), calls each
        # cluster's wb_wakeup(mask) via CallerIfcCL, clears the count.
        # -------------------------------------------------------------------
        @update_once
        def up_fanout_wakeup():
            for bi in range(s.cfg_max_broadcasts):
                if bi >= s.pending_broadcasts_count:
                    break
                p_gid, p_seq, mask = s.pending_broadcasts[bi]
                s.fanout_wakeup_int(p_gid, p_seq, mask)
                s.fanout_wakeup_float(p_gid, p_seq, mask)
                s.fanout_wakeup_branch(p_gid, p_seq, mask)
                s.fanout_wakeup_vector(p_gid, p_seq, mask)
                s.fanout_wakeup_mem(p_gid, p_seq, mask)
            s.pending_broadcasts_count = 0

        s.up_fanout_wakeup = up_fanout_wakeup

        # -------------------------------------------------------------------
        # Layer 4: @update_once — fan out broadcast_nack to all clusters
        # -------------------------------------------------------------------
        @update_once
        def up_fanout_nack():
            for ni in range(s.cfg_max_broadcasts):
                if ni >= s.pending_nack_broadcasts_count:
                    break
                p_gid, p_seq, mask = s.pending_nack_broadcasts[ni]
                s.fanout_nack_int(p_gid, p_seq, mask)
                s.fanout_nack_float(p_gid, p_seq, mask)
                s.fanout_nack_branch(p_gid, p_seq, mask)
                s.fanout_nack_vector(p_gid, p_seq, mask)
                s.fanout_nack_mem(p_gid, p_seq, mask)
            s.pending_nack_broadcasts_count = 0

        s.up_fanout_nack = up_fanout_nack

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL (broadcast to ALL clusters)
        # ADR 0034: Buffers (tid, seqnum) to pending_squash_updates for
        # the SRE state machine. The broadcast to clusters is kept as a
        # no-op (clusters' ic_squash is a no-op; squash detection is via
        # SRE shadow distributed by up_distribute_sre_shadow).
        # -------------------------------------------------------------------
        def _squash_method(seqnum, tid):
            if s.pending_squash_updates_count < s.cfg_squash_width:
                s.pending_squash_updates[s.pending_squash_updates_count] = (
                    tid,
                    seqnum,
                )
                s.pending_squash_updates_count += 1
            for ci in range(s.cfg_num_clusters):
                _get_cluster_by_index(ci).ic_squash(seqnum, tid)

        def _squash_rdy():
            # R20: reference pending_squash_updates (array via len() + count).
            # ADR 0034 §3: per-cycle squash updates are bounded by SquashWidth,
            # and cfg_squash_width = SquashWidth (8) exactly matches that bound.
            # The buffer is drained to count=0 by up_commit_sre (@update_ff)
            # each cycle, so the live capacity check is always True at rdy-eval
            # time (start of cycle, count==0). This is the memiq live-check
            # pattern: honest always-True-because-correctly-sized, so a squash
            # update is never dropped (dropping one would miss an SRE state
            # transition — ADR 0034 §3).
            return (
                len(s.pending_squash_updates) > s.pending_squash_updates_count
            )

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
            if (
                0 <= tid < s.cfg_max_threads
                and 0 <= sre_id < s.cfg_num_sres
                and s.pending_sre_decrements_count < s.cfg_max_completions
            ):
                s.pending_sre_decrements[s.pending_sre_decrements_count] = (
                    tid,
                    sre_id,
                )
                s.pending_sre_decrements_count += 1

        def _sre_decrement_rdy():
            # R20: reference pending_sre_decrements (array via len() + count).
            # ADR 0034 §2: per-cycle decrements are bounded by the completion
            # width (num FUs + LSQ ports), and cfg_max_completions = IQSize (64)
            # is far larger. The buffer is drained to count=0 by up_commit_sre
            # (@update_ff) each cycle, so the live capacity check is always True
            # at rdy-eval time. This is the memiq live-check pattern: honest
            # always-True-because-correctly-sized, so a decrement is never
            # dropped (dropping one would prevent SRE drain-to-IDLE —
            # ADR 0034 §2).
            return (
                len(s.pending_sre_decrements) > s.pending_sre_decrements_count
            )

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
                work = [None] * s.cfg_num_sres
                for sid in range(s.cfg_num_sres):
                    sre = s.state_sre_list[tid][sid]
                    work[sid] = {
                        "state": sre["state"],
                        "oldest": sre["oldest"],
                        "youngest": sre["youngest"],
                        "boundary": sre["boundary"],
                        "counter": sre["counter"],
                    }
                # Apply pending squash updates combinationally
                for si in range(s.cfg_squash_width):
                    if si >= s.pending_squash_updates_count:
                        break
                    sq_tid, sq_seqnum = s.pending_squash_updates[si]
                    if sq_tid == tid:
                        _apply_squash_to_sres(work, sq_seqnum)
                # Extract shadow {state, boundary} and distribute to clusters
                shadow = [None] * s.cfg_num_sres
                for si in range(s.cfg_num_sres):
                    w = work[si]
                    shadow[si] = {
                        "state": w["state"],
                        "boundary": w["boundary"],
                    }
                for ci in range(s.cfg_num_clusters):
                    cluster_iq = _get_cluster_by_index(ci)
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
                # construct init (pre-allocated arrays + count = 0).
                s.pending_broadcasts = [None] * s.cfg_max_broadcasts
                s.pending_broadcasts_count = 0
                s.pending_nack_broadcasts = [None] * s.cfg_max_broadcasts
                s.pending_nack_broadcasts_count = 0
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
                # R17: reset pending SRE buffers to match construct init.
                s.pending_squash_updates = [None] * s.cfg_squash_width
                s.pending_squash_updates_count = 0
                s.pending_sre_increments = [None] * s.cfg_max_sre_increments
                s.pending_sre_increments_count = 0
                s.pending_sre_decrements = [None] * s.cfg_max_completions
                s.pending_sre_decrements_count = 0
                s.pending_sre_allocations = [None] * s.cfg_max_sre_allocations
                s.pending_sre_allocations_count = 0
            else:
                # 1. Apply SRE allocations (IDLE → DISPATCHING)
                for ai in range(s.cfg_max_sre_allocations):
                    if ai >= s.pending_sre_allocations_count:
                        break
                    atid, asid, aseq = s.pending_sre_allocations[ai]
                    sre = s.state_sre_list[atid][asid]
                    sre["state"] = 1  # DISPATCHING
                    sre["oldest"] = aseq
                    sre["youngest"] = aseq
                    sre["boundary"] = 0
                    sre["counter"] = 0
                    s.state_dispatching_sre_id[atid] = asid
                s.pending_sre_allocations_count = 0

                # 2. Apply counter increments + youngest updates
                for ii in range(s.cfg_max_sre_increments):
                    if ii >= s.pending_sre_increments_count:
                        break
                    itid, isid, iseq = s.pending_sre_increments[ii]
                    sre = s.state_sre_list[itid][isid]
                    sre["counter"] += 1
                    if sre["state"] == 1:  # DISPATCHING
                        sre["youngest"] = iseq
                s.pending_sre_increments_count = 0

                # 3. Apply squash updates (SRE state machine transitions)
                for si in range(s.cfg_squash_width):
                    if si >= s.pending_squash_updates_count:
                        break
                    stid, sseq = s.pending_squash_updates[si]
                    _apply_squash_to_sres(s.state_sre_list[stid], sseq)
                    # Clear dispatching_sre_id if the DISPATCHING SRE went SQUASHING
                    for sid in range(s.cfg_num_sres):
                        if (
                            s.state_sre_list[stid][sid]["state"] == 2
                            and s.state_dispatching_sre_id[stid] == sid
                        ):
                            s.state_dispatching_sre_id[stid] = -1
                s.pending_squash_updates_count = 0

                # 4. Apply counter decrements + drain detection (SQUASHING → IDLE)
                for di in range(s.cfg_max_completions):
                    if di >= s.pending_sre_decrements_count:
                        break
                    dtid, dsid = s.pending_sre_decrements[di]
                    sre = s.state_sre_list[dtid][dsid]
                    if sre["counter"] > 0:
                        sre["counter"] -= 1
                        if sre["counter"] == 0 and sre["state"] == 2:
                            sre["state"] = 0  # IDLE
                            sre["boundary"] = 0
                            sre["oldest"] = 0
                            sre["youngest"] = 0
                s.pending_sre_decrements_count = 0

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
