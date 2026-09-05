"""Tests for GshareCL — Gshare conditional predictor.

Spec reference: BPredUnit Block Spec Section 3.8.2

TDD: Each test is written BEFORE the implementation code.
Red-Green-Refactor cycle is followed strictly.
"""

import pymtl3
import pytest
from o3.gshare_cl import GshareCL
from o3.interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredSquashToReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)
from pymtl3 import DefaultPassGroup


def make_gshare(
    ghr_width=4,
    num_counters=16,
    inst_shift=2,
    num_threads=1,
    hist_depth=8,
    train_mode="squash",
):
    """Create a GshareCL DUT with real pymtl3 simulation setup.

    train_mode: cfg_train_mode (2026-09-05 grill decision) — "squash"
    (DEFAULT) trains the counter ONLY in the corrective-squash arm;
    "commit" trains it ONLY in the commit (non-squashed) arm.  GshareCL
    does not read the PYO3_CPRED_TRAIN_MODE env (that maps at
    BPredUnitCL), so unit tests must pass the mode explicitly.
    """
    dut = GshareCL(
        cfg_ghr_width=ghr_width,
        cfg_num_counters=num_counters,
        cfg_inst_shift=inst_shift,
        cfg_num_threads=num_threads,
        cfg_hist_depth=hist_depth,
        cfg_train_mode=train_mode,
    )
    dut.apply(DefaultPassGroup())
    dut.sim_reset()
    return dut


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
        g._state_counters[idx] = 2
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
        g.sim_tick()  # @update_once processes pending → _next_chkpt
        g.sim_tick()  # @update_ff commits _next_chkpt → state
        # A checkpoint should have been allocated
        assert g.chkpt.head(0) != g.chkpt.INVALID
        # The checkpoint should store the current GHR (0)
        entry = g.chkpt.get_by_index(resp.cPred_lookup_bb_idx)
        assert entry.ghr == 0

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
        assert resp.cPred_lookup_bb_idx == -1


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
        g.sim_tick()  # @update_once processes pending → _next_ghr
        g.sim_tick()  # @update_ff commits _next_ghr → state
        # GHR was 0, shifted left | 1 = 1
        assert g._state_ghr[0] == 1

    def test_update_hist_shifts_ghr_not_taken(self):
        """On not-taken, GHR shifts left by 1 and LSB is set to 0."""
        g = make_gshare(ghr_width=4)
        # Set GHR to something non-zero first
        # Must set both state and _next for 5-layer pattern
        # (@update_ff overwrites state with _next before @update_once runs)
        g._state_ghr[0] = 0b1010
        g._next_ghr[0] = 0b1010
        req = CPredUpdateHistReq(
            cPred_update_hist_valid=True,
            cPred_update_hist_pc=0x100,
            cPred_update_hist_tid=0,
            cPred_update_hist_taken=False,
        )
        g.update_hist_req(req)
        g.sim_tick()  # @update_once processes pending → _next_ghr
        g.sim_tick()  # @update_ff commits _next_ghr → state
        # GHR was 0b1010, shifted left = 0b10100, masked to 4 bits = 0b0100
        assert g._state_ghr[0] == 0b0100

    def test_update_hist_masks_ghr_width(self):
        """GHR is masked to ghr_width bits after shift."""
        g = make_gshare(ghr_width=4)
        # Set GHR to max value
        # Must set both state and _next for 5-layer pattern
        g._state_ghr[0] = 0b1111
        g._next_ghr[0] = 0b1111
        req = CPredUpdateHistReq(
            cPred_update_hist_valid=True,
            cPred_update_hist_pc=0x100,
            cPred_update_hist_tid=0,
            cPred_update_hist_taken=True,
        )
        g.update_hist_req(req)
        g.sim_tick()  # @update_once processes pending → _next_ghr
        g.sim_tick()  # @update_ff commits _next_ghr → state
        # GHR was 0b1111, shifted left = 0b11110, | 1 = 0b11111, masked to 4 bits = 0b1111
        assert g._state_ghr[0] == 0b1111


# ---------------------------------------------------------------------------
# TestGshareTrain
# ---------------------------------------------------------------------------


class TestGshareTrain:
    """Spec Section 3.8.2: train_req — counter training + checkpoint release.

    cfg_train_mode (2026-09-05 grill decision) routes the COUNTER update:
    "squash" (default) — only the corrective-squash arm trains, the commit
    (non-squashed) arm only replays the GHR / releases the checkpoint;
    "commit" — mirrored.  The checkpoint release is mode-independent.
    """

    def test_train_increments_counter_on_taken(self):
        """COMMIT mode: on taken, counter is incremented (capped at 3)."""
        g = make_gshare(train_mode="commit")
        idx = ((0x100 >> 2) ^ 0) % 16
        assert g._state_counters[idx] == 0
        req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=True,
        )
        g.train_req(req)
        g.sim_tick()  # @update_once processes pending → _next_counters
        g.sim_tick()  # @update_ff commits _next_counters → state
        assert g._state_counters[idx] == 1

    def test_train_decrements_counter_on_not_taken(self):
        """COMMIT mode: on not-taken, counter is decremented (floored at 0)."""
        g = make_gshare(train_mode="commit")
        idx = ((0x100 >> 2) ^ 0) % 16
        # Must set both state and _next for 5-layer pattern
        g._state_counters[idx] = 2
        g._next_counters[idx] = 2
        req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=False,
        )
        g.train_req(req)
        g.sim_tick()  # @update_once processes pending → _next_counters
        g.sim_tick()  # @update_ff commits _next_counters → state
        assert g._state_counters[idx] == 1

    def test_train_commit_does_not_update_counter_in_squash_mode(self):
        """SQUASH mode (DEFAULT): the commit (non-squashed) arm does NOT
        update the counter — it only replays the GHR (Step 3) and releases
        the checkpoint (release is exercised by
        test_train_consumes_checkpoint)."""
        g = make_gshare()  # train_mode defaults to "squash"
        idx = ((0x100 >> 2) ^ 0) % 16
        assert g._state_counters[idx] == 0
        g.train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=0x100,
                cPred_train_tid=0,
                cPred_train_taken=True,
                cPred_train_update_ghr=True,
            )
        )
        g.sim_tick()
        g.sim_tick()
        # Counter untouched (squash arm owns counter training) ...
        assert g._state_counters[idx] == 0
        # ... but the GHR replay still ran: (0 << 1) | 1 = 1
        assert g._state_ghr[0] == 1

    def test_train_consumes_checkpoint(self):
        """Training consumes (releases) the checkpoint at bb_idx."""
        g = make_gshare()
        # First do a lookup to allocate a checkpoint
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(lookup_req)
        g.sim_tick()  # @update_once allocates checkpoint in _next_chkpt
        g.sim_tick()  # @update_ff commits _next_chkpt → state
        bb_idx = resp.cPred_lookup_bb_idx
        assert g.chkpt.head(0) != g.chkpt.INVALID

        # Now train with that bb_idx
        train_req = CPredTrainReq(
            cPred_train_valid=True,
            cPred_train_pc=0x100,
            cPred_train_tid=0,
            cPred_train_taken=True,
            cPred_train_bb_idx=bb_idx,
        )
        g.train_req(train_req)
        g.sim_tick()  # @update_once processes train → _next_chkpt
        g.sim_tick()  # @update_ff commits _next_chkpt → state
        # Checkpoint should be consumed (released from head)
        assert g.chkpt.head(0) == g.chkpt.INVALID


# ---------------------------------------------------------------------------
# TestGshareSquash
# ---------------------------------------------------------------------------


class TestGshareSquash:
    """Spec Section 3.8.2: squash_req — restore GHR from checkpoint + release."""

    def test_squash_restores_ghr(self):
        """Squash restores GHR from the checkpoint at bb_idx."""
        g = make_gshare(ghr_width=4)
        # Do a lookup to save GHR=0 in checkpoint
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(lookup_req)
        g.sim_tick()  # @update_once processes lookup → _next_chkpt
        g.sim_tick()  # @update_ff commits _next_chkpt → state
        bb_idx = resp.cPred_lookup_bb_idx

        # Mutate GHR speculatively
        # Must set both state and _next for 5-layer pattern
        g._state_ghr[0] = 0b1111
        g._next_ghr[0] = 0b1111

        # Squash should restore GHR from checkpoint
        squash_req = CPredSquashToReq(
            cPred_squash_to_valid=True,
            cPred_squash_to_tid=0,
            cPred_squash_to_bb_idx=bb_idx,
        )
        g.squash_to_req(squash_req)
        g.sim_tick()  # @update_once processes squash → _next_ghr, _next_chkpt
        g.sim_tick()  # @update_ff commits _next_* → state
        assert g._state_ghr[0] == 0

    def test_squash_releases_checkpoint(self):
        """Squash keeps the anchor entry; younger entries are released."""
        g = make_gshare()
        lookup_req = CPredLookupReq(
            cPred_lookup_req_valid=True,
            cPred_lookup_pc=0x100,
            cPred_lookup_tid=0,
        )
        resp = g.lookup_req(lookup_req)
        g.sim_tick()  # @update_once allocates checkpoint in _next_chkpt
        g.sim_tick()  # @update_ff commits _next_chkpt → state
        bb_idx = resp.cPred_lookup_bb_idx
        assert g.chkpt.head(0) != g.chkpt.INVALID

        squash_req = CPredSquashToReq(
            cPred_squash_to_valid=True,
            cPred_squash_to_tid=0,
            cPred_squash_to_bb_idx=bb_idx,
        )
        g.squash_to_req(squash_req)
        g.sim_tick()  # @update_once processes squash → _next_chkpt
        g.sim_tick()  # @update_ff commits _next_chkpt → state
        # Anchor entry is kept by squash_to; it will be released during commit
        assert g.chkpt.head(0) != g.chkpt.INVALID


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
        idx = resp.cPred_lookup_bb_idx
        # Speculatively update GHR to 0xFF
        # Must set both state and _next for 5-layer pattern
        gshare._state_ghr[0] = 0xFF
        gshare._next_ghr[0] = 0xFF
        # Train with squashed=True (corrective squash)
        gshare.train_req(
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
        gshare.sim_tick()  # @update_once processes train → _next_ghr
        gshare.sim_tick()  # @update_ff commits _next_ghr → state
        # GHR should be restored from checkpoint (0) then updated with correct direction
        # After restore: GHR=0, after replay taken: GHR = (0 << 1) | 1 = 1
        assert gshare._state_ghr[0] == 1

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
        idx = resp.cPred_lookup_bb_idx
        # Must set both state and _next for 5-layer pattern
        gshare._state_ghr[0] = 0xFF
        gshare._next_ghr[0] = 0xFF
        gshare.train_req(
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
        gshare.sim_tick()  # @update_once processes train → _next_ghr
        gshare.sim_tick()  # @update_ff commits _next_ghr → state
        # After restore: GHR=0, after replay not-taken: GHR = (0 << 1) | 0 = 0
        assert gshare._state_ghr[0] == 0

    def test_train_squashed_updates_counter_in_squash_mode(self):
        """SQUASH mode (DEFAULT, 2026-09-05 grill): the corrective-squash arm
        ALWAYS updates the counter table — regardless of
        cPred_train_no_lookup (this request leaves it False, as a real
        BTB-hit conditional would).  Replaces the old §3.4/§3.8.2
        "squash does not update counter" rule, which belonged to the
        rejected split routing."""
        gshare = make_gshare(ghr_width=8)  # train_mode defaults to "squash"
        # Lookup at PC=0x100 (GHR=0) → checkpoint saves GHR=0, counter=0
        resp = gshare.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        gshare.sim_tick()  # commit checkpoint alloc
        gshare.sim_tick()
        idx = resp.cPred_lookup_bb_idx
        counter_idx = (0x100 >> 2) % 16
        assert gshare._state_counters[counter_idx] == 0
        # Train with squashed=True, taken, no_lookup left False
        gshare.train_req(
            CPredTrainReq(
                cPred_train_valid=True,
                cPred_train_pc=0x100,
                cPred_train_tid=0,
                cPred_train_taken=True,
                cPred_train_bb_idx=idx,
                cPred_train_squashed=True,
                cPred_train_target=0x200,
                cPred_train_no_lookup=False,
            )
        )
        gshare.sim_tick()  # process train → _next_counters/_next_ghr
        gshare.sim_tick()  # commit
        # Counter trained at the RESTORED checkpoint GHR index (0): 0 → 1
        assert gshare._state_counters[counter_idx] == 1

    def test_train_squashed_does_not_update_counter_in_commit_mode(self):
        """COMMIT mode: the squashed arm does NOT update the counter — it
        only restores + replays the GHR (counter training is the commit
        arm's job, see TestGshareTrain)."""
        gshare = make_gshare(ghr_width=8, train_mode="commit")
        resp = gshare.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        gshare.sim_tick()
        gshare.sim_tick()
        idx = resp.cPred_lookup_bb_idx
        counter_idx = (0x100 >> 2) % 16
        # Speculatively move GHR (must be restored from the checkpoint)
        gshare._state_ghr[0] = 0xFF
        gshare._next_ghr[0] = 0xFF
        gshare.train_req(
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
        gshare.sim_tick()  # process train → _next_ghr only
        gshare.sim_tick()  # commit
        # Counter untouched ...
        assert gshare._state_counters[counter_idx] == 0
        # ... but restore(0)+replay(1) still ran: GHR == 1
        assert gshare._state_ghr[0] == 1

    def test_train_squashed_releases_checkpoint(self):
        """Train with squashed=True keeps the anchor checkpoint (squash_to semantics)."""
        gshare = make_gshare(ghr_width=8)
        resp = gshare.lookup_req(
            CPredLookupReq(
                cPred_lookup_req_valid=True,
                cPred_lookup_pc=0x100,
                cPred_lookup_tid=0,
            )
        )
        gshare.sim_tick()  # @update_once allocates checkpoint in _next_chkpt
        gshare.sim_tick()  # @update_ff commits _next_chkpt → state
        idx = resp.cPred_lookup_bb_idx
        assert gshare.chkpt.head(0) != gshare.chkpt.INVALID
        gshare.train_req(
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
        gshare.sim_tick()  # @update_once processes train → _next_chkpt
        gshare.sim_tick()  # @update_ff commits _next_chkpt → state
        # squash_to keeps the anchor; it will be released during commit
        assert gshare.chkpt.head(0) != gshare.chkpt.INVALID
