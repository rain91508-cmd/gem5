import os
import sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), '..')
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *
from .params import O3Params as P


class FreeListCL(Component):
    """Free List Cycle-Level component.

    Manages available physical registers. Allocates registers on demand
    from Rename and reclaims freed registers from Commit.
    """

    def construct(s, cfg_num_phys_regs=P.NumPhysIntRegs, cfg_max_threads=P.MaxThreads):
        s.num_phys_regs = cfg_num_phys_regs
        s.max_threads = cfg_max_threads

        def alloc_req_method(req):
            pass

        def alloc_req_rdy():
            return True

        s.alloc_req = CalleeIfcCL(method=alloc_req_method, rdy=alloc_req_rdy)

        def free_req_method(req):
            pass

        def free_req_rdy():
            return True

        s.free_req = CalleeIfcCL(method=free_req_method, rdy=free_req_rdy)

        s.alloc_resp = CallerIfcCL(Type=None)  # @export

        @update_ff
        def up_free_list():
            if s.reset:
                pass
            else:
                pass
