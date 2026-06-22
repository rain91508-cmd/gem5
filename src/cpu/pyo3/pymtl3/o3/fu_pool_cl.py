import os
import sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), '..')
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *
from .params import O3Params as P


class FUPoolCL(Component):
    """Functional Unit Pool Cycle-Level component.

    Manages a pool of functional units. Supports allocation and
    release requests from the Issue Queue, and reports availability
    and completion status.
    """

    def construct(s):

        def fu_req_method(req):
            pass

        def fu_req_rdy():
            return True

        s.fu_req = CalleeIfcCL(method=fu_req_method, rdy=fu_req_rdy)

        s.fu_resp = CallerIfcCL(Type=None)  # @export

        @update_ff
        def up_fu_pool():
            if s.reset:
                pass
            else:
                pass
