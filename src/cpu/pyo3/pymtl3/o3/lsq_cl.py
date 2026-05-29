import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P


class LSQCL(Component):
    """Load/Store Queue Cycle-Level component.

    Manages in-flight memory operations. Tracks loads in the load
    queue (LQ) and stores in the store queue (SQ). Handles dispatch
    from IEW, execution requests, commit acknowledgments, and
    D-Cache/DTLB responses.
    """

    def construct(
        s, lq_size=P.LQSize, sq_size=P.SQSize, max_threads=P.MaxThreads
    ):
        s.lq_size = lq_size
        s.sq_size = sq_size
        s.max_threads = max_threads

        def lsq_dispatch_method(req):
            pass

        def lsq_dispatch_rdy():
            return True

        s.lsq_dispatch = CalleeIfcCL(
            method=lsq_dispatch_method, rdy=lsq_dispatch_rdy
        )

        def lsq_execute_method(req):
            pass

        def lsq_execute_rdy():
            return True

        s.lsq_execute = CalleeIfcCL(
            method=lsq_execute_method, rdy=lsq_execute_rdy
        )

        def lsq_commit_method(req):
            pass

        def lsq_commit_rdy():
            return True

        s.lsq_commit = CalleeIfcCL(
            method=lsq_commit_method, rdy=lsq_commit_rdy
        )

        def lsq_dcache_resp_method(req):
            pass

        def lsq_dcache_resp_rdy():
            return True

        s.lsq_dcache_resp = CalleeIfcCL(
            method=lsq_dcache_resp_method, rdy=lsq_dcache_resp_rdy
        )

        def lsq_dtlb_resp_method(req):
            pass

        def lsq_dtlb_resp_rdy():
            return True

        s.lsq_dtlb_resp = CalleeIfcCL(
            method=lsq_dtlb_resp_method, rdy=lsq_dtlb_resp_rdy
        )

        def lsq_snoop_method(req):
            pass

        def lsq_snoop_rdy():
            return True

        s.lsq_snoop = CalleeIfcCL(method=lsq_snoop_method, rdy=lsq_snoop_rdy)

        s.lsq_execute_resp = CallerIfcCL(Type=None)
        s.lsq_dcache_req = CallerIfcCL(Type=None)
        s.lsq_dtlb_req = CallerIfcCL(Type=None)
        s.lsq_status = CallerIfcCL(Type=None)

        @update_ff
        def up_lsq():
            if s.reset:
                pass
            else:
                pass
