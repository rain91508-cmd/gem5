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


class RenameMapCL(Component):
    """Rename Map Table Cycle-Level component.

    Maintains the architectural-to-physical register mappings. Supports
    rename requests from Rename stage and set/restore requests from
    Commit for squash recovery.
    """

    def construct(
        s,
        cfg_num_arch_regs=P.NumArchIntRegs,
        cfg_num_phys_regs=P.NumPhysIntRegs,
        cfg_max_threads=P.MaxThreads,
    ):
        s.num_arch_regs = cfg_num_arch_regs
        s.num_phys_regs = cfg_num_phys_regs
        s.max_threads = cfg_max_threads

        def rename_req_method(req):
            pass

        def rename_req_rdy():
            return True

        s.rename_req = CalleeIfcCL(
            method=rename_req_method, rdy=rename_req_rdy
        )

        def set_req_method(req):
            pass

        def set_req_rdy():
            return True

        s.set_req = CalleeIfcCL(method=set_req_method, rdy=set_req_rdy)

        s.rename_resp = CallerIfcCL(Type=None)  # @export
        s.lookup_resp = CallerIfcCL(Type=None)  # @export

        s.checkpoint_save_req = CalleeIfcCL(
            method=lambda req: None, rdy=lambda: True
        )
        s.checkpoint_save_resp = CallerIfcCL(Type=None)  # @export
        s.checkpoint_restore_req = CalleeIfcCL(
            method=lambda req: None, rdy=lambda: True
        )
        s.checkpoint_restore_resp = CallerIfcCL(Type=None)  # @export

        @update_ff
        def up_rename_map():
            if s.reset:
                pass
            else:
                pass
