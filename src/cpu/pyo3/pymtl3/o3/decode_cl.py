import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P


class DecodeCL(Component):
    """Decode stage - decodes fetched instructions for rename."""

    def construct(s, decode_width=P.MaxWidth, max_threads=P.MaxThreads):

        def fetch_from_method(req):
            pass

        def fetch_from_rdy():
            return True

        s.fetch_from = CalleeIfcCL(
            method=fetch_from_method, rdy=fetch_from_rdy
        )

        def backward_ctrl_method(req):
            pass

        def backward_ctrl_rdy():
            return True

        s.backward_ctrl = CalleeIfcCL(
            method=backward_ctrl_method, rdy=backward_ctrl_rdy
        )

        s.decode_to_rename = CallerIfcCL(Type=None)

        @update_ff
        def up_decode():
            if s.reset:
                pass
            else:
                pass
