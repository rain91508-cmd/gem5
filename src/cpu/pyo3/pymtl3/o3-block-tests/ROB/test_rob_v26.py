"""V-2.6b ROB tests: the head-info vsetvl pair.

The ROB flattening extracts robhi_trap_vl / robhi_trap_vtype
from the head entry's trap_updates record (present-bit tests):
a benign vsetvl's own-entry record carries them to the head;
an entry without the record (and the fault-slot branch) leaves
both None.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from conftest import make_insert_req, make_inst, make_rob, make_wb_update, rob_read_head
from o3.csr_file_cl import TRAP_IDX_VL, TRAP_IDX_VTYPE
from o3.interfaces.types import TrapUpdateSet


class TestV26HeadVsetvlPair:
    def test_head_carries_pair_from_entry_dict(self):
        rob = make_rob()
        req = make_insert_req([True], thread=0, inst_list=[make_inst(1)])
        rob.rob_insert(req)
        rob.sim_tick()
        wb_req = make_wb_update(
            [True], [1], set_completed=[True], rob_idx_list=[0]
        )
        _tu = TrapUpdateSet()
        _tu.values[TRAP_IDX_VL] = 7
        _tu.present[TRAP_IDX_VL] = True
        _tu.values[TRAP_IDX_VTYPE] = 0xD1
        _tu.present[TRAP_IDX_VTYPE] = True
        wb_req.wb_rob_update_trap_updates[0] = _tu
        rob.rob_wb_update(wb_req)
        rob.sim_tick()
        resp = rob_read_head(rob, tid=0)
        assert resp.head_valid
        assert resp.head_inst.robhi_trap_vl == 7
        assert resp.head_inst.robhi_trap_vtype == 0xD1

    def test_head_pair_none_without_dict_and_at_fault_slot(self):
        rob = make_rob()
        req = make_insert_req([True], thread=0, inst_list=[make_inst(1)])
        rob.rob_insert(req)
        rob.sim_tick()
        wb_req = make_wb_update(
            [True], [1], set_completed=[True], rob_idx_list=[0]
        )
        rob.rob_wb_update(wb_req)
        rob.sim_tick()
        resp = rob_read_head(rob, tid=0)
        assert resp.head_inst.robhi_trap_vl is None
        assert resp.head_inst.robhi_trap_vtype is None

        # Fault-slot branch: a faulted head's flattening comes
        # from the shared fault slot, whose exception dict never
        # carries the vsetvl keys -- both stay None.
        from o3.interfaces.types import FaultInfo

        rob2 = make_rob()
        req = make_insert_req([True], thread=0, inst_list=[make_inst(1)])
        rob2.rob_insert(req)
        rob2.sim_tick()
        fault = FaultInfo(fault_valid=True, fault_code=5, fault_addr=0x2000)
        wb_req = make_wb_update(
            [True], [1], set_completed=[True], fault_list=[fault],
            rob_idx_list=[0],
        )
        rob2.rob_wb_update(wb_req)
        rob2.sim_tick()
        resp = rob_read_head(rob2, tid=0)
        assert resp.head_inst.robhi_fault.fault_valid
        assert resp.head_inst.robhi_trap_vl is None
        assert resp.head_inst.robhi_trap_vtype is None
