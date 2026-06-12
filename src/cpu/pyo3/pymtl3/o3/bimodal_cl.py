"""Bimodal conditional predictor — CL (cycle-level) implementation.

Spec reference: Frontend Block Spec v2.0, BPredUnit Section 3.8.2

Bimodal predictor: PC indexes a table of 2-bit saturating counters.
No GHR — update_hist_req is a no-op.
Index: (pc >> inst_shift) % num_entries
Counter rules: >=2 = taken, 0-3 saturating.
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


class BimodalCL(Component):
    """Bimodal conditional predictor.

    Parameters
    ----------
    num_entries : int
        Number of 2-bit saturating counters.  Must be a power of 2.
    inst_shift : int
        Log2 of instruction size (PC >> inst_shift before indexing).
    num_threads : int
        Number of hardware threads.
    hist_depth : int
        Depth of the checkpoint storage.

    Note — no GHR
    --------------
    Bimodal has no global history register.  Therefore _do_squash_to
    only releases checkpoints (no GHR restoration needed).  The
    checkpoint storage still allocates entries at lookup time so that
    the unified StorageManager protocol is preserved, but the saved
    GHR field is always 0 and is never restored.

    Interface contract
    ------------------
    lookup_req(pc, tid)
        Combinational read of the counter table.  Allocates a checkpoint
        slot and returns (taken, bb_idx).  **rdy** when ``_chkpt`` is
        not full; calling when full raises ``RuntimeError``.
    update_hist_req(req)
        No-op (bimodal has no GHR).  Always rdy.
    train_req(req)
        Buffers a training request for the next clock edge.  Always rdy.
    squash_req(req)
        Buffers a squash request for the next clock edge.  Always rdy.

    Clock-edge contract
    -------------------
    ``sim_tick()`` / ``sim_reset()`` drive the ``@update_ff`` block
    (``up_bimodal``) which processes all buffered state mutations.
    On reset: counters zeroed, checkpoint storage reset, pending updates
    cleared.  On normal cycle: pending train/squash operations applied,
    then buffer cleared.

    State invariants
    ----------------
    - ``counters[i]`` is always in ``[0, 3]`` (2-bit saturating).
    - ``_chkpt`` maintains per-thread linked lists: alloc at tail,
      release from head (commit) or squash_to (squash keeps anchor).
    - ``_pending_updates`` is empty at cycle boundaries (drained by
      ``up_bimodal`` / ``apply_update_ff``).
    """

    def construct(
        s, num_entries=4096, inst_shift=2, num_threads=1, hist_depth=64
    ):
        if num_entries & (num_entries - 1) != 0:
            raise ValueError(
                f"num_entries must be a power of 2, got {num_entries}"
            )

        s.num_entries = num_entries
        s.inst_shift = inst_shift
        s.num_threads = num_threads
        s.hist_depth = hist_depth

        # --- Internal state ---
        s.counters = [0] * num_entries

        # Checkpoint storage: each entry stores GHR=0 (bimodal has no GHR)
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
        # @update_ff — sequential state updates driven by sim_tick()
        # ------------------------------------------------------------------

        @update_ff
        def up_bimodal():
            if s.reset:
                # Reset all state
                s.counters = [0] * s.num_entries
                s._chkpt.reset()
                s._pending_updates.clear()
            else:
                # Process all buffered operations
                for op_type, req in s._pending_updates:
                    if op_type == "train":
                        s._do_train(req)
                    elif op_type == "squash":
                        s._do_squash(req)
                s._pending_updates.clear()

        # Expose for test harness (mock environment calls this directly;
        # real PyMTL3 runtime invokes @update_ff automatically)
        s.up_bimodal = up_bimodal

    # ------------------------------------------------------------------
    # Index computation
    # ------------------------------------------------------------------

    def _compute_index(s, pc):
        """index = (pc >> inst_shift) % num_entries"""
        return (pc >> s.inst_shift) % s.num_entries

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
        idx = s._compute_index(req.cPred_lookup_pc)
        taken = s.counters[idx] >= 2

        # Allocate checkpoint saving GHR=0 (bimodal has no GHR)
        bb_idx = s._chkpt.alloc(
            tid,
            {
                "valid": True,
                "tid": tid,
                "ghr": 0,
            },
        )

        return CPredLookupResp(
            cPred_lookup_taken=taken,
            cPred_lookup_bb_idx=bb_idx,
        )

    # ------------------------------------------------------------------
    # Deferred operations (buffered for @update_ff)
    # ------------------------------------------------------------------

    def _update_hist_req_method(s, req):
        """No-op: bimodal has no GHR to update."""
        # req intentionally unused: bimodal has no GHR
        pass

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
        """Compatibility wrapper — delegates to the @update_ff block.

        Prefer using ``sim_tick()`` / ``sim_reset()`` which invoke
        ``s.up_bimodal()`` automatically.  This method exists so that
        existing test code calling ``apply_update_ff()`` continues to
        work.
        """
        s.up_bimodal()

    # ------------------------------------------------------------------
    # @update_ff implementations
    # ------------------------------------------------------------------

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid."""
        return s._chkpt.count[tid]

    def _do_train(s, req):
        """Train counter table and consume checkpoint.

        When squashed=True (corrective squash):
          1. Release checkpoint from head (bimodal has no GHR to restore)
          2. DO NOT update counter tables

        When squashed=False (commit):
          1. Train counter tables with ground-truth direction
          2. Release checkpoint from head
        """
        tid = req.cPred_train_tid
        bb_idx = req.cPred_train_bb_idx

        if req.cPred_train_squashed:
            # Corrective squash: release checkpoint, do NOT update counter
            if bb_idx < s._chkpt.depth:
                s._chkpt.release_head(tid)
        else:
            # Normal commit: update counter, release checkpoint from head
            idx = s._compute_index(req.cPred_train_pc)
            counter = s.counters[idx]
            if req.cPred_train_taken:
                s.counters[idx] = min(counter + 1, 3)
            else:
                s.counters[idx] = max(counter - 1, 0)
            if bb_idx < s._chkpt.depth:
                s._chkpt.release_head(tid)

    def _do_squash(s, req):
        """Release checkpoint (no GHR to restore in bimodal).

        squash_to keeps the anchor entry at bb_idx and frees all younger
        entries. The anchor entry will be freed later during commit via
        release_head.
        """
        tid = req.cPred_squash_tid
        bb_idx = req.cPred_squash_bb_idx

        # Free entries from bb_idx+1 to tail, keeping the anchor at bb_idx.
        # The anchor will be freed during commit via release_head(tid).
        if bb_idx >= 0 and bb_idx < s._chkpt.depth:
            s._chkpt.squash_to(tid, bb_idx)

    def _do_squash_to(s, tid, bb_idx):
        """Bulk squash: invalidate all checkpoint entries from bb_idx to tail.

        Spec reference: Frontend Block Spec v2.0 Section 3.5.2.
        O(1) for prediction restart — tail pointer update.
        Bimodal has no GHR, so no state restoration needed — only
        checkpoint release is performed.
        Background FSM frees entries over multiple cycles (handled by
        _chkpt.squash_to which clears valid flags immediately in CL).
        """
        if bb_idx < 0 or bb_idx >= s._chkpt.depth:
            return
        # No GHR to restore in bimodal
        s._chkpt.squash_to(tid, bb_idx)
