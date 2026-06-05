import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .bpred_unit_cl import BPredUnitCL
from .interfaces.fetch_bac_ifc import (
    BACToFetchResteerResp,
    FetchToBACResteerReq,
)
from .params import O3Params as P


class BACCL(Component):
    """Branch Address Calculator - generates fetch addresses using branch prediction."""

    def construct(s, max_threads=P.MaxThreads):
        s.bpu = BPredUnitCL()

        s.bac_to_ftq = CallerIfcCL(Type=None)
        s.bpu_req = CallerIfcCL(Type=None)

        s.bac_resteer_from_fetch = CalleeIfcCL(
            method=lambda req: None, rdy=lambda: True
        )
        s.bac_resteer_to_fetch = CallerIfcCL(Type=None)

        def ftq_resp_method(req):
            pass

        def ftq_resp_rdy():
            return True

        s.ftq_resp = CalleeIfcCL(method=ftq_resp_method, rdy=ftq_resp_rdy)

        def bpu_resp_method(req):
            pass

        def bpu_resp_rdy():
            return True

        s.bpu_resp = CalleeIfcCL(method=bpu_resp_method, rdy=bpu_resp_rdy)

        def backward_ctrl_method(req):
            pass

        def backward_ctrl_rdy():
            return True

        s.backward_ctrl = CalleeIfcCL(
            method=backward_ctrl_method, rdy=backward_ctrl_rdy
        )

        s.bpu_req_internal = CallerIfcCL(Type=None)
        s.bpu_resp_internal = CalleeIfcCL(
            method=lambda req: None, rdy=lambda: True
        )

        s.bpu.bpu_req //= s.bpu_req_internal
        s.bpu.bpu_resp //= s.bpu_resp_internal

        @update_ff
        def up_bac():
            if s.reset:
                pass
            else:
                pass
