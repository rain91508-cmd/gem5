"""SimpleIndirectPredictorCL — Indirect branch target predictor (CL implementation).

Spec reference: Frontend Block Spec v2.0, BPredUnit Section 3.8.3

Set-associative target cache indexed by PC ^ GHR ^ path_history.
GHR: per-thread global history register.
Path history: compressed sequence of previous indirect branch targets.
Checkpoint: saves GHR and path_hist at lookup time.

Interface Contract
------------------
- lookup_req   : combinational; returns hit/miss + target + checkpoint index
- spec_update  : buffered (@update_ff); speculatively updates GHR & path_hist
- correct_req  : buffered (@update_ff); restores from checkpoint, applies
                 correct direction/target, installs target in cache
- squash_req   : buffered (@update_ff); restores from checkpoint, releases it
- commit_req   : buffered (@update_ff); releases checkpoint (no restore)

Simulation Interface
--------------------
- sim_reset()  : sets reset=True, invokes @update_ff (up_ipred) to clear all
                 state, then sets reset=False
- sim_tick()   : invokes @update_ff (up_ipred) to process buffered operations
                 (spec_update, correct, squash, commit)
- apply_update_ff() : compatibility wrapper that calls s.up_ipred() for
                 existing test harnesses

State Invariants
----------------
1. ghr[tid] and path_hist[tid] always reflect the most recent *committed or
   corrected* speculative state for thread tid.
2. Every lookup allocates a checkpoint; every correct/squash/commit releases
   one.  The checkpoint SRAM head/tail pointers must stay consistent.
3. num_sets must be a power of 2 (enforced by assertion in construct).
4. Target cache index = ((pc >> inst_shift) ^ ghr ^ path_hist) & index_mask,
   which requires AND-mask indexing — hence the power-of-2 constraint.
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.bpu_ipred_ifc import (
    IPredCommitReq,
    IPredCorrectReq,
    IPredLookupReq,
    IPredLookupResp,
    IPredSpecUpdateReq,
    IPredSquashReq,
)
from .storage_manager_cl import StorageManager


def _ckpt_entry():
    """Factory for a default checkpoint entry."""
    return {
        "valid": False,
        "tid": 0,
        "ghr": 0,
        "path_hist": 0,
    }


class SimpleIndirectPredictorCL(Component):
    """Simple indirect branch target predictor.

    Parameters
    ----------
    num_entries : int
        Total number of entries in the target cache.
    assoc : int
        Associativity of the target cache.
    tag_bits : int
        Number of tag bits for the target cache.
    ghr_width : int
        Width of the Global History Register in bits.
    path_hist_width : int
        Width of the path history register in bits.
    inst_shift : int
        Log2 of instruction size (PC >> inst_shift before indexing).
    num_threads : int
        Number of hardware threads.
    hist_depth : int
        Depth of the checkpoint SRAM.
    """

    def construct(
        s,
        num_entries=256,
        assoc=4,
        tag_bits=12,
        ghr_width=20,
        path_hist_width=12,
        inst_shift=2,
        num_threads=1,
        hist_depth=64,
    ):
        s.num_entries = num_entries
        s.assoc = assoc
        s.tag_bits = tag_bits
        s.ghr_width = ghr_width
        s.path_hist_width = path_hist_width
        s.inst_shift = inst_shift
        s.num_threads = num_threads
        s.hist_depth = hist_depth

        # Derived parameters
        s.num_sets = num_entries // assoc
        if s.num_sets & (s.num_sets - 1) != 0:
            raise ValueError(
                f"num_sets ({s.num_sets}) must be a power of 2 for AND-mask indexing. "
                f"Adjust num_entries ({num_entries}) or assoc ({assoc})."
            )
        s.log2_num_sets = (s.num_sets - 1).bit_length() if s.num_sets > 1 else 0

        s._index_mask = s.num_sets - 1
        s._tag_mask = (1 << tag_bits) - 1
        s._ghr_mask = (1 << ghr_width) - 1
        s._path_hist_mask = (1 << path_hist_width) - 1
        s._path_mask = s.num_sets - 1  # mask for path history update

        # --- Internal state ---
        # Target cache: list of sets, each set is a list of ways (dicts)
        s.target_cache = []
        for _ in range(s.num_sets):
            ways = []
            for _ in range(assoc):
                ways.append({"valid": False, "tag": 0, "target": 0})
            s.target_cache.append(ways)

        # LRU counters per set
        s.lru = [[0] * assoc for _ in range(s.num_sets)]

        # Per-thread GHR and path history
        s.ghr = [0] * num_threads
        s.path_hist = [0] * num_threads

        # Checkpoint SRAM
        s._ckpt_sram = StorageManager(
            depth=hist_depth,
            num_threads=num_threads,
            entry_factory=_ckpt_entry,
        )

        # Buffered operations for @update_ff
        # RTL convertibility note: _pending_updates uses dynamic Python list
        # with .append()/.clear(). For RTL conversion, replace with a
        # fixed-size array + valid flags (max per-cycle ops bounded by
        # fetch_width * max_threads).
        s._pending_updates = []

        # --- Interfaces ---
        s.lookup_req = CalleeIfcCL(
            method=s._lookup_req_method,
            rdy=lambda: True,
            Type=IPredLookupReq,
        )
        s.spec_update_req = CalleeIfcCL(
            method=s._spec_update_req_method,
            rdy=lambda: True,
            Type=IPredSpecUpdateReq,
        )
        s.correct_req = CalleeIfcCL(
            method=s._correct_req_method,
            rdy=lambda: True,
            Type=IPredCorrectReq,
        )
        s.squash_req = CalleeIfcCL(
            method=s._squash_req_method,
            rdy=lambda: True,
            Type=IPredSquashReq,
        )
        s.commit_req = CalleeIfcCL(
            method=s._commit_req_method,
            rdy=lambda: True,
            Type=IPredCommitReq,
        )

        # ------------------------------------------------------------------
        # @update_ff — sequential state updates (driven by sim_tick/sim_reset)
        # ------------------------------------------------------------------

        @update_ff
        def up_ipred():
            if s.reset:
                # Reset target cache
                for set_idx in range(s.num_sets):
                    for way_idx in range(s.assoc):
                        s.target_cache[set_idx][way_idx] = {
                            "valid": False,
                            "tag": 0,
                            "target": 0,
                        }
                # Reset LRU
                for set_idx in range(s.num_sets):
                    for way_idx in range(s.assoc):
                        s.lru[set_idx][way_idx] = 0
                # Reset per-thread GHR and path history
                for tid in range(s.num_threads):
                    s.ghr[tid] = 0
                    s.path_hist[tid] = 0
                # Reset checkpoint SRAM
                s._ckpt_sram.reset()
                # Clear pending updates
                s._pending_updates.clear()
            else:
                # Process all buffered operations
                for op_type, req in s._pending_updates:
                    if op_type == "spec_update":
                        s._do_spec_update(req)
                    elif op_type == "correct":
                        s._do_correct(req)
                    elif op_type == "squash":
                        s._do_squash(req)
                    elif op_type == "commit":
                        s._do_commit(req)
                s._pending_updates.clear()

        # Expose for test harness (mock environment calls this directly;
        # real PyMTL3 runtime invokes @update_ff automatically)
        s.up_ipred = up_ipred

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid."""
        return s._ckpt_sram.count[tid]

    # ------------------------------------------------------------------
    # Index / tag computation
    # ------------------------------------------------------------------

    def _compute_index(s, pc, tid):
        """index = ((pc >> inst_shift) ^ ghr ^ (path_hist & index_mask)) & index_mask"""
        shifted_pc = pc >> s.inst_shift
        return (
            shifted_pc ^ s.ghr[tid] ^ (s.path_hist[tid] & s._index_mask)
        ) & s._index_mask

    def _compute_tag(s, pc):
        """tag = (pc >> inst_shift) & tag_mask"""
        return (pc >> s.inst_shift) & s._tag_mask

    # ------------------------------------------------------------------
    # Combinational operations
    # ------------------------------------------------------------------

    def _lookup_req_method(s, req):
        """Combinational lookup: search target cache, allocate checkpoint."""
        if not req.iPred_lookup_req_valid:
            return IPredLookupResp(
                iPred_lookup_hit=False,
                iPred_lookup_target=0,
                iPred_lookup_bb_idx=0,
            )

        tid = req.iPred_lookup_tid
        pc = req.iPred_lookup_pc
        set_idx = s._compute_index(pc, tid)
        tag = s._compute_tag(pc)

        # Search the set for a matching tag
        hit = False
        target = 0
        for way in s.target_cache[set_idx]:
            if way["valid"] and way["tag"] == tag:
                hit = True
                target = way["target"]
                break

        # Allocate checkpoint saving current GHR and path_hist
        chkpt_idx = s._ckpt_sram.alloc(
            tid,
            {
                "valid": True,
                "tid": tid,
                "ghr": s.ghr[tid],
                "path_hist": s.path_hist[tid],
            },
        )

        return IPredLookupResp(
            iPred_lookup_hit=hit,
            iPred_lookup_target=target,
            iPred_lookup_bb_idx=chkpt_idx,
        )

    # ------------------------------------------------------------------
    # Deferred operations (buffered for @update_ff)
    # ------------------------------------------------------------------

    def _spec_update_req_method(s, req):
        """Buffer a speculative update request for @update_ff."""
        if req.iPred_spec_update_valid:
            s._pending_updates.append(("spec_update", req))

    def _correct_req_method(s, req):
        """Buffer a correct request for @update_ff."""
        if req.iPred_correct_valid:
            s._pending_updates.append(("correct", req))

    def _squash_req_method(s, req):
        """Buffer a squash request for @update_ff."""
        if req.iPred_squash_valid:
            s._pending_updates.append(("squash", req))

    def _commit_req_method(s, req):
        """Buffer a commit request for @update_ff."""
        if req.iPred_commit_valid:
            s._pending_updates.append(("commit", req))

    # ------------------------------------------------------------------
    # @update_ff simulation helper
    # ------------------------------------------------------------------

    def apply_update_ff(s):
        """Compatibility wrapper: delegates to the @update_ff block.

        In the real PyMTL3 runtime, @update_ff is invoked automatically
        at the clock edge via sim_tick(). In the mock environment, tests
        may call this explicitly — it simply forwards to s.up_ipred().
        """
        s.up_ipred()

    # ------------------------------------------------------------------
    # @update_ff implementations
    # ------------------------------------------------------------------

    def _do_spec_update(s, req):
        """Speculative GHR + path_hist update.

        ghr = (ghr << 1) | (1 if taken else 0), masked to ghr_width
        path_hist = (path_hist << log2_num_sets) | (target & path_mask),
                    masked to path_hist_width
        """
        tid = req.iPred_spec_update_tid
        taken = req.iPred_spec_update_taken
        target = req.iPred_spec_update_target

        # Update GHR
        s.ghr[tid] = ((s.ghr[tid] << 1) | (1 if taken else 0)) & s._ghr_mask

        # Update path history
        s.path_hist[tid] = (
            (s.path_hist[tid] << s.log2_num_sets) | (target & s._path_mask)
        ) & s._path_hist_mask

    def _do_correct(s, req):
        """Corrective operation: restore from checkpoint, update histories,
        install correct target.

        CRITICAL ORDER:
        1. Read checkpoint values (ckpt_ghr, ckpt_path_hist)
        2. Release checkpoint
        3. Compute final GHR and path_hist from checkpoint values
           (avoids multi-phase dependency: compute from ckpt values,
            not intermediate writes)
        4. Install correct target in target cache using CURRENT
           (post-restore, post-update) GHR and path_hist
        """
        tid = req.iPred_correct_tid
        hist_idx = req.iPred_correct_bb_idx

        # Step 1: Read checkpoint
        ckpt = s._ckpt_sram.get_by_index(hist_idx)
        ckpt_ghr = ckpt["ghr"]
        ckpt_path_hist = ckpt["path_hist"]

        # Step 2: Release checkpoint (keep entry, free younger ones)
        s._ckpt_sram.squash_to(tid, hist_idx)

        # Step 3: Compute final GHR and path_hist from checkpoint values
        # (avoids multi-phase dependency: compute from ckpt values, not intermediate writes)
        if req.iPred_correct_taken:
            final_ghr = ((ckpt_ghr << 1) | 1) & s._ghr_mask
            final_path_hist = (
                (ckpt_path_hist << s.log2_num_sets)
                | (req.iPred_correct_target & s._path_mask)
            ) & s._path_hist_mask
        else:
            final_ghr = ckpt_ghr
            final_path_hist = ckpt_path_hist

        s.ghr[tid] = final_ghr
        s.path_hist[tid] = final_path_hist

        # Step 4: Install correct target in target cache using CURRENT
        # (post-restore, post-update) GHR and path_hist
        pc = req.iPred_correct_pc
        set_idx = s._compute_index(pc, tid)
        tag = s._compute_tag(pc)

        s._install_target(set_idx, tag, req.iPred_correct_target)

    def _do_squash(s, req):
        """Squash: restore GHR + path_hist from checkpoint, release checkpoint."""
        tid = req.iPred_squash_tid
        hist_idx = req.iPred_squash_bb_idx

        # Read checkpoint and restore
        ckpt = s._ckpt_sram.get_by_index(hist_idx)
        if ckpt["valid"]:
            s.ghr[tid] = ckpt["ghr"]
            s.path_hist[tid] = ckpt["path_hist"]

        # Release checkpoint (keep entry, free younger ones)
        s._ckpt_sram.squash_to(tid, hist_idx)

    def _do_squash_to(s, hist_idx):
        """Bulk squash: restore GHR+path_hist from checkpoint, invalidate from hist_idx to tail.

        Spec reference: Frontend Block Spec v2.0 Section 3.5.2.
        O(1) for prediction restart — read checkpoint, restore GHR and
        path_hist, update tail pointer.
        """
        if hist_idx < 0 or hist_idx >= s._ckpt_sram.depth:
            return
        # Read checkpoint and restore GHR + path_hist
        ckpt = s._ckpt_sram.get_by_index(hist_idx)
        if ckpt["valid"]:
            tid = ckpt["tid"]
            s.ghr[tid] = ckpt["ghr"]
            s.path_hist[tid] = ckpt["path_hist"]
        # Invalidate all entries from hist_idx to tail
        s._ckpt_sram.squash_to(tid, hist_idx)

    def _do_commit(s, req):
        """Commit: release checkpoint (no state restoration needed)."""
        tid = req.iPred_commit_tid
        s._ckpt_sram.release_head(tid)

    # ------------------------------------------------------------------
    # Target cache installation
    # ------------------------------------------------------------------

    def _install_target(s, set_idx, tag, target):
        """Install a target in the target cache.

        If a matching tag exists, update the target.
        Otherwise, find an invalid way or evict the LRU way.
        """
        ways = s.target_cache[set_idx]

        # Check for a matching valid entry
        # Parallel scan: OK for small assoc (typically 2-4 ways)
        for i, way in enumerate(ways):
            if way["valid"] and way["tag"] == tag:
                way["target"] = target
                # Update LRU: mark this way as most recently used
                s._touch_lru(set_idx, i)
                return

        # Find an invalid way
        # Parallel scan: OK for small assoc (typically 2-4 ways)
        for i, way in enumerate(ways):
            if not way["valid"]:
                way["valid"] = True
                way["tag"] = tag
                way["target"] = target
                s._touch_lru(set_idx, i)
                return

        # Evict LRU way
        lru_way = s._find_lru(set_idx)
        ways[lru_way]["valid"] = True
        ways[lru_way]["tag"] = tag
        ways[lru_way]["target"] = target
        s._touch_lru(set_idx, lru_way)

    def _touch_lru(s, set_idx, way_idx):
        """Mark a way as most recently used.

        Parallel scan: OK for small assoc (typically 2-4 ways).
        """
        s.lru[set_idx][way_idx] = 0
        for i in range(s.assoc):
            if i != way_idx:
                s.lru[set_idx][i] += 1

    def _find_lru(s, set_idx):
        """Find the least recently used way in a set.

        Parallel scan: OK for small assoc (typically 2-4 ways).
        """
        max_lru = -1
        lru_way = 0
        for i in range(s.assoc):
            if s.lru[set_idx][i] > max_lru:
                max_lru = s.lru[set_idx][i]
                lru_way = i
        return lru_way
