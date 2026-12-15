"""Bimodal_v2 conditional predictor — CL (cycle-level) implementation.

Spec reference: BPredUnit_CL_v2_Block_Spec.md §1.6.2 (the frozen cPred_v2 port
surface), §0 (invariants), §3.3 (train routing), §3.7 (reset), §7 (parameters).

Layer 2b of docs/superpowers/plans/2026-09-20-plan-v2-tdd.md (decision D8):
`bimodal_v2_cl.py` is the SECOND implementation of the frozen cPred_v2 port
surface, alongside `gshare_v2_cl.py`.  The point is that the v2 config surface
(`cfg_cpred_type in {gshare, bimodal}`) is complete rather than a construct-time
failure.  The port surface is what makes this a second implementation rather
than a second design.

No GHR
------
Bimodal indexes a table of 2-bit saturating counters by PC alone: there is no
global history register.  Consequences, all normative here:

  * `update_hist_req` is a NO-OP (§1.6.2 lists it on the surface; bimodal
    simply has no consumer for the bit).
  * `set_ghr_req` is BUFFERED, and the stored GHR image IS applied — to the
    thread's GHR shadow, the value a `chkpt_alloc` snapshots.  It is not
    consulted by any index computation.
  * `squash_to_req` truncates the checkpoint list ONLY, exactly as gshare's
    does (F-6): it writes no GHR register, so a corrective's `g'` cannot be
    clobbered by a same-pass truncation.
  * `_state_ghr` / `_next_ghr` exist and are reset, because `chkpt_alloc`
    takes `{ghr}` and `chkpt_ghr_at` reads it back: the §1.6.2 contract has an
    H0 image even where the hash does not use one.
"""

from dataclasses import dataclass

from pymtl3 import *
from typing import List, Optional

from .interfaces.bpu_cpred_ifc_v2 import (
    CPredBatchLookupReq,
    CPredBatchLookupResp,
    CPredChkptAllocReq,
    CPredFillReqV2,
    CPredSetGhrReq,
    CPredSquashToReqV2,
    CPredTrainReqV2,
    CPredUpdateHistReqV2,
    bank_field,
    counter_step,
    sat_in_dir,
    slot_fold_for,
)
from .storage_manager_cl import StorageManager, StorageManagerCfg
from .tage_v2_cl import BPChkptEntry, WindowResult, _bp_ckpt_entry, path_folds


@dataclass(frozen=True)
class BimodalV2Cfg:
    num_entries: int = 4096
    inst_shift: int = 2
    num_threads: int = 1
    hist_depth: int = 64
    num_banks: int = 1
    port_class: str = "2R1W"
    train_buf_depth: int = 2


class BimodalV2CL(Component):
    """Bimodal conditional predictor (v2 port surface)."""

    def construct(s, cfg: BimodalV2Cfg = BimodalV2Cfg()):
        s._cfg_num_entries = cfg.num_entries
        # ADR-0050 D3 Phase A: the bank count was a hard-coded 1 here, with the
        # reason recorded below (`_counter_index` had no bank field, so a knob
        # would have reported banking the table does not perform). That premise
        # is retired by giving this engine the SAME index rule gshare has — the
        # bank field is the PC's slot field, the fold lands strictly above it —
        # which is what makes §7.1's "per bank, both levels" one law for both
        # engines instead of an engine accident.
        if cfg.num_entries & (cfg.num_entries - 1) != 0:
            raise ValueError(
                f"cfg_num_entries must be a power of 2, got {cfg.num_entries}"
            )
        if cfg.num_banks & (cfg.num_banks - 1) != 0 or cfg.num_banks < 1:
            raise ValueError(
                f"cfg_num_banks must be a power of 2 >= 1, got {cfg.num_banks}"
            )
        if cfg.num_banks > cfg.num_entries:
            raise ValueError(
                f"cfg_num_banks ({cfg.num_banks}) cannot exceed "
                f"cfg_num_entries ({cfg.num_entries})"
            )
        # The width is derived by explicit halving, as gshare derives it: no `/`,
        # no `bit_length()` in this model's style.
        bank_bits = 0
        _t = cfg.num_banks
        for _i in range(32):
            if _t > 1:
                bank_bits = bank_bits + 1
                _t = _t // 2
        s._cfg_bank_bits = bank_bits
        s._cfg_bank_mask = cfg.num_banks - 1
        # ADR-0050 R10: the PORT CLASS is the second, independent fact about a
        # bank, and it is the reason `cfg_num_banks` alone never answered the
        # banking question. It is also why bimodal could not express a deferred
        # train before now: without a shared-port class there is no cycle in which
        # the read port is busy, so nothing can wait for it.
        if cfg.port_class == "2R1W":
            s._cfg_read_ports = 2
            s._cfg_write_shares_port = False
        elif cfg.port_class == "1RW":
            s._cfg_read_ports = 1
            s._cfg_write_shares_port = True
        else:
            raise ValueError(
                f"cfg_port_class must be '2R1W' or '1RW', got {cfg.port_class!r} "
                "(ADR-0050 R10: the port class is ruled per level, so an unknown "
                "name cannot be defaulted without picking an SRAM style)"
            )
        s._cfg_port_class = cfg.port_class
        # ADR-0050 D3: the per-bank train buffer, the same structure gshare has.
        # Depth is per BANK (R3's `cpred_train_buf_depth`), power of two >= 1 — and
        # 1 stays legal because that is the depth the install-visibility gate needs
        # when there is no bypass, so a sweep must be able to sit on it.
        if (
            cfg.train_buf_depth < 1
            or (cfg.train_buf_depth & (cfg.train_buf_depth - 1)) != 0
        ):
            raise ValueError(
                f"cfg_train_buf_depth must be a power of 2 >= 1, got "
                f"{cfg.train_buf_depth} (ADR-0050 R3: the knob names a bank's "
                "buffer, so a non-power-of-two would silently truncate the slot "
                "arithmetic)"
            )
        s._cfg_train_buf_depth = cfg.train_buf_depth
        s._cfg_train_buf_entries = cfg.num_banks * cfg.train_buf_depth
        # The queue is REAL STATE, not a pending latch: an entry can sit here for
        # more than one cycle and R1's bypass has to see it at any age. Slot fields
        # mirror `GshareV2CL` one for one, and the composition step is the
        # CONTRACT's `counter_step` rather than a local copy, so the value a read
        # merges and the value that lands cannot drift by one clamp between engines.
        s._next_train_idx = [0] * s._cfg_train_buf_entries
        s._next_train_taken = [0] * s._cfg_train_buf_entries
        s._next_train_phase = [0] * s._cfg_train_buf_entries
        s._next_train_value = [0] * s._cfg_train_buf_entries
        s._next_train_valid = [False] * s._cfg_train_buf_entries
        s._state_train_idx = [0] * s._cfg_train_buf_entries
        s._state_train_taken = [0] * s._cfg_train_buf_entries
        s._state_train_phase = [0] * s._cfg_train_buf_entries
        s._state_train_value = [0] * s._cfg_train_buf_entries
        s._state_train_valid = [False] * s._cfg_train_buf_entries
        s._state_train_buf_enqueued = 0
        s._state_train_buf_requeued = 0
        s._state_train_buf_drained = 0
        s._state_train_buf_overflow = 0
        s._state_train_buf_residual = 0
        s._state_train_buf_peak = 0
        s._next_train_buf_enqueued = 0
        s._next_train_buf_requeued = 0
        s._next_train_buf_drained = 0
        s._next_train_buf_overflow = 0
        s._next_train_buf_residual = 0
        s._next_train_buf_peak = 0
        s._state_bypass_hits = 0
        s._next_bypass_hits = 0
        s._cfg_inst_shift = cfg.inst_shift
        # §1.6.2 / S21: the odd fold term, reduced into this table's addresses.
        s._cfg_slot_fold = slot_fold_for(cfg.num_entries)
        s._cfg_num_threads = cfg.num_threads
        s._cfg_hist_depth = cfg.hist_depth
        _max_pending_updates = cfg.hist_depth + 4
        s._cfg_max_pending_updates = _max_pending_updates
        # §7 `cfg_ft_max_branches` = 16 FT slots = the batch width.
        s._cfg_bl_max = 16
        # SPEC GAP (reported): §1.6.2's four request ports (`batch_lookup_req`,
        # `train_req`, `set_ghr_req`, `squash_to_req`) and `chkpt_alloc` carry
        # NO tid, while the checkpoint SM and the GHR images are per-tid (§2.3,
        # §2.2).  The only reading of the frozen surface that is consistent
        # with itself is that the state-touching ports are implicit-tid, the
        # queries (`curr_ghr`, `checkpoint_*`) being the tid-carrying ones.
        # `numThreads` default is 1 (§7), so this is unambiguous there; a
        # multi-thread config would need a spec decision, not an invention.
        s._cfg_tid_implicit = 0

        # --- Checkpoint storage (shared design; §2.2) ---
        s.chkpt = StorageManager(  # cl_check: allow=R30
            StorageManagerCfg(
                depth=cfg.hist_depth,
                num_threads=cfg.num_threads,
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
            cfg_entry_factory=_bp_ckpt_entry,
        )

        # NOTE: the SM-forwarding port is `chkpt_alloc_sm`, NOT `chkpt_alloc`:
        # the §1.6.2 port surface owns that name ({ghr} -> idx, ANB path).
        s.chkpt_alloc_sm = CallerIfcCL()
        s.chkpt_alloc_sm //= s.chkpt.alloc
        # TAGE-6c.3a: the finalize completes an allocated entry with the TAGE
        # map (the bimodal payload stays the `(valid, ghr)` prefix).
        s.chkpt_write_sm = CallerIfcCL()
        s.chkpt_write_sm //= s.chkpt.write_entry
        s.chkpt_release_head = CallerIfcCL()
        s.chkpt_release_head //= s.chkpt.release_head
        s.chkpt_squash_to = CallerIfcCL()
        s.chkpt_squash_to //= s.chkpt.squash_to
        s.chkpt_depth = CallerIfcCL()
        s.chkpt_depth //= s.chkpt.depth
        s.chkpt_head = CallerIfcCL()
        s.chkpt_head //= s.chkpt.head
        s.chkpt_next_ptr = CallerIfcCL()
        s.chkpt_next_ptr //= s.chkpt.next_ptr
        s.chkpt_is_empty = CallerIfcCL(Type=None)
        s.chkpt_is_empty //= s.chkpt.is_empty
        s.chkpt_get_by_index = CallerIfcCL()
        s.chkpt_get_by_index //= s.chkpt.get_by_index
        s.chkpt_is_full = CallerIfcCL()
        s.chkpt_is_full //= s.chkpt.is_full

        # --- Per-type pending buffers (R14a: one writer per type) ---
        s._pending_train_req = [None] * _max_pending_updates
        s._pending_train_count = 0
        s._pending_squash_to_req = [None] * _max_pending_updates
        s._pending_squash_to_count = 0
        s._pending_set_ghr = [None] * _max_pending_updates
        s._pending_set_ghr_count = 0
        # 2A.6 T7b B2b: the two RETRY legs, same names and same shapes as
        # `GshareV2CL` — §1.6.2's frozen surface says the BPU composes either engine
        # without a per-engine port set. `retry_restore` is a LEVEL it must still
        # drain (a mark nobody clears is a mark that asserts on the second retry).
        s._pending_retry_restore = False
        s._pending_fill_req = [None] * _max_pending_updates
        s._pending_fill_count = 0

        # --- Next-state shadows (written by @update_once, committed by
        #     @update_ff) ---
        s._next_counters = [0] * cfg.num_entries
        s._next_ghr = [0] * cfg.num_threads
        # ADR-0050 D4 IN SHADOW — censuses only, no suppression (2A.8d).
        # Committed GHR image, per thread.  Bimodal does not feed the GHR
        # into its index; this image is the H0 a `chkpt_alloc` snapshots and a
        # `chkpt_ghr_at` reads back (§1.6.2).  Seeded in BOTH images on reset
        # (§3.7).
        s._state_ghr = [0] * cfg.num_threads

        # --- ADR-0050 D2: the per-bank PORT census --------------------------
        # Same four facts as `GshareV2CL`, same shape, so the two engines report
        # identical traffic for identical access patterns — an engine-dependent
        # port number would make the §7.1 law two laws, which is the mistake D4's
        # shared `sat_in_dir` exists to prevent.
        #
        # Bimodal is banked by the SAME rule as gshare (D3 Phase A): the low
        # `bank_bits` of the index are the PC's slot field and the fold is applied
        # strictly above them, so `cfg_num_banks` is a knob here rather than a
        # description. At the default of 1 bank every cell projects to bank 0 and
        # every number below is what it was before, which is the reduction the
        # port-surface pins hold.
        s._cfg_num_banks = cfg.num_banks
        s._pending_batch_reads = [0] * s._cfg_num_banks
        s._pending_cell_reads = [0] * s._cfg_num_banks
        # A train is an RMW: `_do_train` reads the cell to compute the next value,
        # so the write occupies the READ port too. Counted separately because
        # §7.1's read-first law binds the predict path against it, not against
        # itself. GshareV2CL's census block carries the full rationale; this engine
        # carries the same numbers at `num_banks = 1` so §7.1's port budget means
        # one thing in either engine (§1.6.2 lets cPred-L1 be either).
        s._pending_rmw_reads = [0] * s._cfg_num_banks
        # R14a: one writer per pending variable — the window fetch cannot share
        # `_pending_batch_reads` with the accept-path batch read.
        s._pending_window_reads = [0] * s._cfg_num_banks
        s._pending_bank_writes = [0] * s._cfg_num_banks
        # ADR-0050 D3: DEMAND (`_pending_bank_writes`, the column R9/R10's defers
        # arithmetic reads) and LANDING (what actually reached a cell) are two facts.
        # Collapsing them is the mistake gshare's census pins caught: charging only
        # landings makes a deferred train contribute `wr = 0`, which silently zeroes
        # `port_train_defers` — the number D3 exists to explain.
        s._pending_bank_writes_landed = [0] * s._cfg_num_banks
        # R1's bypass hits, one vector PER READ PATH: a callee may not write
        # `_next_*` (R_FV05) and R14a will not let three callees share one pending
        # counter, so each path charges its own and `up_process` pays the sum.
        s._pending_batch_hits = [0] * s._cfg_num_banks
        s._pending_cell_hits = [0] * s._cfg_num_banks
        s._pending_window_hits = [0] * s._cfg_num_banks
        s._state_bank_reads = [0] * s._cfg_num_banks
        s._state_bank_writes = [0] * s._cfg_num_banks
        s._next_bank_reads = [0] * s._cfg_num_banks
        s._next_bank_writes = [0] * s._cfg_num_banks
        s._state_bank_writes_landed = [0] * s._cfg_num_banks
        s._next_bank_writes_landed = [0] * s._cfg_num_banks
        # 2A.6 T7b B2b: the §3.9 fill leg, same three facts as `GshareV2CL`.
        s._pending_bank_installs = [0] * s._cfg_num_banks
        s._state_bank_installs = [0] * s._cfg_num_banks
        s._next_bank_installs = [0] * s._cfg_num_banks
        s._state_fill_train_collisions = 0
        s._next_fill_train_collisions = 0
        s._state_cpred_fills = 0
        s._next_cpred_fills = 0
        # The fill's own third column, and the one the other two cannot
        # answer: `cpred_fills` counts CELLS and `fill_train_collisions`
        # counts BANK-CYCLES, so neither reports how many cells one retry
        # asked of ONE bank in ONE cycle. That is the question ADR-0050
        # D1/R3 settled for the BTB fill ("one window-wide write per bank,
        # so a fill is never wider than a buffer") and B2b did not ask for
        # this array, where a retry issues one request per member.
        # A RUNNING MAX, so it reads 0 on a tree that never bursts.
        s._state_fill_burst_peak = 0
        s._next_fill_burst_peak = 0
        # 2A.6 T7d rulings 1 and 2: the fill's SAME-PASS LEDGER. The arbitration
        # has to know which cells this pass already wrote, because ruling 1 turns
        # "same cell" into a COMPOSE and ruling 2 turns "same bank, different
        # cell" into a DEFERRAL -- and no count of either writer can tell those two
        # apart afterwards. Like `_l1_fill_claim` in `bpred_unit_v2_cl.py:1098`
        # this is deliberately not `_pending_`/`_next_`/`_state_`: cleared at the
        # top of `up_process`, written by the fill leg, read by the arbitration,
        # all inside one pass. A register would name LAST cycle's fills, which is
        # not the cycle the `fill -> update` law is about.
        s._ledger_idx = [0] * (
            cfg.num_banks * _max_pending_updates
        )  # cl_check: allow=R_VAR
        s._ledger_n = [0] * cfg.num_banks  # cl_check: allow=R_VAR
        # The collision, finally counted at the OUTCOME. D5's whole argument is one
        # name per resource, and `fill_train_collisions` had been carrying a
        # bank-cycle count for what are two different fates for an occurrence: it
        # merged into the fill's write, or it waited. The sum stays under the old
        # name so the identity `collisions == composed + deferred` is checkable.
        s._state_fill_train_composed = 0
        s._next_fill_train_composed = 0
        s._state_fill_train_deferred = 0
        s._next_fill_train_deferred = 0

        s._state_port_read_accesses = 0
        s._state_port_read_collisions = 0
        s._state_port_write_collisions = 0
        s._state_port_rw_conflicts = 0
        s._next_port_read_accesses = 0
        s._next_port_read_collisions = 0
        s._next_port_write_collisions = 0
        s._next_port_rw_conflicts = 0
        s._state_port_rmw_reads = 0
        s._next_port_rmw_reads = 0
        # ADR-0050 R9/R10: on a shared port an operation is a port-CYCLE, so the
        # census needs the quantity that a read-only count cannot express — and
        # the defers column is the one D3 turns from a demand count into a latency.
        s._state_port_ops = 0
        s._next_port_ops = 0
        s._state_port_train_defers = 0
        s._next_port_train_defers = 0

        # ------------------------------------------------------------------
        # CalleeIfcCL method bodies (Layer 1 — combinational)
        # ------------------------------------------------------------------

        def _update_hist_req_method(req: CPredUpdateHistReqV2):
            """NO-OP: bimodal has no GHR, so there is no consumer for the bit.

            §1.6.2 lists `update_hist_req` on the frozen surface, so the port
            exists and accepts (v1 `bimodal_cl.py:196` has the same shape).
            Documented, not an oversight: the caller cannot tell bimodal from
            gshare by port shape — which is the point of a frozen surface.
            """
            pass

        def _advance_front_req_method(req: CPredUpdateHistReqV2):
            """NO-OP, for the same reason `_update_hist_req_method` is one.

            2A.6 T7b: ADR-0049 5 gives bimodal a FRONT history view only if it has
            a history to advance, and 1.6.2's frozen surface says the port exists
            and accepts. Bimodal's `_state_ghr` is the H0 image a checkpoint
            snapshots, not an index input, so there is nothing for a front advance
            to feed -- but the BPU must be able to compose either engine without
            a per-engine port set, which is the whole point of a frozen surface.
            """
            pass

        def _retry_restore_req_method():
            """NO-OP on the history, but it DRAINS (see `up_process`).

            2A.6 T7b B2b: §3.9's `lookahead views <- front` has nothing to restore in
            an engine whose index has no history term, so the write is empty — the
            port still exists (§1.6.2's frozen surface) and its pending mark still has
            to be consumed, which is the half a bare `pass` would get wrong.
            """
            pass

        def _fill_req_method(req: CPredFillReqV2):
            """Buffer one §3.9 cell install.

            `up_process`'s fill leg applies it BEFORE the arbitration, so a
            same-cell pair composes onto this value rather than being overwritten
            by it (2A.6 T7d ruling 1). This engine's index has no history term, so
            `req.ghr` is ignored here — as it is everywhere else in this class.
            """
            slot = s._pending_fill_count
            assert slot < s._cfg_max_pending_updates, (
                f"BimodalV2CL: pending fill buffer full "
                f"(max={s._cfg_max_pending_updates}) — a §3.9 fill is never "
                "droppable, so this is a sizing bug, not backpressure"
            )
            s._pending_fill_req[slot] = req
            s._pending_fill_count = slot + 1

        def _train_rdy():
            """R20: the guard names the pending array it protects."""
            return (
                s._pending_train_count < len(s._pending_train_req)
                and s._pending_train_req is not None
            )

        def _set_ghr_rdy():
            return (
                s._pending_set_ghr_count < len(s._pending_set_ghr)
                and s._pending_set_ghr is not None
            )

        def _squash_to_rdy():
            return (
                s._pending_squash_to_count < len(s._pending_squash_to_req)
                and s._pending_squash_to_req is not None
            )

        def _train_req_method(req: CPredTrainReqV2):
            """Buffer a training request for `up_process`. Counter write ONLY.

            ADR-0048 §3.8 makes the resolve event the model's only train
            caller, and a train mutates nothing but the counter table.  Two
            side effects used to hang off this method, both selected by the
            old `squashed`/mode arm exactly as v1 did
            (`gshare_cl.py:368-371`):

              * `release_head` — sound only while `squashed=0` meant "the
                commit arm, whose row is retiring".  A resolved branch is
                hundreds of cycles from retiring, so this freed some OTHER
                row's checkpoint;
              * `squash_to(anchor)` — TRUNCATED the checkpoint list from a
                training call, which is strictly worse than the leak it was
                written to avoid.

            Truncation belongs to the BPU's `_do_squash` and release to its
            commit walk (`cpred_train_release_head`); both already issue them,
            so a train issuing either would double-claim a pool slot.

            `up_process` (not this method) owns the counter write, and bimodal
            indexes by `key` alone — no GHR — so unlike gshare it captures no
            image here.  It still maintains the GHR shadow because §1.6.2 makes
            `chkpt_alloc{ghr}`/`chkpt_ghr_at` part of the contract and the BPU's
            per-predict I1 comparison reads that image back.
            """
            slot = s._pending_train_count
            assert slot < s._cfg_max_pending_updates, (
                f"BimodalV2CL: pending train buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            s._pending_train_req[slot] = req
            s._pending_train_count = slot + 1
            # The StorageManager op is SELECTED BY THE ARM, exactly as v1 does
            # (`gshare_cl.py:368-371`) — see gshare_v2_cl.py for the full
            # reasoning.  corrective -> `squash_to(anchor)` keeps R's H0 while
            # freeing the younger ckpts; commit -> `release_head` (the row is
            # retiring).  `release_head` for both would free R itself (F-2);
            # neither would leak the younger ckpts.
            # [ADR-0048] A train is a COUNTER WRITE ONLY.  Both arms of the old
            # mode-selected StorageManager op are removed: `release_head` freed a
            # row hundreds of cycles before it retires, and `squash_to` TRUNCATED
            # the checkpoint list from a training call.  Truncation belongs to the
            # BPU's `_do_squash` and release to its commit walk -- both already
            # issue it (`cpred_train_release_head`).

        def _set_ghr_req_method(req: CPredSetGhrReq):
            """Buffer `{g}` (corrective §3.4-3) for `up_process`."""
            slot = s._pending_set_ghr_count
            assert slot < s._cfg_max_pending_updates, (
                f"BimodalV2CL: pending set_ghr buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            s._pending_set_ghr[slot] = req
            s._pending_set_ghr_count = slot + 1

        def _squash_to_req_method(req: CPredSquashToReqV2):
            """Buffer `{ckpt_idx}`: truncate strictly-younger ONLY (F-6).

            No GHR field exists on the port (§1.6.2), so there is nothing to
            write either way — the register stays where `set_ghr_req` put it.
            The StorageManager truncation is issued NOW, in the combinational
            phase (same idiom as v1 `bimodal_cl.py:238` / `gshare_cl.py:403`):
            a caller port cannot be invoked from `@update_ff`, so the SM
            buffers it into its own pending-op array and applies it at the
            edge.  Out-of-range `ckpt_idx` is a defensive no-op — the v2
            contract derives it from the row's `ckpt_idx`, which is always a
            real allocation, so it cannot happen.
            """
            slot = s._pending_squash_to_count
            assert slot < s._cfg_max_pending_updates, (
                f"BimodalV2CL: pending squash_to buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            idx = req.ckpt_idx
            if 0 <= idx < s.chkpt_depth():
                s.chkpt_squash_to(s._cfg_tid_implicit, idx)
            s._pending_squash_to_req[slot] = req
            s._pending_squash_to_count = slot + 1

        # --- The frozen §1.6.2 port surface ---
        def _batch_lookup(req):
            # ADR-0050 D4: the same read answers `== 3` / `== 0` as well as
            # `>= 2`, so the predict-time saturation snapshot costs a wider
            # decode and no second access. Same rule as gshare, one definition
            # (`sat_in_dir`), because two engines implementing one spec row must
            # not be able to disagree about what "saturated" means.
            #
            # ONE LOOP, deliberately. This called `_compute_batch_mask` and then
            # `_compute_sat_mask`, which walked the same keys reading the same
            # cells a second time — i.e. the second access the comment above
            # forbids, in the engine whose comment said it was avoided. With D6
            # live the two questions are answered from the value already in hand,
            # and ADR-0050 D2 counts the read, so a doubled loop would have
            # reported `2k` cells demanded for a `k`-member window.
            mask = 0
            sat = 0
            for i in range(s._cfg_bl_max):
                if i < req.count:
                    idx = s._counter_index(req.keys[i])
                    s._pending_batch_reads[s._bank_of_index(idx)] = (
                        s._pending_batch_reads[s._bank_of_index(idx)] + 1
                    )
                    counter = s._buf_lookup(idx)
                    if s._buf_hit(idx, counter):
                        s._pending_batch_hits[s._bank_of_index(idx)] = (
                            s._pending_batch_hits[s._bank_of_index(idx)] + 1
                        )
                    taken = counter >= 2
                    if taken:
                        mask |= 1 << i
                    if sat_in_dir(counter, taken):
                        sat |= 1 << i
            return CPredBatchLookupResp(  # cl_check: allow=R32
                taken_mask=mask, sat_mask=sat
            )

        # Request-typed ports (the six §1.6.2 request ports).
        # cl_check: allow=R20  (per-bank accumulator, as for `counter_at`.)
        s.batch_lookup_req = CalleeIfcCL(
            method=_batch_lookup, rdy=lambda: True, Type=CPredBatchLookupReq
        )
        s.update_hist_req = CalleeIfcCL(
            method=_update_hist_req_method,
            rdy=lambda: True,
            Type=CPredUpdateHistReqV2,
        )
        s.advance_front_req = CalleeIfcCL(
            method=_advance_front_req_method,
            rdy=lambda: True,
            Type=CPredUpdateHistReqV2,
        )
        s.train_req = CalleeIfcCL(
            method=_train_req_method, rdy=_train_rdy, Type=CPredTrainReqV2
        )
        s.set_ghr_req = CalleeIfcCL(
            method=_set_ghr_req_method, rdy=_set_ghr_rdy, Type=CPredSetGhrReq
        )
        s.squash_to_req = CalleeIfcCL(
            method=_squash_to_req_method,
            rdy=_squash_to_rdy,
            Type=CPredSquashToReqV2,
        )
        # 2A.6 T7b B2b: the two RETRY legs, same names as `GshareV2CL`.
        s.retry_restore_req = CalleeIfcCL(
            method=_retry_restore_req_method,
            rdy=lambda: True,
            Type=None,
        )
        s.fill_req = CalleeIfcCL(
            method=_fill_req_method,
            rdy=lambda: s._pending_fill_count < len(s._pending_fill_req),
            Type=CPredFillReqV2,
        )
        # ANB entry-alloc path (§3.1 entry): allocate a checkpoint whose
        # stored H0 image is the LIVE GHR read at this cycle (§0 I1).  The
        # stored `ghr` IS the value passed (§1.6.2 `{ghr} -> idx`); bimodal
        # hashes on the PC alone, but the image is part of the contract.
        s.chkpt_alloc = CalleeIfcCL(
            method=lambda req: s._do_chkpt_alloc(req.ghr),
            rdy=lambda: not s._chkpt_full(),
            Type=CPredChkptAllocReq,
        )
        # The finalize's field update into the entry it just allocated.
        def _chkpt_write_method(idx: int, data: BPChkptEntry):
            return s._do_chkpt_write(idx, data)

        s.chkpt_write = CalleeIfcCL(
            method=_chkpt_write_method,
            rdy=lambda: s.chkpt_write_sm.rdy(),
            Type=None,
        )

        # Query set (debug / fv / drain; untyped, as v1).
        def _curr_ghr(tid: int) -> int:
            return s._state_ghr[tid]

        s.curr_ghr = CalleeIfcCL(
            method=_curr_ghr, rdy=lambda: True, Type=None
        )
        s.chkpt_ghr_at = CalleeIfcCL(
            method=lambda tid, idx: s._chkpt_ghr_at(tid, idx),
            rdy=lambda: True,
            Type=None,
        )
        # TAGE-6c.3b: the stored map at `idx` (None for a bimodal entry).
        s.chkpt_payload_at = CalleeIfcCL(
            method=lambda tid, idx: s._chkpt_payload_at(tid, idx),
            rdy=lambda: True,
            Type=None,
        )

        # `ghr` is accepted and IGNORED: bimodal's index is the PC key alone.
        # The argument is kept so the query keeps gshare's signature (§1.6.2
        # "same names and signatures") and a debug caller is portable.
        # cl_check: allow=R20  (per-bank accumulator, not a bounded queue — the
        # slot cannot overflow, so no guard could say anything but True.)
        def _counter_at_method(key, ghr):
            idx = s._counter_index(key)
            bank = s._bank_of_index(idx)
            s._pending_cell_reads[bank] = s._pending_cell_reads[bank] + 1
            value = s._buf_lookup(idx)
            if s._buf_hit(idx, value):
                s._pending_cell_hits[bank] = s._pending_cell_hits[bank] + 1
            return value

        # The waiver belongs to the PORT, not the body: R20 asks whether the
        # `rdy()` guard covers the pending state the method writes, and here the
        # answer is that the state is an unbounded-by-construction per-bank
        # accumulator, so no guard could say anything except True.
        s.counter_at = CalleeIfcCL(  # cl_check: allow=R20
            method=_counter_at_method, rdy=lambda: True, Type=None
        )

        def _window_at_method(keys: List[int], count: int, ghr: int,
                              path_mode: bool = False):
            """ADR-0050 R10: the window read, same port as `GshareV2CL.window_at`.

            `ghr` is accepted and ignored — bimodal's index is PC-only (§1.6.2),
            and the caller is the L2 vetting stage, which passes the window's
            `tag_image` without knowing which engine it was given. §1.8 makes
            either engine a legal cPred-L2, so the surfaces must be interchangeable
            even where one of them has no use for an argument.

            BT4 (companion to T3-alpha): `path_mode` is the same law one
            parameter further — TAGE's `window_at` carries it (its window
            read can be addressed by path), the BPU's TAGE-accept call
            passes it positionally, and a combinational engine has no
            path mode to select, so it is accepted and ignored here too.

            One bank (R10 leaves bimodal unbanked — `cfg_num_banks` is a gshare
            index rule), so the whole window is charged to bank 0: that IS the
            port statement, 16 cells against one bank's read ports.
            """
            # R_FV02: a `range()` bound must be a constant or a cfg value, never
            # `len(...)`; the window's slot count is §1.6.2's fixed 16.
            values = [0] * s._cfg_bl_max
            for i in range(s._cfg_bl_max):
                if i >= count:
                    break
                idx = s._counter_index(keys[i])
                bank = s._bank_of_index(idx)
                s._pending_window_reads[bank] = (
                    s._pending_window_reads[bank] + 1
                )
                values[i] = s._buf_lookup(idx)
                if s._buf_hit(idx, values[i]):
                    s._pending_window_hits[bank] = (
                        s._pending_window_hits[bank] + 1
                    )
            return values

        # The waiver is the same as `counter_at`'s: a per-bank accumulator with no
        # capacity to overflow, so no `rdy()` could say anything except True.
        s.window_at = CalleeIfcCL(  # cl_check: allow=R20
            method=_window_at_method, rdy=lambda: True, Type=None
        )
        def _flush_pipeline_method():
            # BT3-A (latent surface completion): the BPU's cpred_l2
            # surface is polymorphic over {gshare, bimodal, TAGE};
            # the flush command belongs to the TAGE's pipelined
            # stages, and this engine has none -- the command is
            # accepted and does nothing, in the TAGE declaration's
            # own shape (a command, always accepted).
            pass

        # cl_check: allow=R20  (the flush is a command: always accepted)
        s.flush_pipeline = CalleeIfcCL(
            Type=None, method=_flush_pipeline_method, rdy=lambda: True
        )
        def _finalize_path_method(keys):
            # BT4 (T3-alpha, TAGE stage-port facade): the BPU's cpred_l2
            # surface is polymorphic over {gshare, bimodal, TAGE}; the
            # path commands belong to the TAGE's pipelined stages, and
            # this engine has none -- the commands are accepted and do
            # nothing, in the TAGE declaration's own shape.  Never
            # called in this configuration in Python: every BPU call
            # site is is_tage-guarded.
            pass

        def _retry_path_method():
            pass

        def _squash_path_method(ckpt, leading_keys, z_key):
            pass

        # cl_check: allow=R20  (a command: always accepted)
        s.finalize_path = CalleeIfcCL(
            Type=None, method=_finalize_path_method, rdy=lambda: True
        )
        # cl_check: allow=R20  (a command: always accepted)
        s.retry_path = CalleeIfcCL(
            Type=None, method=_retry_path_method, rdy=lambda: True
        )
        # cl_check: allow=R20  (a command: always accepted)
        s.squash_path = CalleeIfcCL(
            Type=None, method=_squash_path_method, rdy=lambda: True
        )

        def _make_window_result() -> Optional[WindowResult]:
            # The stage-3 result slot, typed by this annotated factory
            # (the M1 idiom): the slot's value is None on every cycle --
            # a combinational predictor has no stage-3 result, ever --
            # and None alone cannot carry the type the BPU's guarded
            # reads demand, so the type is stated here, not invented.
            return None

        s._state_window_result = _make_window_result()

        def _window_result_method():
            return s._state_window_result

        def _checkpoint_image_method():
            # The folds of the zero path: a well-defined value of the
            # exact type, computed by the TAGE module's own function.
            return (0, path_folds(0))

        s.window_result = CalleeIfcCL(
            Type=None, method=_window_result_method, rdy=lambda: False
        )
        s.checkpoint_image = CalleeIfcCL(
            Type=None, method=_checkpoint_image_method, rdy=lambda: False
        )

        def _window_accept_method(keys: List[int], count: int,
                                  member_keys: List[int],
                                  path_mode: bool = False):
            # BT5 (T3-delta, cpred_l2 port split facade): the accept
            # read is the TAGE window pipeline's entry; this engine
            # is combinational and never accepts a TAGE window -- the
            # port exists so the BPU's accept port has a stated home
            # in every tree, and it refuses (rdy False).  Never
            # called in this configuration in Python: the accept
            # path is populated only by the TAGE accept leg.
            pass

        def _train_tage_method(key: int, taken: bool, ckpt_idx: int,
                               d6_sat: bool = False) -> bool:
            # BT5 (T3-delta) facade: the TAGE form of the training
            # write -- four scalars with ADR-0050 D5's bool refusal.
            # A non-TAGE engine's honest answer to a TAGE train is
            # the refusal value itself: False, with rdy False.
            return False

        # cl_check: allow=R20  (a facade: never ready, never called here)
        s.window_accept = CalleeIfcCL(
            Type=None, method=_window_accept_method, rdy=lambda: False
        )
        # cl_check: allow=R20  (a facade: never ready, never called here)
        s.train_tage = CalleeIfcCL(
            Type=None, method=_train_tage_method, rdy=lambda: False
        )
        def _checkpoint_empty_req(tid: int) -> bool:
            return s.chkpt_is_empty(tid)

        s.checkpoint_empty_req = CalleeIfcCL(
            method=_checkpoint_empty_req,
            rdy=lambda: True,
            Type=None,
        )
        s.checkpoint_head_req = CalleeIfcCL(
            method=lambda tid: s.chkpt_head(tid), rdy=lambda: True, Type=None
        )

        s._state_counters = [0] * cfg.num_entries

        # ------------------------------------------------------------------
        # @update_once — dispatch (Layer 4)
        # ------------------------------------------------------------------

        @update_once
        def up_process():
            """Initialise the shadows from committed state, then apply the
            buffered operations.

            Intra-`up_process` order is normative (§1.6.2):
            `update_hist` -> `set_ghr` -> `squash_to` -> `train`.  Bimodal's
            `update_hist` arm does not exist (no GHR consumer), so the order
            that remains is `set_ghr` -> `squash_to` (truncation, no register
            write) -> `train` — the g' set by a same-pass `set_ghr` cannot be
            clobbered, because `squash_to` writes no register.
            """
            for i in range(s._cfg_num_entries):
                s._next_counters[i] = s._state_counters[i]
            # 2A.6 T7d: the fill ledger is a SAME-PASS fact, so it is emptied
            # here rather than carried — the fill leg refills it before the
            # arbitration reads it, and a pass that issued no fill must not
            # see the previous pass's cells. `_ledger_idx` needs no clearing:
            # every read of it is bounded by `_ledger_n[bank]`.
            for b in range(s._cfg_num_banks):
                s._ledger_n[b] = 0
            for tid in range(s._cfg_num_threads):
                s._next_ghr[tid] = s._state_ghr[tid]
            for b in range(s._cfg_num_banks):
                s._next_bank_reads[b] = s._state_bank_reads[b]
                s._next_bank_writes[b] = s._state_bank_writes[b]
            s._next_port_read_accesses = s._state_port_read_accesses
            s._next_port_read_collisions = s._state_port_read_collisions
            s._next_port_write_collisions = s._state_port_write_collisions
            s._next_port_rw_conflicts = s._state_port_rw_conflicts
            s._next_port_rmw_reads = s._state_port_rmw_reads
            s._next_port_ops = s._state_port_ops
            s._next_port_train_defers = s._state_port_train_defers
            # D3: the queue is state, so it follows the same shadow discipline as
            # the counters — `up_process` works the copy, `up_bimodal` publishes it.
            # That is also what makes R1's bypass well-defined: a callee read sees the
            # queue as of the previous edge, never one half-rewritten by this pass.
            for e in range(s._cfg_train_buf_entries):
                s._next_train_valid[e] = s._state_train_valid[e]
                s._next_train_idx[e] = s._state_train_idx[e]
                s._next_train_taken[e] = s._state_train_taken[e]
                s._next_train_phase[e] = s._state_train_phase[e]
                s._next_train_value[e] = s._state_train_value[e]
            s._next_train_buf_enqueued = s._state_train_buf_enqueued
            s._next_train_buf_requeued = s._state_train_buf_requeued
            s._next_train_buf_drained = s._state_train_buf_drained
            s._next_train_buf_overflow = s._state_train_buf_overflow
            s._next_train_buf_residual = s._state_train_buf_residual
            s._next_train_buf_peak = s._state_train_buf_peak
            s._next_bypass_hits = s._state_bypass_hits
            for b in range(s._cfg_num_banks):
                s._next_bank_writes_landed[b] = s._state_bank_writes_landed[b]
                s._next_bank_installs[b] = s._state_bank_installs[b]
            s._next_fill_train_collisions = s._state_fill_train_collisions
            s._next_cpred_fills = s._state_cpred_fills
            s._next_fill_burst_peak = s._state_fill_burst_peak
            s._next_fill_train_composed = s._state_fill_train_composed
            s._next_fill_train_deferred = s._state_fill_train_deferred

            # 2A.6 T7b B2b: the retry's history leg. Bimodal has no history-driven
            # index, so the restore installs nothing — but it MUST drain the mark,
            # or the level stays set and the second retry of the run hits the
            # callee's own assert. A no-op that does not consume its input is a
            # deadlock dressed as a port.
            if s._pending_retry_restore:
                s._pending_retry_restore = False

            # set_ghr (corrective §3.4-3).  The port carries no tid (§1.6.2),
            # so the write is implicit-tid — see `_cfg_tid_implicit`.
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_set_ghr_count:
                    s._next_ghr[s._cfg_tid_implicit] = s._pending_set_ghr[i].g
            s._pending_set_ghr_count = 0

            # 2A.6 T7d: §3.9's fill, BEFORE the arbitration. Bimodal ignores
            # `req.ghr` for the same reason it ignores the history everywhere else:
            # the index has no history term to install at.
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_fill_count:
                    s._do_fill(s._pending_fill_req[i])
            s._pending_fill_count = 0

            # train (counter table; routing by cfg_cpred_train_mode, §3.3/D4).
            # ADR-0050 D3: this is the ARBITRATION, not the write. 2A.6 T7d moved
            # the fill leg above it: below, `fill -> update` was only a count, and
            # the later statement overwrote the earlier one.
            s._train_arbitrate()
            s._pending_train_count = 0

            # squash_to: dispatched into the StorageManager (already buffered
            # in Layer 1); nothing to do on the counter table or the register.
            s._pending_squash_to_count = 0

            # ADR-0050 D2: fold THIS cycle's port arrivals into the census, then
            # clear the pending vectors (this block is their last consumer).
            # `reads == accesses + collisions` holds by construction, and a pin
            # reconciles against it, so a bank that quietly stopped being counted
            # cannot pass.
            for b in range(s._cfg_num_banks):
                # `pdrd` = the predict path's demand; `rmw` = the train's own read
                # of the cell it updates. The read port serves the sum, but
                # read-first only BINDS the two against each other, so
                # `port_rw_conflicts` is keyed on `pdrd` — otherwise every train
                # would report a conflict with itself and the column would stop
                # meaning "the predict would have had to wait".
                pdrd = (
                    s._pending_batch_reads[b]
                    + s._pending_cell_reads[b]
                    + s._pending_window_reads[b]
                )
                rmw = s._pending_rmw_reads[b]
                rd = pdrd + rmw
                wr = s._pending_bank_writes[b]
                # ADR-0050 R10: the port CLASS decides what a bank's cycle can
                # serve, and the two classes are different arithmetic, not a
                # constant. Bimodal previously hard-coded the shared-port reading
                # (`accesses = 1 if rd > 0`) whatever it was called, so the same
                # access pattern reported differently in the two engines — which
                # is exactly the two-laws mistake D2's shared census exists to
                # prevent.
                if s._cfg_write_shares_port:
                    # One port, read OR write: a train's RMW is TWO port-cycles
                    # (R9), so `ops` counts the write's read and its write.
                    ops = rd + wr
                    served = 1 if ops > 0 else 0
                    over = ops - 1 if ops > 1 else 0
                else:
                    # Two read ports plus a write port of its own: the write never
                    # competes, so `ops` is the read demand alone.
                    ops = rd
                    if ops >= s._cfg_read_ports:
                        served = s._cfg_read_ports
                    else:
                        served = ops
                    over = (
                        ops - s._cfg_read_ports
                        if ops > s._cfg_read_ports
                        else 0
                    )
                if wr > 1:
                    s._next_port_write_collisions = (
                        s._next_port_write_collisions + wr - 1
                    )
                s._next_port_read_accesses = (
                    s._next_port_read_accesses + served
                )
                if over > 0:
                    s._next_port_read_collisions = (
                        s._next_port_read_collisions + over
                    )
                if pdrd > 0 and wr > 0:
                    s._next_port_rw_conflicts = s._next_port_rw_conflicts + 1
                s._next_bank_reads[b] = s._next_bank_reads[b] + rd
                s._next_bank_writes[b] = s._next_bank_writes[b] + wr
                s._next_port_rmw_reads = s._next_port_rmw_reads + rmw
                s._next_port_ops = s._next_port_ops + ops
                # ADR-0050 R10: on a shared port, a write exists and the demand
                # exceeds the one port, the UPDATE waits (never the prediction).
                # Today this is a count of demand; D3 Phase B turns it into the
                # number of trains actually parked in the bank's buffer.
                if (
                    wr > 0
                    and s._cfg_write_shares_port
                    and ops > s._cfg_read_ports
                ):
                    s._next_port_train_defers = s._next_port_train_defers + (
                        ops - s._cfg_read_ports
                    )
                s._next_bank_writes_landed[b] = (
                    s._next_bank_writes_landed[b]
                    + s._pending_bank_writes_landed[b]
                )
                s._pending_bank_writes_landed[b] = 0
                s._next_bypass_hits = (
                    s._next_bypass_hits
                    + s._pending_batch_hits[b]
                    + s._pending_cell_hits[b]
                    + s._pending_window_hits[b]
                )
                s._pending_batch_hits[b] = 0
                s._pending_cell_hits[b] = 0
                s._pending_window_hits[b] = 0
                s._pending_batch_reads[b] = 0
                s._pending_cell_reads[b] = 0
                s._pending_rmw_reads[b] = 0
                s._pending_window_reads[b] = 0
                s._pending_bank_writes[b] = 0
                # 2A.6 T7b B2b: the fill leg of the census (see `GshareV2CL` for the
                # law; the two engines report the same facts or §7.1's port rule is
                # two rules).
                inst = s._pending_bank_installs[b]
                s._next_bank_installs[b] = s._next_bank_installs[b] + inst
                s._next_cpred_fills = s._next_cpred_fills + inst
                if inst > s._next_fill_burst_peak:
                    s._next_fill_burst_peak = inst
                # The accumulator's last consumer is THIS fold. My first version of
                # the T7d census edit replaced this line instead of keeping it, which
                # left `cpred_fills` re-counting one install every cycle thereafter —
                # caught by a four-tick probe, not by the suite.
                s._pending_bank_installs[b] = 0

            # T7d: the collision is counted at the OCCURRENCE now. B2b charged it at
            # the bank-cycle, which could not tell ruling 1's compose from ruling
            # 2's deferral — and the two are different fates for the same training
            # event, which is exactly what D5 says a name must not blur.
            s._next_fill_train_collisions = (
                s._next_fill_train_composed + s._next_fill_train_deferred
            )

        s.up_process = up_process

        # Constraint: up_process runs after the callee methods that buffer the
        # pending requests (R14a / CL error 14 — without this the schedule is
        # random and the pending_* reads below race the writes).
        s.add_constraints(
            M(s.update_hist_req) < U(up_process),
            M(s.train_req) < U(up_process),
            M(s.set_ghr_req) < U(up_process),
            M(s.squash_to_req) < U(up_process),
            M(s.retry_restore_req) < U(up_process),
            M(s.fill_req) < U(up_process),
        )

        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_bimodal():
            if s.reset:
                s._state_counters = [0] * cfg.num_entries
                s._next_counters = [0] * cfg.num_entries
                s._state_ghr = [0] * cfg.num_threads
                s._next_ghr = [0] * cfg.num_threads
                # §3.7 pending-op hygiene: a request buffered in the reset
                # cycle must be DROPPED, not drained.  `@update_once` runs
                # after the flip and re-applies the pending ops, so leaving
                # them set would let a pre-flush train land in the shadow
                # during the reset cycle itself.
                s._pending_train_req = [None] * _max_pending_updates
                s._pending_train_count = 0
                s._pending_squash_to_req = [None] * _max_pending_updates
                s._pending_squash_to_count = 0
                s._pending_set_ghr = [None] * _max_pending_updates
                s._pending_set_ghr_count = 0
                s._pending_retry_restore = False
                s._pending_fill_req = [None] * _max_pending_updates
                s._pending_fill_count = 0
                # R17: the reset arm restates `construct` exactly, census
                # included — a port census that survives a reset reports a run
                # that never happened.
                s._pending_batch_reads = [0] * s._cfg_num_banks
                s._pending_cell_reads = [0] * s._cfg_num_banks
                s._pending_rmw_reads = [0] * s._cfg_num_banks
                s._pending_window_reads = [0] * s._cfg_num_banks
                s._pending_bank_writes = [0] * s._cfg_num_banks
                s._pending_bank_writes_landed = [0] * s._cfg_num_banks
                s._pending_batch_hits = [0] * s._cfg_num_banks
                s._pending_cell_hits = [0] * s._cfg_num_banks
                s._pending_window_hits = [0] * s._cfg_num_banks
                s._state_bank_writes_landed = [0] * s._cfg_num_banks
                s._next_bank_writes_landed = [0] * s._cfg_num_banks
                s._pending_bank_installs = [0] * s._cfg_num_banks
                s._state_bank_installs = [0] * s._cfg_num_banks
                s._next_bank_installs = [0] * s._cfg_num_banks
                s._state_fill_train_collisions = 0
                s._next_fill_train_collisions = 0
                s._state_cpred_fills = 0
                s._next_cpred_fills = 0
                s._state_fill_burst_peak = 0
                s._next_fill_burst_peak = 0
                s._state_fill_train_composed = 0
                s._next_fill_train_composed = 0
                s._state_fill_train_deferred = 0
                s._next_fill_train_deferred = 0

                # D3: a reset EMPTIES the queue. A train still in flight at the flush
                # point belongs to path space the reset has discarded, and letting its
                # write reach the table afterwards is the same class of defect as a
                # stale row landing in a cleared world.
                s._state_train_valid = [False] * s._cfg_train_buf_entries
                s._state_train_idx = [0] * s._cfg_train_buf_entries
                s._state_train_taken = [0] * s._cfg_train_buf_entries
                s._state_train_phase = [0] * s._cfg_train_buf_entries
                s._state_train_value = [0] * s._cfg_train_buf_entries
                s._next_train_valid = [False] * s._cfg_train_buf_entries
                s._next_train_idx = [0] * s._cfg_train_buf_entries
                s._next_train_taken = [0] * s._cfg_train_buf_entries
                s._next_train_phase = [0] * s._cfg_train_buf_entries
                s._next_train_value = [0] * s._cfg_train_buf_entries
                s._state_train_buf_enqueued = 0
                s._state_train_buf_requeued = 0
                s._state_train_buf_drained = 0
                s._state_train_buf_overflow = 0
                s._state_train_buf_residual = 0
                s._state_train_buf_peak = 0
                s._next_train_buf_enqueued = 0
                s._next_train_buf_requeued = 0
                s._next_train_buf_drained = 0
                s._next_train_buf_overflow = 0
                s._next_train_buf_residual = 0
                s._next_train_buf_peak = 0
                s._state_bypass_hits = 0
                s._next_bypass_hits = 0
                s._state_bank_reads = [0] * s._cfg_num_banks
                s._state_bank_writes = [0] * s._cfg_num_banks
                s._next_bank_reads = [0] * s._cfg_num_banks
                s._next_bank_writes = [0] * s._cfg_num_banks
                s._state_port_read_accesses = 0
                s._state_port_read_collisions = 0
                s._state_port_write_collisions = 0
                s._state_port_rw_conflicts = 0
                s._state_port_rmw_reads = 0
                s._next_port_read_accesses = 0
                s._next_port_read_collisions = 0
                s._next_port_write_collisions = 0
                s._next_port_rw_conflicts = 0
                s._next_port_rmw_reads = 0
                s._state_port_ops = 0
                s._state_port_train_defers = 0
                s._next_port_ops = 0
                s._next_port_train_defers = 0
                # The checkpoint StorageManager seeds its OWN state and
                # shadows in its `@update_ff` reset arm, so no explicit
                # reset call exists here (v1's `_do_reset_chkpt` is a
                # never-invoked hook; the SM self-reset is the real one).
            else:
                for i in range(s._cfg_num_entries):
                    s._state_counters[i] = s._next_counters[i]
                for tid in range(s._cfg_num_threads):
                    s._state_ghr[tid] = s._next_ghr[tid]
                for b in range(s._cfg_num_banks):
                    s._state_bank_reads[b] = s._next_bank_reads[b]
                    s._state_bank_writes[b] = s._next_bank_writes[b]
                    s._state_bank_writes_landed[b] = (
                        s._next_bank_writes_landed[b]
                    )
                    s._state_bank_installs[b] = s._next_bank_installs[b]
                s._state_fill_train_collisions = s._next_fill_train_collisions
                s._state_cpred_fills = s._next_cpred_fills
                s._state_fill_burst_peak = s._next_fill_burst_peak
                s._state_fill_train_composed = s._next_fill_train_composed
                s._state_fill_train_deferred = s._next_fill_train_deferred
                for e in range(s._cfg_train_buf_entries):
                    s._state_train_valid[e] = s._next_train_valid[e]
                    s._state_train_idx[e] = s._next_train_idx[e]
                    s._state_train_taken[e] = s._next_train_taken[e]
                    s._state_train_phase[e] = s._next_train_phase[e]
                    s._state_train_value[e] = s._next_train_value[e]
                s._state_train_buf_enqueued = s._next_train_buf_enqueued
                s._state_train_buf_requeued = s._next_train_buf_requeued
                s._state_train_buf_drained = s._next_train_buf_drained
                s._state_train_buf_overflow = s._next_train_buf_overflow
                s._state_train_buf_residual = s._next_train_buf_residual
                s._state_train_buf_peak = s._next_train_buf_peak
                s._state_bypass_hits = s._next_bypass_hits
                s._state_port_read_accesses = s._next_port_read_accesses
                s._state_port_read_collisions = s._next_port_read_collisions
                s._state_port_write_collisions = s._next_port_write_collisions
                s._state_port_rw_conflicts = s._next_port_rw_conflicts
                s._state_port_rmw_reads = s._next_port_rmw_reads
                s._state_port_ops = s._next_port_ops
                s._state_port_train_defers = s._next_port_train_defers
                # Layer 5 MUST NOT clear the pending counts: @update_ff runs
                # BEFORE @update_once in the CL schedule, so clearing here
                # would destroy the requests the callee methods just buffered.
                # (`up_process` clears them.)

        s.up_bimodal = up_bimodal

        # up_bimodal commits the shadows before up_process overwrites them.
        s.add_constraints(U(up_bimodal) < U(up_process))

    # ------------------------------------------------------------------
    # Internal helpers (not part of the §1.6.2 surface)
    # ------------------------------------------------------------------

    def checkpoint_count(s, tid):
        """Live checkpoint entries for `tid` (debug/trace only: O(N) walk).

        Same helper as v1 `bimodal_cl.py:369` / `gshare_cl.py:621`.
        """
        count = 0
        curr = s.chkpt_head(tid)
        for _ in range(s.chkpt_depth()):
            if curr == StorageManager.INVALID:
                break
            count += 1
            curr = s.chkpt_next_ptr(curr)
        return count

    def _chkpt_full(s):
        """Whether the checkpoint storage has no free entry left."""
        return s.chkpt_is_full()

    def _do_chkpt_alloc(s, ghr):
        """ANB-path checkpoint alloc; returns the index.

        The SM carries a scalar (not a BitStruct) entry, so the H0 image is
        the `{ghr}` the port was given, stored with the `valid` flag as a
        pair — the same shape v1 uses with its `{valid, tid, ghr}` entry.
        """
        return s.chkpt_alloc_sm(
            s._cfg_tid_implicit, BPChkptEntry(valid=True, ghr=ghr)
        )

    def _do_chkpt_write(s, idx, data):
        """Complete an allocated checkpoint entry (TAGE terminal/path map).

        The entry keeps `(valid, ghr, map)` so `_chkpt_ghr_at` reads exactly
        the value the alloc stored.
        """
        assert s.chkpt_write_sm.rdy(), (
            "BimodalV2CL: the checkpoint write buffer refused a finalize field "
            "update; the store's cfg_max_write_entries is under-sized"
        )
        return s.chkpt_write_sm(idx, data)

    # ------------------------------------------------------------------
    # ADR-0050 D3: the per-bank train buffer. One structure with `GshareV2CL`,
    # deliberately not shared code: these two engines are the two implementations
    # of the SAME frozen §1.6.2 surface, and what must be shared is the LAWS — so
    # the saturating step is the contract's `counter_step`, the bank field is the
    # contract's `bank_field`, and what is duplicated here is CL plumbing
    # (`_next_*`/`_state_*` arrays and the pass that moves them), which is exactly
    # what the second engine exists to be a second implementation of.
    # ------------------------------------------------------------------

    def _buf_slot(s, bank, j):
        """Flat slot for queue position `j` of bank `bank`."""
        return bank * s._cfg_train_buf_depth + j

    def _buf_count(s, bank):
        """Occupancy of one bank's queue, off the same-pass working copy.

        Entries are kept contiguous from slot 0, so "queue order" IS "slot order" —
        the identity `_buf_base` folds along.
        """
        n = 0
        for j in range(s._cfg_train_buf_depth):
            if s._next_train_valid[s._buf_slot(bank, j)]:
                n = n + 1
        return n

    def _buf_base(s, bank, upto, idx):
        """D3 clause 2: the value occurrence `upto` composes ONTO.

        A left fold over the committed cell and every OLDER queued occurrence to the
        same cell, in queue order: a phase-1 entry contributes the value its own read
        composed (it has not reached the array yet), a phase-0 entry contributes one
        step. Not a net — `min/max` do not distribute, so [not-taken, taken] on a base
        of 0 folds to 1 while a net-and-clamp gives 0, and the lost update has no
        recovery path (D5).
        """
        # T7d: the fold's base is the WORKING cell, not the committed one. The §3.9
        # fill leg writes `_next_counters` in the same pass as this fold, and a base
        # read from `_state_counters` would step over a repair that had already
        # landed — a lost update, which on a counter is permanent (D5). With no fill
        # in the pass the two are identical: the only other writers of the working
        # copy are a served queue head and an applied train, and both leave the bank
        # busy, so this line cannot see them out of order.
        value = s._next_counters[idx]
        for j in range(s._cfg_train_buf_depth):
            if j >= upto:
                break
            e = s._buf_slot(bank, j)
            if not s._next_train_valid[e]:
                continue
            if s._next_train_idx[e] != idx:
                continue
            if s._next_train_phase[e] == 1:
                value = s._next_train_value[e]
            else:
                value = counter_step(value, s._next_train_taken[e] == 1)
        return value

    def _buf_enqueue(s, bank, idx, taken, phase, value):
        """Park one occurrence at the tail of its bank's queue. Full is an assert.

        The message carries the RATE LAW, because "raise the depth" is the wrong
        advice for the case that actually reaches it: an occurrence costs its bank
        TWO port-cycles (R9) and read-first gives it only the cycles the predict
        left, so a bank needs two idle cycles per arrival. R10's bank count supplies
        idle banks; only an ADVANCING window base supplies idle cycles for a
        PARTICULAR bank.
        """
        free = -1
        for j in range(s._cfg_train_buf_depth):
            cand = s._buf_slot(bank, j)
            if not s._next_train_valid[cand]:
                free = cand
                break
        if free < 0:
            s._next_train_buf_overflow = s._next_train_buf_overflow + 1
            assert False, (
                "BimodalV2CL §7.1/D3: bank "
                f"{bank}'s train buffer is full at depth "
                f"{s._cfg_train_buf_depth}. A dropped training update has no "
                "recovery path (D5), so this is a refusal to represent the access "
                "pattern, not a backpressure state. A train costs TWO port-cycles "
                "and read-first gives it only cycles the predict left, so a bank "
                "needs two idle cycles per arrival: 2 x the window's slots gives "
                "idle BANKS, and only an advancing window base gives a PARTICULAR "
                "bank idle cycles (measured in gshare: 32 banks with a stationary "
                "covering window overflow at depth+1 arrivals, the same count with "
                "moving bases drains to residual 0). If the pattern is a fixed "
                "window, raising the depth postpones this line rather than fixing "
                "the configuration."
            )
        s._next_train_valid[free] = True
        s._next_train_idx[free] = idx
        s._next_train_taken[free] = taken
        s._next_train_phase[free] = phase
        s._next_train_value[free] = value
        return free

    def _buf_pop_head(s, bank):
        """Retire the head and keep the queue contiguous (slot order = age order)."""
        for j in range(s._cfg_train_buf_depth):
            e = s._buf_slot(bank, j)
            if j + 1 < s._cfg_train_buf_depth:
                n = s._buf_slot(bank, j + 1)
                s._next_train_valid[e] = s._next_train_valid[n]
                s._next_train_idx[e] = s._next_train_idx[n]
                s._next_train_taken[e] = s._next_train_taken[n]
                s._next_train_phase[e] = s._next_train_phase[n]
                s._next_train_value[e] = s._next_train_value[n]
            else:
                s._next_train_valid[e] = False

    def _predict_demand(s, bank):
        """The predict path's read demand on this bank, THIS cycle."""
        return (
            s._pending_batch_reads[bank]
            + s._pending_cell_reads[bank]
            + s._pending_window_reads[bank]
        )

    def _buf_lookup(s, idx):
        """R1's bypass: the merged value a read of `idx` returns while a train owns it.

        Reads `_state_train_*` and NOTHING else. A predict read is a callee in the
        combinational phase, and the CL schedule gives no order between
        `M(train_req)` and `M(batch_lookup_req)` within a cycle — merging from
        `_pending_*`/`_next_*` would make the answer depend on that permutation,
        which is #42's defect. Reading the committed queue gives ADR-0021 §7's
        "accepted at N, visible at N+1", and that gate is what licenses depth > 1.
        """
        value = s._state_counters[idx]
        bank = s._bank_of_index(idx)
        for j in range(s._cfg_train_buf_depth):
            e = s._buf_slot(bank, j)
            if not s._state_train_valid[e]:
                continue
            if s._state_train_idx[e] != idx:
                continue
            if s._state_train_phase[e] == 1:
                value = s._state_train_value[e]
            else:
                value = counter_step(value, s._state_train_taken[e] == 1)
        return value

    def _buf_hit(s, idx, value):
        """True when the merged answer differs from the committed cell."""
        return value != s._state_counters[idx]

    def _fill_wrote_cell(s, bank, idx):
        """T7d's test: did a fill in THIS pass write exactly this cell?

        A bounded scan of the bank's own ledger, so its cost is `cells installed
        in this bank this cycle` — the quantity the census reports as
        `fill_burst_peak` (measured 1 at shipped bank counts, 3 on the starved
        bed, which is why it is measured and not assumed). A cell maps to exactly
        one bank, so the caller passes the bank it already routed to.
        """
        for j in range(s._cfg_max_pending_updates):
            if j >= s._ledger_n[bank]:
                break
            if s._ledger_idx[bank * s._cfg_max_pending_updates + j] == idx:
                return True
        return False

    def _train_arbitrate(s):
        """D3 + 2A.6 T7d: what a training occurrence costs its bank, this cycle.

        ONE body for both port classes, because T7d ruling 2 removed the only thing
        that made them two. They used to differ by an early `return`: `2R1W` applied
        every occurrence in the cycle it arrived, on the argument that a write with a
        port of its own cannot be starved — true while a TRAIN was the array's only
        writer. §3.9's retry FILL is a second writer, it wants that same single write
        port, and it may never wait. So the deferral law is stated per WRITER:

          * a PREDICTION withholds a train from a `1RW` bank and never from a `2R1W`
            one (D3 ruling 1, unchanged; `train_buf_peak == 0` on a 2R1W array is
            still reported, it is just no longer guaranteed by the code path);
          * a FILL withholds a train from BOTH, because no port class here has a
            second write port to hand over (T7d ruling 2).

        A FILL AND A TRAIN ON THE SAME CELL ARE NOT A COLLISION AT ALL (T7d ruling
        1): the fill is the base and the step folds onto it, so the pair leaves ONE
        value through the write cycle the fill was going to take anyway, and neither
        writer is lost. That is why the fill leg moved ABOVE this arbitration instead
        of staying below it: below, `fill -> update` was a count and the later
        statement overwrote the earlier one — D5's permanent loss wearing a priority
        law's clothes.

        Service order inside a cycle is queue-head-first, THEN this cycle's arrivals,
        so an older occurrence is never overtaken by a newer one — which is what lets
        the fold in `_buf_base` be a fold in enqueue order.
        """
        port_busy = [False] * s._cfg_num_banks
        before = [0] * s._cfg_num_banks
        for b in range(s._cfg_num_banks):
            before[b] = s._buf_count(b)
            fill_here = s._ledger_n[b] > 0
            if s._cfg_write_shares_port and s._predict_demand(b) > 0:
                # Read-first: the prediction has the cycle and nothing else happens
                # on this bank.
                assert not fill_here, (
                    "BimodalV2CL: bank "
                    + str(b)
                    + " was asked for a prediction read and a §3.9 fill in one "
                    "cycle on a shared port. Read-first says the read wins; 'a fill "
                    "is never droppable' says the write lands; one port cannot obey "
                    "both. Unreachable in every configuration this model composes "
                    "today — the BPU installs into L1, whose class is 2R1W — so this "
                    "names the assumption instead of letting a geometry break it in "
                    "silence."
                )
                port_busy[b] = True
                continue
            e = s._buf_slot(b, 0)
            if not s._next_train_valid[e]:
                continue
            head_idx = s._next_train_idx[e]
            if fill_here and s._fill_wrote_cell(b, head_idx):
                # Ruling 1, at the head of the queue: the head IS one step and the
                # fill is its new base. Left to wait it would land next cycle from a
                # base that no longer exists, undoing the repair with an occurrence
                # that was queued before it.
                s._next_counters[head_idx] = counter_step(
                    s._next_counters[head_idx],
                    s._next_train_taken[e] == 1,
                )
                s._pending_bank_writes_landed[b] = (
                    s._pending_bank_writes_landed[b] + 1
                )
                s._next_train_buf_drained = s._next_train_buf_drained + 1
                s._next_fill_train_composed = s._next_fill_train_composed + 1
                s._buf_pop_head(b)
                continue
            if fill_here:
                # Ruling 2: the fill holds the write port and this head wants it for
                # a different cell, so the head waits. `train_buf_requeued` already
                # prices the waiting cycle; this counts the ask.
                s._next_fill_train_deferred = s._next_fill_train_deferred + 1
                port_busy[b] = True
                continue
            if s._next_train_phase[e] == 0:
                # The head owes its read. Serve it, compose, leave it at phase 1.
                # A `2R1W` bank reaches this only through `_do_fill`'s demotion: that
                # class enqueues already-composed (its read port is free), so a
                # phase-0 entry there is one whose base a fill replaced from under it.
                base = s._buf_base(b, 0, head_idx)
                s._next_train_value[e] = counter_step(
                    base, s._next_train_taken[e] == 1
                )
                s._next_train_phase[e] = 1
                port_busy[b] = True
                continue
            # The head owes its write. This is the ONLY line in the engine that lets
            # a queued train reach the array, so `bank_writes_landed` means "writes
            # that landed" by construction rather than by restatement.
            s._next_counters[head_idx] = s._next_train_value[e]
            s._pending_bank_writes_landed[b] = (
                s._pending_bank_writes_landed[b] + 1
            )
            s._next_train_buf_drained = s._next_train_buf_drained + 1
            s._buf_pop_head(b)
            port_busy[b] = True
        for b in range(s._cfg_num_banks):
            # A queued occurrence that survived this cycle without advancing is a
            # cycle of latency on the counter.
            if before[b] > 0 and s._buf_count(b) >= before[b]:
                s._next_train_buf_requeued = s._next_train_buf_requeued + 1

        for i in range(s._cfg_max_pending_updates):
            if i >= s._pending_train_count:
                break
            req = s._pending_train_req[i]
            if req is None:
                continue
            idx = s._counter_index(req.key)
            bank = s._bank_of_index(idx)
            taken = 1 if req.taken else 0
            # Demand is charged whether or not the port serves it: `port_reads`
            # counts it and `port_train_defers` is computed from it, so charging
            # only landings would zero the column D3 exists to explain. The queue
            # changes the landing, not the ask.
            s._pending_rmw_reads[bank] = s._pending_rmw_reads[bank] + 1
            s._pending_bank_writes[bank] = s._pending_bank_writes[bank] + 1
            if s._fill_wrote_cell(bank, idx):
                # Ruling 1: one value, one write cycle — the fill's own. The base is
                # `_next_counters[idx]`, which the fill leg above already wrote.
                s._next_counters[idx] = counter_step(
                    s._next_counters[idx], taken == 1
                )
                s._pending_bank_writes_landed[bank] = (
                    s._pending_bank_writes_landed[bank] + 1
                )
                s._next_fill_train_composed = s._next_fill_train_composed + 1
                continue
            if port_busy[bank] or s._ledger_n[bank] > 0:
                # Either the class withholds the cycle from a prediction, or a fill
                # holds its write port. The occurrence waits, and waiting is not
                # losing: this is the leg where D5's "a lost counter occurrence is
                # permanent" is discharged by a queue instead of by a count.
                if s._ledger_n[bank] > 0:
                    s._next_fill_train_deferred = (
                        s._next_fill_train_deferred + 1
                    )
                if s._cfg_write_shares_port:
                    # It still owes BOTH cycles, so park it unread.
                    s._buf_enqueue(bank, idx, taken, 0, 0)
                else:
                    # The read port is free, so do the read now and leave only the
                    # write waiting: a 2R1W deferral costs one cycle, not two.
                    base = s._buf_base(bank, s._buf_count(bank), idx)
                    s._buf_enqueue(
                        bank, idx, taken, 1, counter_step(base, taken == 1)
                    )
                s._next_train_buf_enqueued = s._next_train_buf_enqueued + 1
                continue
            if s._cfg_write_shares_port:
                # The bank is free: this cycle is the RMW's READ. Compose over the
                # cell plus everything older in the queue, park the entry at phase
                # 1, and let the next served cycle write it.
                base = s._buf_base(bank, s._buf_count(bank), idx)
                s._buf_enqueue(
                    bank, idx, taken, 1, counter_step(base, taken == 1)
                )
                port_busy[bank] = True
                continue
            # 2R1W with its write port free: the occurrence applies in full in the
            # cycle it arrives, exactly as before D3. `_do_train` charges the landing
            # and nothing else, because the two demand lines above already did.
            s._do_train(req)

        peak = 0
        residual = 0
        for b in range(s._cfg_num_banks):
            n = s._buf_count(b)
            residual = residual + n
            if n > peak:
                peak = n
        s._next_train_buf_residual = residual
        if peak > s._next_train_buf_peak:
            s._next_train_buf_peak = peak

    def _do_fill(s, req):
        """2A.6 T7b B2b: install ONE cell (see `GshareV2CL._do_fill` for the law).

        A fill is a write, not a read-modify-write, so it charges no RMW read and
        needs no place in D3's buffer. `req.ghr` is accepted and unused: bimodal's
        index is the PC alone (§1.6.2), which is the same reason its
        `update_hist_req` is a no-op — the frozen surface carries the field for the
        engine that needs it.
        """
        idx = s._counter_index(req.key)
        bank = s._bank_of_index(idx)
        s._pending_bank_installs[bank] = s._pending_bank_installs[bank] + 1
        # T7d: record the cell BEFORE writing it, so the arbitration that runs
        # after this leg can tell a train that COMPOSES onto this value from
        # one that must WAIT for the port it takes. The bound is the fill
        # leg's own capacity; a retry naming the same cell twice writes two
        # entries, which is harmless because the lookup asks "was this cell
        # written", never "how many times".
        n = s._ledger_n[bank]
        assert n < s._cfg_max_pending_updates, (
            f"BimodalV2CL: bank {bank} fill ledger full at {n} \u2014 the "
            "fill leg cannot have issued more cells than its own pending "
            "bound, so this is an accounting bug, not backpressure"
        )
        s._ledger_idx[bank * s._cfg_max_pending_updates + n] = idx
        s._ledger_n[bank] = n + 1
        s._next_counters[idx] = req.value
        # T7d ruling 1, for the occurrences ALREADY in the queue. A phase-1 entry
        # carries a value its own read composed from the cell as it was then; this
        # fill has just replaced that cell, so the stored value is stale and
        # writing it later would undo the repair with an occurrence queued before
        # it. Demoting to phase 0 makes the serve re-read the base through
        # `_buf_base`, which starts at the filled cell — the step survives and
        # folds onto the right value. Phase-0 entries need nothing: never composed.
        for j in range(s._cfg_train_buf_depth):
            e = s._buf_slot(bank, j)
            if (
                s._next_train_valid[e]
                and s._next_train_idx[e] == idx
                and s._next_train_phase[e] == 1
            ):
                s._next_train_phase[e] = 0

    def _do_train(s, req):
        """Apply one training occurrence to the counter shadow.

        One writer, unconditionally: ADR-0048 leaves the RESOLVE as the only
        training event in the model, so there is no mode to route between and no
        `squashed` flag to read -- the deleted flag decided WHETHER a write
        happened at the site that had already committed to it, which is the class
        of silent discard P2.8 removed.

        ADR-0050 D6 asks the same question one level up and answers it in the
        caller, not here: the no-op train is withheld BEFORE this port is called,
        because the only thing that can prove a 2-bit cell is already saturated is
        the read of it, and that read is the access the suppression exists to
        avoid.  So `req` carries no filter field and this function has one job.
        """
        idx = s._counter_index(req.key)
        bank = s._bank_of_index(idx)
        # T7d: the DEMAND lines moved to `_train_arbitrate`'s arrival loop, which
        # charges them before it decides what the port does. What stays here is the
        # landing, so `port_writes - port_writes_landed` is still the backlog.
        s._pending_bank_writes_landed[bank] = (
            s._pending_bank_writes_landed[bank] + 1
        )
        counter = s._next_counters[idx]
        s._next_counters[idx] = counter_step(counter, req.taken)

    def _chkpt_ghr_at(s, tid, idx):
        """Stored H0 image at `idx`, or None when the slot is not live."""
        if 0 <= idx < s.chkpt_depth():
            entry = s.chkpt_get_by_index(idx)
            if entry is not None and entry.valid:
                return entry.ghr
        return None

    def _chkpt_payload_at(s, tid, idx):
        """The TAGE map stored at `idx`, or None (bimodal carries the prefix)."""
        if 0 <= idx < s.chkpt_depth():
            entry = s.chkpt_get_by_index(idx)
            if entry is not None and entry.valid and entry.ckpt is not None:
                return entry.ckpt
        return None

    def _counter_index(s, key):
        """Bimodal index: the PC-derived key alone — no GHR feeding the hash.

        v1 `bimodal_cl.py` uses `(pc >> inst_shift) % num_entries` on the raw
        pc; v2's key is already the caller-derived `last2byte_key(pc, size)`,
        so the shift is not re-applied.  The §1.6.2 slot fold (`key[1]`, S21)
        IS applied: bimodal has the same 4-byte-group alias this removes, and
        no history to distinguish the pair, so it needs the fold more than
        gshare does.

        ADR-0050 D3 Phase A adds the bank partition, and it is ONE expression
        with gshare's: the low `bank_bits` index bits are the PC's slot field
        from the contract's `bank_field()` (R10's fold — parity in the field's
        TOP bit, so a 4-byte-aligned key cannot leave half the banks dead), and
        the fold is reduced into the WITHIN-BANK space and shifted strictly above
        it. Reduce-then-shift rather than shift-then-reduce stays load-bearing for
        the same reason gshare states it: discarding the hash's low `bank_bits`
        drops exactly the entropy that separates adjacent groups.

        At `bank_bits == 0` the expression below reduces to §1.6.2's rule
        verbatim, which is what makes the default one-bank table unchanged to the
        bit — a reduction the port-surface pin holds, not a claim in prose.
        """
        group = key >> s._cfg_inst_shift
        if (key >> 1) & 1:
            group ^= s._cfg_slot_fold
        b = s._cfg_bank_bits
        if b == 0:
            return group % s._cfg_num_entries
        bank = bank_field(key, 1 << b, s._cfg_inst_shift)
        above = group % (s._cfg_num_entries >> b)
        return (above << b) | bank

    def _bank_of_index(s, idx):
        """ADR-0050 D2: which bank owns this index — the PORT's question.

        A projection rather than a second hash, exactly as gshare's:
        `_counter_index` puts the PC's slot field in the LOW `bank_bits` and
        applies the fold strictly above it, so `idx & mask` recovers the bank and
        nothing else can. An unbanked table (`bank_bits == 0`, mask 0) answers
        "bank 0" for every cell — the same code path, one bank, all the traffic on
        it. This is the function whose old docstring promised it would be the only
        thing to change when the index gained a bank field; D3 Phase A is that day.
        """
        return idx & s._cfg_bank_mask

    def get_perf(s):
        """ADR-0050 D2: the array's own port census (see `GshareV2CL.get_perf`)."""
        reads = 0
        writes = 0
        landed = 0
        for b in range(s._cfg_num_banks):
            reads = reads + s._state_bank_reads[b]
            writes = writes + s._state_bank_writes[b]
            landed = landed + s._state_bank_writes_landed[b]
        return {
            "num_banks": s._cfg_num_banks,
            "bank_reads": list(s._state_bank_reads),
            "bank_writes": list(s._state_bank_writes),
            "port_reads": reads,
            "port_writes": writes,
            "port_rmw_reads": s._state_port_rmw_reads,
            "port_read_accesses": s._state_port_read_accesses,
            "port_read_collisions": s._state_port_read_collisions,
            "port_write_collisions": s._state_port_write_collisions,
            "port_rw_conflicts": s._state_port_rw_conflicts,
            # ADR-0050 R10: the key SET is the port surface. An engine missing
            # `port_ops` cannot be asked whether its shared port saturated, so the
            # two engines report the same names whether or not a given geometry
            # ever drives them past zero.
            "port_ops": s._state_port_ops,
            "port_train_defers": s._state_port_train_defers,
            "port_class": s._cfg_port_class,
            "read_ports": s._cfg_read_ports,
            # ADR-0050 D3: the same key vocabulary as `GshareV2CL.get_perf`. The
            # columns may all read zero at an unbanked 2R1W geometry, and that is
            # the measurement rather than an absence — an engine that cannot report
            # them cannot be shown to defer nothing.
            "port_writes_landed": landed,
            "bank_writes_landed": list(s._state_bank_writes_landed),
            # 2A.6 T7b B2b: the §3.9 fill leg — the SAME three keys as
            # `GshareV2CL.get_perf`, or §7.1's port law reads as one rule per engine.
            "bank_installs": list(s._state_bank_installs),
            "cpred_fills": s._state_cpred_fills,
            "fill_burst_peak": s._state_fill_burst_peak,
            "fill_train_composed": s._state_fill_train_composed,
            "fill_train_deferred": s._state_fill_train_deferred,
            "fill_train_collisions": s._state_fill_train_collisions,
            "train_buf_depth": s._cfg_train_buf_depth,
            "train_buf_enqueued": s._state_train_buf_enqueued,
            "train_buf_requeued": s._state_train_buf_requeued,
            "train_buf_drained": s._state_train_buf_drained,
            "train_buf_overflow": s._state_train_buf_overflow,
            "train_buf_residual": s._state_train_buf_residual,
            "train_buf_peak": s._state_train_buf_peak,
            "bypass_hits": s._state_bypass_hits,
        }
