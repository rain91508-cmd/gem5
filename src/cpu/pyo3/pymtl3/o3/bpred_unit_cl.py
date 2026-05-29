import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P


class BPredUnitCL(Component):
    """Branch Predictor Unit Cycle-Level component.

    Provides branch prediction, BTB lookup, squash/restore, and
    update services to the BAC (Branch Address Calculator) stage.
    """

    def construct(s, max_threads=P.MaxThreads):
        s.max_threads = max_threads

        def bpu_req_method(req):
            pass

        def bpu_req_rdy():
            return True

        s.bpu_req = CalleeIfcCL(method=bpu_req_method, rdy=bpu_req_rdy)

        s.bpu_resp = CallerIfcCL(Type=None)

        @update_ff
        def up_bpred():
            if s.reset:
                pass
            else:
                pass
