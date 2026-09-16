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

from .interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredSquashToReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)
from .storage_manager_cl import StorageManager


@dataclass
class BimodalChkptEntry:
    """Checkpoint entry for bimodal predictor (GHR=0, bimodal has no GHR)."""

    valid: bool = False
    tid: int = 0
    ghr: int = 0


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
        s,
        cfg_num_entries=4096,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_hist_depth=64,
        cfg_max_pending_updates=None,
    ):
        if cfg_num_entries & (cfg_num_entries - 1) != 0:
            raise ValueError(
                f"cfg_num_entries must be a power of 2, got {cfg_num_entries}"
            )

        s._cfg_num_entries = cfg_num_entries
        s._cfg_inst_shift = cfg_inst_shift
        s._cfg_num_threads = cfg_num_threads
        s._cfg_hist_depth = cfg_hist_depth

        if cfg_max_pending_updates is None:
            cfg_max_pending_updates = cfg_hist_depth + 4
        s._cfg_max_pending_updates = cfg_max_pending_updates

        # --- Internal state ---
        s._state_counters = [0] * cfg_num_entries

        # Checkpoint storage: each entry stores GHR=0 (bimodal has no GHR)
        s.chkpt = StorageManager(  # cl_check: allow=R30
            cfg_depth=cfg_hist_depth,
            cfg_num_threads=cfg_num_threads,
            cfg_entry_factory=lambda: BimodalChkptEntry(),
            cfg_max_allocs_per_cycle=8,
        )

        # --- Forwarding ports to StorageManager via //= connections ---
        s.chkpt_alloc = CallerIfcCL()
        s.chkpt_alloc //= s.chkpt.alloc

        s.chkpt_release_head = CallerIfcCL()
        s.chkpt_release_head //= s.chkpt.release_head

        s.chkpt_squash_to = CallerIfcCL()
        s.chkpt_squash_to //= s.chkpt.squash_to

        s.chkpt_clear = CallerIfcCL()
        s.chkpt_clear //= s.chkpt.clear

        s.chkpt_depth = CallerIfcCL()
        s.chkpt_depth //= s.chkpt.depth

        s.chkpt_head = CallerIfcCL()
        s.chkpt_head //= s.chkpt.head

        s.chkpt_next_ptr = CallerIfcCL()
        s.chkpt_next_ptr //= s.chkpt.next_ptr

        s.chkpt_is_empty = CallerIfcCL(Type=None)
        s.chkpt_is_empty //= s.chkpt.is_empty

        # --- Per-type pending buffers (R14a: one writer per type) ---

        # train (written only by _train_req_method)
        s._pending_train_req = [None] * cfg_max_pending_updates
        s._pending_train_count = 0

        # squash_to (written only by _squash_to_req_method)
        s._pending_squash_to_req = [None] * cfg_max_pending_updates
        s._pending_squash_to_count = 0

        # --- Next-state wires (written by @update_once, committed by @update_ff) ---
        s._next_counters = [0] * cfg_num_entries

        # ------------------------------------------------------------------
        # CalleeIfcCL methods (Layer 1 — combinational)
        # ------------------------------------------------------------------

        # Index computation
        def _compute_index(pc):
            """index = (pc >> inst_shift) % num_entries"""
            return (pc >> s._cfg_inst_shift) % s._cfg_num_entries

        s._compute_index = _compute_index

        def _lookup_req_method(req):
            """Combinational lookup: read counter table, allocate checkpoint."""
            if not req.cPred_lookup_req_valid:
                return CPredLookupResp(  # cl_check: allow=R32
                    cPred_lookup_taken=False,
                    cPred_lookup_bb_idx=-1,
                )

            tid = req.cPred_lookup_tid
            idx = _compute_index(req.cPred_lookup_pc)
            taken = s._state_counters[idx] >= 2

            # Allocate checkpoint saving GHR=0 (bimodal has no GHR)
            bb_idx = s.chkpt_alloc(
                tid,
                # cl_check: allow=R32 -- message-dataclass constructor (item 5 waiver)
                BimodalChkptEntry(valid=True, tid=tid, ghr=0),
            )

            return CPredLookupResp(  # cl_check: allow=R32
                cPred_lookup_taken=taken,
                cPred_lookup_bb_idx=bb_idx,
            )

        def _update_hist_req_method(req):
            """No-op: bimodal has no GHR to update."""
            pass

        def _train_req_method(req):
            """Buffer a training request for @update_ff.

            StorageManager operations (release_head) are buffered NOW during
            the combinational phase so that both alloc (from lookup) and
            release (from train) are processed together in @update_ff.
            """
            if req.cPred_train_valid:
                # Buffer release_head on StorageManager NOW (combinational)
                bb_idx = req.cPred_train_bb_idx
                if 0 <= bb_idx < s.chkpt_depth():
                    s.chkpt_release_head(req.cPred_train_tid)
                assert s._pending_train_count < len(s._pending_train_req), (
                    f"BimodalCL: pending train buffer full "
                    f"(max={len(s._pending_train_req)})"
                )
                s._pending_train_req[s._pending_train_count] = req
                s._pending_train_count += 1

        def _squash_to_req_method(req):
            """Buffer a bulk squash_to request for @update_ff.

            Spec reference: Frontend Block Spec v2.0 Section 3.5.2.
            O(1) bulk squash — invalidates from bb_idx to tail.

            StorageManager operation (squash_to) is buffered NOW during
            the combinational phase.
            """
            if req.cPred_squash_to_valid:
                # Buffer squash_to on StorageManager NOW (combinational)
                bb_idx = req.cPred_squash_to_bb_idx
                #
                # P3 INVALID-idx edge (plan-set 2026-08-21, user-grilled):
                # bb_idx == -1 means the hist anchor recorded INVALID — the
                # checkpoint SM was EMPTY when the anchor was allocated. Any
                # checkpoints present now are all younger than the anchor →
                # truncate the WHOLE SM via clear(tid) (pending op, applied in
                # the StorageManager @update_ff). NEVER a no-op.
                if bb_idx < 0:
                    # fv-strict R19/R26: route the StorageManager clear through
                    # a CallerIfcCL port (same idiom as chkpt_squash_to above).
                    # The clear is still buffered SAME-CYCLE into the SM's
                    # _pending_pc_* buffer (applied by the SM's @update_ff) —
                    # no visibility shift.
                    s.chkpt_clear(req.cPred_squash_to_tid)
                elif 0 <= bb_idx < s.chkpt_depth():
                    s.chkpt_squash_to(req.cPred_squash_to_tid, bb_idx)
                assert s._pending_squash_to_count < len(
                    s._pending_squash_to_req
                ), (
                    f"BimodalCL: pending squash_to buffer full "
                    f"(max={len(s._pending_squash_to_req)})"
                )
                s._pending_squash_to_req[s._pending_squash_to_count] = req
                s._pending_squash_to_count += 1

        # --- Interfaces (reference the local methods above) ---
        s.checkpoint_empty_req = CalleeIfcCL(
            method=lambda tid: s.chkpt_is_empty(tid),
            rdy=lambda: True,
            Type=None,
        )
        s.lookup_req = CalleeIfcCL(
            method=_lookup_req_method,
            rdy=lambda: not s.chkpt.is_full(),
            Type=CPredLookupReq,
        )
        s.update_hist_req = CalleeIfcCL(
            method=_update_hist_req_method,
            rdy=lambda: True,
            Type=CPredUpdateHistReq,
        )
        s.train_req = CalleeIfcCL(
            method=_train_req_method,
            rdy=lambda: s._pending_train_count < cfg_max_pending_updates
            and len(s._pending_train_req) > 0,
            Type=CPredTrainReq,
        )
        s.squash_to_req = CalleeIfcCL(
            method=_squash_to_req_method,
            rdy=lambda: s._pending_squash_to_count < cfg_max_pending_updates
            and len(s._pending_squash_to_req) > 0,
            Type=CPredSquashToReq,
        )

        # ------------------------------------------------------------------
        # @update_once — dispatch logic (Layer 4)
        # ------------------------------------------------------------------

        def _do_train(req):
            """Train counter table (writes to _next_counters)."""
            if not req.cPred_train_squashed:
                idx = _compute_index(req.cPred_train_pc)
                counter = s._next_counters[idx]
                if req.cPred_train_taken:
                    s._next_counters[idx] = min(counter + 1, 3)
                else:
                    s._next_counters[idx] = max(counter - 1, 0)

        @update_once
        def up_process():
            """Dispatch pending operations (Layer 4)."""
            # 1. Initialise _next_* from committed state
            for i in range(s._cfg_num_entries):
                s._next_counters[i] = s._state_counters[i]

            # 2. Process all buffered operations in order: train -> squash_to
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_train_count:
                    _do_train(s._pending_train_req[i])
            s._pending_train_count = 0

            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_squash_to_count:
                    pass  # squash_to already buffered in Layer 1 (StorageManager itself)
            s._pending_squash_to_count = 0

        s.up_process = up_process

        # Constraint: @update_once (up_process) runs after callee methods
        # that buffer pending_ requests (update_hist_req, train_req,
        # squash_to_req all store to _pending_* variables).
        s.add_constraints(
            M(s.update_hist_req) < U(up_process),
            M(s.train_req) < U(up_process),
            M(s.squash_to_req) < U(up_process),
        )

        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_bimodal():
            if s.reset:
                s._state_counters = [0] * cfg_num_entries
                s._pending_train_req = [None] * cfg_max_pending_updates
                s._pending_train_count = 0
                s._pending_squash_to_req = [None] * cfg_max_pending_updates
                s._pending_squash_to_count = 0
                s._next_counters = [0] * cfg_num_entries
            else:
                # Commit _next_* → state_*
                for i in range(s._cfg_num_entries):
                    s._state_counters[i] = s._next_counters[i]
                # NOTE: Layer 5 (@update_ff) MUST NOT clear _pending_train_count /
                # _pending_squash_to_count here.  Layer 4 (@update_once) already
                # handles clearing them after processing.  Clearing here would
                # destroy pending operations set by CalleeIfcCL methods between
                # ticks, since @update_ff runs BEFORE @update_once in the CL schedule.

        s.up_bimodal = up_bimodal

        def _do_reset_chkpt():
            s.chkpt.reset_storage()

        s._do_reset_chkpt = _do_reset_chkpt

        # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Debug / introspection (kept outside construct — not CalleeIfcCL)
    # ------------------------------------------------------------------

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid (debug/trace only: O(N) walk)."""
        count = 0
        curr = s.chkpt_head(tid)
        for _ in range(s.chkpt_depth()):
            if curr == StorageManager.INVALID:
                break
            count += 1
            curr = s.chkpt_next_ptr(curr)
        return count
