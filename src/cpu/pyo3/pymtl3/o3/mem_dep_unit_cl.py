import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P


class MemDepUnitCL(Component):
    """Memory Dependency Unit Cycle-Level component.

    Tracks store-load dependencies to detect memory ordering
    violations. Supports insert, query, violation notification,
    and store completion from the Issue Queue.
    """

    def construct(s, cfg_max_threads=P.MaxThreads):
        s.max_threads = cfg_max_threads

        def mdu_req_method(req):
            pass

        def mdu_req_rdy():
            return True

        s.mdu_req = CalleeIfcCL(method=mdu_req_method, rdy=mdu_req_rdy)

        s.mdu_resp = CallerIfcCL(Type=None)  # @export
        s.mdu_wakeup_to_iq = CallerIfcCL(Type=None)  # @export

        @update_ff
        def up_mem_dep():
            if s.reset:
                pass
            else:
                pass
