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

from pymtl3 import *

from .interfaces.bpu_cpred_ifc_v2 import (
    CPredBatchLookupReq,
    CPredBatchLookupResp,
    CPredChkptAllocReq,
    CPredSetGhrReq,
    CPredSquashToReqV2,
    CPredTrainReqV2,
    CPredUpdateHistReqV2,
    sat_in_dir,
    slot_fold_for,
)
from .storage_manager_cl import StorageManager


class BimodalV2CL(Component):
    """Bimodal conditional predictor (v2 port surface)."""

    def construct(
        s,
        cfg_num_entries=4096,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_hist_depth=64,
        cfg_max_pending_updates=None,
    ):
        s._cfg_num_entries = cfg_num_entries
        s._cfg_inst_shift = cfg_inst_shift
        # §1.6.2 / S21: the odd fold term, reduced into this table's addresses.
        s._cfg_slot_fold = slot_fold_for(cfg_num_entries)
        s._cfg_num_threads = cfg_num_threads
        s._cfg_hist_depth = cfg_hist_depth
        if cfg_max_pending_updates is None:
            cfg_max_pending_updates = cfg_hist_depth + 4
        s._cfg_max_pending_updates = cfg_max_pending_updates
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
            cfg_depth=cfg_hist_depth,
            cfg_num_threads=cfg_num_threads,
            cfg_entry_factory=lambda: None,
            cfg_max_allocs_per_cycle=8,
        )

        # NOTE: the SM-forwarding port is `chkpt_alloc_sm`, NOT `chkpt_alloc`:
        # the §1.6.2 port surface owns that name ({ghr} -> idx, ANB path).
        s.chkpt_alloc_sm = CallerIfcCL()
        s.chkpt_alloc_sm //= s.chkpt.alloc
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
        s._pending_train_req = [None] * cfg_max_pending_updates
        s._pending_train_count = 0
        s._pending_squash_to_req = [None] * cfg_max_pending_updates
        s._pending_squash_to_count = 0
        s._pending_set_ghr = [None] * cfg_max_pending_updates
        s._pending_set_ghr_count = 0

        # --- Next-state shadows (written by @update_once, committed by
        #     @update_ff) ---
        s._next_counters = [0] * cfg_num_entries
        s._next_ghr = [0] * cfg_num_threads
        # ADR-0050 D4 IN SHADOW — censuses only, no suppression (2A.8d).
        # Committed GHR image, per thread.  Bimodal does not feed the GHR
        # into its index; this image is the H0 a `chkpt_alloc` snapshots and a
        # `chkpt_ghr_at` reads back (§1.6.2).  Seeded in BOTH images on reset
        # (§3.7).
        s._state_ghr = [0] * cfg_num_threads

        # --- ADR-0050 D2: the per-bank PORT census --------------------------
        # Same four facts as `GshareV2CL`, same shape, so the two engines report
        # identical traffic for identical access patterns — an engine-dependent
        # port number would make the §7.1 law two laws, which is the mistake D4's
        # shared `sat_in_dir` exists to prevent.
        #
        # Bimodal has ONE bank and it is NOT a knob: §1.6.2's normative index rule
        # has no bank field for either engine today, and the banked variant exists
        # only in gshare's L2 geometry (ADR-0049 §10/S21b). Whether cPred-L1 banks
        # at all is ADR-0050 D2's open residual, so the census is written against
        # `num_banks` and the answer is an index-rule change, not a rewrite here.
        s._cfg_num_banks = 1
        s._cfg_bank_mask = 0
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
        s._state_bank_reads = [0] * s._cfg_num_banks
        s._state_bank_writes = [0] * s._cfg_num_banks
        s._next_bank_reads = [0] * s._cfg_num_banks
        s._next_bank_writes = [0] * s._cfg_num_banks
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

        # ------------------------------------------------------------------
        # CalleeIfcCL method bodies (Layer 1 — combinational)
        # ------------------------------------------------------------------

        def _update_hist_req_method(req):
            """NO-OP: bimodal has no GHR, so there is no consumer for the bit.

            §1.6.2 lists `update_hist_req` on the frozen surface, so the port
            exists and accepts (v1 `bimodal_cl.py:196` has the same shape).
            Documented, not an oversight: the caller cannot tell bimodal from
            gshare by port shape — which is the point of a frozen surface.
            """
            pass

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

        def _train_req_method(req):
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

        def _set_ghr_req_method(req):
            """Buffer `{g}` (corrective §3.4-3) for `up_process`."""
            slot = s._pending_set_ghr_count
            assert slot < s._cfg_max_pending_updates, (
                f"BimodalV2CL: pending set_ghr buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            s._pending_set_ghr[slot] = req
            s._pending_set_ghr_count = slot + 1

        def _squash_to_req_method(req):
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
                    s._pending_batch_reads[
                        s._bank_of_index(idx)
                    ] = s._pending_batch_reads[s._bank_of_index(idx)] + 1
                    counter = s._state_counters[idx]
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
        # ANB entry-alloc path (§3.1 entry): allocate a checkpoint whose
        # stored H0 image is the LIVE GHR read at this cycle (§0 I1).  The
        # stored `ghr` IS the value passed (§1.6.2 `{ghr} -> idx`); bimodal
        # hashes on the PC alone, but the image is part of the contract.
        s.chkpt_alloc = CalleeIfcCL(
            method=lambda req: s._do_chkpt_alloc(req.ghr),
            rdy=lambda: not s._chkpt_full(),
            Type=CPredChkptAllocReq,
        )

        # Query set (debug / fv / drain; untyped, as v1).
        s.curr_ghr = CalleeIfcCL(
            method=lambda tid: s._state_ghr[tid], rdy=lambda: True, Type=None
        )
        s.chkpt_ghr_at = CalleeIfcCL(
            method=lambda tid, idx: s._chkpt_ghr_at(tid, idx),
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
            return s._state_counters[idx]

        # The waiver belongs to the PORT, not the body: R20 asks whether the
        # `rdy()` guard covers the pending state the method writes, and here the
        # answer is that the state is an unbounded-by-construction per-bank
        # accumulator, so no guard could say anything except True.
        s.counter_at = CalleeIfcCL(  # cl_check: allow=R20
            method=_counter_at_method, rdy=lambda: True, Type=None
        )

        def _window_at_method(keys, count, ghr):
            """ADR-0050 R10: the window read, same port as `GshareV2CL.window_at`.

            `ghr` is accepted and ignored — bimodal's index is PC-only (§1.6.2),
            and the caller is the L2 vetting stage, which passes the window's
            `tag_image` without knowing which engine it was given. §1.8 makes
            either engine a legal cPred-L2, so the surfaces must be interchangeable
            even where one of them has no use for an argument.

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
                values[i] = s._state_counters[idx]
            return values

        # The waiver is the same as `counter_at`'s: a per-bank accumulator with no
        # capacity to overflow, so no `rdy()` could say anything except True.
        s.window_at = CalleeIfcCL(  # cl_check: allow=R20
            method=_window_at_method, rdy=lambda: True, Type=None
        )
        s.checkpoint_empty_req = CalleeIfcCL(
            method=lambda tid: s.chkpt_is_empty(tid), rdy=lambda: True, Type=None
        )
        s.checkpoint_head_req = CalleeIfcCL(
            method=lambda tid: s.chkpt_head(tid), rdy=lambda: True, Type=None
        )

        s._state_counters = [0] * cfg_num_entries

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

            # set_ghr (corrective §3.4-3).  The port carries no tid (§1.6.2),
            # so the write is implicit-tid — see `_cfg_tid_implicit`.
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_set_ghr_count:
                    s._next_ghr[s._cfg_tid_implicit] = s._pending_set_ghr[i].g
            s._pending_set_ghr_count = 0

            # train (counter table; routing by cfg_cpred_train_mode, §3.3/D4)
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_train_count:
                    s._do_train(s._pending_train_req[i])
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
                if rd > 0:
                    s._next_port_read_accesses = (
                        s._next_port_read_accesses + 1
                    )
                if rd > 1:
                    s._next_port_read_collisions = (
                        s._next_port_read_collisions + rd - 1
                    )
                if wr > 1:
                    s._next_port_write_collisions = (
                        s._next_port_write_collisions + wr - 1
                    )
                if pdrd > 0 and wr > 0:
                    s._next_port_rw_conflicts = (
                        s._next_port_rw_conflicts + 1
                    )
                s._next_bank_reads[b] = s._next_bank_reads[b] + rd
                s._next_bank_writes[b] = s._next_bank_writes[b] + wr
                s._next_port_rmw_reads = s._next_port_rmw_reads + rmw
                s._pending_batch_reads[b] = 0
                s._pending_cell_reads[b] = 0
                s._pending_rmw_reads[b] = 0
                s._pending_window_reads[b] = 0
                s._pending_bank_writes[b] = 0

        s.up_process = up_process

        # Constraint: up_process runs after the callee methods that buffer the
        # pending requests (R14a / CL error 14 — without this the schedule is
        # random and the pending_* reads below race the writes).
        s.add_constraints(
            M(s.update_hist_req) < U(up_process),
            M(s.train_req) < U(up_process),
            M(s.set_ghr_req) < U(up_process),
            M(s.squash_to_req) < U(up_process),
        )

        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_bimodal():
            if s.reset:
                s._state_counters = [0] * cfg_num_entries
                s._next_counters = [0] * cfg_num_entries
                s._state_ghr = [0] * cfg_num_threads
                s._next_ghr = [0] * cfg_num_threads
                # §3.7 pending-op hygiene: a request buffered in the reset
                # cycle must be DROPPED, not drained.  `@update_once` runs
                # after the flip and re-applies the pending ops, so leaving
                # them set would let a pre-flush train land in the shadow
                # during the reset cycle itself.
                s._pending_train_req = [None] * cfg_max_pending_updates
                s._pending_train_count = 0
                s._pending_squash_to_req = [None] * cfg_max_pending_updates
                s._pending_squash_to_count = 0
                s._pending_set_ghr = [None] * cfg_max_pending_updates
                s._pending_set_ghr_count = 0
                # R17: the reset arm restates `construct` exactly, census
                # included — a port census that survives a reset reports a run
                # that never happened.
                s._pending_batch_reads = [0] * s._cfg_num_banks
                s._pending_cell_reads = [0] * s._cfg_num_banks
                s._pending_rmw_reads = [0] * s._cfg_num_banks
                s._pending_window_reads = [0] * s._cfg_num_banks
                s._pending_bank_writes = [0] * s._cfg_num_banks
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
                s._state_port_read_accesses = s._next_port_read_accesses
                s._state_port_read_collisions = s._next_port_read_collisions
                s._state_port_write_collisions = s._next_port_write_collisions
                s._state_port_rw_conflicts = s._next_port_rw_conflicts
                s._state_port_rmw_reads = s._next_port_rmw_reads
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
        return s.chkpt_alloc_sm(s._cfg_tid_implicit, (True, ghr))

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
        s._pending_rmw_reads[bank] = s._pending_rmw_reads[bank] + 1
        s._pending_bank_writes[bank] = s._pending_bank_writes[bank] + 1
        counter = s._next_counters[idx]
        if req.taken:
            s._next_counters[idx] = min(counter + 1, 3)
        else:
            s._next_counters[idx] = max(counter - 1, 0)

    def _chkpt_ghr_at(s, tid, idx):
        """Stored H0 image at `idx`, or None when the slot is not live."""
        if 0 <= idx < s.chkpt_depth():
            entry = s.chkpt_get_by_index(idx)
            if entry is not None and entry[0]:
                return entry[1]
        return None

    def _counter_index(s, key):
        """Bimodal index: the PC-derived key alone — no GHR feeding the hash.

        v1 `bimodal_cl.py` uses `(pc >> inst_shift) % num_entries` on the raw
        pc; v2's key is already the caller-derived `_last2byte_key(pc, size)`,
        so the shift is not re-applied.  The §1.6.2 slot fold (`key[1]`, S21)
        IS applied: bimodal has the same 4-byte-group alias this removes, and
        no history to distinguish the pair, so it needs the fold more than
        gshare does.
        """
        group = key >> s._cfg_inst_shift
        if (key >> 1) & 1:
            group ^= s._cfg_slot_fold
        return group % s._cfg_num_entries

    def _bank_of_index(s, idx):
        """ADR-0050 D2: which bank owns this index — the PORT's question.

        Bimodal's index has no bank field (§1.6.2's rule, unchanged for this
        engine), so this is the constant 0 and the whole table is ONE bank. It
        exists as a named projection so the census code is identical to gshare's:
        the day the index gains a bank field, only this function changes.
        """
        return idx & s._cfg_bank_mask

    def get_perf(s):
        """ADR-0050 D2: the array's own port census (see `GshareV2CL.get_perf`)."""
        reads = 0
        writes = 0
        for b in range(s._cfg_num_banks):
            reads = reads + s._state_bank_reads[b]
            writes = writes + s._state_bank_writes[b]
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
        }
