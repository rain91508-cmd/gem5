"""Gshare conditional predictor — CL (cycle-level) implementation.

Spec reference: BPredUnit Block Spec Section 3.8.2

Gshare predictor: XOR of PC and GHR indexes a counter table.
2-bit saturating counters (0-3): >=2 = taken, <2 = not-taken.
GHR (Global History Register): shifted left by 1 on each branch, LSB = taken.

Note: _do_squash_to is called by BPredUnitCL for O(1) bulk squash
per Section 3.5.2.

Checkpoint scheme (Frontend Block Spec):
- Uses the unified bb_idx / StorageManager linked-list checkpoint scheme
  for speculative history management.
- O(1) bulk squash_to per Frontend Block Spec Section 3.5.2.
- bb_idx is used for BPU-internal tracking (squash, checkpoint access).
"""

from dataclasses import dataclass

from pymtl3 import *


@dataclass
class GshareChkptEntry:
    """Checkpoint entry for gshare predictor (GHR snapshot)."""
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
    - update_hist_req / train_req / squash_to_req: always rdy
    - sim_tick() drives the @update_ff block which commits
      all buffered state mutations; sim_reset() drives it with s.reset=True

    State Invariants
    ----------------
    - counters[i] in [0, 3] for all i
    - ghr[tid] always masked by _ghr_mask
    - _pending_updates empty at cycle boundaries (after @update_ff)
    """

    def construct(
        s,
        ghr_width=20,
        num_counters=4096,
        inst_shift=2,
        num_threads=1,
        hist_depth=64,
        max_pending_updates=None,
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

        if max_pending_updates is None:
            max_pending_updates = hist_depth + 4

        # --- Internal state ---
        s.counters = [0] * num_counters
        s.ghr = [0] * num_threads
        # constant: GHR bitmask, never modified after construct
        s._ghr_mask = (1 << ghr_width) - 1

        # Checkpoint SRAM: each entry stores GHR snapshot
        s.chkpt = StorageManager(
            depth=hist_depth,
            num_threads=num_threads,
            entry_factory=lambda: GshareChkptEntry(),
            max_allocs_per_cycle=8,
            max_inserts_per_cycle=1,
            max_squashes_per_cycle=2,
        )

        # --- Buffered operations for @update_once (fixed-size arrays) ---
        s._pu_type = [""] * max_pending_updates
        s._pu_req = [None] * max_pending_updates
        s._pu_count = 0

        # Saved checkpoint data read during combinational phase
        # (used in @update_once to avoid ordering dependency with StorageManager)
        s._saved_chkpt_ghr = [0] * max_pending_updates
        s._saved_chkpt_entry = [None] * max_pending_updates

        # --- Next-state wires (written by @update_once, committed by @update_ff) ---
        s._next_counters = [0] * num_counters
        s._next_ghr = [0] * num_threads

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
            """Dispatch pending operations (Layer 4).

            Runs after @update_ff in CL mode.  Initialises _next_* from
            committed state, then processes buffered operations by writing
            to _next_*.  @update_ff commits _next_* → state_* next cycle.
            """
            # 1. Initialise _next_* from committed state
            for i in range(s.num_counters):
                s._next_counters[i] = s.counters[i]
            for tid in range(s.num_threads):
                s._next_ghr[tid] = s.ghr[tid]

            # 2. Process all pending operations in order
            for i in range(s._pu_count):
                op_type = s._pu_type[i]
                req = s._pu_req[i]
                if op_type == "update_hist":
                    s._do_update_hist(req)
                elif op_type == "train":
                    s._do_train(req, i)
                elif op_type == "squash_to":
                    s._do_squash_to(req, i)
            s._pu_count = 0

        s.up_process = up_process

        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_gshare():
            """Commit _next_* to state, or reset.

            Layer 5: no interface calls, no complex logic.
            """
            if s.reset:
                for i in range(s.num_counters):
                    s.counters[i] = 0
                for tid in range(s.num_threads):
                    s.ghr[tid] = 0
                s._pu_count = 0
            else:
                # Commit _next_* → state_*
                for i in range(s.num_counters):
                    s.counters[i] = s._next_counters[i]
                for tid in range(s.num_threads):
                    s.ghr[tid] = s._next_ghr[tid]
                # NOTE: Layer 5 (@update_ff) MUST NOT clear _pu_count here.
                # Layer 4 (@update_once) already handles clearing _pu_count
                # after processing.  Clearing here would destroy pending
                # operations set by CalleeIfcCL methods between ticks, since
                # @update_ff runs BEFORE @update_once in the CL schedule.

        s.up_gshare = up_gshare

        def _do_reset_chkpt():
            s.chkpt.reset_storage()

        s._do_reset_chkpt = _do_reset_chkpt

    # ------------------------------------------------------------------
    # Index computation
    # ------------------------------------------------------------------

    def _compute_index(s, pc, ghr):
        """index = ((pc >> inst_shift) ^ ghr) % num_counters"""
        shifted_pc = pc >> s.inst_shift
        return (shifted_pc ^ ghr) % s.num_counters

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
        idx = s._compute_index(req.cPred_lookup_pc, s.ghr[tid])
        taken = s.counters[idx] >= 2

        # Allocate checkpoint saving current GHR
        chkpt_idx = s.chkpt.alloc(
            tid,
            GshareChkptEntry(valid=True, tid=tid, ghr=s.ghr[tid]),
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
            assert s._pu_count < len(s._pu_type), (
                f"GshareCL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            s._pu_type[s._pu_count] = "update_hist"
            s._pu_req[s._pu_count] = req
            s._pu_count += 1

    def _train_req_method(s, req):
        """Buffer a training request for @update_ff.

        StorageManager operations (release_head / squash_to) are buffered
        NOW during combinational phase so alloc and release are processed
        together in @update_ff.  Checkpoint GHR is saved for @update_ff use.
        """
        if req.cPred_train_valid:
            bb_idx = req.cPred_train_bb_idx
            tid = req.cPred_train_tid
            slot = s._pu_count
            assert slot < len(s._pu_type), (
                f"GshareCL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            # Read checkpoint GHR now (combinational) and save for @update_ff
            if 0 <= bb_idx < s.chkpt.depth():
                entry = s.chkpt.get_by_index(bb_idx)
                if entry.valid:
                    s._saved_chkpt_ghr[slot] = entry.ghr
                else:
                    s._saved_chkpt_ghr[slot] = s.ghr[tid]
            else:
                s._saved_chkpt_ghr[slot] = s.ghr[tid]

            # Buffer StorageManager operation now (combinational phase)
            if 0 <= bb_idx < s.chkpt.depth():
                if req.cPred_train_squashed:
                    s.chkpt.squash_to(tid, bb_idx)
                else:
                    s.chkpt.release_head(tid)

            s._pu_type[slot] = "train"
            s._pu_req[slot] = req
            s._pu_count = slot + 1

    def _squash_to_req_method(s, req):
        """Buffer a bulk squash_to request for @update_ff.

        Spec reference: Frontend Block Spec v2.0 Section 3.5.2.

        StorageManager operations are buffered NOW during combinational
        phase.  Checkpoint data is saved for @update_ff use.
        """
        if req.cPred_squash_to_valid:
            bb_idx = req.cPred_squash_to_bb_idx
            tid = req.cPred_squash_to_tid
            slot = s._pu_count
            assert slot < len(s._pu_type), (
                f"GshareCL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )

            if 0 <= bb_idx < s.chkpt.depth():
                entry = s.chkpt.get_by_index(bb_idx)

                if req.cPred_squash_to_clone:
                    # Clone mode: save full entry, buffer insert_after
                    if entry.valid:
                        s._saved_chkpt_entry[slot] = entry
                        s.chkpt.insert_after(
                            tid, bb_idx,
                            GshareChkptEntry(valid=True, tid=tid, ghr=entry.ghr),
                        )
                    else:
                        s._saved_chkpt_entry[slot] = None
                else:
                    # Normal squash: save GHR, buffer squash_to
                    if entry.valid:
                        s._saved_chkpt_ghr[slot] = entry.ghr
                    else:
                        s._saved_chkpt_ghr[slot] = s.ghr[tid]
                    s.chkpt.squash_to(tid, bb_idx)

            s._pu_type[slot] = "squash_to"
            s._pu_req[slot] = req
            s._pu_count = slot + 1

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

    def _do_update_hist(s, req):
        """Speculative GHR update: _next_ghr = (_next_ghr << 1) | taken, masked."""
        tid = req.cPred_update_hist_tid
        taken = req.cPred_update_hist_taken
        s._next_ghr[tid] = ((s._next_ghr[tid] << 1) | (1 if taken else 0)) & s._ghr_mask

    def _do_train(s, req, slot_idx=0):
        """Train counter table and consume checkpoint (writes to _next_*)."""
        tid = req.cPred_train_tid
        bb_idx = req.cPred_train_bb_idx

        if req.cPred_train_squashed:
            # Step 1: Restore GHR from saved checkpoint data
            if 0 <= bb_idx < s.chkpt.depth():
                s._next_ghr[tid] = s._saved_chkpt_ghr[slot_idx]
            # Step 2: Replay correct direction into GHR
            s._next_ghr[tid] = (
                (s._next_ghr[tid] << 1) | (1 if req.cPred_train_taken else 0)
            ) & s._ghr_mask
            # Step 3: DO NOT update counter tables
        else:
            # Step 1: Restore predict-time GHR from saved checkpoint data
            chkpt_ghr = s._next_ghr[tid]
            if 0 <= bb_idx < s.chkpt.depth():
                chkpt_ghr = s._saved_chkpt_ghr[slot_idx]

            # Step 2: Train counter with predict-time GHR
            s._next_ghr[tid] = chkpt_ghr
            idx = s._compute_index(req.cPred_train_pc, chkpt_ghr)
            counter = s._next_counters[idx]
            if req.cPred_train_taken:
                s._next_counters[idx] = min(counter + 1, 3)
            else:
                s._next_counters[idx] = max(counter - 1, 0)

            # Step 3: Replay actual outcome into GHR
            s._next_ghr[tid] = (
                (chkpt_ghr << 1) | (1 if req.cPred_train_taken else 0)
            ) & s._ghr_mask

    def _do_squash_to(s, req, slot_idx=0):
        """Bulk squash: restore GHR from saved checkpoint data. (writes to _next_*)"""
        tid = req.cPred_squash_to_tid
        bb_idx = req.cPred_squash_to_bb_idx
        if bb_idx < 0 or bb_idx >= s.chkpt.depth():
            return

        if req.cPred_squash_to_clone:
            return

        s._next_ghr[tid] = s._saved_chkpt_ghr[slot_idx]
