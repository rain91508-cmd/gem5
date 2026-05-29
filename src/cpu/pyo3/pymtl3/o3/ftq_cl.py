import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P


class FTQCL(Component):
    """Fetch Target Queue - buffers fetch targets from BAC for the Fetch stage."""

    def construct(s, ftq_entries=P.FTQEntries, max_threads=P.MaxThreads):

        def bac_to_ftq_method(req):
            pass

        def bac_to_ftq_rdy():
            return True

        s.bac_to_ftq = CalleeIfcCL(
            method=bac_to_ftq_method, rdy=bac_to_ftq_rdy
        )

        s.ftq_to_fetch = CallerIfcCL(Type=None)
        s.ftq_full = CallerIfcCL(Type=None)

        @update_ff
        def up_ftq():
            if s.reset:
                pass
            else:
                pass
