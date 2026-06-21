"""Tests for RASCL — Return Address Stack (CL implementation).

Spec reference: BPredUnit Block Spec Section 3.8.4

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pytest
import pymtl3
from pymtl3 import DefaultPassGroup

from o3.interfaces.bpu_ras_ifc import (
    RASCommitReq,
    RASPopReq,
    RASPopResp,
    RASPushReq,
    RASPushResp,
    RASSquashToReq,
)
from o3.ras_cl import RASCL


def make_ras(depth=8, checkpoint_with_addr=True, num_threads=1, hist_depth=64):
    """Create a RASCL DUT with real pymtl3 simulation setup."""
    dut = RASCL(
        cfg_depth=depth,
        cfg_checkpoint_with_addr=checkpoint_with_addr,
        cfg_num_threads=num_threads,
        cfg_hist_depth=hist_depth,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut



# ===========================================================================
# TestRASPush
# ===========================================================================


class TestRASPush:
    """Spec Section 3.8.4: Push operation."""

    def test_push_returns_hist_idx(self):
        """Push should return a valid hist_idx in the push response."""
        ras = make_ras()
        req = RASPushReq(
            ras_push_valid=True,
            ras_push_tid=0,
            ras_push_return_addr=0x1000,
        )
        resp = ras.push_req(req)
        assert isinstance(resp, RASPushResp)
        assert 0 <= resp.ras_push_bb_idx < ras.ckpt_sram.depth()

    def test_push_stores_return_address(self):
        """Push should store the return address on the stack."""
        ras = make_ras()
        addr = 0xDEADBEEF
        req = RASPushReq(
            ras_push_valid=True,
            ras_push_tid=0,
            ras_push_return_addr=addr,
        )
        ras.push_req(req)
        # Stack writes are buffered — must tick twice to commit
        ras.sim_tick()  # @update_once processes pending → _next_stack
        ras.sim_tick()  # @update_ff commits _next_stack → state
        # The address should be at the bottom of the stack (tos was 0 before push)
        assert ras._state_stack[0][0] == addr

    def test_push_increments_tos(self):
        """Push should increment tos and used for the thread."""
        ras = make_ras()
        assert ras._state_reg_tos[0] == 0
        assert ras._state_reg_used[0] == 0
        req = RASPushReq(
            ras_push_valid=True,
            ras_push_tid=0,
            ras_push_return_addr=0x1000,
        )
        ras.push_req(req)
        # Pending push is applied by @update_once, then committed by @update_ff
        ras.sim_tick()
        ras.sim_tick()
        assert ras._state_reg_tos[0] == 1
        assert ras._state_reg_used[0] == 1

    def test_push_allocates_checkpoint(self):
        """Push should allocate a checkpoint saving PRE-push state."""
        ras = make_ras()
        req = RASPushReq(
            ras_push_valid=True,
            ras_push_tid=0,
            ras_push_return_addr=0x1000,
        )
        resp = ras.push_req(req)
        # alloc only reserves — must tick twice to commit to SRAM
        ras.sim_tick()  # @update_once allocates checkpoint in _next_ckpt
        ras.sim_tick()  # @update_ff commits _next_ckpt → state
        # Checkpoint should exist at the returned hist_idx
        ckpt = ras.ckpt_sram.get_by_index(resp.ras_push_bb_idx)
        assert ckpt.valid is True
        assert ckpt.tid == 0
        assert ckpt.pushed is True
        assert ckpt.poped is False
        # PRE-push state: tos was 0, used was 0
        assert ckpt.tos == 0
        assert ckpt.used == 0


# ===========================================================================
# TestRASPop
# ===========================================================================


class TestRASPop:
    """Spec Section 3.8.4: Pop operation."""

    def test_pop_empty_returns_empty(self):
        """Pop on empty RAS should return empty=True."""
        ras = make_ras()
        req = RASPopReq(
            ras_pop_valid=True,
            ras_pop_tid=0,
        )
        resp = ras.pop_req(req)
        assert isinstance(resp, RASPopResp)
        assert resp.ras_pop_empty is True

    def test_pop_returns_last_pushed(self):
        """Pop should return the most recently pushed address."""
        ras = make_ras()
        addr = 0xCAFEBABE
        push_req = RASPushReq(
            ras_push_valid=True,
            ras_push_tid=0,
            ras_push_return_addr=addr,
        )
        ras.push_req(push_req)
        pop_req = RASPopReq(
            ras_pop_valid=True,
            ras_pop_tid=0,
        )
        resp = ras.pop_req(pop_req)
        assert resp.ras_pop_empty is False
        assert resp.ras_pop_target == addr

    def test_pop_returns_hist_idx(self):
        """Pop should return a valid hist_idx in the pop response."""
        ras = make_ras()
        push_req = RASPushReq(
            ras_push_valid=True,
            ras_push_tid=0,
            ras_push_return_addr=0x1000,
        )
        ras.push_req(push_req)
        pop_req = RASPopReq(
            ras_pop_valid=True,
            ras_pop_tid=0,
        )
        resp = ras.pop_req(pop_req)
        assert isinstance(resp, RASPopResp)
        assert 0 <= resp.ras_pop_bb_idx < ras.ckpt_sram.depth()

    def test_pop_lifo_ordering(self):
        """Pop should return addresses in LIFO order."""
        ras = make_ras()
        addrs = [0x1000, 0x2000, 0x3000]
        for addr in addrs:
            ras.push_req(
                RASPushReq(
                    ras_push_valid=True,
                    ras_push_tid=0,
                    ras_push_return_addr=addr,
                )
            )
        # Pop in reverse order
        for expected in reversed(addrs):
            resp = ras.pop_req(
                RASPopReq(
                    ras_pop_valid=True,
                    ras_pop_tid=0,
                )
            )
            assert resp.ras_pop_target == expected
            assert resp.ras_pop_empty is False


# ===========================================================================
# TestRASSquash
# ===========================================================================


class TestRASSquash:
    """Spec Section 3.8.4: Squash operation (checkpoint restore)."""

    def test_squash_undoes_push(self):
        """Squash after push should restore PRE-push RAS state.

        Push checkpoint saves PRE-push state (tos, used).
        Squash restores that state, undoing the push.
        """
        ras = make_ras()
        # Push an address
        push_resp = ras.push_req(
            RASPushReq(
                ras_push_valid=True,
                ras_push_tid=0,
                ras_push_return_addr=0x1000,
            )
        )
        hist_idx = push_resp.ras_push_bb_idx
        # Tick twice to commit the push to committed state
        ras.sim_tick()
        ras.sim_tick()
        # Verify state changed
        assert ras._state_reg_tos[0] == 1
        assert ras._state_reg_used[0] == 1
        # Squash the push
        squash_req = RASSquashToReq(
            ras_squash_to_valid=True,
            ras_squash_to_tid=0,
            ras_squash_to_bb_idx=hist_idx,
        )
        ras.squash_to_req(squash_req)
        ras.sim_tick()  # @update_once processes squash → _next_tos, _next_used
        ras.sim_tick()  # @update_ff commits _next_* → state
        # State should be restored to PRE-push
        assert ras._state_reg_tos[0] == 0
        assert ras._state_reg_used[0] == 0

    def test_squash_undoes_younger_push_keeps_older(self):
        """Squash of a younger push should undo it but keep older pushes.

        Push A, then Push B. Squash B should undo B but keep A.
        """
        ras = make_ras()
        # Push A
        push_a_resp = ras.push_req(
            RASPushReq(
                ras_push_valid=True,
                ras_push_tid=0,
                ras_push_return_addr=0x1000,
            )
        )
        # Push B
        push_b_resp = ras.push_req(
            RASPushReq(
                ras_push_valid=True,
                ras_push_tid=0,
                ras_push_return_addr=0x2000,
            )
        )
        # Tick twice to commit both pushes
        ras.sim_tick()
        ras.sim_tick()
        # State: tos=2, used=2
        assert ras._state_reg_tos[0] == 2
        assert ras._state_reg_used[0] == 2
        # Squash B (the younger push)
        squash_req = RASSquashToReq(
            ras_squash_to_valid=True,
            ras_squash_to_tid=0,
            ras_squash_to_bb_idx=push_b_resp.ras_push_bb_idx,
        )
        ras.squash_to_req(squash_req)
        ras.sim_tick()  # @update_once processes squash → _next_tos, _next_used
        ras.sim_tick()  # @update_ff commits _next_* → state
        # State should be back to after Push A: tos=1, used=1
        assert ras._state_reg_tos[0] == 1
        assert ras._state_reg_used[0] == 1
        # Pop should return A's address
        pop_resp = ras.pop_req(
            RASPopReq(
                ras_pop_valid=True,
                ras_pop_tid=0,
            )
        )
        assert pop_resp.ras_pop_target == 0x1000


# ===========================================================================
# TestRASCommit
# ===========================================================================


class TestRASCommit:
    """Spec Section 3.8.4: Commit operation (checkpoint release)."""

    def test_commit_releases_checkpoint(self):
        """Commit should release the checkpoint entry."""
        ras = make_ras()
        push_resp = ras.push_req(
            RASPushReq(
                ras_push_valid=True,
                ras_push_tid=0,
                ras_push_return_addr=0x1000,
            )
        )
        hist_idx = push_resp.ras_push_bb_idx
        # alloc only reserves — must tick twice to commit to SRAM
        ras.sim_tick()  # @update_once processes pending → _next_ckpt
        ras.sim_tick()  # @update_ff commits _next_ckpt → state
        # Verify checkpoint is valid
        ckpt = ras.ckpt_sram.get_by_index(hist_idx)
        assert ckpt.valid is True
        # Commit
        commit_req = RASCommitReq(
            ras_commit_valid=True,
            ras_commit_tid=0,
            ras_commit_bb_idx=hist_idx,
        )
        ras.commit_req(commit_req)
        ras.sim_tick()  # @update_once processes commit → _next_ckpt
        ras.sim_tick()  # @update_ff commits _next_ckpt → state
        # Checkpoint should be invalidated
        ckpt = ras.ckpt_sram.get_by_index(hist_idx)
        assert ckpt.valid is False

    def test_commit_preserves_ras_state(self):
        """Commit should not change the RAS stack state."""
        ras = make_ras()
        addr = 0xBEEF
        push_resp = ras.push_req(
            RASPushReq(
                ras_push_valid=True,
                ras_push_tid=0,
                ras_push_return_addr=addr,
            )
        )
        # Commit the push to state before recording pre-commit values
        ras.sim_tick()
        ras.sim_tick()
        # Record state before commit
        tos_before = ras._state_reg_tos[0]
        used_before = ras._state_reg_used[0]
        # Commit
        commit_req = RASCommitReq(
            ras_commit_valid=True,
            ras_commit_tid=0,
            ras_commit_bb_idx=push_resp.ras_push_bb_idx,
        )
        ras.commit_req(commit_req)
        ras.sim_tick()  # @update_once processes commit → _next_ckpt
        ras.sim_tick()  # @update_ff commits _next_ckpt → state
        # State should be unchanged
        assert ras._state_reg_tos[0] == tos_before
        assert ras._state_reg_used[0] == used_before
