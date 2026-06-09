"""Tests for GshareCL — Gshare conditional predictor.

Spec reference: BPredUnit Block Spec Section 3.8.2

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pytest
from o3.gshare_cl import GshareCL
from o3.interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredPlaceholderReq,
    CPredPlaceholderResp,
    CPredSquashReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)


def make_gshare(
    ghr_width=4, num_counters=16, inst_shift=2, num_threads=1, hist_depth=8
):
    """Create a GshareCL instance with small parameters for testing."""
    return GshareCL(
        ghr_width=ghr_width,
        num_counters=num_counters,
        inst_shift=inst_shift,
        num_threads=num_threads,
        hist_depth=hist_depth,
    )


# ---------------------------------------------------------------------------
# TestGshareLookup
# ---------------------------------------------------------------------------


class TestGshareLookup:
    """Spec Section 3.8.2: lookup_req — combinational read."""

    def test_initial_prediction_is_not_taken(self):
        """All counters start at 0 (weakly not-taken), so prediction is not-taken."""
        g = make_gshare()
        req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(req)
        assert resp.cPred_lookup_taken is False

    def test_lookup_returns_taken_or_not_taken(self):
        """After training a counter to >= 2, lookup should return taken."""
        g = make_gshare()
        # Train counter at index for PC=0x100 to taken multiple times
        idx = ((0x100 >> 2) ^ 0) % 16
        g.counters[idx] = 2
        req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(req)
        assert resp.cPred_lookup_taken is True

    def test_lookup_allocates_checkpoint(self):
        """Lookup should allocate a checkpoint saving the current GHR."""
        g = make_gshare()
        req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(req)
        # A checkpoint should have been allocated
        assert g._chkpt.count == 1
        # The checkpoint should store the current GHR (0)
        entry = g._chkpt.read(resp.cPred_lookup_hist_idx)
        assert entry["ghr"] == 0

    def test_lookup_invalid_returns_default(self):
        """Invalid lookup request returns default (not-taken) response."""
        g = make_gshare()
        req = CPredLookupReq(
            cPred_lookup_req_valid=False,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(req)
        assert resp.cPred_lookup_taken is False
        assert resp.cPred_lookup_hist_idx == -1


# ---------------------------------------------------------------------------
# TestGshareUpdateHist
# ---------------------------------------------------------------------------


class TestGshareUpdateHist:
    """Spec Section 3.8.2: update_hist_req — speculative GHR update."""

    def test_update_hist_shifts_ghr_taken(self):
        """On taken, GHR shifts left by 1 and LSB is set to 1."""
        g = make_gshare(ghr_width=4)
        req = CPredUpdateHistReq(
            cPred_update_hist_valid=True,
            cPred_update_hist_pc=0x100,
            cPred_update_hist_tid=0,
            cPred_update_hist_taken=True,
        )
        g.update_hist_req(req)
        g.apply_update_ff()
        # GHR was 0, shifted left | 1 = 1
        assert g.ghr[0] == 1

    def test_update_hist_shifts_ghr_not_taken(self):
        """On not-taken, GHR shifts left by 1 and LSB is set to 0."""
        g = make_gshare(ghr_width=4)
        # Set GHR to something non-zero first
        g.ghr[0] = 0b1010
        req = CPredUpdateHistReq(
            cPred_update_hist_valid=True,
            cPred_update_hist_pc=0x100,
            cPred_update_hist_tid=0,
            cPred_update_hist_taken=False,
        )
        g.update_hist_req(req)
        g.apply_update_ff()
        # GHR was 0b1010, shifted left = 0b10100, masked to 4 bits = 0b0100
        assert g.ghr[0] == 0b0100

    def test_update_hist_masks_ghr_width(self):
        """GHR is masked to ghr_width bits after shift."""
        g = make_gshare(ghr_width=4)
        # Set GHR to max value
        g.ghr[0] = 0b1111
        req = CPredUpdateHistReq(
            cPred_update_hist_valid=True,
            cPred_update_hist_pc=0x100,
            cPred_update_hist_tid=0,
            cPred_update_hist_taken=True,
        )
        g.update_hist_req(req)
        g.apply_update_ff()
        # GHR was 0b1111, shifted left = 0b11110, | 1 = 0b11111, masked to 4 bits = 0b1111
        assert g.ghr[0] == 0b1111


# ---------------------------------------------------------------------------
# TestGshareTrain
# ---------------------------------------------------------------------------


class TestGshareTrain:
    """Spec Section 3.8.2: train_req — train counter table + consume/release checkpoint."""

    def test_train_increments_counter_on_taken(self):
        """On taken, counter is incremented (capped at 3)."""
        g = make_gshare()
        idx = ((0x100 >> 2) ^ 0) % 16
        assert g.counters[idx] == 0
        req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=True,
        )
        g.train_req(req)
        g.apply_update_ff()
        assert g.counters[idx] == 1

    def test_train_decrements_counter_on_not_taken(self):
        """On not-taken, counter is decremented (floored at 0)."""
        g = make_gshare()
        idx = ((0x100 >> 2) ^ 0) % 16
        g.counters[idx] = 2
        req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=False,
        )
        g.train_req(req)
        g.apply_update_ff()
        assert g.counters[idx] == 1

    def test_train_consumes_checkpoint(self):
        """Training consumes (releases) the checkpoint at hist_idx."""
        g = make_gshare()
        # First do a lookup to allocate a checkpoint
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(lookup_req)
        hist_idx = resp.cPred_lookup_hist_idx
        assert g._chkpt.count == 1

        # Now train with that hist_idx
        train_req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=True,
            cPred_train_hist_idx=hist_idx,
        )
        g.train_req(train_req)
        g.apply_update_ff()
        # Checkpoint should be consumed (released from head)
        assert g._chkpt.count == 0


# ---------------------------------------------------------------------------
# TestGshareSquash
# ---------------------------------------------------------------------------


class TestGshareSquash:
    """Spec Section 3.8.2: squash_req — restore GHR from checkpoint + release."""

    def test_squash_restores_ghr(self):
        """Squash restores GHR from the checkpoint at hist_idx."""
        g = make_gshare(ghr_width=4)
        # Do a lookup to save GHR=0 in checkpoint
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(lookup_req)
        hist_idx = resp.cPred_lookup_hist_idx

        # Mutate GHR speculatively
        g.ghr[0] = 0b1111

        # Squash should restore GHR from checkpoint
        squash_req = CPredSquashReq(
            cPred_squash_valid=True,
            cPred_squash_tid=0,
            cPred_squash_hist_idx=hist_idx,
        )
        g.squash_req(squash_req)
        g.apply_update_ff()
        assert g.ghr[0] == 0

    def test_squash_releases_checkpoint(self):
        """Squash releases the checkpoint entry."""
        g = make_gshare()
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(lookup_req)
        hist_idx = resp.cPred_lookup_hist_idx
        assert g._chkpt.count == 1

        squash_req = CPredSquashReq(
            cPred_squash_valid=True,
            cPred_squash_tid=0,
            cPred_squash_hist_idx=hist_idx,
        )
        g.squash_req(squash_req)
        g.apply_update_ff()
        assert g._chkpt.count == 0


# ---------------------------------------------------------------------------
# TestGsharePlaceholder
# ---------------------------------------------------------------------------


class TestGsharePlaceholder:
    """Spec Section 3.8.2: placeholder_req — allocate checkpoint without state change."""

    def test_placeholder_allocates_without_state_change(self):
        """Placeholder allocates a checkpoint but does not change GHR or counters."""
        g = make_gshare(ghr_width=4)
        g.ghr[0] = 0b1010
        req = CPredPlaceholderReq(
            cPred_placeholder_valid=True,
            cPred_placeholder_pc=0x200,
            cPred_placeholder_tid=0,
        )
        resp = g.placeholder_req(req)
        # Checkpoint allocated
        assert g._chkpt.count == 1
        # GHR unchanged
        assert g.ghr[0] == 0b1010
        # Counters unchanged
        assert all(c == 0 for c in g.counters)


# ---------------------------------------------------------------------------
# TestGshareTrainSquashed
# ---------------------------------------------------------------------------


class TestGshareTrainSquashed:
    """Spec Section 2.5.2 step 4: Train with squash=True restores GHR + replays."""

    def test_train_squashed_restores_ghr_and_updates_counter(self):
        """Train with squashed=True restores GHR from checkpoint, then updates counter."""
        gshare = make_gshare(ghr_width=8)
        # Lookup at PC=0x100 with GHR=0 → checkpoint saves GHR=0
        resp = gshare.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        idx = resp.cPred_lookup_hist_idx
        # Speculatively update GHR to 0xFF
        gshare.ghr[0] = 0xFF
        # Train with squashed=True (corrective squash)
        gshare.train_req(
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
        gshare.apply_update_ff()
        # GHR should be restored from checkpoint (0) then updated with correct direction
        # After restore: GHR=0, after replay taken: GHR = (0 << 1) | 1 = 1
        assert gshare.ghr[0] == 1

    def test_train_squashed_not_taken_replays_direction(self):
        """Train with squashed=True and not-taken: GHR restored then shifted with 0."""
        gshare = make_gshare(ghr_width=8)
        resp = gshare.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        idx = resp.cPred_lookup_hist_idx
        gshare.ghr[0] = 0xFF
        gshare.train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=0x100,
                cPred_train_tid=0,
                cPred_train_taken=False,
                cPred_train_hist_idx=idx,
                cPred_train_squashed=True,
                cPred_train_target=0x200,
            )
        )
        gshare.apply_update_ff()
        # After restore: GHR=0, after replay not-taken: GHR = (0 << 1) | 0 = 0
        assert gshare.ghr[0] == 0

    def test_train_squashed_does_not_update_counter(self):
        """Spec Section 3.8.2: Train with squash=True does NOT update counter tables."""
        gshare = make_gshare(ghr_width=8)
        # Lookup at PC=0x100 → counter at index should be 0 (not-taken)
        resp = gshare.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        idx = resp.cPred_lookup_hist_idx
        # Record counter value before squashed train
        counter_idx = gshare._compute_index(0x100, 0)
        counter_before = gshare.counters[counter_idx]
        # Train with squashed=True (corrective squash) — should NOT update counter
        gshare.train_req(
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
        gshare.apply_update_ff()
        # Counter should NOT have changed
        assert gshare.counters[counter_idx] == counter_before

    def test_train_squashed_releases_checkpoint(self):
        """Train with squashed=True releases the checkpoint."""
        gshare = make_gshare(ghr_width=8)
        resp = gshare.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        idx = resp.cPred_lookup_hist_idx
        assert gshare._chkpt.count == 1
        gshare.train_req(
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
        gshare.apply_update_ff()
        assert gshare._chkpt.count == 0
