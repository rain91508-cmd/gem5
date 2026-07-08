import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P
from .iq_cl import IQCL
from .lsq_parent_cl import LSQParentCL


class IEWCL(Component):
    """Issue/Execute/Writeback stage - dispatches, issues, executes, and writes back."""

    def construct(
        s,
        cfg_dispatch_width=P.MaxWidth,
        cfg_issue_width=P.MaxWidth,
        cfg_wb_width=P.MaxWidth,
        cfg_max_threads=P.MaxThreads,
    ):
        s.iq = IQCL()
        # M6 (ADR 0024): replaced stub LSQCL with real LSQParentCL.
        s.lsq = LSQParentCL(cfg_max_threads=cfg_max_threads)

        def rename_from_method(req):
            pass

        def rename_from_rdy():
            return True

        s.rename_from = CalleeIfcCL(method=rename_from_method, rdy=rename_from_rdy)

        def backward_ctrl_method(req):
            pass

        def backward_ctrl_rdy():
            return True

        s.backward_ctrl = CalleeIfcCL(method=backward_ctrl_method, rdy=backward_ctrl_rdy)

        def lsq_execute_resp_method(req):
            pass

        def lsq_execute_resp_rdy():
            return True

        s.lsq_execute_resp = CalleeIfcCL(method=lsq_execute_resp_method, rdy=lsq_execute_resp_rdy)

        def iq_issue_resp_method(req):
            pass

        def iq_issue_resp_rdy():
            return True

        s.iq_issue_resp = CalleeIfcCL(method=iq_issue_resp_method, rdy=iq_issue_resp_rdy)

        s.iew_to_commit = CallerIfcCL(Type=None)  # @export
        s.iq_dispatch = CallerIfcCL(Type=None)  # @export
        s.wb_sb_req = CallerIfcCL(Type=None)  # @export
        s.wb_rf_write = CallerIfcCL(Type=None)  # @export
        s.wb_rob_update = CallerIfcCL(Type=None)  # @export

        s.iq.iq_dispatch //= s.iq_dispatch
        # M6 (ADR 0024): the old LSQCL stub exposed lsq_dispatch / lsq_execute_req
        # CalleeIfcCL ports that don't exist on the real LSQParentCL (which uses
        # execute_load / execute_store / insert_load / insert_store / etc.).
        # The IEW→LSQ wiring will be completed when IEWCL is fully implemented;
        # for now these stub connections are removed to avoid AttributeError.

        @update_ff
        def up_iew():
            if s.reset:
                pass
            else:
                pass
