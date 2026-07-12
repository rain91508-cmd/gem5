"""IQCL — Issue Queue parent (2026-07-09 grilling, ADR 0028).

Composes 5 per-cluster IQ sub-components:
  IntIQCL, FloatIQCL, BranchIQCL, VectorIQCL, MemIQCL.

Routes Dispatch → cluster IQ by op_class. Broadcasts wb_wake_destreg to
all 5 clusters. Aggregates issue requests from all clusters to ReadOperand.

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

# R33: Module-level route prefix constants (avoids string literals in construct)
_ROUTE_PREFIXES = [
    'INT_ALU', 'CSR_', 'SYSTEM_VSETVL', 'SYSTEM_FENCE',
    'ZCMP_', 'LUI', 'AUIPC', 'FPU_', 'BRANCH', 'JAL',
    'JALR', 'SYSTEM_PRIV', 'VEC_', 'LSU_',
]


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
        # Cluster routing table: op_class prefix → cluster IQ (cfg_, never modified)
        # R23: flatten to list of (prefix, cluster) tuples for range iteration
        # -------------------------------------------------------------------
        s.cfg_route_prefixes = _ROUTE_PREFIXES
        s.cfg_route_clusters = [
            s.int_iq, s.int_iq, s.int_iq, s.int_iq,
            s.int_iq, s.int_iq, s.int_iq, s.float_iq, s.branch_iq,
            s.branch_iq, s.branch_iq, s.branch_iq, s.vector_iq, s.mem_iq,
        ]
        # R_FV02: compile-time constant for range bounds
        s.cfg_num_routes = len(s.cfg_route_prefixes)

        # R26: CallerIfcCL for default dispatch routing — wired to IntIQ internally
        s.iq_dispatch_default = CallerIfcCL()
        s.iq_dispatch_default //= s.int_iq.iq_dispatch

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL (routes to cluster)
        # -------------------------------------------------------------------
        def _dispatch_method(req):
            op_class = req.inst.op_class if req.inst else ''
            # R23: use range(N) instead of dict.items()
            for ri in range(s.cfg_num_routes):
                if op_class.startswith(s.cfg_route_prefixes[ri]):
                    s.cfg_route_clusters[ri].iq_dispatch(req)
                    return
            # Default: route to IntIQ (via CallerIfcCL port, R26 fix)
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
