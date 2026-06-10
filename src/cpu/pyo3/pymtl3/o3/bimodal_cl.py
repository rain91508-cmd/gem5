"""Bimodal conditional predictor — CL (cycle-level) implementation.

Spec reference: BPredUnit Block Spec Section 3.8.2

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

from .cond_pred_base_cl import _CheckpointSRAM
from .interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredPlaceholderReq,
    CPredPlaceholderResp,
    CPredSquashReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)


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
        Depth of the checkpoint SRAM.

    Interface contract
    ------------------
    lookup_req(pc, tid)
        Combinational read of the counter table.  Allocates a checkpoint
        slot and returns (taken, hist_idx).  **rdy** when ``_chkpt`` is
        not full; calling when full raises ``RuntimeError``.
    placeholder_req(tid)
        Allocates a checkpoint without reading the counter table.
        **rdy** when ``_chkpt`` is not full.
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
    On reset: counters zeroed, checkpoint SRAM reset, pending updates
    cleared.  On normal cycle: pending train/squash operations applied,
    then buffer cleared.

    State invariants
    ----------------
    - ``counters[i]`` is always in ``[0, 3]`` (2-bit saturating).
    - ``_chkpt`` maintains FIFO order: alloc at head, release from head
      (commit) or tail (squash).
    - ``_pending_updates`` is empty at cycle boundaries (drained by
      ``up_bimodal`` / ``apply_update_ff``).
    """

    def construct(
        s, num_entries=4096, inst_shift=2, num_threads=1, hist_depth=64
    ):
        if num_entries & (num_entries - 1) != 0:
            raise ValueError(f"num_entries must be a power of 2, got {num_entries}")

        s.num_entries = num_entries
        s.inst_shift = inst_shift
        s.num_threads = num_threads
        s.hist_depth = hist_depth

        # --- Internal state ---
        s.counters = [0] * num_entries

        # Checkpoint SRAM: each entry stores GHR=0 (bimodal has no GHR)
        s._chkpt = _CheckpointSRAM(
            depth=hist_depth,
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
        s.placeholder_req = CalleeIfcCL(
            method=s._placeholder_req_method,
            rdy=lambda: not s._chkpt.is_full(),
            Type=CPredPlaceholderReq,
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
                cPred_lookup_hist_idx=-1,
            )

        tid = req.cPred_lookup_tid
        idx = s._compute_index(req.cPred_lookup_pc)
        taken = s.counters[idx] >= 2

        # Allocate checkpoint saving GHR=0 (bimodal has no GHR)
        chkpt_idx = s._chkpt.alloc(
            {
                "valid": True,
                "tid": tid,
                "ghr": 0,
            },
        )

        return CPredLookupResp(
            cPred_lookup_taken=taken,
            cPred_lookup_hist_idx=chkpt_idx,
        )

    def _placeholder_req_method(s, req):
        """Combinational placeholder: allocate checkpoint without state change."""
        if not req.cPred_placeholder_valid:
            return CPredPlaceholderResp(cPred_placeholder_hist_idx=-1)

        tid = req.cPred_placeholder_tid
        chkpt_idx = s._chkpt.alloc(
            {
                "valid": True,
                "tid": tid,
                "ghr": 0,
            },
        )

        return CPredPlaceholderResp(
            cPred_placeholder_hist_idx=chkpt_idx,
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

    def _do_train(s, req):
        """Train counter table and consume checkpoint.

        When squashed=True (corrective squash):
          1. Release checkpoint from tail
          2. DO NOT update counter tables

        When squashed=False (commit):
          1. Train counter tables with ground-truth direction
          2. Release checkpoint from head
        """
        hist_idx = req.cPred_train_hist_idx

        if req.cPred_train_squashed:
            # Corrective squash: release checkpoint from tail, do NOT update counter
            if hist_idx < s._chkpt.depth:
                s._chkpt.release_tail()
        else:
            # Normal commit: update counter, release checkpoint from head
            idx = s._compute_index(req.cPred_train_pc)
            counter = s.counters[idx]
            if req.cPred_train_taken:
                s.counters[idx] = min(counter + 1, 3)
            else:
                s.counters[idx] = max(counter - 1, 0)
            if hist_idx < s._chkpt.depth:
                s._chkpt.release_head()

    def _do_squash(s, req):
        """Release checkpoint (no GHR to restore in bimodal)."""
        # tid unused: bimodal has no per-thread GHR to restore
        hist_idx = req.cPred_squash_hist_idx

        # Release the checkpoint entry
        if hist_idx < s._chkpt.depth:
            s._chkpt.release_tail()
