"""Tests for BimodalCL — Bimodal conditional predictor.

Spec reference: BPredUnit Block Spec Section 3.8.2

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pytest
from o3.bimodal_cl import BimodalCL
from o3.interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredPlaceholderReq,
    CPredPlaceholderResp,
    CPredSquashReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)


def make_bimodal(num_entries=16, inst_shift=2, num_threads=1, hist_depth=8):
    """Create a BimodalCL instance with small parameters for testing."""
    return BimodalCL(
        num_entries=num_entries,
        inst_shift=inst_shift,
        num_threads=num_threads,
        hist_depth=hist_depth,
    )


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
        b.counters[idx] = 2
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
        b.apply_update_ff()
        # No state should have changed — no GHR exists in bimodal
        # Just verify no error and counters are untouched
        assert all(c == 0 for c in b.counters)


# ---------------------------------------------------------------------------
# TestBimodalTrain
# ---------------------------------------------------------------------------


class TestBimodalTrain:
    """Bimodal train_req — train counter table + consume checkpoint."""

    def test_train_increments_counter_on_taken(self):
        """On taken, counter is incremented (capped at 3)."""
        b = make_bimodal()
        idx = (0x100 >> 2) % 16
        assert b.counters[idx] == 0
        req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=True,
        )
        b.train_req(req)
        b.apply_update_ff()
        assert b.counters[idx] == 1

    def test_train_decrements_counter_on_not_taken(self):
        """On not-taken, counter is decremented (floored at 0)."""
        b = make_bimodal()
        idx = (0x100 >> 2) % 16
        b.counters[idx] = 2
        req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=False,
        )
        b.train_req(req)
        b.apply_update_ff()
        assert b.counters[idx] == 1


# ---------------------------------------------------------------------------
# TestBimodalSquash
# ---------------------------------------------------------------------------


class TestBimodalSquash:
    """Bimodal squash_req — release checkpoint (no GHR to restore)."""

    def test_squash_releases_checkpoint(self):
        """Squash releases the checkpoint entry (no GHR to restore in bimodal)."""
        b = make_bimodal()
        # First do a lookup to allocate a checkpoint
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = b.lookup_req(lookup_req)
        hist_idx = resp.cPred_lookup_hist_idx
        assert b._chkpt.count == 1

        # Squash should release the checkpoint
        squash_req = CPredSquashReq(
            cPred_squash_valid=True,
            cPred_squash_tid=0,
            cPred_squash_hist_idx=hist_idx,
        )
        b.squash_req(squash_req)
        b.apply_update_ff()
        assert b._chkpt.count == 0


# ---------------------------------------------------------------------------
# TestBimodalPlaceholder
# ---------------------------------------------------------------------------


class TestBimodalPlaceholder:
    """Bimodal placeholder_req — allocate checkpoint without state change."""

    def test_placeholder_allocates_checkpoint(self):
        """Placeholder allocates a checkpoint but does not change counters."""
        b = make_bimodal()
        req = CPredPlaceholderReq(
            cPred_placeholder_valid=True,
            cPred_placeholder_pc=0x200,
            cPred_placeholder_tid=0,
        )
        resp = b.placeholder_req(req)
        # Checkpoint allocated
        assert b._chkpt.count == 1
        # Counters unchanged
        assert all(c == 0 for c in b.counters)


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
        idx = resp.cPred_lookup_hist_idx
        counter_idx = bimodal._compute_index(0x100)
        counter_before = bimodal.counters[counter_idx]
        bimodal.train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=0x100,
                cPred_train_tid=0,
                cPred_train_taken=True,
                cPred_train_hist_idx=idx,
                cPred_train_squashed=True,
                cPred_train_target=0x200,
            )
        )
        bimodal.apply_update_ff()
        assert bimodal.counters[counter_idx] == counter_before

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
        hist_idx = resp.cPred_lookup_hist_idx
        assert b._chkpt.count == 1
        b.train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=0x100,
                cPred_train_tid=0,
                cPred_train_taken=True,
                cPred_train_hist_idx=hist_idx,
                cPred_train_squashed=True,
                cPred_train_target=0x200,
            )
        )
        b.apply_update_ff()
        assert b._chkpt.count == 0
