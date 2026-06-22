import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P


class CommitCL(Component):
    """Commit stage - retires instructions from the ROB and generates trace packets."""

    def construct(s, cfg_commit_width=P.MaxWidth, cfg_max_threads=P.MaxThreads):

        def iew_from_method(req):
            pass

        def iew_from_rdy():
            return True

        s.iew_from = CalleeIfcCL(method=iew_from_method, rdy=iew_from_rdy)

        def rob_resp_method(req):
            pass

        def rob_resp_rdy():
            return True

        s.rob_resp = CalleeIfcCL(method=rob_resp_method, rdy=rob_resp_rdy)

        def backward_ctrl_in_method(req):
            pass

        def backward_ctrl_in_rdy():
            return True

        s.backward_ctrl_in = CalleeIfcCL(method=backward_ctrl_in_method, rdy=backward_ctrl_in_rdy)

        s.rob_req = CallerIfcCL(Type=None)  # @export
        s.cmt_rmap_req = CallerIfcCL(Type=None)  # @export
        s.cmt_fl_req = CallerIfcCL(Type=None)  # @export
        s.trace_request = CallerIfcCL(Type=None)  # @export

        @update_ff
        def up_commit():
            if s.reset:
                pass
            else:
                pass
