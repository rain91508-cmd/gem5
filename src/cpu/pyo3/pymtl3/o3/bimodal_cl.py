"""Bimodal conditional predictor — CL (cycle-level) implementation.

Spec reference: BPredUnit Block Spec Section 3.8.2

Bimodal predictor: PC indexes a table of 2-bit saturating counters.
No GHR — update_hist_req is a no-op.
Index: (pc >> inst_shift) % num_entries
Counter rules: >=2 = taken, 0-3 saturating.

Checkpoint scheme (Frontend Block Spec):
- Uses the unified bb_idx / StorageManager linked-list checkpoint scheme
  for speculative history management.
- O(1) bulk squash_to per Frontend Block Spec Section 3.5.2.
- bb_idx is used for BPU-internal tracking (squash, checkpoint access).
"""

from dataclasses import dataclass

from pymtl3 import *


@dataclass
class BimodalChkptEntry:
    """Checkpoint entry for bimodal predictor (GHR=0, bimodal has no GHR)."""
    valid: bool = False
    tid: int = 0
    ghr: int = 0

from .interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredSquashToReq,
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
    squash_to_req(req)
        Buffers a bulk squash_to request for the next clock edge.
        Always rdy.  Spec reference: Frontend Block Spec v2.0
        Section 3.5.2.

    Clock-edge contract
    -------------------
    ``sim_tick()`` / ``sim_reset()`` drive the ``@update_ff`` block
    which processes all buffered state mutations.
    On reset: counters zeroed, checkpoint storage reset, pending updates
    cleared.  On normal cycle: pending train/squash_to operations applied,
    then buffer cleared.

    State invariants
    ----------------
    - ``counters[i]`` is always in ``[0, 3]`` (2-bit saturating).
    - ``_chkpt`` maintains per-thread linked lists: alloc at tail,
      release from head (commit) or squash_to (squash keeps anchor).
    - ``_pending_updates`` is empty at cycle boundaries (drained by
      ``@update_ff``).
    """

    def construct(
        s, num_entries=4096, inst_shift=2, num_threads=1, hist_depth=64,
        max_pending_updates=None,
    ):
        if num_entries & (num_entries - 1) != 0:
            raise ValueError(
                f"num_entries must be a power of 2, got {num_entries}"
            )

        s.num_entries = num_entries
        s.inst_shift = inst_shift
        s.num_threads = num_threads
        s.hist_depth = hist_depth

        if max_pending_updates is None:
            max_pending_updates = hist_depth + 4

        # --- Internal state ---
        s.counters = [0] * num_entries

        # Checkpoint storage: each entry stores GHR=0 (bimodal has no GHR)
        s.chkpt = StorageManager(
            depth=hist_depth,
            num_threads=num_threads,
            entry_factory=lambda: BimodalChkptEntry(),
            max_allocs_per_cycle=8,
        )

        # --- Buffered operations for @update_once (fixed-size arrays) ---
        s._pu_type = [""] * max_pending_updates
        s._pu_req = [None] * max_pending_updates
        s._pu_count = 0

        # --- Next-state wires (written by @update_once, committed by @update_ff) ---
        s._next_counters = [0] * num_entries

        # --- Interfaces ---
        s.lookup_req = CalleeIfcCL(
            method=s._lookup_req_method,
            rdy=lambda: not s.chkpt.is_full(),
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
        s.squash_to_req = CalleeIfcCL(
            method=s._squash_to_req_method,
            rdy=lambda: True,
            Type=CPredSquashToReq,
        )

        # ------------------------------------------------------------------
        # @update_once — dispatch logic (Layer 4)
        # ------------------------------------------------------------------

        @update_once
        def up_process():
            """Dispatch pending operations (Layer 4)."""
            # 1. Initialise _next_* from committed state
            for i in range(s.num_entries):
                s._next_counters[i] = s.counters[i]

            # 2. Process all buffered operations
            for i in range(s._pu_count):
                op_type = s._pu_type[i]
                req = s._pu_req[i]
                if op_type == "train":
                    s._do_train(req)
                elif op_type == "squash_to":
                    s._do_squash_to(req)
            s._pu_count = 0

        s.up_process = up_process

        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_bimodal():
            if s.reset:
                s.counters = [0] * s.num_entries
                s._pu_count = 0
            else:
                # Commit _next_* → state_*
                for i in range(s.num_entries):
                    s.counters[i] = s._next_counters[i]
                # NOTE: Layer 5 (@update_ff) MUST NOT clear _pu_count here.
                # Layer 4 (@update_once) already handles clearing _pu_count
                # after processing.  Clearing here would destroy pending
                # operations set by CalleeIfcCL methods between ticks, since
                # @update_ff runs BEFORE @update_once in the CL schedule.

        s.up_bimodal = up_bimodal

        def _do_reset_chkpt():
            s.chkpt.reset_storage()

        s._do_reset_chkpt = _do_reset_chkpt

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
        bb_idx = s.chkpt.alloc(
            tid,
            BimodalChkptEntry(valid=True, tid=tid, ghr=0),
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
        """Buffer a training request for @update_ff.

        StorageManager operations (release_head) are buffered NOW during
        the combinational phase so that both alloc (from lookup) and
        release (from train) are processed together in @update_ff.
        """
        if req.cPred_train_valid:
            # Buffer release_head on StorageManager NOW (combinational)
            bb_idx = req.cPred_train_bb_idx
            if 0 <= bb_idx < s.chkpt.depth():
                s.chkpt.release_head(req.cPred_train_tid)
            assert s._pu_count < len(s._pu_type), (
                f"BimodalCL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            s._pu_type[s._pu_count] = "train"
            s._pu_req[s._pu_count] = req
            s._pu_count += 1

    def _squash_to_req_method(s, req):
        """Buffer a bulk squash_to request for @update_ff.

        Spec reference: Frontend Block Spec v2.0 Section 3.5.2.
        O(1) bulk squash — invalidates from bb_idx to tail.

        StorageManager operation (squash_to) is buffered NOW during
        the combinational phase.
        """
        if req.cPred_squash_to_valid:
            # Buffer squash_to on StorageManager NOW (combinational)
            bb_idx = req.cPred_squash_to_bb_idx
            if 0 <= bb_idx < s.chkpt.depth():
                s.chkpt.squash_to(req.cPred_squash_to_tid, bb_idx)
            assert s._pu_count < len(s._pu_type), (
                f"BimodalCL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            s._pu_type[s._pu_count] = "squash_to"
            s._pu_req[s._pu_count] = req
            s._pu_count += 1

    # ------------------------------------------------------------------
    # @update_once implementations (write to _next_*)
    # ------------------------------------------------------------------

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid (debug/trace only: O(N) walk)."""
        count = 0
        curr = s.chkpt.head(tid)
        for _ in range(s.chkpt.depth()):
            if curr == StorageManager.INVALID:
                break
            count += 1
            curr = s.chkpt.next_ptr(curr)
        return count

    def _do_train(s, req):
        """Train counter table (writes to _next_counters)."""
        if not req.cPred_train_squashed:
            idx = s._compute_index(req.cPred_train_pc)
            counter = s._next_counters[idx]
            if req.cPred_train_taken:
                s._next_counters[idx] = min(counter + 1, 3)
            else:
                s._next_counters[idx] = max(counter - 1, 0)

    def _do_squash_to(s, req):
        """Bulk squash: no-op. squash_to already buffered in Layer 1."""
        pass
