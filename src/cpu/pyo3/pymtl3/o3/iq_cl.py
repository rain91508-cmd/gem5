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
  - iq_set_dependency(producer_global_id, consumer_global_id, src_idx)  (Dispatch → IQ)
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

from dataclasses import dataclass
from typing import List, Tuple

from .branch_iq_cl import BranchIQCL
from .float_iq_cl import FloatIQCL
from .int_iq_cl import IntIQCL, IntIQCfg
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.commit_rob_ifc import SreThreadShadow
from .interfaces.dispatch_iq_ifc import IQDispatchReq
from .mem_iq_cl import MemIQCL, MemIQCfg
from .params import O3Params as P
from .params import get_cluster_for_opclass
from .rob_cl import SreShadowEntry
from .vector_iq_cl import VectorIQCL

# ADR 0033 §1: cluster bases are sourced from O3Params.Cluster_Base_*
# (single source of truth, shared with dispatch_cl.py).


def _resolve_producer_cluster(global_id):
    """ADR 0033 §1: resolve producer_global_id to (cluster_id, local_idx).

    Global ID ranges:
      Int    0..23   (base 0)
      Mem    24..35  (base 24)
      Branch 36..43  (base 36)
      Float  44..55  (base 44)
      Vector 56..63  (base 56)

    Returns (cluster_id, local_idx). cluster_id is the Cluster_*
    enum (0..4), which also indexes the parent's CallerIfcCL fanout
    arrays; the cluster's state is read through the typed accessors
    on IQCL (_cluster_iq_size / _cluster_entry / _cluster_pending_*),
    never through a polymorphic cluster object.
    """
    if P.Cluster_Base_Int <= global_id < P.Cluster_Base_Mem:
        return P.Cluster_Int, global_id - P.Cluster_Base_Int
    elif P.Cluster_Base_Mem <= global_id < P.Cluster_Base_Branch:
        return P.Cluster_Mem, global_id - P.Cluster_Base_Mem
    elif P.Cluster_Base_Branch <= global_id < P.Cluster_Base_Float:
        return P.Cluster_Branch, global_id - P.Cluster_Base_Branch
    elif P.Cluster_Base_Float <= global_id < P.Cluster_Base_Vector:
        return P.Cluster_Float, global_id - P.Cluster_Base_Float
    elif P.Cluster_Base_Vector <= global_id < 64:
        return P.Cluster_Vector, global_id - P.Cluster_Base_Vector
    else:
        return -1, -1  # out of range

# -------------------------------------------------------------------
# R26: CallerIfcCL pass-through fanout arrays (the "outbound"
# complement of the inbound CalleeIfcCL ports below). Each element is
# //=-wired to the corresponding cluster's CalleeIfcCL so ALL
# child-callee calls go through parent-level CallerIfcCL ports
# (1-level alias rule, ADR 0033 §2 Q16 house pattern). Indexed by
# cluster_id enum: P.Cluster_Int=0, P.Cluster_Float=1,
# P.Cluster_Branch=2, P.Cluster_Vector=3, P.Cluster_Mem=4.
# -------------------------------------------------------------------


@dataclass(frozen=True)
class IQCfg:
    iq_size_int: int = P.IQSize_Int
    iq_size_float: int = P.IQSize_Float
    iq_size_branch: int = P.IQSize_Branch
    iq_size_vector: int = P.IQSize_Vector
    iq_size_mem: int = P.IQSize_Mem
    max_threads: int = P.MaxThreads
    num_sres: int = 4
    max_broadcasts_per_cycle: int = P.IssueWidth * 5
    num_clusters: int = 5
    max_pending_inserts: int = P.MaxWidth


class IQCL(Component):
    """Issue Queue parent — composes 5 per-cluster IQs (ADR 0033)."""

    def _iq_set_dependency_method(s,
        producer_global_id, consumer_global_id, src_idx=0
    ):
        # Producer: set bit in consumer_mask. The routing (src_idx)
        # determines which consumer entry receives the dependency:
        # src_idx=0 (RS1) -> primary (STA/AMO/SC), src_idx=1 (RS2) ->
        # paired STD. This lets STA/STD issue independently.
        producer_cluster_id, producer_local_idx = (
            _resolve_producer_cluster(producer_global_id)
        )
        producer_seqnum = 0
        producer_in_flight = False
        # Resolve consumer and apply routing (target consumer entry)
        consumer_cluster_id, consumer_local_idx = (
            _resolve_producer_cluster(consumer_global_id)
        )
        target_consumer_local_idx = consumer_local_idx
        target_consumer_global_id = consumer_global_id
        dual_register_std = False
        dual_std_local_idx = -1
        dual_std_global_id = -1
        if (
            src_idx == 1
            and P.Cluster_Base_Mem
            <= consumer_global_id
            < P.Cluster_Base_Branch
        ):
            c_entry = s.mem_iq.state_entries[consumer_local_idx]
            if c_entry.valid:
                c_uop = c_entry.uop_type
                if c_uop == "STA":
                    std_idx = c_entry.paired_idx
                    if 0 <= std_idx < s.mem_iq.cfg_iq_size:
                        target_consumer_local_idx = std_idx
                        target_consumer_global_id = (
                            s.mem_iq.cfg_cluster_base + std_idx
                        )
                elif c_uop in ("AMO", "SC"):
                    std_idx = c_entry.paired_idx
                    if 0 <= std_idx < s.mem_iq.cfg_iq_size:
                        dual_register_std = True
                        dual_std_local_idx = std_idx
                        dual_std_global_id = (
                            s.mem_iq.cfg_cluster_base + std_idx
                        )
            else:
                # Same-cycle dispatch: look up paired STD from pending_inserts
                # R_FV02: range bound is parent-level cfg_ MAX; the count
                # guard bounds the body.
                for pit_i in range(s.cfg_max_pending_inserts):
                    if pit_i >= s.mem_iq.pending_inserts_count:
                        break
                    pit = s.mem_iq.pending_inserts[pit_i]
                    pidx, sidx, preq = pit[0], pit[1], pit[-1]
                    if pidx == consumer_local_idx and sidx >= 0:
                        if preq.is_store:
                            is_amo = preq.is_load
                            is_sc = preq.is_sc
                            if is_amo or is_sc:
                                dual_register_std = True
                                dual_std_local_idx = sidx
                                dual_std_global_id = (
                                    s.mem_iq.cfg_cluster_base + sidx
                                )
                            else:
                                target_consumer_local_idx = sidx
                                target_consumer_global_id = (
                                    s.mem_iq.cfg_cluster_base + sidx
                                )
                        break
        # Register consumer on producer (set consumer_mask bit). R26:
        # child-callee calls go through the parent-level CallerIfcCL
        # pass-throughs (add_consumer_fanout / increment_src_count_fanout).
        # BT4 (T3-gamma, gamma-3): the producer/consumer state reads
        # go through the typed per-cluster accessors below, not a
        # polymorphic cluster object (the five cluster classes are
        # unrelated, so no single return type states the object).
        if (
            producer_cluster_id >= 0
            and 0
            <= producer_local_idx
            < s._cluster_iq_size(producer_cluster_id)
        ):
            s.add_consumer_fanout[producer_cluster_id](
                producer_local_idx, target_consumer_global_id
            )
            if dual_register_std:
                s.add_consumer_fanout[producer_cluster_id](
                    producer_local_idx, dual_std_global_id
                )
            # Look up producer's seqnum for stale-wakeup filtering.
            p_valid, p_seqnum = s._cluster_entry(
                producer_cluster_id, producer_local_idx
            )
            if p_valid:
                producer_seqnum = p_seqnum
                producer_in_flight = True
            else:
                # Check pending_inserts (same-cycle dispatch). R_FV02:
                # range bound is parent-level cfg_ MAX; the count guard
                # bounds the body. The match accessor returns the
                # matched request's seqnum (0 when the request carries
                # no instruction); producer_seqnum is still its initial
                # 0 in this leg, so the assignment is the body's own.
                for pit_i in range(s.cfg_max_pending_inserts):
                    if pit_i >= s._cluster_pending_count(
                        producer_cluster_id
                    ):
                        break
                    matched, m_seqnum = s._cluster_pending_match(
                        producer_cluster_id, pit_i, producer_local_idx
                    )
                    if matched:
                        producer_seqnum = m_seqnum
                        producer_in_flight = True
                        break
        # Consumer: increment pending_src_count
        if producer_in_flight:
            if (
                consumer_cluster_id >= 0
                and 0
                <= target_consumer_local_idx
                < s._cluster_iq_size(consumer_cluster_id)
            ):
                s.increment_src_count_fanout[consumer_cluster_id](
                    target_consumer_local_idx,
                    producer_global_id,
                    producer_seqnum,
                )
                if (
                    dual_register_std
                    and 0
                    <= dual_std_local_idx
                    < s._cluster_iq_size(consumer_cluster_id)
                ):
                    s.increment_src_count_fanout[consumer_cluster_id](
                        dual_std_local_idx,
                        producer_global_id,
                        producer_seqnum,
                    )

    # BT4 (T3-gamma, gamma-3): the per-cluster state reads of
    # _iq_set_dependency_method, split into typed accessors. The
    # five cluster classes are unrelated (Float/Branch/Vector
    # derive from IntIQCL; MemIQCL stands alone), so the old
    # _get_cluster_iq handed the body a polymorphic object no
    # single return type can state. Each accessor branches over
    # the five children itself (the else leg serves Int and the
    # out-of-range -1 exactly as the old helper did) and returns
    # only the scalar fields the body reads.
    def _cluster_iq_size(s, cluster_id) -> int:
        if cluster_id == P.Cluster_Float:
            return s.float_iq.cfg_iq_size
        elif cluster_id == P.Cluster_Branch:
            return s.branch_iq.cfg_iq_size
        elif cluster_id == P.Cluster_Vector:
            return s.vector_iq.cfg_iq_size
        elif cluster_id == P.Cluster_Mem:
            return s.mem_iq.cfg_iq_size
        else:
            return s.int_iq.cfg_iq_size

    def _cluster_entry(s, cluster_id, idx) -> Tuple[bool, int]:
        # The Mem cluster's entry record (MemIQEntry) is a
        # different class from the Int family's (IntIQEntry,
        # carried by Int and its Float/Branch/Vector subclasses),
        # so the Mem leg returns its scalars directly; the Int
        # family's four legs share one record and one local.
        if cluster_id == P.Cluster_Mem:
            _me = s.mem_iq.state_entries[idx]
            return _me.valid, _me.seqnum
        if cluster_id == P.Cluster_Float:
            entry = s.float_iq.state_entries[idx]
        elif cluster_id == P.Cluster_Branch:
            entry = s.branch_iq.state_entries[idx]
        elif cluster_id == P.Cluster_Vector:
            entry = s.vector_iq.state_entries[idx]
        else:
            entry = s.int_iq.state_entries[idx]
        return entry.valid, entry.seqnum

    def _cluster_pending_count(s, cluster_id) -> int:
        if cluster_id == P.Cluster_Float:
            return s.float_iq.pending_inserts_count
        elif cluster_id == P.Cluster_Branch:
            return s.branch_iq.pending_inserts_count
        elif cluster_id == P.Cluster_Vector:
            return s.vector_iq.pending_inserts_count
        elif cluster_id == P.Cluster_Mem:
            return s.mem_iq.pending_inserts_count
        else:
            return s.int_iq.pending_inserts_count

    def _cluster_pending_match(
        s, cluster_id, i, idx
    ) -> Tuple[bool, int]:
        # The pending tuple's shape differs per cluster family
        # (Int: (idx, req); Mem: (sta_idx, std_idx, req)), so no
        # accessor can return the tuple itself under one type.
        # The body reads only the first element (the local index)
        # and the last (the request), so the match is evaluated
        # here: (True, seqnum) for a match whose request carries
        # an instruction, (True, 0) for a match without one,
        # (False, 0) for no match at this slot.
        if cluster_id == P.Cluster_Mem:
            _pm = s.mem_iq.pending_inserts[i]
            if _pm is None or _pm[0] != idx:
                return False, 0
            req = _pm[-1]  # req is last element
        else:
            if cluster_id == P.Cluster_Float:
                pit = s.float_iq.pending_inserts[i]
            elif cluster_id == P.Cluster_Branch:
                pit = s.branch_iq.pending_inserts[i]
            elif cluster_id == P.Cluster_Vector:
                pit = s.vector_iq.pending_inserts[i]
            else:
                pit = s.int_iq.pending_inserts[i]
            if pit is None or pit[0] != idx:
                return False, 0
            req = pit[-1]  # req is last element
        if req.inst is None:
            return True, 0
        return True, req.inst.seqnum

    # cl_check: const_func

    def construct(s, cfg: IQCfg = IQCfg()):
        s.cfg_max_threads = cfg.max_threads
        s.cfg_iq_size_int = cfg.iq_size_int
        s.cfg_iq_size_float = cfg.iq_size_float
        s.cfg_iq_size_branch = cfg.iq_size_branch
        s.cfg_iq_size_vector = cfg.iq_size_vector
        s.cfg_iq_size_mem = cfg.iq_size_mem
        s.cfg_num_sres = cfg.num_sres
        s.cfg_max_broadcasts_per_cycle = cfg.max_broadcasts_per_cycle
        s.cfg_num_clusters = cfg.num_clusters
        s.cfg_max_pending_inserts = cfg.max_pending_inserts

        # -------------------------------------------------------------------
        # ADR 0034 §2: SRE state lives in the ROB. The IQ parent queries
        # the ROB's rob_sre_query CallerIfcCL each cycle (always-ready,
        # no gating) to refresh the shadow {state, boundary} for all
        # threads, then distributes it to all cluster IQs for the
        # issue-time squash check. No counter, no drain detection in IQ.
        # -------------------------------------------------------------------
        s.rob_sre_query = CallerIfcCL()

        # The declared return rides this wrapper - the
        # port's Type= form cannot carry a List[...]
        # return (Commit's rob_sre_query precedent).
        def _rob_sre_query() -> List[SreThreadShadow]:
            return s.rob_sre_query()

        # -------------------------------------------------------------------
        # 5 cluster IQ sub-components with cfg_cluster_base (ADR 0033 §1)
        # -------------------------------------------------------------------
        s.int_iq = IntIQCL(  # cl_check: allow=R30
            cfg=IntIQCfg(
                iq_size=cfg.iq_size_int,
                max_threads=cfg.max_threads,
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                num_phys_regs=P.NumPhysIntRegs,
                issue_width=P.IssueWidth_Int,
                cluster_base=P.Cluster_Base_Int,
                serialize_branches=False,
                max_pending_inserts=P.MaxWidth,
                max_pending_add_consumers=P.MaxWidth * P.MaxSrcRegs,
                max_pending_increment_src_counts=P.MaxWidth
                * P.MaxSrcRegs,
                max_pending_fu_real_completes=P.IssueWidth,
                max_pending_fu_early_completes=P.IssueWidth,
                max_pending_fu_nacks=P.IssueWidth,
                max_pending_wakeups=P.IssueWidth * 5,
                max_pending_nacks=P.IssueWidth * 5,
                max_sb_pending_unset=P.MaxWidth
                * P.MaxDestRegs,
            )
        )
        s.float_iq = FloatIQCL(
            cfg=IntIQCfg(
                iq_size=cfg.iq_size_float,
                max_threads=cfg.max_threads,
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                num_phys_regs=P.NumPhysFloatRegs,
                issue_width=P.IssueWidth_Float,
                cluster_base=P.Cluster_Base_Float,
                serialize_branches=False,
                max_pending_inserts=P.MaxWidth,
                max_pending_add_consumers=P.MaxWidth * P.MaxSrcRegs,
                max_pending_increment_src_counts=P.MaxWidth
                * P.MaxSrcRegs,
                max_pending_fu_real_completes=P.IssueWidth,
                max_pending_fu_early_completes=P.IssueWidth,
                max_pending_fu_nacks=P.IssueWidth,
                max_pending_wakeups=P.IssueWidth * 5,
                max_pending_nacks=P.IssueWidth * 5,
                max_sb_pending_unset=P.MaxWidth
                * P.MaxDestRegs,
            )
        )
        s.branch_iq = BranchIQCL(
            cfg=IntIQCfg(
                iq_size=cfg.iq_size_branch,
                max_threads=cfg.max_threads,
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                num_phys_regs=P.NumPhysIntRegs,
                issue_width=P.IssueWidth_Branch,
                cluster_base=P.Cluster_Base_Branch,
                serialize_branches=True,
                max_pending_inserts=P.MaxWidth,
                max_pending_add_consumers=P.MaxWidth * P.MaxSrcRegs,
                max_pending_increment_src_counts=P.MaxWidth
                * P.MaxSrcRegs,
                max_pending_fu_real_completes=P.IssueWidth,
                max_pending_fu_early_completes=P.IssueWidth,
                max_pending_fu_nacks=P.IssueWidth,
                max_pending_wakeups=P.IssueWidth * 5,
                max_pending_nacks=P.IssueWidth * 5,
                max_sb_pending_unset=P.MaxWidth
                * P.MaxDestRegs,
            )
        )
        s.vector_iq = VectorIQCL(
            cfg=IntIQCfg(
                iq_size=cfg.iq_size_vector,
                max_threads=cfg.max_threads,
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                num_phys_regs=P.NumPhysVecRegs,
                issue_width=P.IssueWidth_Vector,
                cluster_base=P.Cluster_Base_Vector,
                serialize_branches=False,
                max_pending_inserts=P.MaxWidth,
                max_pending_add_consumers=P.MaxWidth * P.MaxSrcRegs,
                max_pending_increment_src_counts=P.MaxWidth
                * P.MaxSrcRegs,
                max_pending_fu_real_completes=P.IssueWidth,
                max_pending_fu_early_completes=P.IssueWidth,
                max_pending_fu_nacks=P.IssueWidth,
                max_pending_wakeups=P.IssueWidth * 5,
                max_pending_nacks=P.IssueWidth * 5,
                max_sb_pending_unset=P.MaxWidth
                * P.MaxDestRegs,
            )
        )
        s.mem_iq = MemIQCL(  # cl_check: allow=R30
            cfg=MemIQCfg(
                iq_size=cfg.iq_size_mem,
                max_threads=cfg.max_threads,
                max_src_regs=P.MaxSrcRegs,
                max_dest_regs=P.MaxDestRegs,
                num_phys_regs=P.NumPhysIntRegs,
                issue_width=P.NumFUs_Mem,
                cluster_base=P.Cluster_Base_Mem,
                dispatch_width=P.MaxWidth,
                max_sb_pending_unset=P.MaxWidth
                * P.MaxDestRegs,
            )
        )

        # -------------------------------------------------------------------
        # Routing helpers
        # -------------------------------------------------------------------
        # cl_check: const_func
        s.wb_wakeup_fanout = [CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)]
        s.wb_nack_fanout = [CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)]
        s.iq_dispatch_fanout = [CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)]
        s.fu_real_complete_fanout = [
            CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)
        ]
        s.fu_early_complete_fanout = [
            CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)
        ]
        s.fu_nack_fanout = [CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)]
        s.add_consumer_fanout = [CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)]
        s.increment_src_count_fanout = [
            CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)
        ]
        s.ic_squash_fanout = [CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)]
        s.set_sre_shadow_fanout = [CallerIfcCL(Type=object) for _ in range(cfg.num_clusters)]

        # Wire each fanout element to its cluster's CalleeIfcCL. The local
        # tuple is indexed 0..4 in cluster_id enum order (Int, Float, Branch,
        # Vector, Mem).
        _fanout_clusters = (
            s.int_iq,
            s.float_iq,
            s.branch_iq,
            s.vector_iq,
            s.mem_iq,
        )
        for ci in range(s.cfg_num_clusters):
            s.wb_wakeup_fanout[ci] //= _fanout_clusters[ci].wb_wakeup
            s.wb_nack_fanout[ci] //= _fanout_clusters[ci].wb_nack
            s.iq_dispatch_fanout[ci] //= _fanout_clusters[ci].iq_dispatch
            s.fu_real_complete_fanout[ci] //= _fanout_clusters[
                ci
            ].fu_real_complete
            s.fu_early_complete_fanout[ci] //= _fanout_clusters[
                ci
            ].fu_early_complete
            s.fu_nack_fanout[ci] //= _fanout_clusters[ci].fu_nack
            s.add_consumer_fanout[ci] //= _fanout_clusters[ci].add_consumer
            s.increment_src_count_fanout[ci] //= _fanout_clusters[
                ci
            ].increment_src_count
            s.ic_squash_fanout[ci] //= _fanout_clusters[ci].ic_squash
            s.set_sre_shadow_fanout[ci] //= _fanout_clusters[ci].set_sre_shadow

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL (ADR 0033 §2 — batched)
        # Signature: iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]
        #
        # Groups reqs by target cluster (via op_class → cluster_id), issues
        # one batched call per non-empty cluster, concatenates results in
        # original req order. Returns one local index per req (STA index for
        # stores). Caller (Dispatch) computes global_id = cluster_base + idx.
        # -------------------------------------------------------------------
        def _dispatch_method(reqs: List[IQDispatchReq]):
            # Group req indices by target cluster_id.
            # HW-friendly bucketing (CL_MODELING_CHECKLIST R24 + "Iteration
            # order is intentional"): replaces a Python dict with parallel
            # pre-allocated arrays + a small-CAM membership scan. The
            # distinct-cluster list is in deterministic first-seen order,
            # which matches Python 3.7+ dict insertion order, so behavior
            # is identical to the prior dict-based version. (The results
            # array is indexed by orig_idx, so cluster iteration order
            # does not affect the output regardless.)
            # R24/R_FV02/R_FV04: fixed pre-allocated arrays + counts (no
            # .append, no comprehensions). Rows are built with list-multiply
            # + fill loop (dispatch_cl.py:933-935 pattern).
            distinct_clusters = [-1] * s.cfg_num_clusters
            bucket_reqs = [None] * s.cfg_num_clusters
            bucket_orig_idx = [None] * s.cfg_num_clusters
            for _c in range(s.cfg_num_clusters):
                bucket_reqs[_c] = [None] * s.cfg_max_pending_inserts
                bucket_orig_idx[_c] = [None] * s.cfg_max_pending_inserts
            bucket_counts = [0] * s.cfg_num_clusters
            num_distinct = 0

            for orig_idx in range(s.cfg_max_pending_inserts):
                if orig_idx >= len(reqs):
                    break
                req = reqs[orig_idx]
                op_class = req.inst.op_class if req.inst else ""
                # ADR 0040: SYSTEM_PRIV (SRET/MRET/MNRET) decodes with
                # opClass "IntAluOp" but must route to the Branch cluster's
                # dedicated CSR SFU. Dispatch already resolved the category
                # marker before calling iq_dispatch; re-apply it here so the
                # IQ parent's own cluster re-derivation (ADR 0033 §2 routing)
                # agrees with Dispatch's cluster_id.
                if (
                    req.inst is not None
                    and req.inst.category == "SYSTEM_PRIV"
                ):
                    op_class = P.OpClass_SYSTEM_PRIV_ROUTE
                cluster_id = get_cluster_for_opclass(op_class)
                # Plan-set Part A (IQ-STALL-1): NoOp / No_OpClass →
                # Cluster_Int. get_cluster_for_opclass returns -1 for
                # No_OpClass (fence / fence.i / sfence.vma / nops). Python
                # negative indexing would alias iq_dispatch_fanout[-1] →
                # fanout[4] = MEM IQ (Cluster_Mem=4), leaking the entry into
                # the mem IQ and deadlocking the pipeline. Normalize -1 →
                # Cluster_Int BEFORE the small-CAM bucketing / fanout
                # indexing, restoring IQ_Block_Spec §5.1 ("Unmapped opClass →
                # default route to IntIQ") + dispatch_cl.py:818/997 precedent
                # + baseline s._get_cluster_iq(-1) → int_iq.
                if cluster_id < 0:
                    cluster_id = P.Cluster_Int
                # Small-CAM lookup (NumClusters is tiny, ≤5).
                b_idx = -1
                for k in range(s.cfg_num_clusters):
                    if k >= num_distinct:
                        break
                    if distinct_clusters[k] == cluster_id:
                        b_idx = k
                        break
                if b_idx < 0:
                    b_idx = num_distinct
                    distinct_clusters[b_idx] = cluster_id
                    num_distinct += 1
                bucket_reqs[b_idx][bucket_counts[b_idx]] = req
                bucket_orig_idx[b_idx][bucket_counts[b_idx]] = orig_idx
                bucket_counts[b_idx] += 1

            # Result array, one local index per req (default -1 = not allocated)
            results = [-1] * len(reqs)

            # ADR 0034 §2: SRE ID is assigned by the ROB at insert time and
            # threaded through Rename → Dispatch → here (req.sre_id). No SRE
            # state machine in the IQ parent — the ROB owns it.

            # One batched iq_dispatch call per non-empty cluster, in
            # deterministic first-seen order. R26: call through the
            # parent-level CallerIfcCL pass-through (iq_dispatch_fanout);
            # the compact slice (R24-safe) preserves the cluster's expected
            # list-of-len(reqs) contract (no cluster signature change).
            for b_idx in range(s.cfg_num_clusters):
                if b_idx >= num_distinct:
                    break
                cluster_id = distinct_clusters[b_idx]
                cluster_indices = s.iq_dispatch_fanout[cluster_id](
                    bucket_reqs[b_idx][: bucket_counts[b_idx]]
                )
                # Place returned indices back in original-order results array
                for i in range(s.cfg_max_pending_inserts):
                    if i >= bucket_counts[b_idx]:
                        break
                    if i >= len(cluster_indices):
                        break
                    results[bucket_orig_idx[b_idx][i]] = cluster_indices[i]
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
            s.fu_real_complete_fanout[cluster_id](iq_local_id)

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
        # D4-race fix: producer_seqnum (None when the caller doesn't carry
        # it, e.g. FUPool) is forwarded to the cluster IQ, which suppresses
        # the broadcast on seqnum mismatch (recycled local index).
        # -------------------------------------------------------------------
        def _fu_early_complete_method(
            cluster_id, iq_local_id, producer_seqnum=None
        ):
            s.fu_early_complete_fanout[cluster_id](
                iq_local_id, producer_seqnum
            )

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
            s.fu_nack_fanout[cluster_id](iq_local_id)

        def _fu_nack_rdy():
            return True

        s.fu_nack = CalleeIfcCL(
            method=_fu_nack_method,
            rdy=_fu_nack_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: iq_set_dependency CalleeIfcCL (ADR 0033 §3, §4, §11)
        # Signature: iq_set_dependency(producer_global_id, consumer_global_id, src_idx) -> None
        #
        # ADR 0027 STA/STD source dependency split: for store-type entries
        # (STA/AMO/SC) with src_idx == 1 (RS2 = store data), redirect
        # add_consumer + increment_src_count to the paired STD entry. The
        # primary only needs RS1 (base address) for AddressCalcFU; RS2 data
        # is delivered to the LSQ separately by the STD path. This allows
        # STA and STD to issue independently (STA when RS1 ready, STD when
        # RS2 ready).
        #
        # Resolves producer's cluster from global_id range, computes local_idx,
        # routes to cluster's add_consumer(producer_local_idx, target_consumer_gid).
        # ALSO resolves consumer's cluster, routes to increment_src_count.
        #
        # Seqnum-based stale-wakeup filtering: the producer's seqnum is looked
        # up from the producer cluster's state (state_entries if committed, or
        # pending_inserts if same-cycle dispatch). This seqnum is passed to
        # increment_src_count so the consumer can filter stale wakeups from
        # recycled producer slots (same gid, different instruction).
        # -------------------------------------------------------------------
        def _iq_set_dependency_rdy():
            return True

        s.iq_set_dependency = CalleeIfcCL(
            method=s._iq_set_dependency_method,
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
        # R20/R24/R_FV02: fixed pre-allocated broadcast buffers + count (no
        # .append). Sized to cfg_max_broadcasts_per_cycle = IssueWidth × 5
        # (all 5 clusters), matching each cluster's cfg_max_pending_wakeups.
        s.pending_broadcasts = [None] * s.cfg_max_broadcasts_per_cycle
        s.pending_broadcasts_count = 0
        s.pending_nack_broadcasts = [None] * s.cfg_max_broadcasts_per_cycle
        s.pending_nack_broadcasts_count = 0

        def _wakeup_agg_method(producer_gid, producer_seqnum, mask):
            s.pending_broadcasts[s.pending_broadcasts_count] = (
                producer_gid,
                producer_seqnum,
                mask,
            )
            s.pending_broadcasts_count += 1

        def _wakeup_agg_rdy():
            # R20: reference pending_broadcasts (the array) so the rdy guard
            # ties to the pending buffer availability.
            return s.pending_broadcasts_count < len(s.pending_broadcasts)

        def _nack_agg_method(producer_gid, producer_seqnum, mask):
            s.pending_nack_broadcasts[s.pending_nack_broadcasts_count] = (
                producer_gid,
                producer_seqnum,
                mask,
            )
            s.pending_nack_broadcasts_count += 1

        def _nack_agg_rdy():
            # R20: reference pending_nack_broadcasts (the array) so the rdy
            # guard ties to the pending buffer availability.
            return s.pending_nack_broadcasts_count < len(
                s.pending_nack_broadcasts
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
        # BT2-2: explicit per-cluster chains, not a loop over a
        # local holding each child in turn - the compiled
        # tree's wiring census records s.<sub>.<port> chains;
        # the loop form replayed verbatim into _init_state and
        # named a port field the child mirror does not carry
        # (a wired caller port emits no field). Same five
        # wirings, in the same order.
        s.int_iq.broadcast_wakeup //= s.wb_wakeup_agg
        s.int_iq.broadcast_nack //= s.wb_nack_agg
        s.float_iq.broadcast_wakeup //= s.wb_wakeup_agg
        s.float_iq.broadcast_nack //= s.wb_nack_agg
        s.branch_iq.broadcast_wakeup //= s.wb_wakeup_agg
        s.branch_iq.broadcast_nack //= s.wb_nack_agg
        s.vector_iq.broadcast_wakeup //= s.wb_wakeup_agg
        s.vector_iq.broadcast_nack //= s.wb_nack_agg
        s.mem_iq.broadcast_wakeup //= s.wb_wakeup_agg
        s.mem_iq.broadcast_nack //= s.wb_nack_agg

        # -------------------------------------------------------------------
        # Layer 4: @update_once — fan out broadcast_wakeup to all clusters
        # Reads pending_broadcasts (set by _wb_wakeup_agg), calls each
        # cluster's wb_wakeup(mask), clears the buffer.
        # -------------------------------------------------------------------
        @update_once
        def up_fanout_wakeup():
            # R_FV02: loop bound is cfg_ MAX; count guard bounds the body.
            for bi in range(s.cfg_max_broadcasts_per_cycle):
                if bi >= s.pending_broadcasts_count:
                    break
                p_gid, p_seq, mask = s.pending_broadcasts[bi]
                # R26: broadcast to all 5 clusters via CallerIfcCL fanout.
                for ci in range(s.cfg_num_clusters):
                    s.wb_wakeup_fanout[ci](p_gid, p_seq, mask)
            s.pending_broadcasts_count = 0  # last consumer clears

        s.up_fanout_wakeup = up_fanout_wakeup

        # -------------------------------------------------------------------
        # Layer 4: @update_once — fan out broadcast_nack to all clusters
        # -------------------------------------------------------------------
        @update_once
        def up_fanout_nack():
            # R_FV02: loop bound is cfg_ MAX; count guard bounds the body.
            for ni in range(s.cfg_max_broadcasts_per_cycle):
                if ni >= s.pending_nack_broadcasts_count:
                    break
                p_gid, p_seq, mask = s.pending_nack_broadcasts[ni]
                # R26: broadcast to all 5 clusters via CallerIfcCL fanout.
                for ci in range(s.cfg_num_clusters):
                    s.wb_nack_fanout[ci](p_gid, p_seq, mask)
            s.pending_nack_broadcasts_count = 0  # last consumer clears

        s.up_fanout_nack = up_fanout_nack

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL (broadcast to ALL clusters)
        # -------------------------------------------------------------------
        # ADR 0034 §2: ic_squash is now a no-op in the IQ parent. SRE
        # squash processing happens in the ROB (rob_squash). The shadow
        # is refreshed next cycle by up_distribute_sre_shadow querying
        # rob_sre_query. The broadcast to clusters is kept as a no-op
        # (clusters' ic_squash is a no-op; squash detection is via SRE
        # shadow).
        # -------------------------------------------------------------------
        def _squash_method(seqnum, tid):
            # R26: broadcast to all 5 clusters via CallerIfcCL fanout.
            for ci in range(s.cfg_num_clusters):
                s.ic_squash_fanout[ci](seqnum, tid)

        def _squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method,
            rdy=_squash_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 4: @update_once — distribute SRE shadow to all clusters
        # ADR 0034 §2: Queries the ROB's rob_sre_query (always-ready,
        # combinational read) to get the full per-thread SRE list, then
        # pushes a read-only shadow {state, boundary} to each cluster
        # via set_sre_shadow. No gating, no filtering — all SREs routed.
        # U(up_distribute_sre_shadow) < U(cluster.up_process) (per
        # cluster) guarantees the shadow is visible before the cluster's
        # issue-time check.
        # -------------------------------------------------------------------
        def _make_sre_shadow_entry(
            state, boundary, boundary_pos, alloc_count, tail_ptr, max_entries
        ):
            return SreShadowEntry(
                state=state,
                boundary=boundary,
                boundary_pos=boundary_pos,
                alloc_count=alloc_count,
                tail_ptr=tail_ptr,
                max_entries=max_entries,
            )

        @update_once
        def up_distribute_sre_shadow():
            # Query the ROB for the full SRE list (a SreThreadShadow
            # per thread). If unconnected (standalone IQ tests), skip —
            # clusters keep their last shadow.
            try:
                shadow_all = _rob_sre_query()
            except Exception:
                return
            if shadow_all is None:
                return
            for tid in range(s.cfg_max_threads):
                if tid >= len(shadow_all):
                    continue
                _tmeta = shadow_all[tid]
                # P7: the query returns a SreThreadShadow per thread; the
                # per-thread position meta is repeated into every shadow
                # entry so clusters (which index by sre_id) can derive
                # alloc positions locally.
                row = _tmeta.sres
                _ac = _tmeta.alloc_count
                _tp = _tmeta.tail_ptr
                _me = _tmeta.max_entries
                # R_FV04: pre-allocated shadow + count fill (no ListComp).
                shadow = [None] * s.cfg_num_sres
                n = 0
                for si in range(s.cfg_num_sres):
                    if si >= len(row):
                        break
                    shadow[n] = _make_sre_shadow_entry(
                        row[si].state,
                        row[si].boundary,
                        row[si].boundary_pos,
                        _ac,
                        _tp,
                        _me,
                    )
                    n += 1
                # Compact slice REQUIRED — clusters index _sre_shadow[sre_id]
                # guarded by sre_id < len(_sre_shadow).
                shadow = shadow[:n]
                # R26: distribute via CallerIfcCL fanout.
                for ci in range(s.cfg_num_clusters):
                    s.set_sre_shadow_fanout[ci](shadow, tid)

        s.up_distribute_sre_shadow = up_distribute_sre_shadow

        # -------------------------------------------------------------------
        # CallerIfcCL outputs (aggregated from cluster IQs)
        # These will be wired to ReadOperand by the parent IEW block.
        # -------------------------------------------------------------------
        # BT2-2: explicit plain assignment per cluster (was
        # setattr), not a loop over
        # (name, cluster) pairs - the pair list's elements are
        # differently-typed tuples in the compiled tree (each
        # cluster class is its own type there). Same five
        # registrations, in the same order.
        s.iq_issue_int = s.int_iq.iq_issue
        s.iq_issue_float = s.float_iq.iq_issue
        s.iq_issue_branch = s.branch_iq.iq_issue
        s.iq_issue_vector = s.vector_iq.iq_issue
        s.iq_issue_mem = s.mem_iq.iq_issue

        # ic_drain CalleeIfcCL REMOVED 2026-10-01 (dead-interface sweep):
        # the IEW drain broadcast FSM had no live trigger and no receiver
        # ever read its flag. See LSQ_Block_Spec.md §1.3 removal note.

        # -------------------------------------------------------------------
        # @update_ff: reset wakeup-aggregator pending buffers (R17).
        # (The surrounding up_commit_drain block was removed with the drain
        # FSM; only its reset branch — which covers wakeup-aggregator state,
        # NOT drain state — survives.)
        # -------------------------------------------------------------------
        @update_ff
        def up_ff_wakeup_agg_reset():
            if s.reset:
                # R17: reset wakeup-aggregator pending buffers to match
                # construct init (pre-allocated arrays + count).
                s.pending_broadcasts = [None] * s.cfg_max_broadcasts_per_cycle
                s.pending_broadcasts_count = 0
                s.pending_nack_broadcasts = [
                    None
                ] * s.cfg_max_broadcasts_per_cycle
                s.pending_nack_broadcasts_count = 0

        s.up_ff_wakeup_agg_reset = up_ff_wakeup_agg_reset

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
                if s.int_iq.state_entries[ei].valid:
                    used += 1
            total_free += s.cfg_iq_size_int - used
            if used > 0:
                any_used = True
            # FloatIQ
            used = 0
            for ei in range(s.cfg_iq_size_float):
                if s.float_iq.state_entries[ei].valid:
                    used += 1
            total_free += s.cfg_iq_size_float - used
            if used > 0:
                any_used = True
            # BranchIQ
            used = 0
            for ei in range(s.cfg_iq_size_branch):
                if s.branch_iq.state_entries[ei].valid:
                    used += 1
            total_free += s.cfg_iq_size_branch - used
            if used > 0:
                any_used = True
            # VectorIQ
            used = 0
            for ei in range(s.cfg_iq_size_vector):
                if s.vector_iq.state_entries[ei].valid:
                    used += 1
            total_free += s.cfg_iq_size_vector - used
            if used > 0:
                any_used = True
            # MemIQ
            used = 0
            for ei in range(s.cfg_iq_size_mem):
                if s.mem_iq.state_entries[ei].valid:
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
            # ADR 0034 §2: rob_sre_query (ROB read) runs before
            # up_distribute_sre_shadow distributes the shadow.
            M(s.rob_sre_query) < U(s.up_distribute_sre_shadow),
            # ADR 0034: up_distribute_sre_shadow distributes the shadow to
            # each cluster before the cluster's up_process reads it.
            U(s.up_distribute_sre_shadow) < U(s.int_iq.up_process),
            U(s.up_distribute_sre_shadow) < U(s.float_iq.up_process),
            U(s.up_distribute_sre_shadow) < U(s.branch_iq.up_process),
            U(s.up_distribute_sre_shadow) < U(s.vector_iq.up_process),
            U(s.up_distribute_sre_shadow) < U(s.mem_iq.up_process),
        )
