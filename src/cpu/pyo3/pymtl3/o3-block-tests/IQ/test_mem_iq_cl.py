"""MemIQCL tests — STA/STD/LDA splitting (2026-07-09, G6 fix)."""

import os, sys
sys.path.insert(0, os.path.dirname(__file__))
from conftest import make_int_iq  # reuse IQ conftest setup

# Import MemIQCL directly
_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

import types
if "o3" not in sys.modules:
    _o3_module = types.ModuleType("o3")
    _o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
    sys.modules["o3"] = _o3_module
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
    sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import DefaultPassGroup
from o3.interfaces.types import PhysRegId, REG_CLASS_INT


def make_mem_iq(**kwargs):
    from o3.mem_iq_cl import MemIQCL
    dut = MemIQCL(**kwargs)
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    dut.iq_issue.method = lambda req: None
    dut.iq_issue.rdy.method = lambda: True
    return dut


class TestMemIQSTASTD:
    """STA/STD/LDA splitting (ADR 0027, G2 fix)."""

    def test_store_creates_sta_and_std_entries(self):
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=8)

        # Use NOT-ready source to prevent immediate issue
        req = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_store=True)
        req.inst = type('MockInst', (), {
            'seqnum': 42, 'tid': 0, 'op_class': 'LSU_INT_STORE',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req)
        dut.sim_tick()

        # Count valid entries
        sta = std = 0
        for e in dut.state_entries:
            if e["valid"]:
                if e.get("uop_type") == "STA":
                    sta += 1
                elif e.get("uop_type") == "STD":
                    std += 1
        assert sta == 1
        assert std == 1

    def test_sta_issues_with_uop_type(self):
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=8)
        issues = []
        dut.iq_issue.method = lambda req: issues.append(req)

        req = IQDispatchReq(num_src_regs=1, ready_src_idx=[True], is_store=True)
        req.inst = type('MockInst', (), {
            'seqnum': 42, 'tid': 0, 'op_class': 'LSU_INT_STORE',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req)
        dut.sim_tick()
        dut.sim_tick()

        # STA should issue (all srcs ready), STD may not (has data dependency)
        uops = [r.uop_type for r in issues]
        from o3.interfaces.iq_issue_ifc import MemUopType
        assert MemUopType.STA in uops

    def test_load_creates_lda_entry(self):
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=8)

        req = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_load=True)
        req.inst = type('MockInst', (), {
            'seqnum': 42, 'tid': 0, 'op_class': 'LSU_INT_LOAD',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req)
        dut.sim_tick()

        lda = sum(1 for e in dut.state_entries
                  if e["valid"] and e.get("uop_type") == "LDA")
        assert lda == 1


class TestMemIQBackpressure:
    """MEMIQ-1: No RuntimeError on full IQ — backpressure via rdy()."""

    def test_dispatch_rdy_false_when_iq_full(self):
        """rdy() returns False when IQ is full (0 free entries)."""
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=4)
        # Fill all 4 entries with 2 non-ready stores (2 entries each)
        for i in range(2):
            req = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_store=True)
            req.inst = type('MockInst', (), {
                'seqnum': i, 'tid': 0, 'op_class': 'LSU_INT_STORE',
                'phys_src_reg': [], 'phys_dest_reg': [],
            })()
            dut.iq_dispatch(req)
            dut.sim_tick()
        # IQ is full (2 stores × 2 entries = 4)
        assert dut.iq_dispatch.rdy() is False

    def test_dispatch_rdy_false_when_only_1_entry_free(self):
        """rdy() returns False when only 1 entry free — stores need 2."""
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=4)
        # 1 store (2 entries) + 1 load (1 entry) = 3 used, 1 free
        req1 = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_store=True)
        req1.inst = type('MockInst', (), {
            'seqnum': 1, 'tid': 0, 'op_class': 'LSU_INT_STORE',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req1)
        dut.sim_tick()

        req2 = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_load=True)
        req2.inst = type('MockInst', (), {
            'seqnum': 2, 'tid': 0, 'op_class': 'LSU_INT_LOAD',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req2)
        dut.sim_tick()

        # 3 entries used, 1 free — rdy should be False (store needs 2)
        assert dut.iq_dispatch.rdy() is False

    def test_dispatch_rdy_true_when_2_entries_free(self):
        """rdy() returns True when 2+ entries free (can accept a store)."""
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=4)
        # 1 store (2 entries) = 2 used, 2 free
        req = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_store=True)
        req.inst = type('MockInst', (), {
            'seqnum': 1, 'tid': 0, 'op_class': 'LSU_INT_STORE',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req)
        dut.sim_tick()
        assert dut.iq_dispatch.rdy() is True

    def test_no_runtime_error_on_full_iq_dispatch(self):
        """Dispatching when full does not raise RuntimeError.

        If rdy() is False but caller still calls method, the insert is
        buffered to pending_insert. up_process should skip the insert
        gracefully (leave pending_insert for next cycle) instead of
        raising RuntimeError in _alloc_entry.
        """
        from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
        dut = make_mem_iq(cfg_iq_size=4)
        # Fill IQ completely
        for i in range(2):
            req = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_store=True)
            req.inst = type('MockInst', (), {
                'seqnum': i, 'tid': 0, 'op_class': 'LSU_INT_STORE',
                'phys_src_reg': [], 'phys_dest_reg': [],
            })()
            dut.iq_dispatch(req)
            dut.sim_tick()
        assert not dut.iq_dispatch.rdy()
        # Force-call dispatch despite rdy=False (simulates a bug in caller)
        req = IQDispatchReq(num_src_regs=1, ready_src_idx=[False], is_store=True)
        req.inst = type('MockInst', (), {
            'seqnum': 99, 'tid': 0, 'op_class': 'LSU_INT_STORE',
            'phys_src_reg': [], 'phys_dest_reg': [],
        })()
        dut.iq_dispatch(req)  # buffers to pending_insert
        # sim_tick should NOT raise RuntimeError
        dut.sim_tick()
        # The over-capacity insert should have been dropped, not crashed
        # Verify original entries are intact
        valid_count = sum(1 for e in dut.state_entries if e["valid"])
        assert valid_count == 4  # still full, no corruption


def _make_mem_req(seqnum=42, tid=0, is_load=True, num_src=1,
                  ready_src=None, src_regs=None):
    """Helper: build IQDispatchReq for MemIQCL with real PhysRegId srcs."""
    from o3.interfaces.dispatch_iq_ifc import IQDispatchReq
    from o3.interfaces.types import PhysRegId, REG_CLASS_INT
    if ready_src is None:
        ready_src = [True] * num_src
    if src_regs is None:
        src_regs = [PhysRegId(reg_class=REG_CLASS_INT, index=i + 5,
                              flat_index=i + 5) for i in range(num_src)]
    req = IQDispatchReq(
        num_src_regs=num_src, num_dest_regs=0,
        phys_src_reg=src_regs, phys_dest_reg=[],
        ready_src_idx=ready_src,
        is_load=is_load, is_store=not is_load,
    )
    req.inst = type('MockInst', (), {
        'seqnum': seqnum, 'tid': tid,
        'op_class': 'LSU_INT_LOAD' if is_load else 'LSU_INT_STORE',
        'phys_src_reg': src_regs, 'phys_dest_reg': [],
    })()
    return req


class TestMemIQCleanupOnFree:
    """INTIQ-2/3 (applied to MemIQCL): depend_graph + age_matrix cleanup."""

    def test_issue_clears_depend_graph_entry(self):
        dut = make_mem_iq(cfg_iq_size=8)
        dut.iq_dispatch(_make_mem_req(
            seqnum=10, is_load=True, num_src=1, ready_src=[False],
            src_regs=[PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5)],
        ))
        dut.sim_tick()
        entry_idx = None
        for i in range(dut.cfg_iq_size):
            if dut.state_entries[i]["valid"]:
                entry_idx = i
                break
        assert entry_idx is not None
        assert entry_idx in dut.state_depend_graph[5]
        # Wake up producer → LDA ready → issued + freed
        dut.wb_wake_destreg(dest_regs=[5], decr_wb_outstanding=False)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_entries[entry_idx]["valid"] is False
        assert entry_idx not in dut.state_depend_graph[5]

    def test_issue_clears_age_matrix_row_and_col(self):
        dut = make_mem_iq(cfg_iq_size=8)
        # Two not-ready loads so they stay in IQ
        dut.iq_dispatch(_make_mem_req(
            seqnum=10, is_load=True, num_src=1, ready_src=[False],
            src_regs=[PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5)],
        ))
        dut.sim_tick()
        dut.iq_dispatch(_make_mem_req(
            seqnum=20, is_load=True, num_src=1, ready_src=[False],
            src_regs=[PhysRegId(reg_class=REG_CLASS_INT, index=6, flat_index=6)],
        ))
        dut.sim_tick()
        indices = [i for i in range(dut.cfg_iq_size) if dut.state_entries[i]["valid"]]
        assert len(indices) == 2
        idx0, idx1 = indices
        assert dut.state_age_matrix[idx0][idx1] is True
        # Wake up idx0's producer → idx0 issued + freed
        dut.wb_wake_destreg(dest_regs=[5], decr_wb_outstanding=False)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_entries[idx0]["valid"] is False
        for j in range(dut.cfg_iq_size):
            assert dut.state_age_matrix[idx0][j] is False
            assert dut.state_age_matrix[j][idx0] is False

    def test_reused_slot_does_not_inherit_stale_age(self):
        dut = make_mem_iq(cfg_iq_size=8)
        # A (not-ready load) first
        dut.iq_dispatch(_make_mem_req(
            seqnum=10, is_load=True, num_src=1, ready_src=[False],
            src_regs=[PhysRegId(reg_class=REG_CLASS_INT, index=5, flat_index=5)],
        ))
        dut.sim_tick()
        # B (not-ready load) second
        dut.iq_dispatch(_make_mem_req(
            seqnum=20, is_load=True, num_src=1, ready_src=[False],
            src_regs=[PhysRegId(reg_class=REG_CLASS_INT, index=6, flat_index=6)],
        ))
        dut.sim_tick()
        indices = [i for i in range(dut.cfg_iq_size) if dut.state_entries[i]["valid"]]
        assert len(indices) == 2
        idx_a, idx_b = indices
        assert dut.state_age_matrix[idx_a][idx_b] is True
        # Wake up A → A issued + freed
        dut.wb_wake_destreg(dest_regs=[5], decr_wb_outstanding=False)
        dut.sim_tick()
        dut.sim_tick()
        assert dut.state_entries[idx_a]["valid"] is False
        # Insert C (not-ready load) — reuses slot idx_a
        dut.iq_dispatch(_make_mem_req(
            seqnum=30, is_load=True, num_src=1, ready_src=[False],
            src_regs=[PhysRegId(reg_class=REG_CLASS_INT, index=7, flat_index=7)],
        ))
        dut.sim_tick()
        assert dut.state_entries[idx_a]["valid"] is True
        # C is NEWER than B → age_matrix[idx_a][idx_b] must be False
        assert dut.state_age_matrix[idx_a][idx_b] is False
        # B is older than C → age_matrix[idx_b][idx_a] must be True
        assert dut.state_age_matrix[idx_b][idx_a] is True
