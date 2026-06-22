import os
import sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), '..')
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *
from .params import O3Params as P


class PhysRegFileCL(Component):
    """Physical Register File Cycle-Level component.

    Stores integer and floating-point physical register values.
    Supports read requests from Execute and write requests from
    Writeback stage.
    """

    def construct(s, cfg_num_int_regs=P.NumPhysIntRegs, cfg_num_float_regs=P.NumPhysFloatRegs):
        s.num_int_regs = cfg_num_int_regs
        s.num_float_regs = cfg_num_float_regs

        def read_req_method(req):
            pass

        def read_req_rdy():
            return True

        s.read_req = CalleeIfcCL(method=read_req_method, rdy=read_req_rdy)

        def write_req_method(req):
            pass

        def write_req_rdy():
            return True

        s.write_req = CalleeIfcCL(method=write_req_method, rdy=write_req_rdy)

        s.read_resp = CallerIfcCL(Type=None)  # @export

        @update_ff
        def up_phys_reg_file():
            if s.reset:
                pass
            else:
                pass
