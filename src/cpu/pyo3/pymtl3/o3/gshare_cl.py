"""Gshare conditional predictor — CL (cycle-level) implementation.

Spec reference: Frontend Block Spec v2.0 Section 3.8.2

Gshare predictor: XOR of PC and GHR indexes a counter table.
2-bit saturating counters (0-3): >=2 = taken, <2 = not-taken.
GHR (Global History Register): shifted left by 1 on each branch, LSB = taken.

Note: _do_squash_to is called by BPredUnitCL for O(1) bulk squash
per Section 3.5.2.
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredSquashReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)
from .storage_manager_cl import StorageManager


class GshareCL(Component):
    """Gshare conditional predictor.

    Parameters
    ----------
    ghr_width : int
        Width of the Global History Register in bits.
    num_counters : int
        Number of 2-bit saturating counters.
    inst_shift : int
        Log2 of instruction size (PC >> inst_shift before XOR with GHR).
    num_threads : int
        Number of hardware threads.
    hist_depth : int
        Depth of the checkpoint SRAM.

    Interface Contract
    ------------------
    - lookup_req: rdy when checkpoint SRAM is not full
    - update_hist_req / train_req / squash_req: always rdy
    - sim_tick() drives the @update_ff block (up_gshare) which commits
      all buffered state mutations; sim_reset() drives it with s.reset=True

    State Invariants
    ----------------
    - counters[i] in [0, 3] for all i
    - ghr[tid] always masked by _ghr_mask
    - _pending_updates empty at cycle boundaries (after up_gshare)
    """

    def construct(
        s,
        ghr_width=20,
        num_counters=4096,
        inst_shift=2,
        num_threads=1,
        hist_depth=64,
    ):
        s.ghr_width = ghr_width
        s.num_counters = num_counters
        if num_counters & (num_counters - 1) != 0:
            raise ValueError(
                f"num_counters must be a power of 2, got {num_counters}"
            )
        s.inst_shift = inst_shift
        s.num_threads = num_threads
        s.hist_depth = hist_depth

        # --- Internal state ---
        s.counters = [0] * num_counters
        s.ghr = [0] * num_threads
        # constant: GHR bitmask, never modified after construct
        s._ghr_mask = (1 << ghr_width) - 1

        # Checkpoint SRAM: each entry stores GHR snapshot
        s._chkpt = StorageManager(
            depth=hist_depth,
            num_threads=num_threads,
            entry_factory=lambda: {"valid": False, "tid": 0, "ghr": 0},
        )

        # --- Buffered operations for @update_ff ---
        # RTL convertibility note: _pending_updates uses dynamic Python list
        # with .append()/.clear(). For RTL conversion, replace with a
        # fixed-size array + valid flags (max per-cycle ops bounded by
        # fetch_width * max_threads).
        s._pending_updates = []

        # --- Interfaces ---
        s.lookup_req = CalleeIfcCL(
            method=s._lookup_req_method,
            rdy=lambda: not s._chkpt.is_full(),
            Type=CPredLookupReq,
        )
        s.update_hist_req = CalleeIfcCL(
            method=s._update_hist_req_method,
            rdy=lambda: True,
            Type=CPredUpdateHistReq,
        )
        s.train_req = CalleeIfcCL(
            method=s._train_req_method,
            rdy=lambda: True,
            Type=CPredTrainReq,
        )
        s.squash_req = CalleeIfcCL(
            method=s._squash_req_method,
            rdy=lambda: True,
            Type=CPredSquashReq,
        )

        # ------------------------------------------------------------------
        # @update_ff — sequential state updates (driven by sim_tick/sim_reset)
        # ------------------------------------------------------------------

        @update_ff
        def up_gshare():
            """Process all buffered operations (sequential logic).

            On reset (s.reset): clear counters, GHR, checkpoints, and
            pending updates.
            On normal cycle: process all pending update_hist, train, and
            squash operations, then clear the pending buffer.
            """
            if s.reset:
                # Reset all counters to zero
                for i in range(s.num_counters):
                    s.counters[i] = 0
                # Reset all GHRs to zero
                for tid in range(s.num_threads):
                    s.ghr[tid] = 0
                # Reset checkpoint SRAM
                s._chkpt.reset()
                # Clear pending updates
                s._pending_updates.clear()
            else:
                # Process all pending operations in order
                for op_type, req in s._pending_updates:
                    if op_type == "update_hist":
                        s._do_update_hist(req)
                    elif op_type == "train":
                        s._do_train(req)
                    elif op_type == "squash":
                        s._do_squash(req)
                s._pending_updates.clear()

        s.up_gshare = up_gshare

    # ------------------------------------------------------------------
    # Index computation
    # ------------------------------------------------------------------

    def _compute_index(s, pc, tid):
        """index = ((pc >> inst_shift) ^ ghr) % num_counters"""
        shifted_pc = pc >> s.inst_shift
        return (shifted_pc ^ s.ghr[tid]) % s.num_counters

    # ------------------------------------------------------------------
    # Combinational operations
    # ------------------------------------------------------------------

    def _lookup_req_method(s, req):
        """Combinational lookup: read counter table, allocate checkpoint."""
        if not req.cPred_lookup_req_valid:
            return CPredLookupResp(
                cPred_lookup_taken=False,
                cPred_lookup_bb_idx=-1,
            )

        tid = req.cPred_lookup_tid
        idx = s._compute_index(req.cPred_lookup_pc, tid)
        taken = s.counters[idx] >= 2

        # Allocate checkpoint saving current GHR
        chkpt_idx = s._chkpt.alloc(
            tid,
            {
                "valid": True,
                "tid": tid,
                "ghr": s.ghr[tid],
            },
        )

        return CPredLookupResp(
            cPred_lookup_taken=taken,
            cPred_lookup_bb_idx=chkpt_idx,
        )

    # ------------------------------------------------------------------
    # Deferred operations (buffered for @update_ff)
    # ------------------------------------------------------------------

    def _update_hist_req_method(s, req):
        """Buffer a speculative GHR update for @update_ff."""
        if req.cPred_update_hist_valid:
            s._pending_updates.append(("update_hist", req))

    def _train_req_method(s, req):
        """Buffer a training request for @update_ff."""
        if req.cPred_train_valid:
            s._pending_updates.append(("train", req))

    def _squash_req_method(s, req):
        """Buffer a squash request for @update_ff."""
        if req.cPred_squash_valid:
            s._pending_updates.append(("squash", req))

    # ------------------------------------------------------------------
    # @update_ff simulation helper
    # ------------------------------------------------------------------

    def apply_update_ff(s):
        """Compatibility wrapper: delegates to the @update_ff block.

        In the real PyMTL3 runtime, @update_ff is invoked automatically
        by sim_tick() at the clock edge.  In the mock environment, tests
        may call this method explicitly to flush pending operations.
        """
        s.up_gshare()

    # ------------------------------------------------------------------
    # @update_ff implementations
    # ------------------------------------------------------------------

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid."""
        return s._chkpt.count[tid]

    def _do_update_hist(s, req):
        """Speculative GHR update: ghr = (ghr << 1) | taken, masked to width."""
        # Note: pc, uncond, target, idx unused by gshare; only tid and taken needed for GHR update
        tid = req.cPred_update_hist_tid
        taken = req.cPred_update_hist_taken
        s.ghr[tid] = ((s.ghr[tid] << 1) | (1 if taken else 0)) & s._ghr_mask

    def _do_train(s, req):
        """Train counter table and consume checkpoint.

        When squashed=True (corrective squash):
          1. Restore GHR from checkpoint at bb_idx
          2. Release younger entries (squash_to keeps bb_idx, frees younger)
          3. If speculativeHistUpdate: replay correct direction into GHR
          4. DO NOT update counter tables

        When squashed=False (commit):
          1. Train counter tables with ground-truth direction
          2. Release checkpoint from head
        """
        # Note: cPred_train_target unused by gshare (target does not affect counter training)
        tid = req.cPred_train_tid
        bb_idx = req.cPred_train_bb_idx

        if req.cPred_train_squashed:
            # Step 1: Restore GHR from checkpoint
            if bb_idx < s._chkpt.depth:
                entry = s._chkpt.get_by_index(bb_idx)
                if entry["valid"]:
                    s.ghr[tid] = entry["ghr"]
                # Step 2: Release younger entries (keeps bb_idx, frees younger)
                s._chkpt.squash_to(tid, bb_idx)
            # Step 3: Replay correct direction into GHR
            s.ghr[tid] = (
                (s.ghr[tid] << 1) | (1 if req.cPred_train_taken else 0)
            ) & s._ghr_mask
            # Step 4: DO NOT update counter tables
        else:
            # Normal train: compute index with current GHR, update counter, consume checkpoint
            idx = s._compute_index(req.cPred_train_pc, tid)
            counter = s.counters[idx]
            if req.cPred_train_taken:
                s.counters[idx] = min(counter + 1, 3)
            else:
                s.counters[idx] = max(counter - 1, 0)
            if bb_idx < s._chkpt.depth:
                s._chkpt.release_head(tid)

    def _do_squash(s, req):
        """Restore GHR from checkpoint and release it."""
        tid = req.cPred_squash_tid
        bb_idx = req.cPred_squash_bb_idx

        # Read checkpoint and restore GHR
        if bb_idx < s._chkpt.depth:
            entry = s._chkpt.get_by_index(bb_idx)
            if entry["valid"]:
                s.ghr[tid] = entry["ghr"]
            s._chkpt.squash_to(tid, bb_idx)

    def _do_squash_to(s, tid, bb_idx):
        """Bulk squash: restore GHR from checkpoint, invalidate from bb_idx to tail.

        Spec reference: Frontend Block Spec v2.0 Section 3.5.2.
        O(1) for prediction restart — read checkpoint, restore GHR,
        update tail pointer.

        Called by BPredUnitCL for O(1) bulk squash per Section 3.5.2.
        """
        if bb_idx < 0 or bb_idx >= s._chkpt.depth:
            return
        # Read checkpoint and restore GHR
        entry = s._chkpt.get_by_index(bb_idx)
        if entry["valid"]:
            s.ghr[tid] = entry["ghr"]
        # Invalidate all entries from bb_idx to tail
        s._chkpt.squash_to(tid, bb_idx)
