"""Tests for BTBCL — Branch Target Buffer (CL level).

Spec reference: Frontend Block Spec Section 4.1 / BPredUnit Block Spec Section 3.8.1

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pytest
import pymtl3
from pymtl3 import DefaultPassGroup

from o3.btb_cl import BTBCL
from o3.interfaces.bpu_btb_ifc import (
    BTBAccessReq,
    BTBAccessResp,
    BTBUpdateReq,
)


def make_btb(
    cfg_num_entries=64, cfg_assoc=4, cfg_tag_bits=16, cfg_inst_shift=2, cfg_num_threads=1
):
    """Create a BTBCL DUT with real pymtl3 simulation setup."""
    dut = BTBCL(
        cfg_num_entries=cfg_num_entries,
        cfg_assoc=cfg_assoc,
        cfg_tag_bits=cfg_tag_bits,
        cfg_inst_shift=cfg_inst_shift,
        cfg_num_threads=cfg_num_threads,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


class TestBTBAccess:
    """Spec Section 3.8.1: BTB access (lookup with MRU update)."""

    def test_access_miss_returns_no_hit(self):
        """Accessing an empty BTB should return a miss."""
        btb = make_btb()
        req = BTBAccessReq(
            btb_access_req_valid=True,
            btb_access_pc=0x1000,
            btb_access_tid=0,
            btb_access_type=0,
        )
        resp = btb.access_req(req)
        assert resp.btb_access_hit is False

    def test_access_hit_after_install(self):
        """After installing an entry via update, access should hit."""
        btb = make_btb()
        # Install an entry
        update_req = BTBUpdateReq(
            btb_update_valid=True,
            btb_update_pc=0x1000,
            btb_update_tid=0,
            btb_update_target=0x2000,
            btb_update_type=1,
            btb_update_is_call=False,
            btb_update_is_return=False,
            btb_update_is_indirect=False,
            btb_update_is_uncond=False,
            btb_update_inst_size=4,
        )
        btb.update_req(update_req)
        # Tick 1: @update_once processes pending → _next_* (entry in _next, not state)
        btb.sim_tick()
        # Tick 2: @update_ff commits _next_* → state_* (entry now visible to access)
        btb.sim_tick()

        # Now access should hit
        access_req = BTBAccessReq(
            btb_access_req_valid=True,
            btb_access_pc=0x1000,
            btb_access_tid=0,
            btb_access_type=0,
        )
        resp = btb.access_req(access_req)
        assert resp.btb_access_hit is True
        assert resp.btb_access_target == 0x2000

    def test_access_returns_branch_metadata(self):
        """Access response should include all branch metadata fields."""
        btb = make_btb()
        update_req = BTBUpdateReq(
            btb_update_valid=True,
            btb_update_pc=0x1000,
            btb_update_tid=0,
            btb_update_target=0x2000,
            btb_update_type=2,
            btb_update_is_call=True,
            btb_update_is_return=False,
            btb_update_is_indirect=True,
            btb_update_is_uncond=True,
            btb_update_inst_size=4,
        )
        btb.update_req(update_req)
        btb.sim_tick()
        btb.sim_tick()

        access_req = BTBAccessReq(
            btb_access_req_valid=True,
            btb_access_pc=0x1000,
            btb_access_tid=0,
            btb_access_type=0,
        )
        resp = btb.access_req(access_req)
        assert resp.btb_access_hit is True
        assert resp.btb_access_target == 0x2000
        assert resp.btb_access_type == 2
        assert resp.btb_access_is_call is True
        assert resp.btb_access_is_return is False
        assert resp.btb_access_is_indirect is True
        assert resp.btb_access_is_uncond is True
        assert resp.btb_access_inst_size == 4

    def test_access_different_pc_misses(self):
        """Accessing a PC that was never installed should miss."""
        btb = make_btb()
        update_req = BTBUpdateReq(
            btb_update_valid=True,
            btb_update_pc=0x1000,
            btb_update_tid=0,
            btb_update_target=0x2000,
            btb_update_type=1,
        )
        btb.update_req(update_req)
        btb.sim_tick()

        # Access a different PC
        access_req = BTBAccessReq(
            btb_access_req_valid=True,
            btb_access_pc=0x3000,
            btb_access_tid=0,
            btb_access_type=0,
        )
        resp = btb.access_req(access_req)
        assert resp.btb_access_hit is False


class TestBTBUpdate:
    """Spec Section 3.8.1: BTB update (install entry, deferred to @update_ff)."""

    def test_update_req_buffers_update(self):
        """Update request is deferred: entry not visible until tick() runs."""
        btb = make_btb()
        update_req = BTBUpdateReq(
            btb_update_valid=True,
            btb_update_pc=0x1000,
            btb_update_tid=0,
            btb_update_target=0x2000,
            btb_update_type=1,
        )
        # Buffer the update
        btb.update_req(update_req)

        # Before tick(), the entry should NOT be visible
        access_req = BTBAccessReq(
            btb_access_req_valid=True,
            btb_access_pc=0x1000,
            btb_access_tid=0,
            btb_access_type=0,
        )
        resp = btb.access_req(access_req)
        assert resp.btb_access_hit is False

        # After tick(), the entry should be visible
        # First tick: @update_once processes pending → _next_*
        btb.sim_tick()
        # Second tick: @update_ff commits _next_* → state_*
        btb.sim_tick()
        resp = btb.access_req(access_req)
        assert resp.btb_access_hit is True
        assert resp.btb_access_target == 0x2000


class TestBTBFlush:
    """Spec Section 3.8.1: BTB flush (invalidate all entries)."""

    def test_flush_invalidates_all_entries(self):
        """After flush, all previously installed entries should miss."""
        btb = make_btb()
        # Install two entries at different PCs
        for pc, target in [(0x1000, 0x2000), (0x5000, 0x6000)]:
            update_req = BTBUpdateReq(
                btb_update_valid=True,
                btb_update_pc=pc,
                btb_update_tid=0,
                btb_update_target=target,
                btb_update_type=1,
            )
            btb.update_req(update_req)
            btb.sim_tick()  # @update_once processes pending → _next_*
            btb.sim_tick()  # @update_ff commits _next_* → state_*

        # Verify both entries are present before flush
        for pc in [0x1000, 0x5000]:
            access_req = BTBAccessReq(
                btb_access_req_valid=True,
                btb_access_pc=pc,
                btb_access_tid=0,
                btb_access_type=0,
            )
            resp = btb.access_req(access_req)
            assert resp.btb_access_hit is True

        # Flush the BTB
        btb.flush_req()
        btb.sim_tick()  # @update_once processes flush → _next_* invalid
        btb.sim_tick()  # @update_ff commits _next_* → state_* invalid

        # Both entries should now miss
        for pc in [0x1000, 0x5000]:
            access_req = BTBAccessReq(
                btb_access_req_valid=True,
                btb_access_pc=pc,
                btb_access_tid=0,
                btb_access_type=0,
            )
            resp = btb.access_req(access_req)
            assert resp.btb_access_hit is False
