import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .bac_cl import BACCL
from .commit_cl import CommitCL
from .decode_cl import DecodeCL
from .fetch_cl import FetchCL
from .free_list_cl import FreeListCL
from .ftq_cl import FTQCL
from .iew_cl import IEWCL
from .interfaces.fetch_bac_ifc import (
    BACToFetchResteerResp,
    FetchToBACResteerReq,
)
from .interfaces.renamemap_checkpoint_ifc import (
    RenameMapCheckpointRestoreReq,
    RenameMapCheckpointRestoreResp,
    RenameMapCheckpointSaveReq,
    RenameMapCheckpointSaveResp,
)
from .params import O3Params as P
from .phys_reg_file_cl import PhysRegFileCL
from .rename_cl import RenameCL
from .rename_map_cl import RenameMapCL
from .rob_cl import ROBCL
from .scoreboard_cl import ScoreboardCL


class O3CoreCL(Component):
    """Out-of-Order pipeline core matching gem5 O3 architecture.

    Drop-in replacement for SimplePipelineCL. Exposes the same external
    interfaces: MMU translation (ifetch/dmem), PL2 cache (ifetch/dmem),
    and trace request for checker CPU.

    Internal hierarchy (matching C++ O3 cpu.hh):
        BAC, FTQ, Fetch, Decode, Rename, IEW, Commit   (pipeline stages)
        ROB, PhysRegFile, FreeList, RenameMap, Scoreboard  (shared resources)
        IQ, LSQ, FUPool, MemDepUnit, BPredUnit          (nested in stages)
    """

    def construct(s, cfg_bridge=None):
        s.bridge = cfg_bridge

        s.bac = BACCL()
        s.ftq = FTQCL()
        s.fetch = FetchCL()
        s.decode = DecodeCL()
        s.rename = RenameCL()
        s.iew = IEWCL()
        s.commit = CommitCL()

        s.rob = ROBCL()
        s.reg_file = PhysRegFileCL()
        s.free_list = FreeListCL()
        s.rename_map = RenameMapCL()
        s.scoreboard = ScoreboardCL()

        s.mmu_ifetch_request = CallerIfcCL(Type=None)  # @export

        def mmu_ifetch_resp_method(resp):
            pass

        def mmu_ifetch_resp_rdy():
            return True

        s.mmu_ifetch_response = CalleeIfcCL(
            method=mmu_ifetch_resp_method, rdy=mmu_ifetch_resp_rdy
        )

        s.mmu_dmem_request = CallerIfcCL(Type=None)  # @export

        def mmu_dmem_resp_method(resp):
            pass

        def mmu_dmem_resp_rdy():
            return True

        s.mmu_dmem_response = CalleeIfcCL(
            method=mmu_dmem_resp_method, rdy=mmu_dmem_resp_rdy
        )

        s.ifetch_request = CallerIfcCL(Type=None)  # @export

        def ifetch_resp_method(resp):
            pass

        def ifetch_resp_rdy():
            return True

        s.ifetch_response = CalleeIfcCL(
            method=ifetch_resp_method, rdy=ifetch_resp_rdy
        )

        s.dmem_request = CallerIfcCL(Type=None)  # @export

        def dmem_resp_method(resp):
            pass

        def dmem_resp_rdy():
            return True

        s.dmem_response = CalleeIfcCL(
            method=dmem_resp_method, rdy=dmem_resp_rdy
        )

        s.trace_request = CallerIfcCL(Type=None)  # @export

        s.pc = 0
        s.reg_arch = [0] * 32

        s.bac.bac_to_ftq //= s.ftq.bac_to_ftq

        s.fetch.fetch_to_decode //= s.decode.fetch_from

        s.decode.decode_to_rename //= s.rename.decode_from

        s.rename.rename_to_iew //= s.iew.rename_from

        s.iew.iew_to_commit //= s.commit.iew_from

        s.fetch.icache_req //= s.ifetch_request
        s.ifetch_response //= s.fetch.icache_resp

        s.iew.lsq.lsq_dtlb_req //= s.mmu_dmem_request
        s.mmu_dmem_response //= s.iew.lsq.lsq_dtlb_resp

        s.iew.lsq.lsq_dcache_req //= s.dmem_request
        # D-Cache responses use separate load/store ports.
        # TODO: external PL2 dmem_response needs to fan out to both.
        # For now both wired to the same CalleeIfcCL — when external
        # D-Cache model exists, split dmem_response into load/store.
        s.dmem_response //= s.iew.lsq.lsq_dcache_load_resp
        s.dmem_response //= s.iew.lsq.lsq_dcache_store_resp

        s.commit.trace_request //= s.trace_request

        s.rename.rmap_req //= s.rename_map.rename_req
        s.rename_map.rename_resp //= s.rename.rmap_resp

        s.commit.cmt_rmap_req //= s.rename_map.set_req

        s.rename.fl_req //= s.free_list.alloc_req
        s.free_list.alloc_resp //= s.rename.fl_resp

        s.commit.cmt_fl_req //= s.free_list.free_req

        s.rename.sb_req //= s.scoreboard.unset_req
        s.iew.wb_sb_req //= s.scoreboard.set_req

        s.rename.rob_req //= s.rob.rob_insert
        s.rob.rob_insert_resp //= s.rename.rob_resp
        s.rob.rob_squash_walk //= s.rename.rob_squash_walk

        s.iew.wb_rob_update //= s.rob.rob_wb_update

        s.commit.rob_req //= s.rob.rob_commit
        s.rob.rob_commit_resp //= s.commit.rob_resp

        s.iew.wb_rf_write //= s.reg_file.write_req

        # Fetch <-> BAC bac_resteer interface
        s.fetch.bac_resteer_to_bac //= s.bac.bac_resteer_from_fetch
        s.bac.bac_resteer_to_fetch //= s.fetch.bac_resteer_from_bac

        # TODO: Backward control bus wiring (Section 3.3)
        # The backward ctrl bus is a shared TimeBuffer that carries signals
        # from Commit/Decode/IEW/Rename back to Fetch. When the TimeBuffer
        # infrastructure is implemented, connect:
        # For now, Fetch receives backward ctrl via its CalleeIfcCL port.

        # Rename <-> RenameMap checkpoint interface
        s.rename.checkpoint_save_req //= s.rename_map.checkpoint_save_req
        s.rename_map.checkpoint_save_resp //= s.rename.checkpoint_save_resp
        s.rename.checkpoint_restore_req //= s.rename_map.checkpoint_restore_req
        s.rename_map.checkpoint_restore_resp //= (
            s.rename.checkpoint_restore_resp
        )

        # ADR 0024 D2: IQ <-> MemDepUnit wiring removed (MemDepUnitCL deleted;
        # StoreSet logic moved to LSQ-private StoreSetCL).  C3 will re-wire
        # IQ to LSQ.store_set for StoreSet predictions.
        # s.iew.iq.mdu_wakeup_from_memdep //= (
        #     s.iew.iq.mem_dep_unit.mdu_wakeup_to_iq
        # )

        @update_ff
        def up_o3_core():
            if s.reset:
                s.pc = 0
            else:
                pass

    def get_pc(s):
        return s.pc

    def set_pc(s, pc):
        s.pc = int(pc) & 0xFFFFFFFFFFFFFFFF

    def get_reg(s, idx):
        if idx == 0:
            return 0
        return s.reg_arch[idx]

    def set_reg(s, idx, val):
        if idx != 0:
            s.reg_arch[idx] = int(val) & 0xFFFFFFFFFFFFFFFF
