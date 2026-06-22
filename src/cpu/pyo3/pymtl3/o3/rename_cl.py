import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.renamemap_checkpoint_ifc import (
    RenameMapCheckpointRestoreReq,
    RenameMapCheckpointRestoreResp,
    RenameMapCheckpointSaveReq,
    RenameMapCheckpointSaveResp,
)
from .params import O3Params as P


class RenameCL(Component):
    """Rename stage - maps architectural registers to physical registers."""

    def construct(s, cfg_rename_width=P.MaxWidth, cfg_max_threads=P.MaxThreads):

        def decode_from_method(req):
            pass

        def decode_from_rdy():
            return True

        s.decode_from = CalleeIfcCL(
            method=decode_from_method, rdy=decode_from_rdy
        )

        def backward_ctrl_method(req):
            pass

        def backward_ctrl_rdy():
            return True

        s.backward_ctrl = CalleeIfcCL(
            method=backward_ctrl_method, rdy=backward_ctrl_rdy
        )

        def rmap_resp_method(req):
            pass

        def rmap_resp_rdy():
            return True

        s.rmap_resp = CalleeIfcCL(method=rmap_resp_method, rdy=rmap_resp_rdy)

        def fl_resp_method(req):
            pass

        def fl_resp_rdy():
            return True

        s.fl_resp = CalleeIfcCL(method=fl_resp_method, rdy=fl_resp_rdy)

        def sb_resp_method(req):
            pass

        def sb_resp_rdy():
            return True

        s.sb_resp = CalleeIfcCL(method=sb_resp_method, rdy=sb_resp_rdy)

        def rob_resp_method(req):
            pass

        def rob_resp_rdy():
            return True

        s.rob_resp = CalleeIfcCL(method=rob_resp_method, rdy=rob_resp_rdy)

        def rob_squash_walk_method(req):
            pass

        def rob_squash_walk_rdy():
            return True

        s.rob_squash_walk = CalleeIfcCL(
            method=rob_squash_walk_method, rdy=rob_squash_walk_rdy
        )

        s.rename_to_iew = CallerIfcCL(Type=None)  # @export
        s.rmap_req = CallerIfcCL(Type=None)  # @export
        s.fl_req = CallerIfcCL(Type=None)  # @export
        s.sb_req = CallerIfcCL(Type=None)  # @export
        s.rob_req = CallerIfcCL(Type=None)  # @export

        s.checkpoint_save_req = CallerIfcCL(Type=None)  # @export
        s.checkpoint_save_resp = CalleeIfcCL(
            method=lambda resp: None, rdy=lambda: True
        )
        s.checkpoint_restore_req = CallerIfcCL(Type=None)  # @export
        s.checkpoint_restore_resp = CalleeIfcCL(
            method=lambda resp: None, rdy=lambda: True
        )

        @update_ff
        def up_rename():
            if s.reset:
                pass
            else:
                pass
