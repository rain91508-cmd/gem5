"""SimpleIndirectPredictorCL — Indirect branch target predictor (CL implementation).

Spec reference: BPredUnit Block Spec Section 3.8.3

Set-associative target cache indexed by PC ^ GHR ^ path_history.
GHR: per-thread global history register.
Path history: compressed sequence of previous indirect branch targets.
Checkpoint: saves GHR and path_hist at lookup time.
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .cond_pred_base_cl import _CheckpointSRAM
from .interfaces.bpu_ipred_ifc import (
    IPredCommitReq,
    IPredCorrectReq,
    IPredLookupReq,
    IPredLookupResp,
    IPredSpecUpdateReq,
    IPredSquashReq,
)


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
        s.log2_num_sets = 0
        n = s.num_sets
        while n > 1:
            s.log2_num_sets += 1
            n >>= 1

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
        s._ckpt_sram = _CheckpointSRAM(
            depth=hist_depth,
            entry_factory=_ckpt_entry,
        )

        # Buffered operations for @update_ff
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
                iPred_lookup_hist_idx=0,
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
            iPred_lookup_hist_idx=chkpt_idx,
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
        """Apply all buffered @update_ff operations.

        In the real PyMTL3 runtime, @update_ff is invoked automatically
        at the clock edge. In the mock environment, tests call this
        explicitly to flush pending operations.
        """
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
        2. Restore GHR and path_hist from checkpoint
        3. Release checkpoint
        4. If taken: update GHR with correct direction, update path_hist
           with correct target
        5. Install correct target in target cache using CURRENT
           (post-restore, post-update) GHR and path_hist
        """
        tid = req.iPred_correct_tid
        hist_idx = req.iPred_correct_hist_idx

        # Step 1: Read checkpoint
        ckpt = s._ckpt_sram.read(hist_idx)
        ckpt_ghr = ckpt["ghr"]
        ckpt_path_hist = ckpt["path_hist"]

        # Step 2: Restore GHR and path_hist from checkpoint
        s.ghr[tid] = ckpt_ghr
        s.path_hist[tid] = ckpt_path_hist

        # Step 3: Release checkpoint
        s._ckpt_sram.release_tail()

        # Step 4: If taken, update GHR and path_hist with correct values
        if req.iPred_correct_taken:
            s.ghr[tid] = ((s.ghr[tid] << 1) | 1) & s._ghr_mask
            s.path_hist[tid] = (
                (s.path_hist[tid] << s.log2_num_sets)
                | (req.iPred_correct_target & s._path_mask)
            ) & s._path_hist_mask

        # Step 5: Install correct target in target cache using CURRENT
        # (post-restore, post-update) GHR and path_hist
        pc = req.iPred_correct_pc
        set_idx = s._compute_index(pc, tid)
        tag = s._compute_tag(pc)

        s._install_target(set_idx, tag, req.iPred_correct_target)

    def _do_squash(s, req):
        """Squash: restore GHR + path_hist from checkpoint, release checkpoint."""
        tid = req.iPred_squash_tid
        hist_idx = req.iPred_squash_hist_idx

        # Read checkpoint and restore
        ckpt = s._ckpt_sram.read(hist_idx)
        if ckpt["valid"]:
            s.ghr[tid] = ckpt["ghr"]
            s.path_hist[tid] = ckpt["path_hist"]

        # Release checkpoint
        s._ckpt_sram.release_tail()

    def _do_commit(s, req):
        """Commit: release checkpoint (no state restoration needed)."""
        s._ckpt_sram.release_head()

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
        for i, way in enumerate(ways):
            if way["valid"] and way["tag"] == tag:
                way["target"] = target
                # Update LRU: mark this way as most recently used
                s._touch_lru(set_idx, i)
                return

        # Find an invalid way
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
        """Mark a way as most recently used."""
        s.lru[set_idx][way_idx] = 0
        for i in range(s.assoc):
            if i != way_idx:
                s.lru[set_idx][i] += 1

    def _find_lru(s, set_idx):
        """Find the least recently used way in a set."""
        max_lru = -1
        lru_way = 0
        for i in range(s.assoc):
            if s.lru[set_idx][i] > max_lru:
                max_lru = s.lru[set_idx][i]
                lru_way = i
        return lru_way
