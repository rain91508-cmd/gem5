"""Tests for TAGECL — TAGE conditional predictor.

Spec reference: BPredUnit Block Spec Section 3.8.2

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pytest
import pymtl3
from pymtl3 import DefaultPassGroup

from o3.interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredSquashToReq,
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
    """Create a TAGECL DUT with real pymtl3 simulation setup."""
    dut = TAGECL(
        cfg_num_tables=num_tables,
        cfg_max_hist=max_hist,
        cfg_base_size=base_size,
        cfg_tagged_size=tagged_size,
        cfg_tag_bits=tag_bits,
        cfg_useful_bits=useful_bits,
        cfg_inst_shift=inst_shift,
        cfg_num_threads=num_threads,
        cfg_hist_depth=hist_depth,
        cfg_speculative_hist_update=speculative_hist_update,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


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
        t._state_base_table[base_idx] = 2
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
        t.sim_tick()  # @update_once processes pending → _next_chkpt
        t.sim_tick()  # @update_ff commits _next_chkpt → state
        # A checkpoint should have been allocated
        assert t.chkpt.head(0) != t.chkpt.INVALID
        # The checkpoint should store the current GHR (0) and path_hist (0)
        entry = t.chkpt.get_by_index(resp.cPred_lookup_bb_idx)
        assert entry.ghr == 0
        assert entry.path_hist == 0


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
        t.sim_tick()  # @update_once processes pending → _next_ghr, _next_path_hist
        t.sim_tick()  # @update_ff commits _next_* → state
        # GHR was 0, shifted left | 1 = 1
        assert t._state_ghr[0] == 1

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
        t.sim_tick()  # @update_once processes pending → _next_ghr, _next_path_hist
        t.sim_tick()  # @update_ff commits _next_* → state
        # Path history should have been shifted and updated with PC bits
        # path_hist = (path_hist << 1) | ((pc >> inst_shift) & 1)
        expected = (0 << 1) | ((0x100 >> 2) & 1)
        assert t._state_path_hist[0] == expected


# ---------------------------------------------------------------------------
# TestTAGESquash
# ---------------------------------------------------------------------------


class TestTAGESquash:
    """Spec Section 3.8.2: squash_req — restore GHR and path history from checkpoint."""

    def test_squash_restores_ghr_and_path_hist(self):
        """Squash restores GHR and path_hist from the checkpoint at bb_idx."""
        t = make_tage()
        # Do a lookup to save GHR=0, path_hist=0 in checkpoint
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = t.lookup_req(lookup_req)
        t.sim_tick()  # @update_once processes lookup → _next_chkpt
        t.sim_tick()  # @update_ff commits _next_chkpt → state
        bb_idx = resp.cPred_lookup_bb_idx

        # Mutate GHR and path_hist speculatively
        # Must set both state and _next for 5-layer pattern
        t._state_ghr[0] = 0xFF
        t._next_ghr[0] = 0xFF
        t._state_path_hist[0] = 0xFF
        t._next_path_hist[0] = 0xFF

        # Squash should restore GHR and path_hist from checkpoint
        squash_req = CPredSquashToReq(
            cPred_squash_to_valid=True,
            cPred_squash_to_tid=0,
            cPred_squash_to_bb_idx=bb_idx,
        )
        t.squash_to_req(squash_req)
        t.sim_tick()  # @update_once processes squash → _next_ghr, _next_path_hist
        t.sim_tick()  # @update_ff commits _next_* → state
        assert t._state_ghr[0] == 0
        assert t._state_path_hist[0] == 0

    def test_squash_releases_checkpoint(self):
        """Squash keeps the anchor entry; younger entries are released."""
        t = make_tage()
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = t.lookup_req(lookup_req)
        t.sim_tick()  # @update_once allocates checkpoint in _next_chkpt
        t.sim_tick()  # @update_ff commits _next_chkpt → state
        bb_idx = resp.cPred_lookup_bb_idx
        assert t.chkpt.head(0) != t.chkpt.INVALID

        squash_req = CPredSquashToReq(
            cPred_squash_to_valid=True,
            cPred_squash_to_tid=0,
            cPred_squash_to_bb_idx=bb_idx,
        )
        t.squash_to_req(squash_req)
        t.sim_tick()  # @update_once processes squash → _next_chkpt
        t.sim_tick()  # @update_ff commits _next_chkpt → state
        # Anchor entry is kept by squash_to; it will be released during commit
        assert t.chkpt.head(0) != t.chkpt.INVALID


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
        idx = resp.cPred_lookup_bb_idx
        # Speculatively update GHR and path_hist
        # Must set both state and _next for 5-layer pattern
        t._state_ghr[0] = 0xFF
        t._next_ghr[0] = 0xFF
        t._state_path_hist[0] = 0xFF
        t._next_path_hist[0] = 0xFF
        # Train with squashed=True (corrective squash)
        t.train_req(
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
        t.sim_tick()  # @update_once processes train → _next_ghr, _next_path_hist
        t.sim_tick()  # @update_ff commits _next_* → state
        # GHR should be restored from checkpoint (0) then updated with correct direction
        # After restore: GHR=0, after replay taken: GHR = (0 << 1) | 1 = 1
        assert t._state_ghr[0] == 1
        # path_hist should be restored from checkpoint (0) then updated with PC bits
        # After restore: path_hist=0, after replay: path_hist = (0 << 1) | ((0x100 >> 2) & 1) = 0
        expected_path = (0 << 1) | ((0x100 >> 2) & 1)
        assert t._state_path_hist[0] == expected_path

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
        idx = resp.cPred_lookup_bb_idx
        # Must set both state and _next for 5-layer pattern
        t._state_ghr[0] = 0xFF
        t._next_ghr[0] = 0xFF
        t._state_path_hist[0] = 0xFF
        t._next_path_hist[0] = 0xFF
        t.train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=0x100,
                cPred_train_tid=0,
                cPred_train_taken=False,
                cPred_train_bb_idx=idx,
                cPred_train_squashed=True,
                cPred_train_target=0x200,
            )
        )
        t.sim_tick()  # @update_once processes train → _next_ghr
        t.sim_tick()  # @update_ff commits _next_ghr → state
        # After restore: GHR=0, after replay not-taken: GHR = (0 << 1) | 0 = 0
        assert t._state_ghr[0] == 0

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
        idx = resp.cPred_lookup_bb_idx
        base_idx = tage._compute_base_index(0x100)
        counter_before = tage._state_base_table[base_idx]
        tage.train_req(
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
        tage.sim_tick()  # @update_once processes train → _next_base_table
        tage.sim_tick()  # @update_ff commits _next_base_table → state
        assert tage._state_base_table[base_idx] == counter_before

    def test_train_squashed_releases_checkpoint(self):
        """Train with squashed=True keeps the anchor checkpoint (squash_to semantics)."""
        t = make_tage(max_hist=8, base_size=16, tagged_size=8, hist_depth=8)
        resp = t.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        t.sim_tick()  # @update_once allocates checkpoint in _next_chkpt
        t.sim_tick()  # @update_ff commits _next_chkpt → state
        idx = resp.cPred_lookup_bb_idx
        assert t.chkpt.head(0) != t.chkpt.INVALID
        t.train_req(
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
        t.sim_tick()  # @update_once processes train → _next_chkpt
        t.sim_tick()  # @update_ff commits _next_chkpt → state
        # squash_to keeps the anchor; it will be released during commit
        assert t.chkpt.head(0) != t.chkpt.INVALID
