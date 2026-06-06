import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .bpred_unit_cl import BPredUnitCL
from .interfaces.bpu_btb_lookup_ifc import (
    BPUBTBLookupReq,
    BPUBTBLookupResp,
)
from .interfaces.bpu_insert_ifc import BPUInsertReq
from .interfaces.bpu_placeholder_ifc import (
    BPUPlaceholderReq,
    BPUPlaceholderResp,
)
from .interfaces.bpu_predict_ifc import (
    BPUPredictReq,
    BPUPredictResp,
)
from .interfaces.bpu_squash_ifc import BPUSquashReq
from .interfaces.bpu_update_ifc import BPUUpdateReq
from .interfaces.fetch_bac_ifc import (
    BACToFetchResteerResp,
    FetchToBACResteerReq,
)
from .params import O3Params as P


class BACCL(Component):
    """Branch Address Calculator - generates fetch addresses using branch prediction.

    Wires to BPredUnitCL via split CL interfaces:
      - predict_req / predict_resp
      - update_req
      - squash_req
      - btb_lookup
      - placeholder_req
      - insert_req

    Spec reference: BPredUnit Block Spec Section 3.1
    """

    def construct(s, max_threads=P.MaxThreads):
        # --- Instantiate BPU sub-component ---
        s.bpu = BPredUnitCL()

        # --- External interfaces ---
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

        # --- Internal BPU wiring ---
        # The BPU now exposes split interfaces (predict_req, update_req,
        # squash_req, btb_lookup, placeholder_req, insert_req) instead of
        # the old flat bpu_req/bpu_resp pair. These are CalleeIfcCL on the
        # BPU side; BAC calls them directly.

        # BAC-side CallerIfcCL stubs for BPU split interfaces
        # (These will be connected when BAC logic is fully implemented)
        s.bpu_predict_req = CallerIfcCL(Type=None)
        s.bpu_update_req = CallerIfcCL(Type=None)
        s.bpu_squash_req = CallerIfcCL(Type=None)
        s.bpu_btb_lookup = CallerIfcCL(Type=None)
        s.bpu_placeholder_req = CallerIfcCL(Type=None)
        s.bpu_insert_req = CallerIfcCL(Type=None)

        # Wire BAC callers to BPU callees
        s.bpu_predict_req //= s.bpu.predict_req
        s.bpu_update_req //= s.bpu.update_req
        s.bpu_squash_req //= s.bpu.squash_req
        s.bpu_btb_lookup //= s.bpu.btb_lookup
        s.bpu_placeholder_req //= s.bpu.placeholder_req
        s.bpu_insert_req //= s.bpu.insert_req

        @update_ff
        def up_bac():
            if s.reset:
                pass
            else:
                pass
