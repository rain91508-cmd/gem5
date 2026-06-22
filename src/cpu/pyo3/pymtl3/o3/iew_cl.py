import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P
from .iq_cl import IQCL
from .lsq_cl import LSQCL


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
        s.lsq = LSQCL()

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
        s.lsq_dispatch = CallerIfcCL(Type=None)  # @export
        s.lsq_execute_req = CallerIfcCL(Type=None)  # @export
        s.wb_sb_req = CallerIfcCL(Type=None)  # @export
        s.wb_rf_write = CallerIfcCL(Type=None)  # @export
        s.wb_rob_update = CallerIfcCL(Type=None)  # @export

        s.iq.iq_dispatch //= s.iq_dispatch
        s.lsq.lsq_dispatch //= s.lsq_dispatch
        s.lsq.lsq_execute_req //= s.lsq_execute_req

        @update_ff
        def up_iew():
            if s.reset:
                pass
            else:
                pass
