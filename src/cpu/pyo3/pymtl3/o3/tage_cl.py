"""TAGE conditional predictor — CL (cycle-level) implementation.

Spec reference: BPredUnit Block Spec Section 3.8.2

TAGE (TAgged GEometric history length) predictor:
- Base table: bimodal predictor (2-bit counters), indexed by PC
- Tagged tables: multiple tables with geometrically increasing history lengths
- Each tagged entry: tag, counter (2-3 bits), useful bits
- Lookup: find longest-matching tagged table hit; if none, use base table
- GHR and path history for indexing tagged tables

Checkpoint scheme (Frontend Block Spec):
- Uses the unified bb_idx / StorageManager linked-list checkpoint scheme
  for speculative history management.
- O(1) bulk squash_to per Frontend Block Spec Section 3.5.2.
- bb_idx is used for BPU-internal tracking (squash, checkpoint access).
"""

from dataclasses import dataclass

from pymtl3 import *


@dataclass
class TAGETaggedEntry:
    """Tagged table entry for TAGE predictor."""
    tag: int = 0
    counter: int = 0
    useful: int = 0


@dataclass
class TAGEChkptEntry:
    """Checkpoint entry for TAGE predictor."""
    valid: bool = False
    tid: int = 0
    ghr: int = 0
    path_hist: int = 0

from .interfaces.bpu_cpred_ifc import (
    CPredLookupReq,
    CPredLookupResp,
    CPredSquashToReq,
    CPredTrainReq,
    CPredUpdateHistReq,
)
from .storage_manager_cl import StorageManager


class TAGECL(Component):
    """TAGE conditional predictor.

    Parameters
    ----------
    num_tables : int
        Number of tagged tables (excluding base table).
    max_hist : int
        Maximum history length (for the longest tagged table).
    base_size : int
        Number of entries in the base (bimodal) table.  Must be a power of 2.
    tagged_size : int
        Number of entries per tagged table.  Must be a power of 2.
    tag_bits : int
        Width of the tag field in tagged entries.
    useful_bits : int
        Width of the useful counter (typically 2 bits).
    inst_shift : int
        Log2 of instruction size (PC >> inst_shift before indexing).
    num_threads : int
        Number of hardware threads.
    hist_depth : int
        Depth of the checkpoint SRAM.
    speculative_hist_update : bool
        Whether to speculatively update GHR on update_hist.

    Interface Contract
    ------------------
    - lookup_req: combinational; rdy deasserted when checkpoint SRAM
      is full (cannot allocate a new checkpoint).
    - update_hist_req / train_req / squash_to_req: buffered and applied
      at the next clock edge via the @update_ff block;
      always ready.
    - Every lookup allocation must be paired with exactly one train
      (commit or squash) to release the checkpoint.
    - sim_reset(): set s.reset=True, call @update_ff, set s.reset=False
      to reset all predictor state.
    - sim_tick(): call @update_ff to advance one cycle (process pending
      update_hist / train / squash_to operations).

    State Invariants
    ----------------
    - base_table[i] ∈ [0, 3]  (2-bit saturating counters)
    - tagged_tables[t][i].counter ∈ [0, 3]
    - tagged_tables[t][i].useful ∈ [0, 2^useful_bits - 1]
    - ghr[tid] ∈ [0, 2^max_hist - 1]
    - path_hist[tid] ∈ [0, 2^max_hist - 1]
    - _chkpt entries are managed per-thread via StorageManager
      (release_head for commit, squash_to for corrective squash)
    """

    def construct(
        s,
        num_tables=4,
        max_hist=64,
        base_size=1024,
        tagged_size=512,
        tag_bits=8,
        useful_bits=2,
        inst_shift=2,
        num_threads=1,
        hist_depth=64,
        speculative_hist_update=True,
        max_pending_updates=None,
    ):
        s.num_tables = num_tables
        s.max_hist = max_hist
        s.base_size = base_size
        s.tagged_size = tagged_size
        s.tag_bits = tag_bits
        s.useful_bits = useful_bits
        s.inst_shift = inst_shift

        if max_pending_updates is None:
            max_pending_updates = hist_depth + 4
        s.num_threads = num_threads
        s.hist_depth = hist_depth
        s.speculative_hist_update = speculative_hist_update

        if base_size & (base_size - 1) != 0:
            raise ValueError(
                f"base_size must be a power of 2, got {base_size}"
            )
        if tagged_size & (tagged_size - 1) != 0:
            raise ValueError(
                f"tagged_size must be a power of 2, got {tagged_size}"
            )

        # Compute geometric history lengths for tagged tables
        # Table i has history length: min_hist * (max_hist/min_hist)^(i/(num_tables-1))
        # Simplified: linearly interpolate in log-space, or just use
        # hist_len[i] = int(max_hist ** ((i + 1) / num_tables))
        s._hist_lengths = []  # constant: never modified after construct
        for i in range(num_tables):
            s._hist_lengths.append(int(max_hist ** ((i + 1) / num_tables)))

        # GHR width = max_hist
        s._ghr_width = max_hist  # constant: never modified after construct
        s._ghr_mask = (
            1 << max_hist
        ) - 1  # constant: never modified after construct

        # Path history width
        s._path_hist_width = (
            max_hist  # constant: never modified after construct
        )
        s._path_hist_mask = (
            1 << max_hist
        ) - 1  # constant: never modified after construct

        # --- Internal state ---
        # Base table: 2-bit saturating counters
        s.base_table = [0] * base_size

        # Tagged tables: each entry has {tag, counter, useful}
        s.tagged_tables = []
        for _ in range(num_tables):
            table = [TAGETaggedEntry() for _ in range(tagged_size)]
            s.tagged_tables.append(table)

        # GHR and path history per thread
        s.ghr = [0] * num_threads
        s.path_hist = [0] * num_threads

        # Checkpoint SRAM: each entry stores GHR and path_hist snapshot
        s.chkpt = StorageManager(
            depth=hist_depth,
            num_threads=num_threads,
            entry_factory=lambda: TAGEChkptEntry(),
            max_allocs_per_cycle=8,
        )

        # --- Buffered operations for @update_once (fixed-size arrays) ---
        s._pu_type = [""] * max_pending_updates
        s._pu_req = [None] * max_pending_updates
        s._pu_count = 0

        # --- Next-state wires (written by @update_once, committed by @update_ff) ---
        s._next_base_table = [0] * base_size
        s._next_tagged_tables = []
        for _ in range(num_tables):
            s._next_tagged_tables.append([TAGETaggedEntry() for _ in range(tagged_size)])
        s._next_ghr = [0] * num_threads
        s._next_path_hist = [0] * num_threads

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
            for i in range(s.base_size):
                s._next_base_table[i] = s.base_table[i]
            for t in range(s.num_tables):
                for i in range(s.tagged_size):
                    s._next_tagged_tables[t][i] = s.tagged_tables[t][i]
            for tid in range(s.num_threads):
                s._next_ghr[tid] = s.ghr[tid]
                s._next_path_hist[tid] = s.path_hist[tid]

            # 2. Process all pending operations
            for i in range(s._pu_count):
                op_type = s._pu_type[i]
                req = s._pu_req[i]
                if op_type == "update_hist":
                    s._do_update_hist(req)
                elif op_type == "train":
                    s._do_train(req)
                elif op_type == "squash_to":
                    s._do_squash_to(req)
            s._pu_count = 0

        s.up_process = up_process

        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_tage():
            """Commit _next_* to state, or reset.

            Layer 5: no interface calls, no complex logic.
            """
            if s.reset:
                for i in range(s.base_size):
                    s.base_table[i] = 0
                for t in range(s.num_tables):
                    for i in range(s.tagged_size):
                        s.tagged_tables[t][i] = TAGETaggedEntry()
                for tid in range(s.num_threads):
                    s.ghr[tid] = 0
                    s.path_hist[tid] = 0
                s._pu_count = 0
                return

            # Commit _next_* → state_*
            for i in range(s.base_size):
                s.base_table[i] = s._next_base_table[i]
            for t in range(s.num_tables):
                for i in range(s.tagged_size):
                    s.tagged_tables[t][i] = s._next_tagged_tables[t][i]
            for tid in range(s.num_threads):
                s.ghr[tid] = s._next_ghr[tid]
                s.path_hist[tid] = s._next_path_hist[tid]
            # NOTE: Layer 5 (@update_ff) MUST NOT clear _pu_count here.
            # Layer 4 (@update_once) already handles clearing _pu_count
            # after processing.  Clearing here would destroy pending
            # operations set by CalleeIfcCL methods between ticks, since
            # @update_ff runs BEFORE @update_once in the CL schedule.

        s.up_tage = up_tage

        def _do_reset_chkpt():
            s.chkpt.reset_storage()

        s._do_reset_chkpt = _do_reset_chkpt

    # ------------------------------------------------------------------
    # Index and tag computation
    # ------------------------------------------------------------------

    def _compute_base_index(s, pc):
        """Base table index: (pc >> inst_shift) % base_size"""
        return (pc >> s.inst_shift) % s.base_size

    def _compute_tagged_index(s, pc, tid, table_idx):
        """Tagged table index: (pc >> inst_shift) ^ folded_history) % tagged_size"""
        shifted_pc = pc >> s.inst_shift
        hist_len = s._hist_lengths[table_idx]
        # Fold GHR to tagged_size bits by XOR-ing chunks
        folded = s._fold_history(s.ghr[tid], hist_len, s.tagged_size)
        return (shifted_pc ^ folded) % s.tagged_size

    def _compute_tag(s, pc):
        """Tag: (pc >> inst_shift) & tag_mask"""
        return (pc >> s.inst_shift) & ((1 << s.tag_bits) - 1)

    def _fold_history(s, hist, hist_len, table_size):
        """Fold history to table_size bits by XOR-ing chunks.

        Bounded iteration: chunk_bits >= 1 and hist_len <= max_hist,
        so at most max_hist iterations.  Uses a for-loop with early
        break instead of while for RTL convertibility.
        """
        chunk_bits = (
            max(1, table_size.bit_length() - 1) if table_size > 1 else 1
        )
        mask = table_size - 1
        result = 0
        remaining = hist & ((1 << hist_len) - 1)
        # Parallel scan: OK for small N (max_hist typically <= 64)
        for _ in range(s.max_hist):
            if remaining == 0:
                break
            result ^= remaining & mask
            remaining >>= chunk_bits
        return result & mask

    # ------------------------------------------------------------------
    # Combinational operations
    # ------------------------------------------------------------------

    def _lookup_req_method(s, req):
        """Combinational lookup: find longest-matching tagged table hit; use base if none."""
        if not req.cPred_lookup_req_valid:
            return CPredLookupResp(
                cPred_lookup_taken=False,
                cPred_lookup_bb_idx=-1,
            )

        tid = req.cPred_lookup_tid
        pc = req.cPred_lookup_pc

        # Search tagged tables from longest history to shortest
        provider_table = -1
        provider_idx = -1
        for t in range(s.num_tables - 1, -1, -1):
            idx = s._compute_tagged_index(pc, tid, t)
            entry = s.tagged_tables[t][idx]
            if entry.tag == s._compute_tag(pc):
                provider_table = t
                provider_idx = idx
                break

        if provider_table >= 0:
            # Tagged hit: use the tagged table's counter
            taken = (
                s.tagged_tables[provider_table][provider_idx].counter >= 2
            )
        else:
            # No tagged hit: use base table
            base_idx = s._compute_base_index(pc)
            taken = s.base_table[base_idx] >= 2

        # Allocate checkpoint saving current GHR and path_hist
        chkpt_idx = s.chkpt.alloc(
            tid,
            TAGEChkptEntry(valid=True, tid=tid, ghr=s.ghr[tid], path_hist=s.path_hist[tid]),
        )

        return CPredLookupResp(
            cPred_lookup_taken=taken,
            cPred_lookup_bb_idx=chkpt_idx,
        )

    # ------------------------------------------------------------------
    # Deferred operations (buffered for @update_ff)
    # ------------------------------------------------------------------

    def _update_hist_req_method(s, req):
        """Buffer a speculative GHR/path_hist update for @update_ff."""
        # Note: cPred_update_hist_bb_idx, target, uncond unused by TAGE update_hist
        if req.cPred_update_hist_valid:
            assert s._pu_count < len(s._pu_type), (
                f"TAGECL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            s._pu_type[s._pu_count] = "update_hist"
            s._pu_req[s._pu_count] = req
            s._pu_count += 1

    def _train_req_method(s, req):
        """Buffer a training request for @update_ff."""
        if req.cPred_train_valid:
            assert s._pu_count < len(s._pu_type), (
                f"TAGECL: pending update buffer full "
                f"(max={len(s._pu_type)})"
            )
            s._pu_type[s._pu_count] = "train"
            s._pu_req[s._pu_count] = req
            s._pu_count += 1

    def _squash_to_req_method(s, req):
        """Buffer a bulk squash_to request for @update_ff.

        Spec reference: Frontend Block Spec Section 3.5.2.
        O(1) bulk squash — restores GHR and path_hist from checkpoint,
        invalidates from bb_idx to tail.
        """
        if req.cPred_squash_to_valid:
            assert s._pu_count < len(s._pu_type), (
                f"TAGECL: pending update buffer full "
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

    def _do_update_hist(s, req):
        """Speculative GHR and path history update (writes to _next_*)."""
        tid = req.cPred_update_hist_tid
        taken = req.cPred_update_hist_taken
        pc = req.cPred_update_hist_pc

        s._next_ghr[tid] = ((s._next_ghr[tid] << 1) | (1 if taken else 0)) & s._ghr_mask
        pc_bit = (pc >> s.inst_shift) & 1
        s._next_path_hist[tid] = (
            (s._next_path_hist[tid] << 1) | pc_bit
        ) & s._path_hist_mask

    def _do_train(s, req):
        """Train base and tagged tables, consume checkpoint (writes to _next_*)."""
        tid = req.cPred_train_tid
        pc = req.cPred_train_pc
        taken = req.cPred_train_taken
        bb_idx = req.cPred_train_bb_idx

        if req.cPred_train_squashed:
            # Restore GHR and path_hist from checkpoint
            if bb_idx >= 0 and bb_idx < s.chkpt.depth():
                entry = s.chkpt.get_by_index(bb_idx)
                if entry.valid:
                    s._next_ghr[tid] = entry.ghr
                    s._next_path_hist[tid] = entry.path_hist
                s.chkpt.squash_to(tid, bb_idx)
            # Replay correct direction if speculative
            if s.speculative_hist_update:
                s._next_ghr[tid] = (
                    (s._next_ghr[tid] << 1) | (1 if taken else 0)
                ) & s._ghr_mask
                pc_bit = (pc >> s.inst_shift) & 1
                s._next_path_hist[tid] = (
                    (s._next_path_hist[tid] << 1) | pc_bit
                ) & s._path_hist_mask
        else:
            # Train base table
            base_idx = s._compute_base_index(pc)
            counter = s._next_base_table[base_idx]
            if taken:
                s._next_base_table[base_idx] = min(counter + 1, 3)
            else:
                s._next_base_table[base_idx] = max(counter - 1, 0)

            # Train tagged tables
            for t in range(s.num_tables):
                idx = s._compute_tagged_index(pc, tid, t)
                entry = s._next_tagged_tables[t][idx]
                if entry.tag == s._compute_tag(pc):
                    ctr = entry.counter
                    if taken:
                        entry.counter = min(ctr + 1, 3)
                    else:
                        entry.counter = max(ctr - 1, 0)
                    max_useful = (1 << s.useful_bits) - 1
                    if (ctr >= 2) == taken:
                        entry.useful = min(entry.useful + 1, max_useful)
                    else:
                        entry.useful = max(entry.useful - 1, 0)

            s.chkpt.release_head(tid)

    def _do_squash_to(s, req):
        """Bulk squash: restore GHR and path_hist from checkpoint (writes to _next_*)."""
        tid = req.cPred_squash_to_tid
        bb_idx = req.cPred_squash_to_bb_idx
        if bb_idx < 0 or bb_idx >= s.chkpt.depth():
            return
        entry = s.chkpt.get_by_index(bb_idx)
        if entry.valid:
            s._next_ghr[tid] = entry.ghr
            s._next_path_hist[tid] = entry.path_hist
        s.chkpt.squash_to(tid, bb_idx)
