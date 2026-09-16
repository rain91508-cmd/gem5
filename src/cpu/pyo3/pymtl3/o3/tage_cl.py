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
from enum import Enum

from pymtl3 import *


class PendingOpType(Enum):
    """Pending operation types for TAGE predictor updates."""

    UPDATE_HIST = "update_hist"
    TRAIN = "train"
    SQUASH_TO = "squash_to"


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
        cfg_num_tables=4,
        cfg_max_hist=64,
        cfg_base_size=1024,
        cfg_tagged_size=512,
        cfg_tag_bits=8,
        cfg_useful_bits=2,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_hist_depth=64,
        cfg_speculative_hist_update=True,
        cfg_max_pending_updates=None,
    ):
        s.cfg_num_tables = cfg_num_tables
        s.cfg_max_hist = cfg_max_hist
        s.cfg_base_size = cfg_base_size
        s.cfg_tagged_size = cfg_tagged_size
        s.cfg_tag_bits = cfg_tag_bits
        s.cfg_useful_bits = cfg_useful_bits
        s.cfg_inst_shift = cfg_inst_shift

        if cfg_max_pending_updates is None:
            cfg_max_pending_updates = cfg_hist_depth + 4
        s.cfg_num_threads = cfg_num_threads
        s.cfg_hist_depth = cfg_hist_depth
        s.cfg_speculative_hist_update = cfg_speculative_hist_update

        if cfg_base_size & (cfg_base_size - 1) != 0:
            raise ValueError(
                f"cfg_base_size must be a power of 2, got {cfg_base_size}"
            )
        if cfg_tagged_size & (cfg_tagged_size - 1) != 0:
            raise ValueError(
                f"cfg_tagged_size must be a power of 2, got {cfg_tagged_size}"
            )

        # Compute geometric history lengths for tagged tables
        # Table i has history length: min_hist * (max_hist/min_hist)^(i/(num_tables-1))
        # Simplified: linearly interpolate in log-space, or just use
        # hist_len[i] = int(max_hist ** ((i + 1) / num_tables))
        s.cfg_hist_lengths = []  # constant: never modified after construct
        for i in range(cfg_num_tables):
            s.cfg_hist_lengths.append(
                int(cfg_max_hist ** ((i + 1) / cfg_num_tables))
            )

        # GHR width = max_hist
        s.cfg_ghr_width = (
            cfg_max_hist  # constant: never modified after construct
        )
        s.cfg_ghr_mask = (
            1 << cfg_max_hist
        ) - 1  # constant: never modified after construct

        # Path history width
        s.cfg_path_hist_width = (
            cfg_max_hist  # constant: never modified after construct
        )
        s.cfg_path_hist_mask = (
            1 << cfg_max_hist
        ) - 1  # constant: never modified after construct

        # --- Internal state ---
        # Base table: 2-bit saturating counters
        s._state_base_table = [0] * s.cfg_base_size

        # Default tagged entry (class constant for R_FV12)
        s.DEFAULT_TAGGED_ENTRY = TAGETaggedEntry()

        # Tagged tables: each entry has {tag, counter, useful}
        s._state_tagged_tables = [s.DEFAULT_TAGGED_ENTRY] * (
            s.cfg_num_tables * s.cfg_tagged_size
        )

        # GHR and path history per thread
        s._state_ghr = [0] * s.cfg_num_threads
        s._state_path_hist = [0] * s.cfg_num_threads

        # Checkpoint SRAM: each entry stores GHR and path_hist snapshot
        s.chkpt = StorageManager(  # cl_check: allow=R30
            cfg_depth=s.cfg_hist_depth,
            cfg_num_threads=s.cfg_num_threads,
            cfg_entry_factory=lambda: TAGEChkptEntry(),
            cfg_max_allocs_per_cycle=8,
        )

        # --- Buffered operations for @update_once (fixed-size arrays) ---
        # Separate pending buffers for each operation type (R14a: single writer)
        s._pending_update_hist_valid = False
        s._pending_update_hist_req = None

        s._pending_train_valid = False
        s._pending_train_req = None

        s._pending_squash_to_valid = False
        s._pending_squash_to_req = None

        # --- Next-state wires (written by @update_once, committed by @update_ff) ---
        s._next_base_table = [0] * s.cfg_base_size
        s._next_tagged_tables = [s.DEFAULT_TAGGED_ENTRY] * (
            s.cfg_num_tables * s.cfg_tagged_size
        )
        s._next_ghr = [0] * s.cfg_num_threads
        s._next_path_hist = [0] * s.cfg_num_threads

        # ------------------------------------------------------------------
        # Local helper functions (avoid external calls in methods)
        # ------------------------------------------------------------------

        def _make_lookup_resp(taken, bb_idx):
            return CPredLookupResp(
                cPred_lookup_taken=taken,
                cPred_lookup_bb_idx=bb_idx,
            )

        def _make_chkpt_entry(tid, ghr, path_hist):
            return TAGEChkptEntry(
                valid=True, tid=tid, ghr=ghr, path_hist=path_hist
            )

        # --- Forwarding ports to StorageManager via //= connections ---
        s.chkpt_alloc = CallerIfcCL()
        s.chkpt_alloc //= s.chkpt.alloc

        s.chkpt_get_by_index = CallerIfcCL()
        s.chkpt_get_by_index //= s.chkpt.get_by_index

        s.chkpt_squash_to = CallerIfcCL()
        s.chkpt_squash_to //= s.chkpt.squash_to

        s.chkpt_clear = CallerIfcCL()
        s.chkpt_clear //= s.chkpt.clear

        s.chkpt_release_head = CallerIfcCL()
        s.chkpt_release_head //= s.chkpt.release_head

        s.chkpt_depth = CallerIfcCL()
        s.chkpt_depth //= s.chkpt.depth

        s.chkpt_head = CallerIfcCL()
        s.chkpt_head //= s.chkpt.head

        s.chkpt_next_ptr = CallerIfcCL()
        s.chkpt_next_ptr //= s.chkpt.next_ptr

        s.chkpt_is_empty = CallerIfcCL(Type=None)
        s.chkpt_is_empty //= s.chkpt.is_empty

        # ------------------------------------------------------------------
        # CalleeIfcCL methods (defined inside construct for CL discipline)
        # ------------------------------------------------------------------

        def _lookup_req_method(req):
            """Combinational lookup: find longest-matching tagged table hit; use base if none."""
            if not req.cPred_lookup_req_valid:
                return _make_lookup_resp(False, -1)

            tid = req.cPred_lookup_tid
            pc = req.cPred_lookup_pc

            # Search tagged tables from longest history to shortest
            provider_table = -1
            provider_idx = -1
            for t in range(s.cfg_num_tables - 1, -1, -1):
                idx = s._compute_tagged_index(pc, tid, t)
                entry = s._state_tagged_tables[t * s.cfg_tagged_size + idx]
                if entry.tag == s._compute_tag(pc):
                    provider_table = t
                    provider_idx = idx
                    break

            if provider_table >= 0:
                # Tagged hit: use the tagged table's counter
                taken = (
                    s._state_tagged_tables[
                        provider_table * s.cfg_tagged_size + provider_idx
                    ].counter
                    >= 2
                )
            else:
                # No tagged hit: use base table
                base_idx = s._compute_base_index(pc)
                taken = s._state_base_table[base_idx] >= 2

            # Allocate checkpoint saving current GHR and path_hist
            chkpt_idx = s.chkpt_alloc(
                tid,
                _make_chkpt_entry(
                    tid, s._state_ghr[tid], s._state_path_hist[tid]
                ),
            )

            return _make_lookup_resp(taken, chkpt_idx)

        def _update_hist_req_method(req):
            """Buffer a speculative GHR/path_hist update for @update_once."""
            if req.cPred_update_hist_valid:
                s._pending_update_hist_valid = True
                s._pending_update_hist_req = req

        def _train_req_method(req):
            """Buffer a training request for @update_once."""
            if req.cPred_train_valid:
                s._pending_train_valid = True
                s._pending_train_req = req

        def _squash_to_req_method(req):
            """Buffer a bulk squash_to request for @update_once."""
            if req.cPred_squash_to_valid:
                s._pending_squash_to_valid = True
                s._pending_squash_to_req = req

        # --- Interfaces ---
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
            rdy=lambda: not s._pending_update_hist_valid
            and s._pending_update_hist_req is None,
            Type=CPredUpdateHistReq,
        )
        s.train_req = CalleeIfcCL(
            method=_train_req_method,
            rdy=lambda: not s._pending_train_valid
            and s._pending_train_req is None,
            Type=CPredTrainReq,
        )
        s.squash_to_req = CalleeIfcCL(
            method=_squash_to_req_method,
            rdy=lambda: not s._pending_squash_to_valid
            and s._pending_squash_to_req is None,
            Type=CPredSquashToReq,
        )

        # ------------------------------------------------------------------
        # @update_once — dispatch logic (Layer 4)
        # ------------------------------------------------------------------

        @update_once
        def up_process():
            """Dispatch pending operations (Layer 4)."""
            # 1. Initialise _next_* from committed state
            for i in range(s.cfg_base_size):
                s._next_base_table[i] = s._state_base_table[i]
            for t in range(s.cfg_num_tables):
                for i in range(s.cfg_tagged_size):
                    s._next_tagged_tables[t * s.cfg_tagged_size + i] = (
                        s._state_tagged_tables[t * s.cfg_tagged_size + i]
                    )
            for tid in range(s.cfg_num_threads):
                s._next_ghr[tid] = s._state_ghr[tid]
                s._next_path_hist[tid] = s._state_path_hist[tid]

            # 2. Process pending update_hist operation
            if s._pending_update_hist_valid:
                s._do_update_hist(s._pending_update_hist_req)
                s._pending_update_hist_valid = False

            # 3. Process pending train operation
            if s._pending_train_valid:
                s._do_train(s._pending_train_req)
                s._pending_train_valid = False

            # 4. Process pending squash_to operation
            if s._pending_squash_to_valid:
                s._do_squash_to(s._pending_squash_to_req)
                s._pending_squash_to_valid = False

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
        def up_tage():
            """Commit _next_* to state, or reset.

            Layer 5: no interface calls, no complex logic.
            """
            if s.reset:
                s._state_base_table = [0] * s.cfg_base_size
                s._state_tagged_tables = [s.DEFAULT_TAGGED_ENTRY] * (
                    s.cfg_num_tables * s.cfg_tagged_size
                )
                s._state_ghr = [0] * s.cfg_num_threads
                s._state_path_hist = [0] * s.cfg_num_threads
                # Reset pending flags and requests
                s._pending_update_hist_valid = False
                s._pending_train_valid = False
                s._pending_squash_to_valid = False
                s._pending_update_hist_req = None
                s._pending_train_req = None
                s._pending_squash_to_req = None
                # Reset next-state wires
                s._next_base_table = [0] * s.cfg_base_size
                s._next_tagged_tables = [s.DEFAULT_TAGGED_ENTRY] * (
                    s.cfg_num_tables * s.cfg_tagged_size
                )
                s._next_ghr = [0] * s.cfg_num_threads
                s._next_path_hist = [0] * s.cfg_num_threads
                return

            # Commit _next_* → state_*
            for i in range(s.cfg_base_size):
                s._state_base_table[i] = s._next_base_table[i]
            for t in range(s.cfg_num_tables):
                for i in range(s.cfg_tagged_size):
                    s._state_tagged_tables[t * s.cfg_tagged_size + i] = (
                        s._next_tagged_tables[t * s.cfg_tagged_size + i]
                    )
            for tid in range(s.cfg_num_threads):
                s._state_ghr[tid] = s._next_ghr[tid]
                s._state_path_hist[tid] = s._next_path_hist[tid]

        s.up_tage = up_tage

        def _do_reset_chkpt():
            s.chkpt.reset_storage()

        s._do_reset_chkpt = _do_reset_chkpt

        # ------------------------------------------------------------------
        # Internal helpers (used by @update_ff for reset)
        # ------------------------------------------------------------------

        def _make_tagged_entry():
            """Factory function for TAGETaggedEntry (avoids direct call in @update_ff)."""
            return TAGETaggedEntry()

        s._make_tagged_entry = _make_tagged_entry

    # ------------------------------------------------------------------
    # Index and tag computation
    # ------------------------------------------------------------------

    def _compute_base_index(s, pc):
        """Base table index: (pc >> cfg_inst_shift) % cfg_base_size"""
        return (pc >> s.cfg_inst_shift) % s.cfg_base_size

    def _compute_tagged_index(s, pc, tid, table_idx):
        """Tagged table index: (pc >> cfg_inst_shift) ^ folded_history) % cfg_tagged_size"""
        shifted_pc = pc >> s.cfg_inst_shift
        hist_len = s.cfg_hist_lengths[table_idx]
        # Fold GHR to cfg_tagged_size bits by XOR-ing chunks
        folded = s._fold_history(
            s._state_ghr[tid], hist_len, s.cfg_tagged_size
        )
        return (shifted_pc ^ folded) % s.cfg_tagged_size

    def _compute_tag(s, pc):
        """Tag: (pc >> cfg_inst_shift) & tag_mask"""
        return (pc >> s.cfg_inst_shift) & ((1 << s.cfg_tag_bits) - 1)

    def _fold_history(s, hist, hist_len, table_size):
        """Fold history to table_size bits by XOR-ing chunks.

        Bounded iteration: chunk_bits >= 1 and hist_len <= cfg_max_hist,
        so at most cfg_max_hist iterations.  Uses a for-loop with early
        break instead of while for RTL convertibility.
        """
        chunk_bits = (
            max(1, table_size.bit_length() - 1) if table_size > 1 else 1
        )
        mask = table_size - 1
        result = 0
        remaining = hist & ((1 << hist_len) - 1)
        # Parallel scan: OK for small N (cfg_max_hist typically <= 64)
        for _ in range(s.cfg_max_hist):
            if remaining == 0:
                break
            result ^= remaining & mask
            remaining >>= chunk_bits
        return result & mask

    # ------------------------------------------------------------------
    # @update_once implementations (write to _next_*)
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

    def _do_update_hist(s, req):
        """Speculative GHR and path history update (writes to _next_*)."""
        tid = req.cPred_update_hist_tid
        taken = req.cPred_update_hist_taken
        pc = req.cPred_update_hist_pc

        s._next_ghr[tid] = (
            (s._next_ghr[tid] << 1) | (1 if taken else 0)
        ) & s.cfg_ghr_mask
        pc_bit = (pc >> s.cfg_inst_shift) & 1
        s._next_path_hist[tid] = (
            (s._next_path_hist[tid] << 1) | pc_bit
        ) & s.cfg_path_hist_mask

    def _do_train(s, req):
        """Train base and tagged tables, consume checkpoint (writes to _next_*)."""
        tid = req.cPred_train_tid
        pc = req.cPred_train_pc
        taken = req.cPred_train_taken
        bb_idx = req.cPred_train_bb_idx

        if req.cPred_train_squashed:
            # Restore GHR and path_hist from checkpoint
            if bb_idx >= 0 and bb_idx < s.chkpt_depth():
                entry = s.chkpt_get_by_index(bb_idx)
                if entry.valid:
                    s._next_ghr[tid] = entry.ghr
                    s._next_path_hist[tid] = entry.path_hist
                s.chkpt_squash_to(tid, bb_idx)
            # Replay correct direction if speculative
            if s.cfg_speculative_hist_update:
                s._next_ghr[tid] = (
                    (s._next_ghr[tid] << 1) | (1 if taken else 0)
                ) & s.cfg_ghr_mask
                pc_bit = (pc >> s.cfg_inst_shift) & 1
                s._next_path_hist[tid] = (
                    (s._next_path_hist[tid] << 1) | pc_bit
                ) & s.cfg_path_hist_mask
        else:
            # Train base table
            base_idx = s._compute_base_index(pc)
            counter = s._next_base_table[base_idx]
            if taken:
                s._next_base_table[base_idx] = min(counter + 1, 3)
            else:
                s._next_base_table[base_idx] = max(counter - 1, 0)

            # Train tagged tables
            for t in range(s.cfg_num_tables):
                idx = s._compute_tagged_index(pc, tid, t)
                entry = s._next_tagged_tables[t * s.cfg_tagged_size + idx]
                if entry.tag == s._compute_tag(pc):
                    ctr = entry.counter
                    if taken:
                        entry.counter = min(ctr + 1, 3)
                    else:
                        entry.counter = max(ctr - 1, 0)
                    max_useful = (1 << s.cfg_useful_bits) - 1
                    if (ctr >= 2) == taken:
                        entry.useful = min(entry.useful + 1, max_useful)
                    else:
                        entry.useful = max(entry.useful - 1, 0)

            s.chkpt_release_head(tid)

    def _do_squash_to(s, req):
        """Bulk squash: restore GHR and path_hist from checkpoint (writes to _next_*).

        P3 INVALID-idx edge (plan-set 2026-08-21, user-grilled): bb_idx == -1
        means the hist anchor recorded INVALID — the checkpoint SM was EMPTY
        when the anchor was allocated. Any checkpoints present now are all
        younger than the anchor → truncate the WHOLE SM via clear(tid)
        (pending op, applied in the StorageManager @update_ff). NEVER a no-op.
        """
        tid = req.cPred_squash_to_tid
        bb_idx = req.cPred_squash_to_bb_idx
        if bb_idx < 0:
            # fv-strict R26: route the StorageManager clear through a
            # CallerIfcCL port.  Same-cycle buffering into the SM's
            # _pending_pc_* buffer is unchanged — no visibility shift.
            s.chkpt_clear(tid)
            return
        if bb_idx >= s.chkpt_depth():
            return
        entry = s.chkpt_get_by_index(bb_idx)
        if entry.valid:
            s._next_ghr[tid] = entry.ghr
            s._next_path_hist[tid] = entry.path_hist
        s.chkpt_squash_to(tid, bb_idx)
