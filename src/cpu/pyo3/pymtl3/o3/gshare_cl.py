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
from enum import (
    Enum,
    auto,
)

from pymtl3 import *


@dataclass
class GshareChkptEntry:
    """Checkpoint entry for gshare predictor (GHR snapshot)."""

    valid: bool = False
    tid: int = 0
    ghr: int = 0


class PendingOpType(Enum):
    """Enum for pending operation types in the gshare predictor buffer."""

    UPDATE_HIST = auto()
    TRAIN = auto()
    SQUASH_TO = auto()


class VandPairTag(Enum):
    """fv-strict R33: VAND-PAIR call-log tags as an Enum instead of bare string
    literals.  `.value` is passed to StorageManager so the diag call-log content
    is byte-identical to the previous "chkpt"/"hist" strings.  HIST is consumed
    by bpred_unit_cl.py (its hist_buf SM), CHKPT by this file."""

    CHKPT = "chkpt"
    HIST = "hist"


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
    cfg_ghr_width : int
        Width of the Global History Register in bits.
    cfg_num_counters : int
        Number of 2-bit saturating counters.
    cfg_inst_shift : int
        Log2 of instruction size (PC >> cfg_inst_shift before XOR with GHR).
    cfg_num_threads : int
        Number of hardware threads.
    cfg_hist_depth : int
        Depth of the checkpoint SRAM.
    cfg_train_mode : str
        Counter-training mode knob (2026-09-05 grill decision): "squash"
        (default) trains the direction counter ONLY in the corrective-squash
        arm; "commit" trains it ONLY in the commit (non-squashed) arm.  The
        mode is the single routing decision (no per-branch split); the GHR
        replay runs in both arms in both modes.

    Interface Contract
    ------------------
    - lookup_req: rdy when checkpoint SRAM is not full
    - update_hist_req / train_req / squash_to_req: always rdy
    - sim_tick() drives the @update_ff block which commits
      all buffered state mutations; sim_reset() drives it with s.reset=True

    State Invariants
    ----------------
    - counters[i] in [0, 3] for all i
    - ghr[tid] always masked by _cfg_ghr_mask
    - pending update hist/train/squash_to counts == 0 at cycle boundaries
    """

    def construct(
        s,
        cfg_ghr_width=20,
        cfg_num_counters=4096,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_hist_depth=64,
        cfg_max_pending_updates=None,
        cfg_train_mode="squash",
    ):
        if cfg_train_mode not in ("squash", "commit"):
            raise ValueError(
                f"GshareCL: cfg_train_mode must be 'squash' or 'commit', "
                f"got {cfg_train_mode!r}"
            )
        s._cfg_ghr_width = cfg_ghr_width
        s._cfg_num_counters = cfg_num_counters
        if cfg_num_counters & (cfg_num_counters - 1) != 0:
            raise ValueError(
                f"cfg_num_counters must be a power of 2, got {cfg_num_counters}"
            )
        s._cfg_inst_shift = cfg_inst_shift
        s._cfg_num_threads = cfg_num_threads
        s._cfg_hist_depth = cfg_hist_depth
        # 2026-09-05 grill decision (plan-set 2026-09-02 Task 2): single
        # routing knob for cpred counter training — "squash" (default) or
        # "commit".  Replaces the M1 no_lookup SPLIT (which trained
        # never-looked-up branches at squash time and looked-up branches at
        # commit time); cPred_train_no_lookup stays as bookkeeping only.
        s._cfg_train_mode = cfg_train_mode

        if cfg_max_pending_updates is None:
            cfg_max_pending_updates = cfg_hist_depth + 4
        s._cfg_max_pending_updates = cfg_max_pending_updates

        # --- Internal state ---
        s._state_counters = [0] * cfg_num_counters
        s._state_ghr = [0] * cfg_num_threads
        # constant: GHR bitmask, never modified after construct
        s._cfg_ghr_mask = (1 << cfg_ghr_width) - 1

        # Checkpoint SRAM: each entry stores GHR snapshot
        s.chkpt = StorageManager(  # cl_check: allow=R30
            cfg_depth=cfg_hist_depth,
            cfg_num_threads=cfg_num_threads,
            cfg_entry_factory=lambda: GshareChkptEntry(),
            cfg_max_allocs_per_cycle=8,
            cfg_max_inserts_per_cycle=1,
            cfg_max_squashes_per_cycle=2,
            cfg_max_write_entries_per_cycle=cfg_max_pending_updates,
# VAND-PAIR-BEGIN
            cfg_pair_tag=VandPairTag.CHKPT.value,
# VAND-PAIR-END
        )

        # --- Local helper functions (avoid R26 direct sub-comp calls, avoid R32 external calls) ---
        def _local_lookup_resp(**kw):
            return CPredLookupResp(**kw)

        def _local_chkpt_entry(**kw):
            return GshareChkptEntry(**kw)

        # --- Forwarding ports to StorageManager via //= connections ---
        s.chkpt_alloc = CallerIfcCL()
        s.chkpt_alloc //= s.chkpt.alloc

        s.chkpt_write_entry_caller = CallerIfcCL()
        s.chkpt_write_entry_caller //= s.chkpt.write_entry

        s.chkpt_get_by_index = CallerIfcCL()
        s.chkpt_get_by_index //= s.chkpt.get_by_index

        s.chkpt_squash_to = CallerIfcCL()
        s.chkpt_squash_to //= s.chkpt.squash_to

        s.chkpt_clear = CallerIfcCL()
        s.chkpt_clear //= s.chkpt.clear

        s.chkpt_release_head = CallerIfcCL()
        s.chkpt_release_head //= s.chkpt.release_head

        s.chkpt_insert_after = CallerIfcCL()
        s.chkpt_insert_after //= s.chkpt.insert_after

        s.chkpt_depth = CallerIfcCL()
        s.chkpt_depth //= s.chkpt.depth

        s.chkpt_head = CallerIfcCL()
        s.chkpt_head //= s.chkpt.head

        s.chkpt_next_ptr = CallerIfcCL()
        s.chkpt_next_ptr //= s.chkpt.next_ptr

        s.chkpt_is_empty = CallerIfcCL(Type=None)
        s.chkpt_is_empty //= s.chkpt.is_empty

        # ------------------------------------------------------------------
        # fv-strict R34: P1 mechanism accessors moved INSIDE construct() as
        # closures (were class-level methods).  Bodies byte-identical.  These
        # three CalleeIfcCL ports below reference the closures; Python needs
        # the defs to precede the port construction, so they live here right
        # after the StorageManager forwarding ports.
        # ------------------------------------------------------------------

        def _counter_at(pc, inst_size, ghr):
            """Read the 2-bit direction counter at (pc, inst_size, ghr) key."""
            idx = s._compute_index_keyed(pc, inst_size, ghr)
            return s._state_counters[idx]

        def _chkpt_ghr_at(tid, bb_idx):
            """Return the checkpoint GHR snapshot at bb_idx, or None if invalid."""
            if 0 <= bb_idx < s.chkpt_depth():
                _centry = s.chkpt_get_by_index(bb_idx)
                if _centry is not None and _centry.valid:
                    return _centry.ghr
            return None

        def _curr_ghr(tid):
            """Current committed GHR for a thread (combinational read)."""
            return s._state_ghr[tid]

        # P1 mechanism accessors (BPredUnitCL reads them for the BTB-install
        # gating decision): direction counter read + checkpoint GHR read.
        s.counter_at = CalleeIfcCL(
            method=_counter_at, rdy=lambda: True, Type=None
        )
        s.chkpt_ghr_at = CalleeIfcCL(
            method=_chkpt_ghr_at, rdy=lambda: True, Type=None
        )
        s.curr_ghr = CalleeIfcCL(
            method=_curr_ghr, rdy=lambda: True, Type=None
        )
        # ADR-0023 point 4 (2026-09-10): allocate a checkpoint with an EXPLICIT
        # GHR.  Used by the resolve-time promotion so the promoted no-lookup
        # branch's target row R_{n+1} carries the advanced BB-start GHR
        # (R_n GHR << 1) | own_resolved — preserving the per-BB invariant that
        # every BB's row carries its previous ending branch's checkpoint.
        s.chkpt_alloc_ghr = CalleeIfcCL(
            method=lambda tid, ghr: s.chkpt_alloc(
                tid,
                _local_chkpt_entry(
                    valid=True, tid=tid, ghr=ghr & s._cfg_ghr_mask
                ),
            ),
            rdy=lambda: not s.chkpt.is_full(),
            Type=None,
        )
        # Plan-set S8 round-2 ROUTE 1 heal: write the resolved post-E GHR into an
        # EXISTING checkpoint slot (the inherited one) so the refetched branch's
        # row carries the GHR it actually reads with.  Reusing the inherited slot
        # (rather than allocating a new one) avoids orphaning the live slot the row
        # used to reference — no checkpoint-pool leak.  The write goes through
        # StorageManager's write_entry callee and is committed in its @update_ff
        # (no direct submodule-state write from this @update_once).
        s.chkpt_write_entry = CalleeIfcCL(
            method=lambda tid, idx, ghr: s.chkpt_write_entry_caller(
                idx,
                GshareChkptEntry(valid=True, tid=tid, ghr=ghr & s._cfg_ghr_mask),
            ),
            rdy=lambda: True,
            Type=None,
        )

        # --- Per-type pending buffers (R14a: one writer per type) ---

        # update_hist (written only by _update_hist_req_method)
        s._pending_update_hist_valid = [False] * cfg_max_pending_updates
        s._pending_update_hist_req = [None] * cfg_max_pending_updates
        s._pending_update_hist_count = 0

        # train (written only by _train_req_method)
        s._pending_train_valid = [False] * cfg_max_pending_updates
        s._pending_train_req = [None] * cfg_max_pending_updates
        s._pending_train_saved_ghr = [0] * cfg_max_pending_updates
        s._pending_train_count = 0

        # squash_to (written only by _squash_to_req_method)
        s._pending_squash_to_valid = [False] * cfg_max_pending_updates
        s._pending_squash_to_req = [None] * cfg_max_pending_updates
        s._pending_squash_to_saved_ghr = [0] * cfg_max_pending_updates
        s._pending_squash_to_saved_entry = [None] * cfg_max_pending_updates
        s._pending_squash_to_count = 0

        # --- Next-state wires (written by @update_once, committed by @update_ff) ---
        s._next_counters = [0] * cfg_num_counters
        s._next_ghr = [0] * cfg_num_threads

        # --- CalleeIfcCL methods (defined as closures inside construct) ---

        def _lookup_req_method(req):
            """Combinational lookup: read counter table, allocate checkpoint."""
            if not req.cPred_lookup_req_valid:
                return _local_lookup_resp(
                    cPred_lookup_taken=False,
                    cPred_lookup_bb_idx=-1,
                )

            tid = req.cPred_lookup_tid
            idx = s._compute_index(req.cPred_lookup_pc, s._state_ghr[tid])
            taken = s._state_counters[idx] >= 2

            # Allocate checkpoint saving the BB-start GHR advanced by this
            # branch's predicted direction (ADR-0023 store-time advance):
            # (running_ghr << 1) | pred_taken — the GHR in effect at the
            # start of the NEXT basic block.
            # ADR-0042 (2026-09-11): uncond/return/indirect/BTB-miss branches
            # leave the GHR unchanged; the checkpoint payload is the running
            # GHR (R) unchanged. A BTB-hit conditional advances it by its
            # final predicted direction (R << 1) | taken. The source bit is
            # the counter table opinion, which equals pred_taken for every
            # conditional branch (measured 1709/1709); only the advance
            # policy differs between branches.
            R = s._state_ghr[tid]
            if req.cPred_lookup_uncond:
                adv_ghr = R & s._cfg_ghr_mask
            else:
                adv_ghr = (
                    (R << 1) | (1 if taken else 0)
                ) & s._cfg_ghr_mask
            chkpt_idx = s.chkpt_alloc(
                tid,
                _local_chkpt_entry(valid=True, tid=tid, ghr=adv_ghr),
            )

            return _local_lookup_resp(
                cPred_lookup_taken=taken,
                cPred_lookup_bb_idx=chkpt_idx,
            )

        def _update_hist_req_method(req):
            """Buffer a speculative GHR update for @update_ff."""
            if req.cPred_update_hist_valid:
                idx = s._pending_update_hist_count
                assert idx < len(s._pending_update_hist_valid), (
                    f"GshareCL: pending update_hist buffer full "
                    f"(max={len(s._pending_update_hist_valid)})"
                )
                s._pending_update_hist_valid[idx] = True
                s._pending_update_hist_req[idx] = req
                s._pending_update_hist_count = idx + 1

        def _train_req_method(req):
            """Buffer a training request for @update_ff.

            StorageManager operations (release_head / squash_to) are buffered
            NOW during combinational phase so alloc and release are processed
            together in @update_ff.  Checkpoint GHR is saved for @update_ff use.
            """
            if req.cPred_train_valid:
                bb_idx = req.cPred_train_bb_idx
                tid = req.cPred_train_tid
                slot = s._pending_train_count
                assert slot < len(s._pending_train_valid), (
                    f"GshareCL: pending train buffer full "
                    f"(max={len(s._pending_train_valid)})"
                )
                # Read checkpoint GHR now (combinational) and save for @update_ff
                if 0 <= bb_idx < s.chkpt_depth():
                    entry = s.chkpt_get_by_index(bb_idx)
                    if entry is not None and entry.valid:
                        s._pending_train_saved_ghr[slot] = entry.ghr
                    else:
                        s._pending_train_saved_ghr[slot] = s._state_ghr[tid]
                else:
                    s._pending_train_saved_ghr[slot] = s._state_ghr[tid]

                # Buffer StorageManager operation now (combinational phase)
                if 0 <= bb_idx < s.chkpt_depth():
                    if req.cPred_train_squashed:
                        s.chkpt_squash_to(tid, bb_idx)
                    else:
                        s.chkpt_release_head(tid)

                s._pending_train_valid[slot] = True
                s._pending_train_req[slot] = req
                s._pending_train_count = slot + 1
                # ADR-0042 round-2 (route 1): the successor row's checkpoint is
                # healed at the refetched branch's PREDICT (bpred_unit_cl.py),
                # which reuses the inherited slot and writes the live GHR into it.
                # No write-back is required here: the successor slot E allocated
                # is already released by E's corrective squash (checkpoint
                # squash_to), so a write-back would be inert.

        def _squash_to_req_method(req):
            """Buffer a bulk squash_to request for @update_ff.

            Spec reference: Frontend Block Spec v2.0 Section 3.5.2.

            StorageManager operations are buffered NOW during combinational
            phase.  Checkpoint data is saved for @update_ff use.

            P3 INVALID-idx edge (plan-set 2026-08-21, user-grilled): bb_idx
            == -1 means the hist anchor recorded INVALID — the checkpoint SM
            was EMPTY when the anchor was allocated. Any checkpoints present
            now are all younger than the anchor → truncate the WHOLE SM via
            clear(tid) (pending op, applied in the StorageManager @update_ff).
            NEVER a no-op: a no-op would re-leak the younger checkpoints
            (P3 root cause).
            """
            if req.cPred_squash_to_valid:
                bb_idx = req.cPred_squash_to_bb_idx
                tid = req.cPred_squash_to_tid
                slot = s._pending_squash_to_count
                assert slot < len(s._pending_squash_to_valid), (
                    f"GshareCL: pending squash_to buffer full "
                    f"(max={len(s._pending_squash_to_valid)})"
                )

                if bb_idx < 0:
                    # fv-strict R19/R26: route the StorageManager clear through
                    # a CallerIfcCL port (same idiom as chkpt_squash_to above).
                    # The clear is still buffered SAME-CYCLE into the SM's
                    # _pending_pc_* buffer (applied by the SM's @update_ff) —
                    # no visibility shift.
                    s.chkpt_clear(tid)
                elif 0 <= bb_idx < s.chkpt_depth():
                    entry = s.chkpt_get_by_index(bb_idx)

                    if req.cPred_squash_to_clone:
                        # Clone mode: save full entry, buffer insert_after
                        if entry.valid:
                            s._pending_squash_to_saved_entry[slot] = entry
                            s.chkpt_insert_after(
                                tid,
                                bb_idx,
                                _local_chkpt_entry(
                                    valid=True, tid=tid, ghr=entry.ghr
                                ),
                            )
                        else:
                            s._pending_squash_to_saved_entry[slot] = None
                    else:
                        # Normal squash: save GHR, buffer squash_to
                        if entry.valid:
                            s._pending_squash_to_saved_ghr[slot] = entry.ghr
                        else:
                            s._pending_squash_to_saved_ghr[slot] = (
                                s._state_ghr[tid]
                            )
                        s.chkpt_squash_to(tid, bb_idx)

                s._pending_squash_to_valid[slot] = True
                s._pending_squash_to_req[slot] = req
                s._pending_squash_to_count = slot + 1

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
            rdy=lambda: (
                s._pending_update_hist_count < cfg_max_pending_updates
                and bool(s._pending_update_hist_valid)
                and s._pending_update_hist_req is not None
            ),
            Type=CPredUpdateHistReq,
        )
        s.train_req = CalleeIfcCL(
            method=_train_req_method,
            rdy=lambda: (
                s._pending_train_count < cfg_max_pending_updates
                and bool(s._pending_train_valid)
                and s._pending_train_req is not None
                and len(s._pending_train_saved_ghr) > 0
            ),
            Type=CPredTrainReq,
        )
        s.squash_to_req = CalleeIfcCL(
            method=_squash_to_req_method,
            rdy=lambda: (
                s._pending_squash_to_count < cfg_max_pending_updates
                and bool(s._pending_squash_to_valid)
                and s._pending_squash_to_req is not None
                and len(s._pending_squash_to_saved_ghr) > 0
                and len(s._pending_squash_to_saved_entry) > 0
            ),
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
            for i in range(s._cfg_num_counters):
                s._next_counters[i] = s._state_counters[i]
            for tid in range(s._cfg_num_threads):
                s._next_ghr[tid] = s._state_ghr[tid]

            # 2. Process all pending operations in order: update_hist →
            # squash_to → train.  squash_to must run before train because
            # train(squashed=True) replays the correct direction on top of
            # the restored GHR, and train(squashed=False) trains the
            # predictor using the predict-time checkpoint GHR and then
            # replays the actual outcome.
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_update_hist_count:
                    s._do_update_hist(s._pending_update_hist_req[i])
            s._pending_update_hist_count = 0

            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_squash_to_count:
                    s._do_squash_to(s._pending_squash_to_req[i], i)
            s._pending_squash_to_count = 0

            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_train_count:
                    s._do_train(s._pending_train_req[i], i)
            s._pending_train_count = 0

        s.up_process = up_process

        # Constraint: up_process runs after callee methods that buffer
        # pending_ requests.
        s.add_constraints(
            M(s.update_hist_req) < U(up_process),
            M(s.train_req) < U(up_process),
            M(s.squash_to_req) < U(up_process),
        )
        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_gshare():
            """Commit _next_* to state, or reset.

            Layer 5: no interface calls, no complex logic.
            """
            if s.reset:
                s._state_counters = [0] * cfg_num_counters
                s._state_ghr = [0] * cfg_num_threads
                s._pending_update_hist_valid = [
                    False
                ] * cfg_max_pending_updates
                s._pending_update_hist_req = [None] * cfg_max_pending_updates
                s._pending_update_hist_count = 0
                s._pending_train_valid = [False] * cfg_max_pending_updates
                s._pending_train_req = [None] * cfg_max_pending_updates
                s._pending_train_saved_ghr = [0] * cfg_max_pending_updates
                s._pending_train_count = 0
                s._pending_squash_to_valid = [False] * cfg_max_pending_updates
                s._pending_squash_to_req = [None] * cfg_max_pending_updates
                s._pending_squash_to_saved_ghr = [0] * cfg_max_pending_updates
                s._pending_squash_to_saved_entry = [
                    None
                ] * cfg_max_pending_updates
                s._pending_squash_to_count = 0
                s._next_counters = [0] * cfg_num_counters
                s._next_ghr = [0] * cfg_num_threads
            else:
                # Commit _next_* → state_*
                for i in range(s._cfg_num_counters):
                    s._state_counters[i] = s._next_counters[i]
                for tid in range(s._cfg_num_threads):
                    s._state_ghr[tid] = s._next_ghr[tid]
                # NOTE: Layer 5 (@update_ff) MUST NOT clear pending counts here.

        s.up_gshare = up_gshare

        # Constraint: @update_ff (up_gshare) commits _next_* before
        # @update_once (up_process) overwrites it with the next cycle's
        # values.
        s.add_constraints(
            U(up_gshare) < U(up_process),
        )

        def _do_reset_chkpt():
            s.chkpt.reset_storage()

        s._do_reset_chkpt = _do_reset_chkpt

    # ------------------------------------------------------------------
    # Index computation
    # ------------------------------------------------------------------

    @staticmethod
    def last2byte_key(pc, inst_size):
        """ADR0018 last-2-byte training key: I = (pc + inst_size - 1) & ~1.

        inst_size: accepts BOTH the BTB 0/1 convention (1 = 32-bit/4 bytes,
        0 = 16-bit/2 bytes) AND the raw byte size (4 or 2).
        """
        if inst_size == 1:
            sz = 4
        elif inst_size == 0:
            sz = 2
        else:
            sz = inst_size
        return (pc + sz - 1) & ~1

    def _compute_index(s, pc, ghr):
        """index = ((pc >> cfg_inst_shift) ^ ghr) % cfg_num_counters"""
        shifted_pc = pc >> s._cfg_inst_shift
        return (shifted_pc ^ ghr) % s._cfg_num_counters

    def _compute_index_keyed(s, pc, inst_size, ghr):
        """Index keyed on the branch's last-2-byte address (ADR0018)."""
        return s._compute_index(s.last2byte_key(pc, inst_size), ghr)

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
        """Speculative GHR update: _next_ghr = (_next_ghr << 1) | taken, masked."""
        tid = req.cPred_update_hist_tid
        taken = req.cPred_update_hist_taken
        # ADR-0042 (2026-09-11): uncond/return/indirect/BTB-miss branches do
        # not shift the GHR; honour the flag now that it is wired (was dead).
        if req.cPred_update_hist_uncond:
            return
        old = s._next_ghr[tid]
        s._next_ghr[tid] = (
            (s._next_ghr[tid] << 1) | (1 if taken else 0)
        ) & s._cfg_ghr_mask

    def _do_train(s, req, slot_idx=0):
        """Train counter table and consume checkpoint (writes to _next_*).

        slot_idx indexes into the per-type pending_train_saved_ghr buffer.
        """
        tid = req.cPred_train_tid
        bb_idx = req.cPred_train_bb_idx
        saved = (
            s._pending_train_saved_ghr[slot_idx]
            if 0 <= slot_idx < len(s._pending_train_saved_ghr)
            else -1
        )

        if req.cPred_train_squashed:
            # Step 1: Restore GHR from saved checkpoint data, or — ADR-0023
            # resolve-time promotion (2026-09-10) — from the EXPLICIT BB-start
            # GHR supplied by BPredUnit's promotion of an anchor-less taken
            # no-lookup branch.  The promoted row has condBbIdx=-1 (no
            # checkpoint of its own); the value is read DIRECTLY from the
            # current BB row's checkpoint (which the store-time advance already
            # stores as the advanced BB-start GHR — ADR-0023 point 4, no
            # reconstruction).  restore_valid=False (the bbidx-OWNER path and
            # all other trains) keeps the pre-existing behavior exactly.
            if req.cPred_train_restore_valid:
                s._next_ghr[tid] = (
                    req.cPred_train_restore_ghr & s._cfg_ghr_mask
                )
            elif 0 <= bb_idx < s.chkpt_depth():
                s._next_ghr[tid] = s._pending_train_saved_ghr[slot_idx]
            # Step 1.5: §3.5.3 amendment (M1, plan-set 2026-09-03 residual #2),
            # re-scoped by the 2026-09-05 grill decision into the cfg_train_mode
            # knob: in SQUASH mode (the DEFAULT) this arm ALWAYS updates the
            # direction counter at (last-2-byte key, restored checkpoint GHR),
            # regardless of cPred_train_no_lookup — the old M1 split routing
            # (no_lookup=True trains here, no_lookup=False trains at commit)
            # is replaced by the uniform mode.  In COMMIT mode this arm does
            # NOT touch the counter table (Step 1 restore + Step 2 GHR replay
            # below still run).  Exactly one counter update per occurrence in
            # both modes: the commit arm is the complementary gate below.
            if s._cfg_train_mode == "squash":
                idx = s._compute_index(req.cPred_train_pc, s._next_ghr[tid])
                counter = s._next_counters[idx]
                if req.cPred_train_taken:
                    s._next_counters[idx] = min(counter + 1, 3)
                else:
                    s._next_counters[idx] = max(counter - 1, 0)
            # Step 2: Replay correct direction into GHR. ADR-0042: skip for
            # uncond/return/indirect/BTB-miss branches (they leave the GHR
            # unchanged, so replaying would re-inject the shift the lookup
            # no longer performs).
            if not req.cPred_train_uncond:
                old = s._next_ghr[tid]
                s._next_ghr[tid] = (
                    (s._next_ghr[tid] << 1) | (1 if req.cPred_train_taken else 0)
                ) & s._cfg_ghr_mask
        else:
            # Non-squashed commit-time training
            chkpt_ghr = s._next_ghr[tid]
            if 0 <= bb_idx < s.chkpt_depth():
                chkpt_ghr = s._pending_train_saved_ghr[slot_idx]

            # Step 2: Train counter with predict-time GHR.  cfg_train_mode
            # (2026-09-05 grill decision): in COMMIT mode this arm ALWAYS
            # updates the counter — the M1 no_lookup guard is dropped, the
            # mode is the single routing decision (the squashed arm above
            # becomes GHR-restore/replay only, so still <=1 counter update
            # per occurrence).  In SQUASH mode this arm does NOT train; only
            # the checkpoint release (in _train_req_method) and the GHR
            # replay (Step 3) run here.
            if s._cfg_train_mode == "commit":
                idx = s._compute_index(req.cPred_train_pc, chkpt_ghr)
                counter = s._next_counters[idx]
                if req.cPred_train_taken:
                    s._next_counters[idx] = min(counter + 1, 3)
                else:
                    s._next_counters[idx] = max(counter - 1, 0)

            # Step 3: Replay actual outcome into GHR only when requested.
            # For entries already corrected by a squash, BPredUnitCL sets
            # cPred_train_update_ghr=False so the squash-corrected GHR is
            # preserved (the counter trains here only in COMMIT mode).
            if req.cPred_train_update_ghr and not req.cPred_train_uncond:
                s._next_ghr[tid] = (
                    (chkpt_ghr << 1) | (1 if req.cPred_train_taken else 0)
                ) & s._cfg_ghr_mask

    def _do_squash_to(s, req, slot_idx=0):
        """Bulk squash: restore GHR from saved checkpoint data. (writes to _next_*)"""
        tid = req.cPred_squash_to_tid
        bb_idx = req.cPred_squash_to_bb_idx
        if bb_idx < 0 or bb_idx >= s.chkpt_depth():
            return

        if req.cPred_squash_to_clone:
            return

        s._next_ghr[tid] = s._pending_squash_to_saved_ghr[slot_idx]
