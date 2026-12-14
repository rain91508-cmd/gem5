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
from .storage_manager_cl import StorageManager, StorageManagerCfg


def _ckpt_entry():
    """Factory for a default checkpoint entry."""
    return IPredChkptEntry()


@dataclass(frozen=True)
class SimpleIndirectPredictorCfg:
    num_entries: int = 256
    assoc: int = 4
    tag_bits: int = 12
    ghr_width: int = 20
    path_hist_width: int = 12
    inst_shift: int = 2
    num_threads: int = 1
    hist_depth: int = 64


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

    def construct(s, cfg: SimpleIndirectPredictorCfg = SimpleIndirectPredictorCfg()):
        s.cfg_num_entries = cfg.num_entries
        s.cfg_assoc = cfg.assoc
        s.cfg_tag_bits = cfg.tag_bits
        s.cfg_ghr_width = cfg.ghr_width
        s.cfg_path_hist_width = cfg.path_hist_width
        s.cfg_inst_shift = cfg.inst_shift
        s.cfg_num_threads = cfg.num_threads
        s.cfg_hist_depth = cfg.hist_depth

        # Derived parameters
        s.cfg_num_sets = s.cfg_num_entries // s.cfg_assoc
        if s.cfg_num_sets & (s.cfg_num_sets - 1) != 0:
            raise ValueError(
                f"num_sets ({s.cfg_num_sets}) must be a power of 2 for AND-mask indexing. "
                f"Adjust num_entries ({cfg.num_entries}) or assoc ({cfg.assoc})."
            )
        s.cfg_log2_num_sets = (
            (s.cfg_num_sets - 1).bit_length() if s.cfg_num_sets > 1 else 0
        )

        s._cfg_index_mask = s.cfg_num_sets - 1
        s._cfg_tag_mask = (1 << cfg.tag_bits) - 1
        s._cfg_ghr_mask = (1 << cfg.ghr_width) - 1
        s._cfg_path_hist_mask = (1 << cfg.path_hist_width) - 1
        s._cfg_path_mask = s.cfg_num_sets - 1  # mask for path history update

        # --- Internal state ---
        # Local helper for creating default target entries (avoids direct
        # external call in @update_ff — per R32 rule).
        def _make_target_entry():
            """Local helper for creating default target entries."""
            return IPredTargetEntry()

        # cl_check: const_func
        def _make_target_cache_initial():
            """Target cache initial value: all sets, all default entries."""
            return [
                [_make_target_entry() for _ in range(s.cfg_assoc)]
                for _ in range(s.cfg_num_sets)
            ]

        # Target cache: list of sets, each set is a list of ways (dicts)
        s._state_target_cache = _make_target_cache_initial()

        # LRU counters per set (valid permutation: 0, 1, ..., assoc-1 per set)
        # cl_check: const_func
        def _make_lru_initial():
            return [list(range(s.cfg_assoc))] * s.cfg_num_sets

        s._state_lru = _make_lru_initial()

        # Per-thread GHR and path history
        s._state_ghr = [0] * s.cfg_num_threads
        s._state_path_hist = [0] * s.cfg_num_threads
        s._next_ghr = [0] * s.cfg_num_threads
        s._next_path_hist = [0] * s.cfg_num_threads

        # Checkpoint SRAM
        s.ckpt_sram = StorageManager(  # cl_check: allow=R30
            StorageManagerCfg(
                depth=s.cfg_hist_depth,
                num_threads=s.cfg_num_threads,
                support_squash_at_idx=True,
                max_allocs_per_cycle=8,
                max_inserts_per_cycle=1,
                max_squashes_per_cycle=1,
                max_releases_per_cycle=1,
                max_pops_per_cycle=1,
                max_clears_per_cycle=1,
                max_resets_per_cycle=1,
                max_write_entries_per_cycle=1,
                enable_peek_port=False,
                max_peek_advances=1,
                pair_tag="",
            ),
            cfg_entry_factory=_ckpt_entry,
        )

        # CallerIfcCL forwarding ports for StorageManager methods (R26)
        s.ckpt_alloc = CallerIfcCL()
        s.ckpt_alloc //= s.ckpt_sram.alloc

        s.ckpt_get_by_index = CallerIfcCL()
        s.ckpt_get_by_index //= s.ckpt_sram.get_by_index

        s.ckpt_squash_to = CallerIfcCL()
        s.ckpt_squash_to //= s.ckpt_sram.squash_to

        s.ckpt_clear = CallerIfcCL()
        s.ckpt_clear //= s.ckpt_sram.clear

        s.ckpt_release_head = CallerIfcCL()
        s.ckpt_release_head //= s.ckpt_sram.release_head

        s.ckpt_depth = CallerIfcCL()
        s.ckpt_depth //= s.ckpt_sram.depth

        s.ckpt_head = CallerIfcCL()
        s.ckpt_head //= s.ckpt_sram.head

        s.ckpt_next_ptr = CallerIfcCL()
        s.ckpt_next_ptr //= s.ckpt_sram.next_ptr

        s.ckpt_is_empty = CallerIfcCL(Type=None)
        s.ckpt_is_empty //= s.ckpt_sram.is_empty

        # Single-slot pending buffers (one per callee method)
        # Each pending variable is written by exactly one method (R14a).
        # rdy guards check slot availability (R20).
        s._pending_spec_update = None
        s._pending_correct = None
        s._pending_squash_to = None
        s._pending_commit = None

        # Pending buffers for target cache installation and LRU touch
        # (R15: state mutations buffered for @update_ff)
        s._pending_target_install = (
            None  # (set_idx, way, tag, target, is_update) or None
        )
        s._pending_lru_touch = None  # (set_idx, way_idx) or None

        # ------------------------------------------------------------------
        # CalleeIfcCL methods (defined inside construct for proper CL discipline
        # and RTL convertibility — per R34 rule).
        # ------------------------------------------------------------------

        # Local helpers for constructing response/checkpoint dataclass
        # instances (avoids direct external calls inside CalleeIfcCL methods
        # — per R32 rule).
        def _make_lookup_resp(hit, target, bb_idx):
            return IPredLookupResp(
                iPred_lookup_hit=hit,
                iPred_lookup_target=target,
                iPred_lookup_bb_idx=bb_idx,
            )

        def _make_chkpt_entry(tid, ghr, path_hist):
            return IPredChkptEntry(
                valid=True, tid=tid, ghr=ghr, path_hist=path_hist
            )

        # Use CallerIfcCL interface per R26 rule

        def _lookup_req_method(req):
            """Combinational lookup: search target cache, allocate checkpoint."""
            if not req.iPred_lookup_req_valid:
                return _make_lookup_resp(False, 0, 0)

            tid = req.iPred_lookup_tid
            pc = req.iPred_lookup_pc
            set_idx = s._compute_index(pc, tid)
            tag = s._compute_tag(pc)

            # Search the set for a matching tag (indexed loop per R23 rule)
            hit = False
            target = 0
            for way_idx in range(s.cfg_assoc):
                way = s._state_target_cache[set_idx][way_idx]
                if way.valid and way.tag == tag:
                    hit = True
                    target = way.target
                    break

            # Allocate checkpoint saving current GHR and path_hist
            # Use CallerIfcCL interface per R26 rule
            chkpt_idx = s.ckpt_alloc(
                tid,
                _make_chkpt_entry(
                    tid, s._state_ghr[tid], s._state_path_hist[tid]
                ),
            )

            return _make_lookup_resp(hit, target, chkpt_idx)

        def _spec_update_req_method(req):
            """Buffer a speculative update request for @update_ff."""
            if req.iPred_spec_update_valid:
                s._pending_spec_update = req

        def _correct_req_method(req):
            """Buffer a correct request for @update_ff."""
            if req.iPred_correct_valid:
                s._pending_correct = req

        def _squash_to_req_method(req):
            """Buffer a bulk squash_to request for @update_ff.

            Spec reference: Frontend Block Spec Section 3.5.2.
            O(1) bulk squash — restores GHR+path_hist from checkpoint.
            """
            if req.iPred_squash_to_valid:
                s._pending_squash_to = req

        def _commit_req_method(req):
            """Buffer a commit request for @update_ff."""
            if req.iPred_commit_valid:
                s._pending_commit = req

        # --- Interfaces ---
        def _checkpoint_empty_req(tid: int) -> bool:
            return s.ckpt_is_empty(tid)

        s.checkpoint_empty_req = CalleeIfcCL(
            method=_checkpoint_empty_req,
            rdy=lambda: True,
            Type=None,
        )
        # fv-strict R26 (bpred_unit 1471): expose the checkpoint-list head as a
        # CalleeIfcCL so the parent reads it through an interface port instead
        # of calling s.ipred.ckpt_head(...) directly.
        s.checkpoint_head_req = CalleeIfcCL(
            method=lambda tid: s.ckpt_head(tid),
            rdy=lambda: True,
            Type=None,
        )
        s.lookup_req = CalleeIfcCL(
            method=_lookup_req_method,
            rdy=lambda: True,
            Type=IPredLookupReq,
        )
        s.spec_update_req = CalleeIfcCL(
            method=_spec_update_req_method,
            rdy=lambda: s._pending_spec_update is None,
            Type=IPredSpecUpdateReq,
        )
        s.correct_req = CalleeIfcCL(
            method=_correct_req_method,
            rdy=lambda: s._pending_correct is None,
            Type=IPredCorrectReq,
        )
        s.squash_to_req = CalleeIfcCL(
            method=_squash_to_req_method,
            rdy=lambda: s._pending_squash_to is None,
            Type=IPredSquashToReq,
        )
        s.commit_req = CalleeIfcCL(
            method=_commit_req_method,
            rdy=lambda: s._pending_commit is None,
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
            # Process each pending slot (one per request type)
            if s._pending_spec_update is not None:
                tid, new_ghr, new_path_hist = s._do_spec_update(
                    s._pending_spec_update
                )
                next_ghr = list(s._state_ghr)
                next_ghr[tid] = new_ghr
                s._next_ghr = next_ghr
                next_path_hist = list(s._state_path_hist)
                next_path_hist[tid] = new_path_hist
                s._next_path_hist = next_path_hist
                s._pending_spec_update = None
            if s._pending_correct is not None:
                tid, new_ghr, new_path_hist = s._do_correct(s._pending_correct)
                next_ghr = list(s._state_ghr)
                next_ghr[tid] = new_ghr
                s._next_ghr = next_ghr
                next_path_hist = list(s._state_path_hist)
                next_path_hist[tid] = new_path_hist
                s._next_path_hist = next_path_hist
                s._pending_correct = None
            if s._pending_squash_to is not None:
                result = s._do_squash_to(s._pending_squash_to)
                if result is not None:
                    tid, new_ghr, new_path_hist = result
                    next_ghr = list(s._state_ghr)
                    next_ghr[tid] = new_ghr
                    s._next_ghr = next_ghr
                    next_path_hist = list(s._state_path_hist)
                    next_path_hist[tid] = new_path_hist
                    s._next_path_hist = next_path_hist
                s._pending_squash_to = None
            if s._pending_commit is not None:
                s._do_commit(s._pending_commit)
                s._pending_commit = None

        s.up_ipred = up_ipred

        # Constraint: caller @update_once runs after callee methods that
        # buffer the pending_ requests, and after allocs that populate
        # checkpoint data read by _do_correct / _do_squash_to.
        s.add_constraints(
            M(s.spec_update_req) < U(up_ipred),
            M(s.correct_req) < U(up_ipred),
            M(s.squash_to_req) < U(up_ipred),
            M(s.commit_req) < U(up_ipred),
            M(s.ckpt_alloc) < U(up_ipred),
        )

        # ------------------------------------------------------------------
        # @update_ff — commit next_ variables to state_ on clock edge.
        # No interface calls, no complex processing.  Handles reset.
        # ------------------------------------------------------------------

        def _mru_update_lru(set_idx, way_idx):
            """MRU update helper for LRU permutation array.
            Copy-on-write: detach this set's list before mutation
            so sets remain independent despite shared initial reference."""
            s._state_lru[set_idx] = list(s._state_lru[set_idx])
            s._state_lru[set_idx][way_idx] = 0
            for i in range(s.cfg_assoc):
                if i != way_idx:
                    s._state_lru[set_idx][i] += 1

        s._mru_update_lru = _mru_update_lru

        @update_ff
        def up_ipred_ff():
            if s.reset:
                # Reset target cache (matching construct initial)
                s._state_target_cache = _make_target_cache_initial()
                # Reset LRU (matching construct initial)
                s._state_lru = _make_lru_initial()
                # Reset per-thread GHR and path history (whole-array matching construct initial)
                s._state_ghr = [0] * s.cfg_num_threads
                s._state_path_hist = [0] * s.cfg_num_threads
                s._next_ghr = [0] * s.cfg_num_threads
                s._next_path_hist = [0] * s.cfg_num_threads
                # Clear pending updates
                s._pending_spec_update = None
                s._pending_correct = None
                s._pending_squash_to = None
                s._pending_commit = None
                s._pending_target_install = None
                s._pending_lru_touch = None
            else:
                # Commit next_ values to state_
                for tid in range(s.cfg_num_threads):
                    s._state_ghr[tid] = s._next_ghr[tid]
                    s._state_path_hist[tid] = s._next_path_hist[tid]
                # Apply buffered target installation (R15: state mutation in @update_ff)
                if s._pending_target_install is not None:
                    set_idx, way, tag, target, is_update = (
                        s._pending_target_install
                    )
                    if is_update:
                        s._state_target_cache[set_idx][way].target = target
                    else:
                        s._state_target_cache[set_idx][way].valid = True
                        s._state_target_cache[set_idx][way].tag = tag
                        s._state_target_cache[set_idx][way].target = target
                    s._pending_target_install = None
                # Apply buffered LRU touch (R15: state mutation in @update_ff)
                if s._pending_lru_touch is not None:
                    set_idx, way_idx = s._pending_lru_touch
                    s._mru_update_lru(set_idx, way_idx)
                    s._pending_lru_touch = None

        s.up_ipred_ff = up_ipred_ff

        def _do_reset_ckpt_sram():
            s.ckpt_sram.reset_storage()

        s._do_reset_ckpt_sram = _do_reset_ckpt_sram

    def checkpoint_count(s, tid):
        """Return the number of checkpoint entries for thread tid (debug/trace only: O(N) walk)."""
        count = 0
        curr = s.ckpt_head(tid)
        for _ in range(s.ckpt_depth()):
            if curr == StorageManager.INVALID:
                break
            count += 1
            curr = s.ckpt_next_ptr(curr)
        return count

    # ------------------------------------------------------------------
    # Index / tag computation
    # ------------------------------------------------------------------

    def _compute_index(s, pc, tid):
        """index = ((pc >> inst_shift) ^ ghr ^ (path_hist & index_mask)) & index_mask"""
        shifted_pc = pc >> s.cfg_inst_shift
        return (
            shifted_pc
            ^ s._state_ghr[tid]
            ^ (s._state_path_hist[tid] & s._cfg_index_mask)
        ) & s._cfg_index_mask

    def _compute_tag(s, pc):
        """tag = (pc >> inst_shift) & tag_mask"""
        return (pc >> s.cfg_inst_shift) & s._cfg_tag_mask

    # ------------------------------------------------------------------
    # @update_ff implementations
    # ------------------------------------------------------------------

    def _do_spec_update(s, req):
        """Speculative GHR + path_hist update.

        ghr = (ghr << 1) | (1 if taken else 0), masked to ghr_width
        path_hist = (path_hist << log2_num_sets) | (target & path_mask),
                    masked to path_hist_width
        Returns (tid, new_ghr, new_path_hist).
        """
        tid = req.iPred_spec_update_tid
        taken = req.iPred_spec_update_taken
        target = req.iPred_spec_update_target

        new_ghr = (
            (s._state_ghr[tid] << 1) | (1 if taken else 0)
        ) & s._cfg_ghr_mask
        new_path_hist = (
            (s._state_path_hist[tid] << s.cfg_log2_num_sets)
            | (target & s._cfg_path_mask)
        ) & s._cfg_path_hist_mask
        return tid, new_ghr, new_path_hist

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
        ckpt = s.ckpt_get_by_index(hist_idx)
        ckpt_ghr = ckpt.ghr
        ckpt_path_hist = ckpt.path_hist

        # Step 2: Release checkpoint (keep entry, free younger ones)
        s.ckpt_squash_to(tid, hist_idx)

        # Step 3: Compute final GHR and path_hist from checkpoint values
        # (avoids multi-phase dependency: compute from ckpt values, not intermediate writes)
        if req.iPred_correct_taken:
            final_ghr = ((ckpt_ghr << 1) | 1) & s._cfg_ghr_mask
            final_path_hist = (
                (ckpt_path_hist << s.cfg_log2_num_sets)
                | (req.iPred_correct_target & s._cfg_path_mask)
            ) & s._cfg_path_hist_mask
        else:
            final_ghr = ckpt_ghr
            final_path_hist = ckpt_path_hist

        # Step 4: Install correct target
        pc = req.iPred_correct_pc
        set_idx = s._compute_index(pc, tid)
        tag = s._compute_tag(pc)

        s._install_target(set_idx, tag, req.iPred_correct_target)

        return tid, final_ghr, final_path_hist

    def _do_squash_to(s, req):
        """Bulk squash: restore GHR+path_hist from checkpoint, invalidate from bb_idx to tail.

        Spec reference: Frontend Block Spec Section 3.5.2.

        P3 INVALID-idx edge (plan-set 2026-08-21, user-grilled): bb_idx == -1
        means the hist anchor recorded INVALID — the checkpoint SM was EMPTY
        when the anchor was allocated. Any checkpoints present now are all
        younger than the anchor → truncate the WHOLE SM via clear(tid)
        (pending op, applied in the StorageManager @update_ff). NEVER a no-op.
        """
        tid = req.iPred_squash_to_tid
        bb_idx = req.iPred_squash_to_bb_idx
        if bb_idx < 0:
            # fv-strict R26: route the StorageManager clear through a
            # CallerIfcCL port.  Same-cycle buffering into the SM's
            # _pending_pc_* buffer is unchanged — no visibility shift.
            s.ckpt_clear(tid)
            return None
        if bb_idx >= s.ckpt_depth():
            return
        ckpt = s.ckpt_get_by_index(bb_idx)
        if ckpt.valid:
            s.ckpt_squash_to(tid, bb_idx)
            return tid, ckpt.ghr, ckpt.path_hist
        s.ckpt_squash_to(tid, bb_idx)
        return None

    def _do_commit(s, req):
        """Commit: release checkpoint (no state restoration needed)."""
        tid = req.iPred_commit_tid
        s.ckpt_release_head(tid)

    # ------------------------------------------------------------------
    # Target cache installation
    # ------------------------------------------------------------------

    def _install_target(s, set_idx, tag, target):
        """Buffer a target installation for @update_ff.

        Reads committed state to find the correct way, then buffers
        the operation as pending.  @update_ff applies the buffered
        install and LRU touch.
        """
        ways = s._state_target_cache[set_idx]

        # Check for a matching valid entry
        for i in range(s.cfg_assoc):
            way = ways[i]
            if way.valid and way.tag == tag:
                s._pending_target_install = (set_idx, i, tag, target, True)
                s._pending_lru_touch = (set_idx, i)
                return

        # Find an invalid way
        for i in range(s.cfg_assoc):
            way = ways[i]
            if not way.valid:
                s._pending_target_install = (set_idx, i, tag, target, False)
                s._pending_lru_touch = (set_idx, i)
                return

        # Evict LRU way
        lru_way = s._find_lru(set_idx)
        s._pending_target_install = (set_idx, lru_way, tag, target, False)
        s._pending_lru_touch = (set_idx, lru_way)

    def _touch_lru(s, set_idx, way_idx):
        """Mark a way as most recently used.

        Parallel scan: OK for small assoc (typically 2-4 ways).
        """
        s._state_lru[set_idx][way_idx] = 0
        for i in range(s.cfg_assoc):
            if i != way_idx:
                s._state_lru[set_idx][i] += 1

    def _find_lru(s, set_idx):
        """Find the least recently used way in a set.

        Parallel scan: OK for small assoc (typically 2-4 ways).
        """
        max_lru = -1
        lru_way = 0
        for i in range(s.cfg_assoc):
            if s._state_lru[set_idx][i] > max_lru:
                max_lru = s._state_lru[set_idx][i]
                lru_way = i
        return lru_way
