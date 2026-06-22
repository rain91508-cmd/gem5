import os
import sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), '..')
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *
from .params import O3Params as P


class ScoreboardCL(Component):
    """Scoreboard Cycle-Level component.

    Tracks readiness of physical registers. Supports set (mark busy)
    from Rename/Writeback, unset (mark ready) from Writeback, and
    queries from Rename/Issue Queue to determine operand readiness.
    """

    def construct(s, cfg_num_phys_regs=P.NumPhysIntRegs + P.NumPhysFloatRegs):
        s.num_phys_regs = cfg_num_phys_regs

        def unset_req_method(req):
            pass

        def unset_req_rdy():
            return True

        s.unset_req = CalleeIfcCL(method=unset_req_method, rdy=unset_req_rdy)

        def set_req_method(req):
            pass

        def set_req_rdy():
            return True

        s.set_req = CalleeIfcCL(method=set_req_method, rdy=set_req_rdy)

        def query_req_method(req):
            pass

        def query_req_rdy():
            return True

        s.query_req = CalleeIfcCL(method=query_req_method, rdy=query_req_rdy)

        s.query_resp = CallerIfcCL(Type=None)  # @export

        @update_ff
        def up_scoreboard():
            if s.reset:
                pass
            else:
                pass
