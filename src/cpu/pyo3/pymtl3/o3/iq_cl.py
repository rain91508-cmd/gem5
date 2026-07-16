"""IQCL — Issue Queue parent (2026-07-09 grilling, ADR 0028).

Composes 5 per-cluster IQ sub-components:
  IntIQCL, FloatIQCL, BranchIQCL, VectorIQCL, MemIQCL.

Routes Dispatch → cluster IQ by op_class (gem5 standard opClass strings,
mapped via params.py O3Params.get_cluster_for_opclass()). Broadcasts
wb_wake_destreg to all 5 clusters. Aggregates issue requests from all
clusters to ReadOperand.

ADR 0028: no seqnum CAM, no fu_or_lsq_done_idx, combined IQ entry.
"""

import os, sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL, CallerIfcCL, Component, M, U, update_ff, update_once,
)
from .int_iq_cl import IntIQCL
from .float_iq_cl import FloatIQCL
from .branch_iq_cl import BranchIQCL
from .vector_iq_cl import VectorIQCL
from .mem_iq_cl import MemIQCL
from .params import O3Params as P
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus


class IQCL(Component):
    """Issue Queue parent — composes 5 per-cluster IQs."""

    def construct(
        s,
        cfg_iq_size_int=P.IQSize_Int,
        cfg_iq_size_float=P.IQSize_Float,
        cfg_iq_size_branch=P.IQSize_Branch,
        cfg_iq_size_vector=P.IQSize_Vector,
        cfg_iq_size_mem=P.IQSize_Mem,
        cfg_max_threads=P.MaxThreads,
    ):
        s.cfg_max_threads = cfg_max_threads
        s.cfg_iq_size_int = cfg_iq_size_int
        s.cfg_iq_size_float = cfg_iq_size_float
        s.cfg_iq_size_branch = cfg_iq_size_branch
        s.cfg_iq_size_vector = cfg_iq_size_vector
        s.cfg_iq_size_mem = cfg_iq_size_mem
        # -------------------------------------------------------------------
        # 5 cluster IQ sub-components
        # -------------------------------------------------------------------
        s.int_iq = IntIQCL(  # cl_check: allow=R30
            cfg_iq_size=cfg_iq_size_int,
            cfg_max_threads=cfg_max_threads,
        )
        s.float_iq = FloatIQCL(
            cfg_iq_size=cfg_iq_size_float,
            cfg_max_threads=cfg_max_threads,
        )
        s.branch_iq = BranchIQCL(
            cfg_iq_size=cfg_iq_size_branch,
            cfg_max_threads=cfg_max_threads,
        )
        s.vector_iq = VectorIQCL(
            cfg_iq_size=cfg_iq_size_vector,
            cfg_max_threads=cfg_max_threads,
        )
        s.mem_iq = MemIQCL(  # cl_check: allow=R30
            cfg_iq_size=cfg_iq_size_mem,
            cfg_max_threads=cfg_max_threads,
        )

        # -------------------------------------------------------------------
        # Cluster routing: opClass string → cluster IQ via params.py mapping.
        # Uses get_cluster_for_opclass() which maps gem5-standard opClass
        # strings (IntAluOp, CondBranchOp, MemReadOp, etc.) to cluster IDs.
        # No_OpClass → -1 (NoNeedFU) — still dispatched to IntIQ (the IQ
        # detects No_OpClass and issues with fu_idx=-1 per IQ spec §3.4).
        # -------------------------------------------------------------------
        # R26: CallerIfcCL for default dispatch routing — wired to IntIQ internally
        s.iq_dispatch_default = CallerIfcCL()
        s.iq_dispatch_default //= s.int_iq.iq_dispatch

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL (routes to cluster)
        # -------------------------------------------------------------------
        def _dispatch_method(req):
            op_class = req.inst.op_class if req.inst else ''
            cluster_id = P.get_cluster_for_opclass(op_class)
            if cluster_id == P.Cluster_Float:
                # cl_check: allow=R26  IQCL is a container that delegates to sub-IQs (float/branch/vector/mem). Direct calls are an internal implementation detail; interface abstraction would add unnecessary indirection for internal dispatch routing.
                s.float_iq.iq_dispatch(req)
            elif cluster_id == P.Cluster_Branch:
                # cl_check: allow=R26  IQCL is a container that delegates to sub-IQs (float/branch/vector/mem). Direct calls are an internal implementation detail; interface abstraction would add unnecessary indirection for internal dispatch routing.
                s.branch_iq.iq_dispatch(req)
            elif cluster_id == P.Cluster_Vector:
                # cl_check: allow=R26  IQCL is a container that delegates to sub-IQs (float/branch/vector/mem). Direct calls are an internal implementation detail; interface abstraction would add unnecessary indirection for internal dispatch routing.
                s.vector_iq.iq_dispatch(req)
            elif cluster_id == P.Cluster_Mem:
                # cl_check: allow=R26  IQCL is a container that delegates to sub-IQs (float/branch/vector/mem). Direct calls are an internal implementation detail; interface abstraction would add unnecessary indirection for internal dispatch routing.
                s.mem_iq.iq_dispatch(req)
            else:
                # Cluster_Int or NoNeedFU(-1) or unknown → IntIQ
                s.iq_dispatch_default(req)

        def _dispatch_rdy():
            # IQ-1: Conservative rdy — require ALL clusters to have space.
            # The target cluster is determined by op_class at dispatch time,
            # but rdy() has no access to the request. Using `or` is permissive
            # and unsafe (dispatch could call into a full cluster, causing
            # RuntimeError or silent drop). Using `and` is conservative but
            # safe (stalls until every cluster can accept any op_class).
            return (
                s.int_iq.iq_dispatch.rdy() and
                s.float_iq.iq_dispatch.rdy() and
                s.branch_iq.iq_dispatch.rdy() and
                s.vector_iq.iq_dispatch.rdy() and
                s.mem_iq.iq_dispatch.rdy()
            )

        s.iq_dispatch = CalleeIfcCL(
            method=_dispatch_method, rdy=_dispatch_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: wb_wake_destreg CalleeIfcCL (broadcast to ALL clusters)
        # -------------------------------------------------------------------
        def _wake_method(dest_regs, decr_wb_outstanding):
            # R23: use range(N) instead of iterating list literal
            _clusters = (s.int_iq, s.float_iq, s.branch_iq, s.vector_iq, s.mem_iq)
            for ci in range(5):
                _clusters[ci].wb_wake_destreg(dest_regs, decr_wb_outstanding)

        def _wake_rdy():
            return True

        s.wb_wake_destreg = CalleeIfcCL(
            method=_wake_method, rdy=_wake_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL (broadcast to ALL clusters)
        # -------------------------------------------------------------------
        def _squash_method(seqnum, tid):
            # R23: use range(N) instead of iterating list literal
            _clusters = (s.int_iq, s.float_iq, s.branch_iq, s.vector_iq, s.mem_iq)
            for ci in range(5):
                _clusters[ci].ic_squash(seqnum, tid)

        def _squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method, rdy=_squash_rdy,
        )

        # -------------------------------------------------------------------
        # CallerIfcCL outputs (aggregated from cluster IQs)
        # These will be wired to ReadOperand by the parent IEW block.
        # For now, declared as exported ports.
        # -------------------------------------------------------------------
        # Export all cluster IQ issue ports so IEW can wire them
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
            method=_ic_drain_method(), rdy=lambda: True,
        )

        # -------------------------------------------------------------------
        # @update_ff: commit pending_ic_drain -> state_ic_drain
        # R17: if s.reset: at TOP LEVEL for checker visibility.
        # -------------------------------------------------------------------
        @update_ff
        def up_commit_drain():
            if s.reset:
                s.pending_ic_drain_valid = [False] * s.cfg_max_threads
                s.pending_ic_drain_flag = [False] * s.cfg_max_threads
                s.state_ic_drain = [False] * s.cfg_max_threads
            else:
                for tid in range(s.cfg_max_threads):
                    if s.pending_ic_drain_valid[tid]:
                        s.state_ic_drain[tid] = s.pending_ic_drain_flag[tid]
                        s.pending_ic_drain_valid[tid] = False

        s.up_commit_drain = up_commit_drain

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
