import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .params import O3Params as P


class ROBCL(Component):
    """Reorder Buffer (ROB) Cycle-Level component.

    Tracks in-flight instructions in program order. Accepts inserts from
    Rename, completion updates from Writeback, and commit/squash commands
    from Commit.
    """

    def construct(s, rob_size=P.ROBSize, max_threads=P.MaxThreads):
        s.rob_size = rob_size
        s.max_threads = max_threads

        def rob_insert_method(req):
            pass

        def rob_insert_rdy():
            return True

        s.rob_insert = CalleeIfcCL(
            method=rob_insert_method, rdy=rob_insert_rdy
        )

        def rob_commit_method(req):
            pass

        def rob_commit_rdy():
            return True

        s.rob_commit = CalleeIfcCL(
            method=rob_commit_method, rdy=rob_commit_rdy
        )

        def rob_wb_update_method(req):
            pass

        def rob_wb_update_rdy():
            return True

        s.rob_wb_update = CalleeIfcCL(
            method=rob_wb_update_method, rdy=rob_wb_update_rdy
        )

        s.rob_insert_resp = CallerIfcCL(Type=None)
        s.rob_commit_resp = CallerIfcCL(Type=None)
        s.rob_squash_walk = CallerIfcCL(Type=None)

        @update_ff
        def up_rob():
            if s.reset:
                pass
            else:
                pass
