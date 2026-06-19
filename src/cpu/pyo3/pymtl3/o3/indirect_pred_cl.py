"""SimpleIndirectPredictorCL — Indirect branch target predictor (CL implementation).

Spec reference: BPredUnit Block Spec Section 3.8.3

Set-associative target cache indexed by PC ^ GHR ^ path_history.
GHR: per-thread global history register.
Path history: compressed sequence of previous indirect branch targets.
Checkpoint: saves GHR and path_hist at lookup time.

Unified Checkpoint Scheme (Frontend Block Spec)
------------------------------------------------
- Checkpoints use the unified bb_idx / StorageManager linked-list scheme.
  Each lookup allocates a checkpoint indexed by bb_idx; StorageManager
  maintains per-thread linked lists enabling O(1) bulk squash_to.
- O(1) bulk squash_to per Frontend Block Spec Section 3.5.2: squash_to
  restores GHR+path_hist from the checkpoint at bb_idx and invalidates
  all younger entries in a single StorageManager operation — no per-entry
  walk required.
- bb_idx is used for iPred internal tracking.  All interface signals
  carry bb_idx (e.g., iPred_lookup_bb_idx, iPred_correct_bb_idx,
  iPred_squash_to_bb_idx).

Interface Contract
------------------
- lookup_req   : combinational; returns hit/miss + target + checkpoint index
- spec_update  : buffered (@update_ff); speculatively updates GHR & path_hist
- correct_req  : buffered (@update_ff); restores from checkpoint, applies
                 correct direction/target, installs target in cache
- squash_to_req: buffered (@update_ff); bulk squash — restores GHR+path_hist
                 from checkpoint, invalidates from bb_idx to tail
- commit_req   : buffered (@update_ff); releases checkpoint (no restore)

Simulation Interface
--------------------
- sim_reset()  : sets reset=True, invokes @update_ff to clear all
                 state, then sets reset=False
- sim_tick()   : invokes @update_ff to process buffered operations
                 (spec_update, correct, squash_to, commit)

State Invariants
----------------
1. ghr[tid] and path_hist[tid] always reflect the most recent *committed or
   corrected* speculative state for thread tid.
2. Every lookup allocates a checkpoint; every correct/squash_to/commit releases
   one.  The checkpoint SRAM head/tail pointers must stay consistent.
3. num_sets must be a power of 2 (enforced by assertion in construct).
4. Target cache index = ((pc >> inst_shift) ^ ghr ^ path_hist) & index_mask,
   which requires AND-mask indexing — hence the power-of-2 constraint.
"""

from dataclasses import dataclass

from pymtl3 import *


@dataclass
class IPredTargetEntry:
    """Target cache entry for indirect predictor."""
    valid: bool = False
    tag: int = 0
    target: int = 0


@dataclass
class IPredChkptEntry:
    """Checkpoint entry for indirect predictor."""
    valid: bool = False
    tid: int = 0
    ghr: int = 0
    path_hist: int = 0

from .interfaces.bpu_ipred_ifc import (
    IPredCommitReq,
    IPredCorrectReq,
    IPredLookupReq,
    IPredLookupResp,
    IPredSpecUpdateReq,
    IPredSquashToReq,
)
from .storage_manager_cl import StorageManager


def _ckpt_entry():
    """Factory for a default checkpoint entry."""
    return IPredChkptEntry()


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
        max_pending_updates=None,
    ):
        s.num_entries = num_entries
        s.assoc = assoc
        s.tag_bits = tag_bits
        s.ghr_width = ghr_width
        s.path_hist_width = path_hist_width
        s.inst_shift = inst_shift
        s.num_threads = num_threads
        s.hist_depth = hist_depth

        if max_pending_updates is None:
            max_pending_updates = hist_depth + 4

        # Derived parameters
        s.num_sets = num_entries // assoc
        if s.num_sets & (s.num_sets - 1) != 0:
            raise ValueError(
                f"num_sets ({s.num_sets}) must be a power of 2 for AND-mask indexing. "
                f"Adjust num_entries ({num_entries}) or assoc ({assoc})."
            )
        s.log2_num_sets = (
            (s.num_sets - 1).bit_length() if s.num_sets > 1 else 0
        )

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
                ways.append(IPredTargetEntry())
            s.target_cache.append(ways)

        # LRU counters per set
        s.lru = [[0] * assoc for _ in range(s.num_sets)]

        # Per-thread GHR and path history
        s.ghr = [0] * num_threads
        s.path_hist = [0] * num_threads

        # Checkpoint SRAM
        s.ckpt_sram = StorageManager(
            depth=hist_depth,
            num_threads=num_threads,
            entry_factory=_ckpt_entry,
            max_allocs_per_cycle=8,
        )

        # Buffered operations for @update_ff (fixed-size arrays)
        s._pu_type = [""] * max_pending_updates
        s._pu_req = [None] * max_pending_updates
        s._pu_count = 0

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
        s.squash_to_req = CalleeIfcCL(
            method=s._squash_to_req_method,
            rdy=lambda: True,
            Type=IPredSquashToReq,
        )
        s.commit_req = CalleeIfcCL(
            method=s._commit_req_method,
            rdy=lambda: True,
            Type=IPredCommitReq,
        )

        # ------------------------------------------------------------------
        # @update_once — caller block (runs before @update_ff so StorageManager
        # operations queued here are committed by up_storage_manager in the
        # same cycle).  Per pattern: reads pending_ buffered by callee methods
        # (spec_update_req, correct_req, squash_to_req, commit_req), processes
        # them, and calls external StorageManager interfaces.
        # ------------------------------------------------------------------

        @update_once
        def up_ipred():
            if s.reset:
                return  # reset is handled by dedicated @update_ff
            # Process all buffered operations
            for i in range(s._pu_count):
                op_type = s._pu_type[i]
                req = s._pu_req[i]
                if op_type == "spec_update":
                    s._do_spec_update(req)
                elif op_type == "correct":
                    s._do_correct(req)
                elif op_type == "squash_to":
                    s._do_squash_to(req)
                elif op_type == "commit":
                    s._do_commit(req)
            s._pu_count = 0

        s.up_ipred = up_ipred

        # Constraint: caller @update_once runs after callee methods that
        # buffer the pending_ requests, and after allocs that populate
        # checkpoint data read by _do_correct / _do_squash_to.
        s.add_constraints(
            M(s.spec_update_req) < U(up_ipred),
            M(s.correct_req) < U(up_ipred),
            M(s.squash_to_req) < U(up_ipred),
            M(s.commit_req) < U(up_ipred),
            M(s.ckpt_sram.alloc) < U(up_ipred),
        )

        # ------------------------------------------------------------------
        # @update_ff — commit next_ variables to state_ on clock edge.
        # No interface calls, no complex processing.  Handles reset.
        # ------------------------------------------------------------------

        @update_ff
        def up_ipred_ff():
            if s.reset:
                # Reset target cache
                for set_idx in range(s.num_sets):
                    for way_idx in range(s.assoc):
                        s.target_cache[set_idx][way_idx] = IPredTargetEntry()
                # Reset LRU
                for set_idx in range(s.num_sets):
                    for way_idx in range(s.assoc):
                        s.lru[set_idx][way_idx] = 0
                # Reset per-thread GHR and path history
                for tid in range(s.num_threads):
                    s.ghr[tid] = 0
                    s.path_hist[tid] = 0
                # Clear pending updates
                s._pu_count = 0
            # else: no state commit needed (next_ variables not used yet)

        s.up_ipred_ff = up_ipred_ff

        def _do_reset_ckpt_sram():
            s.ckpt_sram.reset_storage()

        s._do_reset_ckpt_sram = _do_reset_ckpt_sram

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid (debug/trace only: O(N) walk)."""
        count = 0
        curr = s.ckpt_sram.head(tid)
        for _ in range(s.ckpt_sram.depth()):
            if curr == StorageManager.INVALID:
                break
            count += 1
            curr = s.ckpt_sram.next_ptr(curr)
        return count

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
            if way.valid and way.tag == tag:
                hit = True
                target = way.target
                break

        # Allocate checkpoint saving current GHR and path_hist
        chkpt_idx = s.ckpt_sram.alloc(
            tid,
            IPredChkptEntry(valid=True, tid=tid, ghr=s.ghr[tid], path_hist=s.path_hist[tid]),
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
            assert s._pu_count < len(s._pu_type), (
                f"IndirectPredCL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            s._pu_type[s._pu_count] = "spec_update"
            s._pu_req[s._pu_count] = req
            s._pu_count += 1

    def _correct_req_method(s, req):
        """Buffer a correct request for @update_ff."""
        if req.iPred_correct_valid:
            assert s._pu_count < len(s._pu_type), (
                f"IndirectPredCL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            s._pu_type[s._pu_count] = "correct"
            s._pu_req[s._pu_count] = req
            s._pu_count += 1

    def _squash_to_req_method(s, req):
        """Buffer a bulk squash_to request for @update_ff.

        Spec reference: Frontend Block Spec Section 3.5.2.
        O(1) bulk squash — restores GHR+path_hist from checkpoint.
        """
        if req.iPred_squash_to_valid:
            assert s._pu_count < len(s._pu_type), (
                f"IndirectPredCL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            s._pu_type[s._pu_count] = "squash_to"
            s._pu_req[s._pu_count] = req
            s._pu_count += 1

    def _commit_req_method(s, req):
        """Buffer a commit request for @update_ff."""
        if req.iPred_commit_valid:
            assert s._pu_count < len(s._pu_type), (
                f"IndirectPredCL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            s._pu_type[s._pu_count] = "commit"
            s._pu_req[s._pu_count] = req
            s._pu_count += 1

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

        CRITICAL ORDER (BPredUnit Block Spec Section 2.5.2):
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
        ckpt = s.ckpt_sram.get_by_index(hist_idx)
        ckpt_ghr = ckpt.ghr
        ckpt_path_hist = ckpt.path_hist

        # Step 2: Release checkpoint (keep entry, free younger ones)
        s.ckpt_sram.squash_to(tid, hist_idx)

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

    def _do_squash_to(s, req):
        """Bulk squash: restore GHR+path_hist from checkpoint, invalidate from bb_idx to tail.

        Spec reference: Frontend Block Spec Section 3.5.2.
        """
        tid = req.iPred_squash_to_tid
        bb_idx = req.iPred_squash_to_bb_idx
        if bb_idx < 0 or bb_idx >= s.ckpt_sram.depth():
            return
        ckpt = s.ckpt_sram.get_by_index(bb_idx)
        if ckpt.valid:
            s.ghr[tid] = ckpt.ghr
            s.path_hist[tid] = ckpt.path_hist
        s.ckpt_sram.squash_to(tid, bb_idx)

    def _do_commit(s, req):
        """Commit: release checkpoint (no state restoration needed)."""
        tid = req.iPred_commit_tid
        s.ckpt_sram.release_head(tid)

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
            if way.valid and way.tag == tag:
                way.target = target
                # Update LRU: mark this way as most recently used
                s._touch_lru(set_idx, i)
                return

        # Find an invalid way
        # Parallel scan: OK for small assoc (typically 2-4 ways)
        for i, way in enumerate(ways):
            if not way.valid:
                way.valid = True
                way.tag = tag
                way.target = target
                s._touch_lru(set_idx, i)
                return

        # Evict LRU way
        lru_way = s._find_lru(set_idx)
        ways[lru_way].valid = True
        ways[lru_way].tag = tag
        ways[lru_way].target = target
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
