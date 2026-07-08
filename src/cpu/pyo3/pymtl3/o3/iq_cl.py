import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .fu_pool_cl import FUPoolCL
from .interfaces.iq_memdep_ifc import MemDepToIQResp
from .params import O3Params as P
# ADR 0024 D2: MemDepUnitCL was deleted; StoreSet predictor logic moved to
# StoreSetCL (LSQ-private).  IQ↔StoreSet wiring will be added in C3.
# from .mem_dep_unit_cl import MemDepUnitCL  # deleted (ADR 0024 D2)


class IQCL(Component):
    """Issue Queue Cycle-Level component.

    Buffers dispatched instructions, tracks operand readiness via the
    scoreboard, and issues ready instructions to the functional units via
    FUPool.  ADR 0024 D2: memory-dependency prediction (StoreSet) moved
    from IQ-local MemDepUnitCL to LSQ-private StoreSetCL; IQ↔StoreSet
    wiring is deferred to C3.
    """

    def construct(s, cfg_iq_size=P.IQSize, cfg_max_threads=P.MaxThreads):
        s.iq_size = cfg_iq_size
        s.max_threads = cfg_max_threads

        # ADR 0024 D2: MemDepUnitCL deleted; s.mem_dep removed.
        # StoreSetCL (in LSQ) now owns the predictor.  C3 will wire
        # IQ dispatch to LSQ.store_set.check_inst for predictions.
        # s.mem_dep = MemDepUnitCL()  # deleted (ADR 0024 D2)
        s.fu_pool = FUPoolCL()

        def iq_dispatch_method(req):
            pass

        def iq_dispatch_rdy():
            return True

        s.iq_dispatch = CalleeIfcCL(
            method=iq_dispatch_method, rdy=iq_dispatch_rdy
        )

        def iq_sb_query_resp_method(req):
            pass

        def iq_sb_query_resp_rdy():
            return True

        s.iq_sb_query_resp = CalleeIfcCL(
            method=iq_sb_query_resp_method, rdy=iq_sb_query_resp_rdy
        )

        def iq_fu_resp_method(req):
            pass

        def iq_fu_resp_rdy():
            return True

        s.iq_fu_resp = CalleeIfcCL(
            method=iq_fu_resp_method, rdy=iq_fu_resp_rdy
        )

        def iq_mdu_resp_method(req):
            pass

        def iq_mdu_resp_rdy():
            return True

        s.iq_mdu_resp = CalleeIfcCL(
            method=iq_mdu_resp_method, rdy=iq_mdu_resp_rdy
        )

        s.iq_issue = CallerIfcCL(Type=None)  # @export
        s.iq_sb_query_req = CallerIfcCL(Type=None)  # @export
        s.iq_fu_req = CallerIfcCL(Type=None)  # @export
        s.iq_mdu_req = CallerIfcCL(Type=None)  # @export

        s.mdu_wakeup_from_memdep = CalleeIfcCL(
            method=lambda resp: None, rdy=lambda: True
        )

        s.fu_req_out = CallerIfcCL(Type=None)  # @export
        s.mdu_req_out = CallerIfcCL(Type=None)  # @export

        # ADR 0024 D2: MemDepUnitCL deleted; s.mem_dep.mdu_req wiring removed.
        # C3 will re-wire IQ to LSQ.store_set for StoreSet predictions.
        # s.mem_dep.mdu_req //= s.mdu_req_out  # deleted (ADR 0024 D2)
        s.fu_pool.fu_req //= s.fu_req_out

        @update_ff
        def up_iq():
            if s.reset:
                pass
            else:
                pass
