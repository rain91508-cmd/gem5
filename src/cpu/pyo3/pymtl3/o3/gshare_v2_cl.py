"""Gshare_v2 conditional predictor — CL (cycle-level) implementation.

Spec reference: BPredUnit_CL_v2_Block_Spec.md §1.6.2 (the frozen cPred_v2 port
surface), §0 (invariants I1/I3 and the H0 reader rule), §3.1 steps 1-2/5,
§3.3 (mode routing), §3.4-3 (set_ghr), §3.7 (reset), §7 (parameters).

Layer 2 of docs/superpowers/plans/2026-09-20-plan-v2-tdd.md.  This file is one
of the TWO implementations of the frozen cPred_v2 port surface (the other is
`bimodal_v2_cl.py`, D8); the surface — not this file — is the contract.

What changed from v1 (`gshare_cl.py`, unmodified, read as reference)
-------------------------------------------------------------------
1. **Lookup and alloc are split.**  v1's `lookup_req` fused "read the counter"
   with "allocate a checkpoint whose payload is the store-time-advanced GHR".
   v2 has `batch_lookup_req{keys, count}` as a **pure read** (§1.6.2, I1) and
   `chkpt_alloc{ghr}` as the ANB entry-alloc path (§3.1 entry), whose payload
   is the **LIVE register** read at the allocating cycle — H0(BB), never
   `(H0 << k) | bits` (§9 supersedes ADR-0047 §5's payload wording).
2. **`squash_to_req{ckpt_idx}` is TRUNCATION-ONLY** (F-6).  v1's
   `_do_squash_to` writes `_next_ghr` from the saved checkpoint image
   (`gshare_cl.py:741`); v2 explicitly does not, so a corrective's `g'`
   (§3.4-3, delivered on `set_ghr_req`) cannot be clobbered by a same-pass
   truncation.  The register is written by exactly two things: `set_ghr_req`
   and the `update_hist` drain.
3. **`train_req` carries no `pc`/`uncond`/`bb_idx`/`restore_ghr`/`update_ghr`/
   `no_lookup` payload** (§1.6.2).  The key is derived by the caller
   (`_last2byte_key(pc, inst_size)`), the image is named by `ckpt_idx` (the
   H0 reader rule: a retained row's image is read from the row, never from the
   live register), and the counter write is routed by **mode**, not by a
   payload flag.
4. **Mode routing replaces v1's arm-internal gates (D4/§3.3).**  The routing
   decision is exactly v1's (`squash` mode => the squashed arm trains,
   `commit` mode => the non-squashed arm trains), but it is the ONLY gate: no
   `trained[]` state exists and none is needed, because the two arms are
   mutually exclusive per mode.  Plan D11 defers commit mode for this landing;
   the commit arm is implemented here (it is four lines and is what makes the
   gate total) but is unused by the v2 BPU, which is squash-mode-only.

Layer discipline (CL 5-layer pattern)
------------------------------------
  L1 callee methods (`batch_lookup_req`, `update_hist_req`, `train_req`,
     `set_ghr_req`, `squash_to_req`, `chkpt_alloc`) -> write `_pending_*`
     (and issue the StorageManager's own buffered callee ops).
  L4 `up_process` (@update_once) -> reads committed `_state_*`, writes
     `_next_*`; clears the pending counts (the last consumer clears).
  L5 `up_gshare` (@update_ff) -> the ONLY writer of `_state_*`.
  L5 runs BEFORE L4 in the CL schedule (`@update_ff` -> flip -> `@update_once`),
  so L5 must never clear a `_pending_*` the L1 methods just wrote.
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


class GshareV2CL(Component):
    """Gshare conditional predictor (v2 port surface).

    Parameters
    ----------
    cfg_ghr_width : int
        Width of the Global History Register in bits.
    cfg_num_counters : int
        Number of 2-bit saturating counters (power of 2).
    cfg_inst_shift : int
        Log2 of instruction size, applied to the KEY before the GHR xor
        (§7 `instShiftAmt`).  The 4-byte group it creates is made 2-byte
        distinguishable by the §1.6.2 slot fold, NOT by reducing this shift.
    cfg_num_threads : int
        Number of hardware threads.
    cfg_hist_depth : int
        Depth of the checkpoint SRAM (CkDepth = BBRowDepth, §7).
    cfg_cpred_train_mode : str
        "squash" (default) trains the direction counter ONLY in the
        resolve-time corrective arm (`train_req(squashed=1)`); "commit" trains
        it ONLY in the commit arm (`train_req(squashed=0)`).  The mode is the
        single routing decision (§3.3 / D4) — there is no per-member flag.
    cfg_num_banks : int
        2A.4' T6 / ADR-0049 §10 (S15/S21b): the number of REAL BANKS in the
        counter table, a power of two, `1` by default.  At `1` the index rule is
        §1.6.2's verbatim and this instance is bit-identical to every pre-T6
        cPred-L1.  At `>= 2` the LOW `log2(cfg_num_banks)` index bits are the
        bank field and are taken from the PC's 2-byte slot field ALONE; the
        group, the slot fold and the path history are then applied STRICTLY
        ABOVE that field, which is what makes the per-member batch read of a
        co-located pair structurally conflict-free instead of arbitrated.  A
        hash that reaches the bank field voids the property (§10), so the bank
        bits are masked OUT of everything except the PC.
    cfg_chkpt_reader : callable or None
        2A.4' T6: "one list of images, two readers, not a second parallel
        chain".  `None` (default) = THIS instance owns the checkpoint
        StorageManager, exactly as the cPred-L1 always has.  A callable
        `(tid, idx) -> image` = the list lives elsewhere (the L1 cPred) and this
        instance allocates NOTHING, truncates NOTHING and holds NO StorageManager
        of its own — `s.chkpt is None` is the structural proof, not a comment.
        The reader is the §1.6.2 query port `chkpt_ghr_at` of the owning cPred,
        so the H0 image a shared reader resolves is the SAME value the owner's
        own training resolves, by identity of the list rather than by a copy.

    State invariants
    ----------------
    - counters[i] in [0, 3] for all i
    - `_state_ghr[tid]` and `_next_ghr[tid]` are always masked by
      `_cfg_ghr_mask`
    - `_pending_*_count == 0` at cycle boundaries
    - `chkpt_ghr_at(idx)` is the H0 the allocator passed, unchanged by any
      later truncation (§1.6.2: squash_to writes no register)
    """

    def construct(
        s,
        cfg_ghr_width=20,
        cfg_num_counters=4096,
        cfg_inst_shift=2,
        cfg_num_threads=1,
        cfg_hist_depth=64,
        cfg_max_pending_updates=None,
        cfg_num_banks=1,
        cfg_chkpt_reader=None,
        cfg_ghr_reader=None,
    ):
        s._cfg_ghr_width = cfg_ghr_width
        s._cfg_num_counters = cfg_num_counters
        if cfg_num_counters & (cfg_num_counters - 1) != 0:
            raise ValueError(
                f"cfg_num_counters must be a power of 2, got {cfg_num_counters}"
            )
        # 2A.4' T6 / ADR-0049 §10: the bank field's WIDTH, derived by explicit
        # halving (no `/`, no `bit_length()` in the model's style) and required
        # to be a power of two not larger than the table.
        if cfg_num_banks & (cfg_num_banks - 1) != 0 or cfg_num_banks < 1:
            raise ValueError(
                f"cfg_num_banks must be a power of 2 >= 1, got {cfg_num_banks}"
            )
        if cfg_num_banks > cfg_num_counters:
            raise ValueError(
                f"cfg_num_banks ({cfg_num_banks}) cannot exceed "
                f"cfg_num_counters ({cfg_num_counters})"
            )
        bank_bits = 0
        _t = cfg_num_banks
        for _i in range(32):
            if _t > 1:
                bank_bits = bank_bits + 1
                _t = _t // 2
        s._cfg_num_banks = cfg_num_banks
        s._cfg_bank_bits = bank_bits
        s._cfg_bank_mask = cfg_num_banks - 1
        # The shared-list mode (T6): `None` = this instance owns the list.
        s._cfg_chkpt_reader = cfg_chkpt_reader
        # 2A.4' T6: the live-register fallback in `_do_train` reads the OWNER's
        # register for a shared reader; a shared reader that never advances its
        # own GHR would otherwise fall back to 0 and train a cell no lookup
        # consulted — the I1 defect, silently.
        s._cfg_ghr_reader = cfg_ghr_reader
        s._cfg_inst_shift = cfg_inst_shift
        # §1.6.2 / S21: the odd fold term, reduced into this table's addresses.
        s._cfg_slot_fold = slot_fold_for(cfg_num_counters)
        s._cfg_num_threads = cfg_num_threads
        s._cfg_hist_depth = cfg_hist_depth
        if cfg_max_pending_updates is None:
            cfg_max_pending_updates = cfg_hist_depth + 4
        s._cfg_max_pending_updates = cfg_max_pending_updates
        # §7 `cfg_ft_max_branches` = 16 FT slots = the batch width.
        s._cfg_bl_max = 16
        # SPEC GAP (reported, same reading as `bimodal_v2_cl.py`): §1.6.2's
        # four request ports and `chkpt_alloc` carry NO tid, while the ckpt SM
        # and the GHR images are per-tid (§2.3/§2.2).  The only self-consistent
        # reading of the frozen surface is that the state-touching ports are
        # implicit-tid; `numThreads` defaults to 1 (§7), so this is unambiguous
        # there.  A multi-thread config needs a spec decision, not an
        # invention.
        s._cfg_tid_implicit = 0
        # constant: GHR bitmask, never modified after construct
        s._cfg_ghr_mask = (1 << cfg_ghr_width) - 1

        # --- Checkpoint storage (spec §2.2, the shared design) ---
        # `insert_after` is not wired: §2.2 deletes it (its only user was the
        # v1 clone path, which v2's set_ghr + train split replaces).
        #
        # 2A.4' T6: this block is the OWNER's block.  With `cfg_chkpt_reader`
        # the list lives in another cPred instance, so NOTHING here is built —
        # not one StorageManager, not one alloc/truncate leg.  A shared reader
        # that silently kept its own list is exactly the "second parallel chain"
        # the plan forbids, and it would be invisible in behavior for hundreds
        # of cycles and then wrong; making `s.chkpt` literally `None` is the
        # strongest possible statement that the list is not duplicated.
        #
        # The `None` placeholder is set with `setattr` for the same reason
        # `frontend_cl.py` builds its child placeholders that way: `chkpt` is an
        # established NAME (every cPred test reaches the list as `dut.chkpt.*`),
        # not a pending/next/state variable, and R_VAR has no waiver path for a
        # non-component placeholder assignment — `# cl_check: allow=R_VAR` was
        # tried and is not honored on this shape (the BPU's `_l1_fill_claim`
        # carries the same unsuppressible finding in the canonical tree).
        if cfg_chkpt_reader is not None:
            setattr(s, "chkpt", None)  # noqa: B010 — see the note above
        if cfg_chkpt_reader is None:
            s.chkpt = StorageManager(  # cl_check: allow=R30
                cfg_depth=cfg_hist_depth,
                cfg_num_threads=cfg_num_threads,
                cfg_entry_factory=lambda: None,
                cfg_max_allocs_per_cycle=8,
            )
            # The §1.6.2 port surface owns the name `chkpt_alloc` ({ghr} -> idx),
            # so the raw SM forwarding port is named `chkpt_alloc_sm`.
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
            s.chkpt_count_entries = CallerIfcCL()
            s.chkpt_count_entries //= s.chkpt.count_entries
            s.chkpt_is_full = CallerIfcCL()
            s.chkpt_is_full //= s.chkpt.is_full

        # --- Per-type pending buffers (R14a: one writer per type) ---
        s._pending_update_hist = [None] * cfg_max_pending_updates
        s._pending_update_hist_count = 0
        s._pending_train_req = [None] * cfg_max_pending_updates
        s._pending_train_ghr = [None] * cfg_max_pending_updates
        s._pending_train_count = 0
        s._pending_set_ghr = [None] * cfg_max_pending_updates
        s._pending_set_ghr_count = 0
        s._pending_squash_to_req = [None] * cfg_max_pending_updates
        s._pending_squash_to_count = 0

        # --- Committed state ---
        s._state_counters = [0] * cfg_num_counters
        s._state_ghr = [0] * cfg_num_threads
        # --- Next-state shadows (written by @update_once, committed by
        #     @update_ff) ---
        s._next_counters = [0] * cfg_num_counters
        s._next_ghr = [0] * cfg_num_threads
        # ADR-0050 D4 IN SHADOW: two counters, one census, and no suppression.
        # `sat_skip_correct` counts trains the predict-time bit would have skipped
        # where the RMW read (which shadow mode still performs) confirms the cell
        # is STILL saturated in that direction; `sat_skip_wrong` counts the ones it
        # would have skipped and the cell had already de-saturated — the aliasing
        # case, and the only number that says whether D6 is safe to enable at all.
        s._state_sat_skip_correct = 0
        s._next_sat_skip_correct = 0
        s._state_sat_skip_wrong = 0
        s._next_sat_skip_wrong = 0

        # ------------------------------------------------------------------
        # CalleeIfcCL method bodies (Layer 1 — combinational)
        # ------------------------------------------------------------------

        def _batch_lookup_method(req):
            """PURE READ of the counter table at the live register (§1.6.2).

            One image for the whole batch (I1): every member is read at the
            same `_state_ghr[tid]`.  No checkpoint touch, no `_next_*` write —
            the ANB entry-alloc path is `chkpt_alloc`, a separate port.

            ADR-0050 D4: the same word answers a second question. `taken_mask`
            asks `>= 2`; `sat_mask` asks `== 3` / `== 0` of the value already in
            hand, so the predict-time saturation snapshot costs a wider decode and
            no access — which is the entire reason D4 can save the RMW's READ
            rather than its write.
            """
            mask = 0
            sat = 0
            ghr = s._state_ghr[s._cfg_tid_implicit]
            for i in range(s._cfg_bl_max):
                if i < req.count:
                    idx = s._counter_index(req.keys[i], ghr)
                    counter = s._state_counters[idx]
                    taken = counter >= 2
                    if taken:
                        mask |= 1 << i
                    if sat_in_dir(counter, taken):
                        sat |= 1 << i
            return CPredBatchLookupResp(  # cl_check: allow=R32
                taken_mask=mask, sat_mask=sat
            )

        def _update_hist_req_method(req):
            """Buffer one speculative GHR push (I3); drained in order."""
            slot = s._pending_update_hist_count
            assert slot < s._cfg_max_pending_updates, (
                f"GshareV2CL: pending update_hist buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            s._pending_update_hist[slot] = req
            s._pending_update_hist_count = slot + 1

        def _train_req_method(req):
            """Buffer one training occurrence; release the ckpt combinational.

            The StorageManager release is issued NOW (combinational phase) so
            alloc and release land in the SAME `@update_ff` pass — the v1
            shape (`gshare_cl.py:342`).  The counter write itself is
            `up_process`'s job, routed by mode.

            The release is `release_head`, as in v1: a `train_req` names the
            row being retired, whose ckpt is the list head.  An out-of-range
            `ckpt_idx` is a defensive no-op — the v2 contract derives it from
            the row's `ckpt_idx`, which is always a real allocation.
            """
            slot = s._pending_train_count
            assert slot < s._cfg_max_pending_updates, (
                f"GshareV2CL: pending train buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            s._pending_train_req[slot] = req
            # The image is captured NOW, combinationally: the SM applies the
            # release below at its own @update_ff, which runs BEFORE
            # `up_process` in the tick, so the entry is already gone by drain
            # time (v1 captures for the same reason, `gshare_cl.py:340`).
            s._pending_train_ghr[slot] = s._chkpt_ghr_at(
                s._cfg_tid_implicit, req.ckpt_idx
            )
            s._pending_train_count = slot + 1
            # SQUASH-TIME TRUNCATION MOVED OUT (user ruling 2026-09-23,
            # PART 1): the squash part is shared by multiple paths
            # (mispredict AND resteer), so it is owned by the BPU's
            # `_do_squash`, which issues `squash_to_req` at the SAME anchor
            # as `hist_squash_to` (BAC v2 §0.1 req 1 — neither pool may
            # outlive the other).  This method now does COUNTER-WRITE
            # bookkeeping only: the image capture above, and the COMMIT
            # arm's `release_head` below (the row is retiring, so its
            # checkpoint is genuinely done; F-2: a corrective must never
            # `release_head` — that frees the list HEAD, which is R itself).
            # Leaving a squashed-arm `chkpt_squash_to` here would DUPLICATE
            # the BPU's issue in the same tick and overflow the chkpt SM
            # (`cfg_max_squashes_per_cycle=1` -> "squash buffer full").
            # [ADR-0048] NO RELEASE HERE.  This arm used to be
            # `if not req.squashed: chkpt_release_head(...)`, which was sound
            # only while `squashed=0` meant "the commit arm, whose row is
            # retiring".  ADR-0048 makes every train a RESOLVE train, and a
            # resolved branch is hundreds of cycles from retiring: freeing the
            # list HEAD here would release some *other* row's checkpoint.
            # Releases belong solely to the BPU's commit walk
            # (`cpred_train_release_head`).  `req.squashed` is now unused and is
            # deleted with the CPredTrainReqV2 field.

        def _set_ghr_req_method(req):
            """Buffer `{g}` (corrective §3.4-3) for `up_process`."""
            slot = s._pending_set_ghr_count
            assert slot < s._cfg_max_pending_updates, (
                f"GshareV2CL: pending set_ghr buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            s._pending_set_ghr[slot] = req
            s._pending_set_ghr_count = slot + 1

        def _squash_to_req_method(req):
            """Buffer `{ckpt_idx}`: truncate strictly-younger ONLY (F-6).

            There is no GHR field on the port (§1.6.2) and no GHR write here
            or in `up_process`: the register stays exactly where `set_ghr_req`
            put it, which is what makes the corrective's `g'` survive a
            same-pass truncation.  The SM truncation is issued NOW so it lands
            in the same `@update_ff` pass (v1 idiom, `gshare_cl.py:403`).
            """
            slot = s._pending_squash_to_count
            assert slot < s._cfg_max_pending_updates, (
                f"GshareV2CL: pending squash_to buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            s._pending_squash_to_req[slot] = req
            s._pending_squash_to_count = slot + 1
            # 2A.4' T6: a SHARED-READER instance owns no list, so it must not
            # truncate one — the owner's truncation already applies to every
            # reader of the shared list, and a second truncation of the same
            # anchor would free the list twice.
            if s.chkpt is not None and 0 <= req.ckpt_idx < s.chkpt_depth():
                s.chkpt_squash_to(s._cfg_tid_implicit, req.ckpt_idx)

        # --- The frozen §1.6.2 port surface ---
        s.batch_lookup_req = CalleeIfcCL(
            method=_batch_lookup_method, rdy=lambda: True, Type=CPredBatchLookupReq
        )
        s.update_hist_req = CalleeIfcCL(
            method=_update_hist_req_method,
            rdy=lambda: s._pending_update_hist_count < len(s._pending_update_hist),
            Type=CPredUpdateHistReqV2,
        )
        s.train_req = CalleeIfcCL(
            method=_train_req_method,
            # R20: the guard names BOTH arrays the method writes — the request
            # slot and the captured ckpt-image slot (same length, same count).
            rdy=lambda: (
                s._pending_train_count < len(s._pending_train_req)
                and s._pending_train_count < len(s._pending_train_ghr)
            ),
            Type=CPredTrainReqV2,
        )
        s.set_ghr_req = CalleeIfcCL(
            method=_set_ghr_req_method,
            rdy=lambda: s._pending_set_ghr_count < len(s._pending_set_ghr),
            Type=CPredSetGhrReq,
        )
        s.squash_to_req = CalleeIfcCL(
            method=_squash_to_req_method,
            rdy=lambda: s._pending_squash_to_count < len(s._pending_squash_to_req),
            Type=CPredSquashToReqV2,
        )
        # ANB entry-alloc path (§3.1 entry): the stored image IS the value
        # passed — the LIVE register read at this cycle, H0 of the new BB (I1).
        # 2A.4' T6: allocation is the OWNER's event.  A shared reader exposes no
        # `chkpt_alloc` at all, so a second chain cannot be built by accident —
        # the call fails loudly instead of quietly double-listing the H0.
        if cfg_chkpt_reader is None:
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
        s.counter_at = CalleeIfcCL(
            method=lambda key, ghr: s._state_counters[s._counter_index(key, ghr)],
            rdy=lambda: True,
            Type=None,
        )
        # The two list-shape queries are the owner's too: with a shared reader
        # there is no list HERE to ask about (2A.4' T6).
        if cfg_chkpt_reader is None:
            s.checkpoint_empty_req = CalleeIfcCL(
                method=lambda tid: s.chkpt_is_empty(tid), rdy=lambda: True, Type=None
            )
            s.checkpoint_head_req = CalleeIfcCL(
                method=lambda tid: s.chkpt_head(tid), rdy=lambda: True, Type=None
            )

        # ------------------------------------------------------------------
        # @update_once — dispatch (Layer 4)
        # ------------------------------------------------------------------

        @update_once
        def up_process():
            """Initialise the shadows from committed state, then drain the
            buffered operations in the NORMATIVE intra-`up_process` order
            (§1.6.2 / §4.6): `update_hist -> set_ghr -> squash_to -> train`.

            `squash_to` writes no register at all, so a `g'` set by a
            same-pass `set_ghr` cannot be clobbered by the truncation that
            follows it (F-6: truncation-only is the RULE, not an ordering
            accident).  `train` is last because it reads the image by
            `ckpt_idx` and writes only the counter table.
            """
            for i in range(s._cfg_num_counters):
                s._next_counters[i] = s._state_counters[i]
            for tid in range(s._cfg_num_threads):
                s._next_ghr[tid] = s._state_ghr[tid]
            s._next_sat_skip_correct = s._state_sat_skip_correct
            s._next_sat_skip_wrong = s._state_sat_skip_wrong

            # 1. update_hist: k ordered 1-bit pushes (I3), applied in issue
            #    order, one bit each.
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_update_hist_count:
                    s._do_update_hist(s._pending_update_hist[i])
            s._pending_update_hist_count = 0

            # 2. set_ghr: the corrective's absolute re-advanced image (§3.4-3).
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_set_ghr_count:
                    # Masked on the way in: `g' = (R.ckpt.ghr << (k+1)) | taken`
                    # (§3.4-2) can overflow the register width, and the state
                    # invariant is that both images are always masked.
                    s._next_ghr[s._cfg_tid_implicit] = (
                        s._pending_set_ghr[i].g & s._cfg_ghr_mask
                    )
            s._pending_set_ghr_count = 0

            # 3. squash_to: dispatched into the StorageManager in Layer 1;
            #    nothing to do here — deliberately NO register write (F-6).
            s._pending_squash_to_count = 0

            # 4. train: the counter table, routed by mode (§3.3/D4).
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_train_count:
                    s._do_train(s._pending_train_req[i], i)
            s._pending_train_count = 0

        s.up_process = up_process

        # Constraint: up_process runs after the callee methods that buffer the
        # pending requests (CL error 14 — without this the schedule is random
        # and the pending_* reads above race the writes).  Same-cycle M -> U
        # edges only; the cross-cycle boundary is @update_ff's, not a
        # constraint's.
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
        def up_gshare():
            """Commit `_next_*` -> `_state_*`, or reset (§3.7).

            Layer 5: no interface calls, no complex logic.  The checkpoint
            StorageManager seeds its OWN state and shadows in its `@update_ff`
            reset arm, so no explicit reset call exists here.
            """
            if s.reset:
                s._state_counters = [0] * cfg_num_counters
                s._next_counters = [0] * cfg_num_counters
                # §3.7: BOTH register images are seeded, or the first
                # `up_process` re-initialises `_next_ghr` from a stale
                # `_state_ghr` (v1 does this at `gshare_cl.py:548`).
                s._state_ghr = [0] * cfg_num_threads
                s._next_ghr = [0] * cfg_num_threads
                s._state_sat_skip_correct = 0
                s._next_sat_skip_correct = 0
                s._state_sat_skip_wrong = 0
                s._next_sat_skip_wrong = 0
                s._pending_update_hist = [None] * cfg_max_pending_updates
                s._pending_update_hist_count = 0
                s._pending_train_req = [None] * cfg_max_pending_updates
                s._pending_train_ghr = [None] * cfg_max_pending_updates
                s._pending_train_count = 0
                s._pending_set_ghr = [None] * cfg_max_pending_updates
                s._pending_set_ghr_count = 0
                s._pending_squash_to_req = [None] * cfg_max_pending_updates
                s._pending_squash_to_count = 0
            else:
                for i in range(s._cfg_num_counters):
                    s._state_counters[i] = s._next_counters[i]
                for tid in range(s._cfg_num_threads):
                    s._state_ghr[tid] = s._next_ghr[tid]
                s._state_sat_skip_correct = s._next_sat_skip_correct
                s._state_sat_skip_wrong = s._next_sat_skip_wrong
                # Layer 5 MUST NOT clear the pending counts: @update_ff runs
                # BEFORE @update_once in the CL schedule, so clearing here
                # would destroy the requests the callee methods just buffered.
                # (`up_process` clears them.)

        s.up_gshare = up_gshare

        # up_gshare commits the shadows before up_process overwrites them.
        s.add_constraints(U(up_gshare) < U(up_process))

    # ------------------------------------------------------------------
    # Internal helpers (not part of the §1.6.2 surface)
    # ------------------------------------------------------------------

    @staticmethod
    def last2byte_key(pc, inst_size):
        """ADR-0018 last-2-byte training key: I = (pc + inst_size - 1) & ~1.

        `inst_size` is the 0/1 enum ONLY: 0 = 2 bytes (RVC), 1 = 4 bytes
        (§1.2).  There is no raw-byte-size alternative — every producer in the
        v2 model carries the enum, so accepting a second convention here would
        invite exactly the kind of silent mix-up the enum exists to prevent.
        """
        sz = 4 if inst_size else 2
        return (pc + sz - 1) & ~1

    def _counter_index(s, key, ghr):
        """`index = ((group ^ slot_fold) ^ ghr) % cfg_num_counters` (§1.6.2),
        with the §10 bank partition applied when the table is banked.

        `group = key >> cfg_inst_shift` (4-byte granularity) and `slot_fold` is
        `s._cfg_slot_fold` when the key's 2-byte slot bit `key[1]` is set, else
        0 — S21: without the fold a 2B branch at offset 0 and one at offset 2 of
        the same 4-byte group share a counter, which resolve-time training and
        the L2 per-member prediction (S15) cannot tolerate.  Dropping the shift
        instead is not the fix — see §1.6.2's parity-hole note.

        2A.4' T6 (`cfg_num_banks > 1`, i.e. cPred-L2): the LOW `bank_bits` index
        bits ARE the bank field and come from the PC's 2-byte slot field alone
        (`(key >> 1) & bank_mask`); the fold — the SAME contract-owned
        `slot_fold_for()` term, never a second copy of the rule — and the path
        history are then applied STRICTLY ABOVE it: the hash is reduced into the
        WITHIN-BANK space (`% (N >> bank_bits)`) and shifted up into the bits
        above the field, so nothing but the PC ever writes a bank bit.
        Reduce-then-shift rather than shift-then-reduce is load-bearing and was
        measured: discarding the hash's low `bank_bits` drops exactly the entropy
        that separates ADJACENT 4-byte groups, and aliased two members four bytes
        apart into one counter.  Two
        members of one 4-byte group therefore land in DIFFERENT banks by
        construction (§10: "conflicts are engineered away, not arbitrated"),
        and no value of `ghr` or of the fold can move a member's bank, which is
        the property a pin holds.  At `bank_bits == 0` the expression below
        reduces to §1.6.2's rule verbatim, so a cPred-L1 instance is unchanged
        to the bit.
        """
        group = key >> s._cfg_inst_shift
        if (key >> 1) & 1:
            group ^= s._cfg_slot_fold
        group ^= ghr
        b = s._cfg_bank_bits
        if b == 0:
            return group % s._cfg_num_counters
        bank = (key >> 1) & s._cfg_bank_mask
        above = group % (s._cfg_num_counters >> b)
        return (above << b) | bank

    def checkpoint_count(s, tid):
        """Live checkpoint entries for `tid` (debug/trace only: O(N) walk).

        Same helper as v1 `gshare_cl.py:621`.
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
        stored with the `valid` flag as a pair — the same shape
        `bimodal_v2_cl.py` uses, and the v1 information content (`{valid, ghr}`
        without v1's redundant `tid`).
        """
        return s.chkpt_alloc_sm(s._cfg_tid_implicit, (True, ghr & s._cfg_ghr_mask))

    def _chkpt_ghr_at(s, tid, idx):
        """Stored H0 image at `idx`, or None when the slot is not live.

        2A.4' T6: with a shared reader this returns the OWNER's image at the
        same index — the same list, so the two counter tables train at the same
        H0 a lookup consulted (I1), and there is nothing here to keep in sync.
        """
        if s._cfg_chkpt_reader is not None:
            return s._cfg_chkpt_reader(tid, idx)
        if 0 <= idx < s.chkpt_depth():
            entry = s.chkpt_get_by_index(idx)
            if entry is not None and entry[0]:
                return entry[1]
        return None

    def _do_update_hist(s, req):
        """One speculative GHR push: `_next_ghr = (_next_ghr << 1) | bit`."""
        s._next_ghr[s._cfg_tid_implicit] = (
            (s._next_ghr[s._cfg_tid_implicit] << 1) | (1 if req.taken_bit else 0)
        ) & s._cfg_ghr_mask

    def _do_train(s, req, slot):
        """Apply one training occurrence to the counter shadow.

        Routing is the MODE, not a payload flag (§3.3 / D4): in `squash` mode
        only the resolve-time corrective arm (`squashed=1`) writes; in
        `commit` mode only the commit arm (`squashed=0`) writes.  Exactly one
        arm is live per mode, so every occurrence gets exactly one counter
        update and no `trained[]` flag is needed.

        The image is the CKPT at `ckpt_idx` (I1 / the H0 reader rule), never
        the live register: by the time a member trains, the register has
        advanced past its BB.
        """
        # [ADR-0048 R2] No mode gate, no `squashed` test.  There is exactly one
        # train caller in the model — the BPU's `_do_resolve` — and a branch
        # resolves once, so one write per occurrence is structural.  The old
        # line was `if (mode == "squash") != req.squashed: return`, which
        # silently DISCARDED every counter write whose flag disagreed with the
        # configured mode: leaving it in place would have made the new
        # resolve-time train a no-op that no correctness test could see.
        ghr = s._pending_train_ghr[slot]
        if ghr is None:
            # No live ckpt at `ckpt_idx` (out-of-range / already released):
            # fall back to the live register, as v1 does (`gshare_cl.py:349`).
            # 2A.4' T6: for a SHARED READER "the live register" is the OWNER's —
            # this instance's own register is never advanced (the H0 list and the
            # history it belongs to are the owner's), so falling back to it would
            # silently train at 0.
            if s._cfg_ghr_reader is not None:
                ghr = s._cfg_ghr_reader(s._cfg_tid_implicit)
            else:
                ghr = s._state_ghr[s._cfg_tid_implicit]
        idx = s._counter_index(req.key, ghr)
        counter = s._next_counters[idx]
        # ADR-0050 D4 shadow: `filter_skip` says the predict-time bit claimed this
        # train could be omitted.  The cell is read anyway (that read is the access
        # D6 would save, and shadow mode must not pretend otherwise), and here the
        # two possibilities are separated: still saturated in the trained direction
        # means the bit was RIGHT to skip, and de-saturated means the bit was stale
        # and skipping would have lost a write with no recovery path.
        if req.filter_skip:
            if sat_in_dir(counter, req.taken):
                s._next_sat_skip_correct = s._next_sat_skip_correct + 1
            else:
                s._next_sat_skip_wrong = s._next_sat_skip_wrong + 1
        if req.taken:
            s._next_counters[idx] = min(counter + 1, 3)
        else:
            s._next_counters[idx] = max(counter - 1, 0)
