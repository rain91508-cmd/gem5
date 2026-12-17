"""V-3b vec-LSU channel tests for LSQParentCL.

The walker (execute_vec_load) and the SQ vec payload path
(execute_vec_store -> SQStore walk -> commit drain) driven
end-to-end over the real sub-blocks, with the DTLB and
D-Cache mocked at the parent's external ports (the
conftest idiom).
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_lsq_parent
from o3.interfaces.fu_complete_ifc import VecLsuPayload
from o3.interfaces.lsq_dcache_ifc import LoadDCacheResp, StoreDCacheResp
from o3.interfaces.types import FaultInfo

HINT = 1 << 30


def _capture(dut):
    cap = {"resps": [], "loads": [], "stores": [], "frc": []}
    dut.lsq_execute_resp.method = lambda b: cap["resps"].append(b)
    dut.dcache_load_pa_req.method = lambda r: cap["loads"].append(r)
    dut.dcache_store_pa_req.method = lambda r: cap["stores"].append(r)
    dut.fu_real_complete.method = lambda *a, **k: cap["frc"].append(a)
    return cap


class TestVecLoadWalk:
    def test_two_element_load_assembles_in_order(self):
        dut = make_lsq_parent()
        cap = _capture(dut)
        lq_idx = dut.insert_load(
            seqnum=11, tid=0, pc=0, mem_size=4,
            dest_phys_reg=33, rob_idx=5,
        )
        dut.sim_tick()  # dispatch: entry valid
        dut.execute_vec_load(
            lq_idx,
            VecLsuPayload(eff_addrs=[0x1000, 0x1004], elem_size=4),
            0,
            cluster_id=2, iq_local_id=3,
        )
        dut.sim_tick()  # claim walker + translate element 0
        assert dut.vec_walkers[0] is not None
        assert dut.vec_lq_owner[lq_idx] == 0
        assert (
            dut.dtlb_probe.state_in_flight[lq_idx].vaddr == 0x1000
        )
        dut.translate_result(lq_idx, 0x8000, FaultInfo(), False, 0)
        dut.sim_tick()  # divert to walker + fire DCache elem 0
        assert len(cap["loads"]) == 1
        assert cap["loads"][0].paddr == 0x8000
        assert cap["loads"][0].size == 4
        assert cap["loads"][0].cflow_hint == HINT
        dut.dcache_load_resp(
            LoadDCacheResp(
                idx=lq_idx, is_frag1=False, data=0xAAAA,
                fault=0, cflow_hint=HINT,
            )
        )
        dut.sim_tick()  # assemble elem 0 + translate elem 1
        dut.sim_tick()  # (vaddr staging settles)
        dut.translate_result(lq_idx, 0x9000, FaultInfo(), False, 0)
        dut.sim_tick()  # divert + fire DCache elem 1
        assert len(cap["loads"]) == 2
        assert cap["loads"][1].paddr == 0x9000
        dut.dcache_load_resp(
            LoadDCacheResp(
                idx=lq_idx, is_frag1=False, data=0xBBBB,
                fault=0, cflow_hint=HINT,
            )
        )
        dut.sim_tick()  # assemble + complete
        assert len(cap["resps"]) == 1
        resp = cap["resps"][0]
        # (a2) split channel: the assembled register rides
        # vec_result, not the shared scalar result.
        assert resp.vec_result_valid is True
        assert resp.vec_result == 0xAAAA | (0xBBBB << 32)
        assert resp.fault_info.fault_valid is False
        assert (2, 3) in cap["frc"]
        assert dut.vec_walkers[0] is None
        dut.sim_tick()  # force_complete drains
        assert dut.lq_core.state_lq[lq_idx].completed is True

    def test_old_vd_seed_preserves_uncovered_elements(self):
        """V-5b: the walker seeds its assembly from the
        payload's old_vd; a one-element load overwrites only
        element 0's field (masked placement, not an OR - the
        seed's element-0 bits are all ones, the loaded data
        is not)."""
        dut = make_lsq_parent()
        cap = _capture(dut)
        lq_idx = dut.insert_load(
            seqnum=14, tid=0, pc=0, mem_size=4,
            dest_phys_reg=33, rob_idx=8,
        )
        dut.sim_tick()
        old_vd = (0xDEAD << 96) | (0xBEEF << 64) | (0xCAFE << 32) \
            | 0xFFFFFFFF
        dut.execute_vec_load(
            lq_idx,
            VecLsuPayload(
                eff_addrs=[0x1000], elem_size=4, old_vd=old_vd),
            0,
        )
        dut.sim_tick()
        dut.translate_result(lq_idx, 0x8000, FaultInfo(), False, 0)
        dut.sim_tick()
        dut.dcache_load_resp(
            LoadDCacheResp(
                idx=lq_idx, is_frag1=False, data=0xAAAA,
                fault=0, cflow_hint=HINT,
            )
        )
        dut.sim_tick()
        assert len(cap["resps"]) == 1
        assert cap["resps"][0].vec_result_valid is True
        assert cap["resps"][0].vec_result == (
            (old_vd & ~0xFFFFFFFF) | 0xAAAA)

    def test_empty_load_returns_old_vd(self):
        """V-5b: a vl=0 load completes with vd undisturbed -
        the assembled result is the seed itself."""
        dut = make_lsq_parent()
        cap = _capture(dut)
        lq_idx = dut.insert_load(
            seqnum=15, tid=0, pc=0, mem_size=4,
            dest_phys_reg=33, rob_idx=9,
        )
        dut.sim_tick()
        old_vd = (0x1234 << 64) | 0x5678
        dut.execute_vec_load(
            lq_idx,
            VecLsuPayload(eff_addrs=[], elem_size=4, old_vd=old_vd),
            0,
        )
        dut.sim_tick()
        assert len(cap["resps"]) == 1
        assert cap["resps"][0].vec_result_valid is True
        assert cap["resps"][0].vec_result == old_vd
        assert cap["loads"] == []

    def test_fault_on_second_element_completes_faulted(self):
        dut = make_lsq_parent()
        cap = _capture(dut)
        lq_idx = dut.insert_load(
            seqnum=12, tid=0, pc=0, mem_size=4,
            dest_phys_reg=33, rob_idx=6,
        )
        dut.sim_tick()
        dut.execute_vec_load(
            lq_idx,
            VecLsuPayload(eff_addrs=[0x1000, 0x1004], elem_size=4),
            0,
        )
        dut.sim_tick()
        dut.translate_result(lq_idx, 0x8000, FaultInfo(), False, 0)
        dut.sim_tick()
        dut.dcache_load_resp(
            LoadDCacheResp(
                idx=lq_idx, is_frag1=False, data=0xAAAA,
                fault=0, cflow_hint=HINT,
            )
        )
        dut.sim_tick()
        dut.sim_tick()
        dut.translate_result(
            lq_idx,
            0,
            FaultInfo(
                fault_valid=True, fault_code=13, fault_addr=0x1004
            ),
            False,
            0,
        )
        dut.sim_tick()  # walker completes faulted
        assert len(cap["loads"]) == 1  # no DCache access for elem 1
        assert len(cap["resps"]) == 1
        resp = cap["resps"][0]
        assert resp.fault_info.fault_valid is True
        assert resp.fault_info.fault_code == 13
        assert dut.vec_walkers[0] is None

    def test_empty_load_completes_immediately(self):
        dut = make_lsq_parent()
        cap = _capture(dut)
        lq_idx = dut.insert_load(
            seqnum=13, tid=0, pc=0, mem_size=4,
            dest_phys_reg=33, rob_idx=7,
        )
        dut.sim_tick()
        dut.execute_vec_load(
            lq_idx, VecLsuPayload(eff_addrs=[], elem_size=4), 0
        )
        dut.sim_tick()  # claim + immediate completion (vl=0)
        assert len(cap["resps"]) == 1
        assert cap["resps"][0].result == 0
        assert cap["loads"] == []
        assert dut.vec_walkers[0] is None


class TestVecStoreWalk:
    def _drive_walk(self, dut, sq_idx, sq_tag):
        dut.translate_result(sq_tag, 0xA000, FaultInfo(), False, 0)
        dut.sim_tick()  # parent SQ arm buffers set_phys_addr
        dut.sim_tick()  # SQStore divert + walk fires elem 1 xlate
        dut.translate_result(sq_tag, 0xB000, FaultInfo(), False, 0)
        dut.sim_tick()
        dut.sim_tick()  # divert + walk drains (bypass resp)

    def test_store_walk_commit_drain_and_acks(self):
        dut = make_lsq_parent()
        cap = _capture(dut)
        sq_idx = dut.insert_store(seqnum=21, tid=0, pc=0, mem_size=4)
        dut.sim_tick()
        dut.execute_vec_store(
            sq_idx,
            VecLsuPayload(
                eff_addrs=[0x2000, 0x2004],
                elem_size=4,
                store_data=[0x1111, 0x2222],
            ),
            0,
        )
        dut.sim_tick()  # parent routes the payload
        dut.sim_tick()  # SQStore stages it + walk fires elem 0 xlate
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        assert (
            dut.dtlb_probe.state_in_flight[sq_tag].vaddr == 0x2000
        )
        self._drive_walk(dut, sq_idx, sq_tag)
        entry = dut.sq_store.state_sq[sq_idx]
        assert entry.vec_phase == "drain"
        assert entry.eff_addr_valid is True
        dut.commit_stores(tid=0, youngest_seqnum=21)
        # Drain: ack each element as its request appears
        # (the per-thread in-flight cap may serialize them).
        seen = 0
        for _ in range(12):
            dut.sim_tick()
            while seen < len(cap["stores"]):
                req = cap["stores"][seen]
                seen += 1
                dut.dcache_store_resp(
                    StoreDCacheResp(
                        idx=sq_idx, is_frag1=False, fault=0
                    )
                )
            if seen == 2 and dut.sq_store.state_sq[sq_idx].completed:
                break
        assert seen == 2
        assert cap["stores"][0].phys_addr == 0xA000
        assert cap["stores"][0].data == 0x1111
        assert cap["stores"][0].size == 4
        assert cap["stores"][1].phys_addr == 0xB000
        assert cap["stores"][1].data == 0x2222
        # The second ack completed the store (store_complete
        # is a Layer-1 method - the flag is set by the ack
        # itself); the batch-pop then frees the entry.
        assert dut.sq_store.state_sq[sq_idx].completed is True
        dut.sim_tick()
        dut.sim_tick()
        assert dut.sq_store.state_sq[sq_idx].valid is False

    def test_store_translation_fault_suppresses_writes(self):
        dut = make_lsq_parent()
        cap = _capture(dut)
        sq_idx = dut.insert_store(seqnum=22, tid=0, pc=0, mem_size=4)
        dut.sim_tick()
        dut.execute_vec_store(
            sq_idx,
            VecLsuPayload(
                eff_addrs=[0x2000], elem_size=4,
                store_data=[0x1111],
            ),
            0,
        )
        dut.sim_tick()
        dut.sim_tick()
        sq_tag = (1 << (dut.cfg_tag_n + 1)) | sq_idx
        dut.translate_result(
            sq_tag,
            0,
            FaultInfo(
                fault_valid=True, fault_code=15, fault_addr=0x2000
            ),
            False,
            0,
        )
        dut.sim_tick()
        dut.sim_tick()  # divert + F2 fault resp
        fault_resps = [
            r for r in cap["resps"] if r.fault_info.fault_valid
        ]
        assert len(fault_resps) == 1
        assert fault_resps[0].fault_info.fault_code == 15
        dut.commit_stores(tid=0, youngest_seqnum=22)
        for _ in range(4):
            dut.sim_tick()
        assert cap["stores"] == []  # no D-Cache write ever fires
