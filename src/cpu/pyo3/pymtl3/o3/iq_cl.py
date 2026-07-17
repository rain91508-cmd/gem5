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
        # (Scoreboard reference is set by IEWCL via object.__setattr__ on
        # each cluster IQ's _sb_ref attribute, for insert-time readiness
        # check — lost-wakeup fix.)
        # -------------------------------------------------------------------
        s.int_iq = IntIQCL(  # cl_check: allow=R30
            cfg_iq_size=cfg_iq_size_int,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Int,
        )
        s.float_iq = FloatIQCL(
            cfg_iq_size=cfg_iq_size_float,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Float,
        )
        s.branch_iq = BranchIQCL(
            cfg_iq_size=cfg_iq_size_branch,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Branch,
        )
        s.vector_iq = VectorIQCL(
            cfg_iq_size=cfg_iq_size_vector,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Vector,
        )
        s.mem_iq = MemIQCL(  # cl_check: allow=R30
            cfg_iq_size=cfg_iq_size_mem,
            cfg_max_threads=cfg_max_threads,
            cfg_issue_width=P.IssueWidth_Mem,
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
        # Overflow buffer: when container rdy (or) says "yes" but the target
        # cluster is full, buffer the req here. Drained by @update_ff
        # up_drain_overflow after cluster IQs clear their pending_inserts.
        # -------------------------------------------------------------------
        s.pending_overflow = []  # list of reqs awaiting cluster space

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

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL (routes to cluster)
        # -------------------------------------------------------------------
        def _dispatch_method(req):
            op_class = req.inst.op_class if req.inst else ''
            cluster_id = P.get_cluster_for_opclass(op_class)
            target_iq = _get_cluster_iq(cluster_id)
            if target_iq.iq_dispatch.rdy():
                target_iq.iq_dispatch(req)
            else:
                # Target cluster full — buffer for later drain
                s.pending_overflow += [req]

        def _dispatch_rdy():
            # If overflow pending, stop accepting new dispatches until
            # overflow is drained (prevents unbounded overflow growth).
            if s.pending_overflow:
                return False
            # Permissive rdy — return True if ANY cluster has space.
            # Each cluster IQ supports multi-insert per cycle (pending_inserts
            # list). If the target cluster is full, _dispatch_method buffers
            # the req in pending_overflow for next-cycle drain.
            return (
                s.int_iq.iq_dispatch.rdy() or
                s.float_iq.iq_dispatch.rdy() or
                s.branch_iq.iq_dispatch.rdy() or
                s.vector_iq.iq_dispatch.rdy() or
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
        # @update_ff: drain pending_overflow → cluster IQs
        # Runs AFTER cluster IQs' up_commit (which clears pending_inserts
        # and inserts them into state_entries). This ensures rdy() reflects
        # the post-commit state, so overflow reqs are only forwarded when
        # the cluster truly has space.
        # -------------------------------------------------------------------
        @update_ff
        def up_drain_overflow():
            if s.reset:
                s.pending_overflow = []
            elif s.pending_overflow:
                remaining = []
                for oi in range(len(s.pending_overflow)):
                    req = s.pending_overflow[oi]
                    op_class = req.inst.op_class if req.inst else ''
                    cluster_id = P.get_cluster_for_opclass(op_class)
                    target_iq = _get_cluster_iq(cluster_id)
                    if target_iq.iq_dispatch.rdy():
                        target_iq.iq_dispatch(req)
                    else:
                        remaining += [req]
                s.pending_overflow = remaining

        s.up_drain_overflow = up_drain_overflow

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
        # up_drain_overflow must run AFTER all cluster IQs' up_commit so
        # that pending_inserts are cleared and state_entries updated before
        # the overflow drain checks rdy().
        # -------------------------------------------------------------------
        s.add_constraints(
            U(s.int_iq.up_commit) < U(s.up_drain_overflow),
            U(s.float_iq.up_commit) < U(s.up_drain_overflow),
            U(s.branch_iq.up_commit) < U(s.up_drain_overflow),
            U(s.vector_iq.up_commit) < U(s.up_drain_overflow),
            U(s.mem_iq.up_commit) < U(s.up_drain_overflow),
        )
