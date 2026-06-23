"""Tests for BimodalCL — Bimodal conditional predictor.

Uses real PyMTL3 simulation: DefaultPassGroup(), sim_reset(), sim_tick().

Spec reference: BPredUnit Block Spec Section 3.8.2
"""

import pytest
import pymtl3
from pymtl3 import DefaultPassGroup

from o3.bimodal_cl import BimodalCL
from o3.interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredSquashToReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)


def make_bimodal(cfg_num_entries=16, cfg_inst_shift=2, cfg_num_threads=1, cfg_hist_depth=8):
    """Create a BimodalCL DUT with real pymtl3 simulation setup."""
    dut = BimodalCL(
        cfg_num_entries=cfg_num_entries,
        cfg_inst_shift=cfg_inst_shift,
        cfg_num_threads=cfg_num_threads,
        cfg_hist_depth=cfg_hist_depth,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


# ---------------------------------------------------------------------------
# TestBimodalLookup
# ---------------------------------------------------------------------------


class TestBimodalLookup:
    """Bimodal lookup_req — combinational read of counter table."""

    def test_initial_prediction_is_not_taken(self):
        """All counters start at 0 (weakly not-taken), so prediction is not-taken."""
        b = make_bimodal()
        req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = b.lookup_req(req)
        assert resp.cPred_lookup_taken is False

    def test_lookup_returns_prediction(self):
        """After setting a counter to >= 2, lookup should return taken."""
        b = make_bimodal()
        # Index for PC=0x100: (0x100 >> 2) % 16 = 64 % 16 = 0
        idx = (0x100 >> 2) % 16
        b._state_counters[idx] = 2
        req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = b.lookup_req(req)
        assert resp.cPred_lookup_taken is True


# ---------------------------------------------------------------------------
# TestBimodalUpdateHist
# ---------------------------------------------------------------------------


class TestBimodalUpdateHist:
    """Bimodal update_hist_req — no-op (bimodal has no GHR)."""

    def test_update_hist_is_noop(self):
        """update_hist_req does nothing in bimodal predictor (no GHR to update)."""
        b = make_bimodal()
        req = CPredUpdateHistReq(
            cPred_update_hist_valid=True,
            cPred_update_hist_pc=0x100,
            cPred_update_hist_tid=0,
            cPred_update_hist_taken=True,
        )
        b.update_hist_req(req)
        b.sim_tick()
        # No state should have changed — no GHR exists in bimodal
        # Just verify no error and counters are untouched
        assert all(c == 0 for c in b._state_counters)


# ---------------------------------------------------------------------------
# TestBimodalTrain
# ---------------------------------------------------------------------------


class TestBimodalTrain:
    """Bimodal train_req — train counter table + consume checkpoint."""

    def test_train_increments_counter_on_taken(self):
        """On taken, counter is incremented (capped at 3)."""
        b = make_bimodal()
        idx = (0x100 >> 2) % 16
        assert b._state_counters[idx] == 0
        req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=True,
        )
        b.train_req(req)
        b.sim_tick()  # @update_once processes pending → _next_*
        b.sim_tick()  # @update_ff commits _next_* → state_*
        assert b._state_counters[idx] == 1

    def test_train_decrements_counter_on_not_taken(self):
        """On not-taken, counter is decremented (floored at 0)."""
        b = make_bimodal()
        idx = (0x100 >> 2) % 16
        # Must set both state and _next for 5-layer pattern
        # (@update_ff overwrites state with _next before @update_once runs)
        b._state_counters[idx] = 2
        b._next_counters[idx] = 2
        req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=False,
        )
        b.train_req(req)
        b.sim_tick()  # @update_once processes pending → _next_*
        b.sim_tick()  # @update_ff commits _next_* → state_*
        assert b._state_counters[idx] == 1


# ---------------------------------------------------------------------------
# TestBimodalSquash
# ---------------------------------------------------------------------------


class TestBimodalSquash:
    """Bimodal squash_req — release checkpoint (no GHR to restore)."""

    def test_squash_releases_checkpoint(self):
        """Squash keeps the anchor entry; younger entries are released."""
        b = make_bimodal()
        # First do a lookup to allocate a checkpoint
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = b.lookup_req(lookup_req)
        b.sim_tick()  # @update_once allocates checkpoint in _next_chkpt
        b.sim_tick()  # @update_ff commits _next_chkpt → state
        bb_idx = resp.cPred_lookup_bb_idx
        assert b.chkpt.head(0) != b.chkpt.INVALID

        # Squash should keep the anchor entry (squash_to keeps anchor)
        squash_req = CPredSquashToReq(
            cPred_squash_to_valid=True,
            cPred_squash_to_tid=0,
            cPred_squash_to_bb_idx=bb_idx,
        )
        b.squash_to_req(squash_req)
        b.sim_tick()  # @update_once processes squash → _next_chkpt
        b.sim_tick()  # @update_ff commits _next_chkpt → state
        # Anchor entry is kept by squash_to; it will be released during commit
        assert b.chkpt.head(0) != b.chkpt.INVALID


# ---------------------------------------------------------------------------
# TestBimodalTrainSquashed
# ---------------------------------------------------------------------------


class TestBimodalTrainSquashed:
    """Spec Section 2.5.2 step 4: Train with squash=True (no GHR, just train counter)."""

    def test_train_squashed_does_not_update_counter(self):
        """Spec Section 3.8.2: Train with squash=True does NOT update counter tables."""
        bimodal = make_bimodal()
        resp = bimodal.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        idx = resp.cPred_lookup_bb_idx
        counter_idx = bimodal._compute_index(0x100)
        counter_before = bimodal._state_counters[counter_idx]
        bimodal.train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=0x100,
                cPred_train_tid=0,
                cPred_train_taken=True,
                cPred_train_bb_idx=idx,
                cPred_train_squashed=True,
                cPred_train_target=0x200,
            )
        )
        bimodal.sim_tick()  # @update_once processes train → _next_counters
        bimodal.sim_tick()  # @update_ff commits _next_counters → state
        assert bimodal._state_counters[counter_idx] == counter_before

    def test_train_squashed_releases_checkpoint(self):
        """Train with squashed=True releases the checkpoint."""
        b = make_bimodal()
        resp = b.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        b.sim_tick()  # @update_once allocates checkpoint
        b.sim_tick()  # @update_ff commits checkpoint
        bb_idx = resp.cPred_lookup_bb_idx
        assert b.chkpt.head(0) != b.chkpt.INVALID
        b.train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=0x100,
                cPred_train_tid=0,
                cPred_train_taken=True,
                cPred_train_bb_idx=bb_idx,
                cPred_train_squashed=True,
                cPred_train_target=0x200,
            )
        )
        b.sim_tick()  # @update_once processes train → _next_chkpt
        b.sim_tick()  # @update_ff commits _next_chkpt → state
        assert b.chkpt.head(0) == b.chkpt.INVALID
