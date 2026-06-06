"""Tests for TAGECL — TAGE conditional predictor.

Spec reference: BPredUnit Block Spec Section 3.8.2

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pytest
from o3.interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredPlaceholderReq,
    CPredPlaceholderResp,
    CPredSquashReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)
from o3.tage_cl import TAGECL


def make_tage(
    num_tables=4,
    max_hist=64,
    base_size=16,
    tagged_size=8,
    tag_bits=8,
    useful_bits=2,
    inst_shift=2,
    num_threads=1,
    hist_depth=8,
    speculative_hist_update=True,
):
    """Create a TAGECL instance with small parameters for testing."""
    return TAGECL(
        num_tables=num_tables,
        max_hist=max_hist,
        base_size=base_size,
        tagged_size=tagged_size,
        tag_bits=tag_bits,
        useful_bits=useful_bits,
        inst_shift=inst_shift,
        num_threads=num_threads,
        hist_depth=hist_depth,
        speculative_hist_update=speculative_hist_update,
    )


# ---------------------------------------------------------------------------
# TestTAGELookup
# ---------------------------------------------------------------------------


class TestTAGELookup:
    """Spec Section 3.8.2: lookup_req — combinational read."""

    def test_lookup_returns_prediction(self):
        """Lookup with valid request returns a prediction response."""
        t = make_tage()
        req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = t.lookup_req(req)
        assert isinstance(resp, CPredLookupResp)
        # With all-zero state, base table counter is 0 → not-taken
        assert resp.cPred_lookup_taken is False

    def test_lookup_uses_base_table_on_no_tagged_hit(self):
        """When no tagged table hits, prediction comes from base table."""
        t = make_tage()
        # Set a base table entry to taken (counter >= 2)
        base_idx = (0x100 >> 2) % 16
        t.base_table[base_idx] = 2
        req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = t.lookup_req(req)
        assert resp.cPred_lookup_taken is True

    def test_lookup_allocates_checkpoint(self):
        """Lookup should allocate a checkpoint saving current GHR and path_hist."""
        t = make_tage()
        req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = t.lookup_req(req)
        # A checkpoint should have been allocated
        assert t._chkpt.count == 1
        # The checkpoint should store the current GHR (0) and path_hist (0)
        entry = t._chkpt.read(resp.cPred_lookup_hist_idx)
        assert entry["ghr"] == 0
        assert entry["path_hist"] == 0


# ---------------------------------------------------------------------------
# TestTAGEUpdateHist
# ---------------------------------------------------------------------------


class TestTAGEUpdateHist:
    """Spec Section 3.8.2: update_hist_req — speculative GHR and path history update."""

    def test_update_hist_shifts_ghr(self):
        """On taken, GHR shifts left by 1 and LSB is set to 1."""
        t = make_tage()
        req = CPredUpdateHistReq(
            cPred_update_hist_valid=True,
            cPred_update_hist_pc=0x100,
            cPred_update_hist_tid=0,
            cPred_update_hist_taken=True,
        )
        t.update_hist_req(req)
        t.apply_update_ff()
        # GHR was 0, shifted left | 1 = 1
        assert t.ghr[0] == 1

    def test_update_hist_updates_path_history(self):
        """On update_hist, path history is updated with PC bits."""
        t = make_tage()
        req = CPredUpdateHistReq(
            cPred_update_hist_valid=True,
            cPred_update_hist_pc=0x100,
            cPred_update_hist_tid=0,
            cPred_update_hist_taken=True,
        )
        t.update_hist_req(req)
        t.apply_update_ff()
        # Path history should have been shifted and updated with PC bits
        # path_hist = (path_hist << 1) | ((pc >> inst_shift) & 1)
        expected = (0 << 1) | ((0x100 >> 2) & 1)
        assert t.path_hist[0] == expected


# ---------------------------------------------------------------------------
# TestTAGESquash
# ---------------------------------------------------------------------------


class TestTAGESquash:
    """Spec Section 3.8.2: squash_req — restore GHR and path history from checkpoint."""

    def test_squash_restores_ghr_and_path_hist(self):
        """Squash restores GHR and path_hist from the checkpoint at hist_idx."""
        t = make_tage()
        # Do a lookup to save GHR=0, path_hist=0 in checkpoint
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = t.lookup_req(lookup_req)
        hist_idx = resp.cPred_lookup_hist_idx

        # Mutate GHR and path_hist speculatively
        t.ghr[0] = 0xFF
        t.path_hist[0] = 0xFF

        # Squash should restore GHR and path_hist from checkpoint
        squash_req = CPredSquashReq(
            cPred_squash_valid=True,
            cPred_squash_tid=0,
            cPred_squash_hist_idx=hist_idx,
        )
        t.squash_req(squash_req)
        t.apply_update_ff()
        assert t.ghr[0] == 0
        assert t.path_hist[0] == 0

    def test_squash_releases_checkpoint(self):
        """Squash releases the checkpoint entry."""
        t = make_tage()
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = t.lookup_req(lookup_req)
        hist_idx = resp.cPred_lookup_hist_idx
        assert t._chkpt.count == 1

        squash_req = CPredSquashReq(
            cPred_squash_valid=True,
            cPred_squash_tid=0,
            cPred_squash_hist_idx=hist_idx,
        )
        t.squash_req(squash_req)
        t.apply_update_ff()
        assert t._chkpt.count == 0


# ---------------------------------------------------------------------------
# TestTAGEPlaceholder
# ---------------------------------------------------------------------------


class TestTAGEPlaceholder:
    """Spec Section 3.8.2: placeholder_req — allocate checkpoint without state change."""

    def test_placeholder_no_state_change(self):
        """Placeholder allocates a checkpoint but does not change GHR, path_hist, or tables."""
        t = make_tage()
        t.ghr[0] = 0b1010
        t.path_hist[0] = 0b1100
        req = CPredPlaceholderReq(
            cPred_placeholder_valid=True,
            cPred_placeholder_pc=0x200,
            cPred_placeholder_tid=0,
        )
        resp = t.placeholder_req(req)
        # Checkpoint allocated
        assert t._chkpt.count == 1
        # GHR unchanged
        assert t.ghr[0] == 0b1010
        # path_hist unchanged
        assert t.path_hist[0] == 0b1100
        # Base table unchanged
        assert all(c == 0 for c in t.base_table)


# ---------------------------------------------------------------------------
# TestTAGETrainSquashed
# ---------------------------------------------------------------------------


class TestTAGETrainSquashed:
    """Spec Section 2.5.2 step 4: Train with squash=True restores GHR + path_hist + replays."""

    def test_train_squashed_restores_ghr_and_path_hist(self):
        """Train with squashed=True restores GHR and path_hist from checkpoint."""
        t = make_tage(max_hist=8, base_size=16, tagged_size=8, hist_depth=8)
        # Lookup at PC=0x100 with GHR=0, path_hist=0 → checkpoint saves both
        resp = t.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        idx = resp.cPred_lookup_hist_idx
        # Speculatively update GHR and path_hist
        t.ghr[0] = 0xFF
        t.path_hist[0] = 0xFF
        # Train with squashed=True (corrective squash)
        t.train_req(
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
        t.apply_update_ff()
        # GHR should be restored from checkpoint (0) then updated with correct direction
        # After restore: GHR=0, after replay taken: GHR = (0 << 1) | 1 = 1
        assert t.ghr[0] == 1
        # path_hist should be restored from checkpoint (0) then updated with PC bits
        # After restore: path_hist=0, after replay: path_hist = (0 << 1) | ((0x100 >> 2) & 1) = 0
        expected_path = (0 << 1) | ((0x100 >> 2) & 1)
        assert t.path_hist[0] == expected_path

    def test_train_squashed_not_taken_replays_direction(self):
        """Train with squashed=True and not-taken: GHR restored then shifted with 0."""
        t = make_tage(max_hist=8, base_size=16, tagged_size=8, hist_depth=8)
        resp = t.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        idx = resp.cPred_lookup_hist_idx
        t.ghr[0] = 0xFF
        t.path_hist[0] = 0xFF
        t.train_req(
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
        t.apply_update_ff()
        # After restore: GHR=0, after replay not-taken: GHR = (0 << 1) | 0 = 0
        assert t.ghr[0] == 0

    def test_train_squashed_does_not_update_base_table(self):
        """Spec Section 3.8.2: Train with squash=True does NOT update counter tables."""
        tage = make_tage()
        resp = tage.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        idx = resp.cPred_lookup_hist_idx
        base_idx = tage._compute_base_index(0x100)
        counter_before = tage.base_table[base_idx]
        tage.train_req(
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
        tage.apply_update_ff()
        assert tage.base_table[base_idx] == counter_before

    def test_train_squashed_releases_checkpoint(self):
        """Train with squashed=True releases the checkpoint."""
        t = make_tage(max_hist=8, base_size=16, tagged_size=8, hist_depth=8)
        resp = t.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        idx = resp.cPred_lookup_hist_idx
        assert t._chkpt.count == 1
        t.train_req(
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
        t.apply_update_ff()
        assert t._chkpt.count == 0
