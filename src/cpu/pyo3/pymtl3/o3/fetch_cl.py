import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.fetch_bac_ifc import (
    BACToFetchResteerResp,
    FetchToBACResteerReq,
)
from .params import O3Params as P


class FetchCL(Component):
    """Fetch stage - fetches instructions from I-Cache using FTQ targets."""

    def construct(s, fetch_width=P.MaxWidth, max_threads=P.MaxThreads):

        def ftq_from_method(req):
            pass

        def ftq_from_rdy():
            return True

        s.ftq_from = CalleeIfcCL(method=ftq_from_method, rdy=ftq_from_rdy)

        def icache_resp_method(req):
            pass

        def icache_resp_rdy():
            return True

        s.icache_resp = CalleeIfcCL(
            method=icache_resp_method, rdy=icache_resp_rdy
        )

        def itlb_resp_method(req):
            pass

        def itlb_resp_rdy():
            return True

        s.itlb_resp = CalleeIfcCL(method=itlb_resp_method, rdy=itlb_resp_rdy)

        def backward_ctrl_method(req):
            pass

        def backward_ctrl_rdy():
            return True

        s.backward_ctrl = CalleeIfcCL(
            method=backward_ctrl_method, rdy=backward_ctrl_rdy
        )

        s.fetch_to_decode = CallerIfcCL(Type=None)
        s.icache_req = CallerIfcCL(Type=None)
        s.itlb_req = CallerIfcCL(Type=None)

        s.bac_resteer_to_bac = CallerIfcCL(Type=None)
        s.bac_resteer_from_bac = CalleeIfcCL(
            method=lambda resp: None, rdy=lambda: True
        )

        @update_ff
        def up_fetch():
            if s.reset:
                pass
            else:
                pass
