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
   (`last2byte_key(pc, inst_size)`), the image is named by `ckpt_idx` (the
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

from dataclasses import dataclass

from pymtl3 import *
from typing import List, Optional, Tuple

from .tage_v2_cl import (
    BPChkptEntry,
    TageCheckpoint,
    WindowResult,
    _bp_ckpt_entry,
    path_folds,
)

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
from .interfaces.bpu_btb_ifc_v2 import (
    last2byte_key as contract_last2byte_key,
)
from .storage_manager_cl import StorageManager, StorageManagerCfg


@dataclass(frozen=True)
class GshareV2Cfg:
    ghr_width: int = 20
    num_counters: int = 4096
    inst_shift: int = 2
    num_threads: int = 1
    hist_depth: int = 64
    num_banks: int = 1
    port_class: str = "2R1W"
    train_buf_depth: int = 2
    shared_chkpt: bool = False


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
        2A.4' T6 / ADR-0049 §10 (S15/S21b), bank field ruled twice on 2026-10-03
        (ADR-0050 D2): the number of REAL BANKS in the counter table, a power of
        two, `1` by default.  At `1` the index rule is §1.6.2's verbatim and this
        instance is bit-identical to every pre-T6 cPred-L1.  At `>= 2` the LOW
        `log2(cfg_num_banks)` index bits are the bank field, taken from the PC as
        `slot ^ group` (Grey code) by the contract's `bank_field()`, with the fold
        and the path history applied STRICTLY ABOVE that field.  A hash that
        reaches the bank field voids the property (§10), so the bank bits are
        masked OUT of everything except the PC.  One bit answers to both parities
        this way: a 4-byte member's slot bit 0 is fixed by its SIZE, so the group
        bit carries its spread, and two 2-byte members of one group share a group,
        so the slot bit separates them.  The residual is a PORT collision, counted,
        never an alias — see `_counter_index` for both rulings and what each
        measured like.
    cfg_shared_chkpt : bool
        2A.4' T6: "one list of images, two readers, not a second parallel
        chain".  False (default) = THIS instance owns the checkpoint
        StorageManager, exactly as the cPred-L1 always has.  True = the
        list lives elsewhere (the L1 cPred) and this instance allocates
        NOTHING, truncates NOTHING and holds NO StorageManager of its
        own -- `s.chkpt is None` is the structural proof, not a comment.
        The reads themselves arrive through the `chkpt_reader` /
        `ghr_reader` caller ports, wired by the BPU to the owning
        cPred's query interfaces (the owner's `chkpt_ghr_at` among
        them), so the H0 image a shared reader resolves is the SAME
        value the owner's own training resolves, by identity of the
        list rather than by a copy.

    State invariants
    ----------------
    - counters[i] in [0, 3] for all i
    - `_state_ghr[tid]` and `_next_ghr[tid]` are always masked by
      `_cfg_ghr_mask`
    - `_pending_*_count == 0` at cycle boundaries
    - `chkpt_ghr_at(idx)` is the H0 the allocator passed, unchanged by any
      later truncation (§1.6.2: squash_to writes no register)
    """

    def construct(s, cfg: GshareV2Cfg = GshareV2Cfg()):
        s._cfg_ghr_width = cfg.ghr_width
        s._cfg_num_counters = cfg.num_counters
        if cfg.num_counters & (cfg.num_counters - 1) != 0:
            raise ValueError(
                f"cfg_num_counters must be a power of 2, got {cfg.num_counters}"
            )
        # 2A.4' T6 / ADR-0049 §10: the bank field's WIDTH, derived by explicit
        # halving (no `/`, no `bit_length()` in the model's style) and required
        # to be a power of two not larger than the table.
        if cfg.num_banks & (cfg.num_banks - 1) != 0 or cfg.num_banks < 1:
            raise ValueError(
                f"cfg_num_banks must be a power of 2 >= 1, got {cfg.num_banks}"
            )
        if cfg.num_banks > cfg.num_counters:
            raise ValueError(
                f"cfg_num_banks ({cfg.num_banks}) cannot exceed "
                f"cfg_num_counters ({cfg.num_counters})"
            )
        bank_bits = 0
        _t = cfg.num_banks
        for _i in range(32):
            if _t > 1:
                bank_bits = bank_bits + 1
                _t = _t // 2
        s._cfg_num_banks = cfg.num_banks
        s._cfg_bank_bits = bank_bits
        s._cfg_bank_mask = cfg.num_banks - 1
        # ADR-0050 R10: the PORT CLASS is a second, independent fact about a bank,
        # and it is the reason `cfg_num_banks` alone never answered the banking
        # question. `2R1W` = two read ports plus a write port (L1, register
        # implemented: an extra read port on a 256-cell column is a mux). `1RW` =
        # ONE port that reads or writes (L2, SRAM-shaped: prediction takes it, the
        # training RMW needs it TWICE — read then write — and takes the bank only
        # where the window is not reading).
        #
        # `cfg_read_ports` is the R-port count; `cfg_write_shares_port` says
        # whether a write consumes one of them, which is the whole difference
        # between the classes and the reason a `1RW` table can be saturated by its
        # own maintenance. Census-only: neither changes a value or a decision.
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
        # --- ADR-0050 D3: the per-bank TRAIN BUFFER --------------------------
        # R9 made a training occurrence a read-modify-write, and R10 made the L2's
        # banks a single shared port, so a predict read and a maintenance read can
        # want the same cycle. Read-first resolves it in the prediction's favour;
        # D3 decides what happens to the thing that lost, and the answer must not
        # be "nothing" — which is what the census alone amounted to, since the
        # write landed anyway.
        #
        # Depth is a per-BANK fact (`cpred_train_buf_depth`, R3's cPred knob), not
        # a per-table one: a bank that cannot be busy cannot need a queue, and one
        # knob sized to the busiest bank would make every bank's backlog invisible.
        # Power of two >= 1 by the same reasoning as the bank count; 1 is a legal
        # value (it is what the install-visibility gate needs without a bypass), so
        # it is not rejected — R1's point is that depth >1 only becomes affordable
        # BECAUSE of the bypass, and a sweep has to be able to sit at 1.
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
        # more than one cycle, and the bypass (R1) has to see it at any age. That
        # is why it is `_next_*`/`_state_*` and not `_pending_*` — a pending
        # variable is drained by definition, and a drained queue cannot be looked
        # up in.
        #
        # One slot is one OCCURRENCE in one PHASE of its RMW:
        #   `_idx`    the cell it will write (bank and cell in one integer: the
        #             bank is the low `bank_bits`, so this is also the CAM key)
        #   `_taken`  the step it applies when its read is served
        #   `_phase`  0 = still owes its read of the base; 1 = read served, value
        #             composed, now owes its write (ruling 2: two port-cycles)
        #   `_value`  the composed counter value, meaningful only at phase 1
        #   `_valid`  slot occupancy; entries are kept CONTIGUOUS from slot 0 so
        #             "queue order" is "slot order" and the head is always slot 0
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
        # The queue's own censuses, all four facts D3 needs to be a measurement
        # rather than a structure: what was parked, what had to wait again, what
        # drained, and how deep any bank ever got. `overflow` is expected to be
        # UNREACHABLE — and is counted anyway, because an assert that cannot be
        # demonstrated unreachable is a claim (#53's lesson, applied to myself).
        s._state_train_buf_enqueued = 0
        s._state_train_buf_requeued = 0
        s._state_train_buf_drained = 0
        s._state_train_buf_overflow = 0
        s._state_train_buf_residual = 0
        s._state_train_buf_peak = 0
        # R1's bypass is only worth having if it FIRES. `bypass_hits` counts reads
        # whose answer was the queue's merged value rather than the committed cell,
        # so "a lookup sees buffered work" is a column a run reports instead of a
        # sentence in a docstring. A run with defers and zero hits is the proof the
        # merge is unreachable — a bug in the merge, not a clean result.
        s._state_bypass_hits = 0
        s._next_bypass_hits = 0
        s._next_train_buf_enqueued = 0
        s._next_train_buf_requeued = 0
        s._next_train_buf_drained = 0
        s._next_train_buf_overflow = 0
        s._next_train_buf_residual = 0
        s._next_train_buf_peak = 0
        # The shared-list mode (T6): False = this instance owns the list.
        s._cfg_shared_chkpt = cfg.shared_chkpt
        # The shared-mode reads: the checkpoint images and the owner's
        # live GHR arrive through these caller ports (wired by the BPU
        # to the owning cPred's query interfaces).  2A.4' T6: the
        # live-register fallback in `_do_train` reads the OWNER's
        # register for a shared reader; a shared reader that never
        # advances its own GHR would otherwise fall back to 0 and train
        # a cell no lookup consulted -- the I1 defect, silently.
        # BT2-3(i)(b): the two checkpoint queries are two
        # ports (the owner's two services - shared_chkpt_ghr /
        # shared_chkpt_payload - were conflated into one port
        # whose two call sites demand Optional[int] and
        # Optional[TageCheckpoint] from a single signature;
        # in shared mode the payload query today returns the
        # owner's ghr int against its own contract - a latent
        # wrong-value path no consumer exercises: the only
        # payload consumer is the owner's L1-wired
        # cpred_chkpt_payload, census 2026-12-10).
        s.chkpt_ghr_reader = CallerIfcCL()  # @export
        s.chkpt_payload_reader = CallerIfcCL()  # @export
        s.ghr_reader = CallerIfcCL()  # @export
        s._cfg_inst_shift = cfg.inst_shift
        # §1.6.2 / S21: the odd fold term, reduced into this table's addresses.
        s._cfg_slot_fold = slot_fold_for(cfg.num_counters)
        s._cfg_num_threads = cfg.num_threads
        s._cfg_hist_depth = cfg.hist_depth
        _max_pending_updates = cfg.hist_depth + 4
        s._cfg_max_pending_updates = _max_pending_updates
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
        s._cfg_ghr_mask = (1 << cfg.ghr_width) - 1

        # --- Checkpoint storage (spec §2.2, the shared design) ---
        # `insert_after` is not wired: §2.2 deletes it (its only user was the
        # v1 clone path, which v2's set_ghr + train split replaces).
        #
        # 2A.4' T6: this block is the OWNER's block.  With `cfg_shared_chkpt`
        # the list lives in another cPred instance, so NOTHING here is built —
        # not one StorageManager, not one alloc/truncate leg.  A shared reader
        # that silently kept its own list is exactly the "second parallel chain"
        # the plan forbids, and it would be invisible in behavior for hundreds
        # of cycles and then wrong; making `s.chkpt` literally `None` is the
        # strongest possible statement that the list is not duplicated.
        #
        # The `None` placeholder is a plain assignment: `chkpt` is an
        # established NAME (every cPred test reaches the list as `dut.chkpt.*`),
        # not a pending/next/state variable. SM static-members landing:
        # cl_checker R_VAR carries a placeholder-None waiver arm for
        # exactly this shape - a member whose construct assignments
        # are only a None placeholder and a component construction -
        # and the `# cl_check: allow=R_VAR` comment on the placeholder
        # line below is honored through it. (An earlier form wrote
        # the placeholder with `setattr`, when R_VAR had no such
        # waiver path.)
        if cfg.shared_chkpt:
            s.chkpt = None  # cl_check: allow=R_VAR
        if not cfg.shared_chkpt:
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
            # The §1.6.2 port surface owns the name `chkpt_alloc` ({ghr} -> idx),
            # so the raw SM forwarding port is named `chkpt_alloc_sm`.
            s.chkpt_alloc_sm = CallerIfcCL()
            s.chkpt_alloc_sm //= s.chkpt.alloc
            # TAGE-6c.3a: the finalize completes an allocated entry with the
            # TAGE map (the gshare payload stays the `(valid, ghr)` prefix).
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
            s.chkpt_count_entries = CallerIfcCL()
            s.chkpt_count_entries //= s.chkpt.count_entries
            s.chkpt_is_full = CallerIfcCL()
            s.chkpt_is_full //= s.chkpt.is_full

        # --- Per-type pending buffers (R14a: one writer per type) ---
        s._pending_update_hist = [None] * _max_pending_updates
        s._pending_update_hist_count = 0
        s._pending_advance_front = [None] * _max_pending_updates
        s._pending_advance_front_count = 0
        s._pending_train_req = [None] * _max_pending_updates
        s._pending_train_ghr = [None] * _max_pending_updates
        s._pending_train_count = 0
        s._pending_set_ghr = [None] * _max_pending_updates
        s._pending_set_ghr_count = 0
        s._pending_squash_to_req = [None] * _max_pending_updates
        s._pending_squash_to_count = 0
        # 2A.6 T7b B2b — the two RETRY legs. `retry_restore` is a single LEVEL
        # because it is one event per cycle at most (3.9 retries the OLDEST window
        # only, and a second retry cannot be issued before the first has been
        # consumed) and an array would invite two of them in one cycle. `fill`
        # is an array because a window has k members and each is one cell.
        s._pending_retry_restore = False
        s._pending_fill_req = [None] * _max_pending_updates
        s._pending_fill_count = 0

        # --- Committed state ---
        s._state_counters = [0] * cfg.num_counters
        s._state_ghr = [0] * cfg.num_threads
        # ADR-0049 5 / 2A.6 T7b: the TWO history views. `_state_ghr` is the
        # LOOKAHEAD view -- the speculative front edge, which is what `curr_ghr`
        # answers, what every accept-time H0 capture reads and what 1.8's I1 check
        # compares against. `_state_ghr_front` is the FRONT view: advanced only by
        # a FINALIZE, with the FINAL direction bits (3.9's `advance front GHR`),
        # so it is the value a retry restores the lookahead FROM. Before this
        # package there was one register and the accept advanced it -- which is why
        # 3.9's RETRY line had nothing to restore from, and why the census could
        # report `retry_total` without any consequence.
        s._state_ghr_front = [0] * cfg.num_threads
        # --- Next-state shadows (written by @update_once, committed by
        #     @update_ff) ---
        s._next_counters = [0] * cfg.num_counters
        s._next_ghr = [0] * cfg.num_threads
        s._next_ghr_front = [0] * cfg.num_threads

        # --- ADR-0050 D2: the per-bank PORT census --------------------------
        # §7.1 declares this table "1R1W **per bank**", and the law is about the
        # BANK, so the census lives here rather than as a mirror on the BPU (the
        # #52 lesson: a bound stated in two places is wrong in whichever one
        # nobody reads).  Three facts come out of one per-cycle arrival vector:
        #   bank_reads[b]        lifetime counter reads served by bank b — the
        #                        direct evidence of §10's "an FT's members land in
        #                        distinct banks by construction", which is only
        #                        evidence if it can be uneven.
        #   port_read_accesses   bank-reads a cycle actually demanded (1 per bank
        #                        that saw any read).
        #   port_read_collisions reads - accesses: the cells a 1R-per-bank array
        #                        was asked for and CANNOT serve in that cycle.
        # The identity `reads == accesses + collisions` is pinned, because a
        # census that cannot be reconciled against its own inputs is a number and
        # not a measurement.
        #
        # NOTHING here changes an answer: the model still returns the whole batch
        # in one cycle, exactly as §7.1's "collisions counted, not asserted"
        # says.  That is what makes the instrument safe to add before the sweep,
        # and it is also the divergence D3's bypass buffers exist to close.
        # Two READ vectors, not one, and R14a is only the proximate reason.
        # `batch_lookup_req` is the predict path's one-call-for-the-window;
        # `counter_at` is the L2 vetting path's one-call-per-member. They arrive
        # on different ports of §1.6.2's surface and R3's taxonomy keeps them
        # distinct everywhere else, so merging them into one accumulator would
        # make the census answer "how busy was bank b" and lose "which path made
        # it busy" — the one question a sweep at two levels still needs to ask.
        s._pending_batch_reads = [0] * cfg.num_banks
        s._pending_cell_reads = [0] * cfg.num_banks
        # A TRAIN IS A READ TOO. `_do_train` reads the cell to compute
        # `min(c+1,3)`/`max(c-1,0)`, so a training occurrence occupies the bank's
        # READ port as well as its write port — which on a 1R1W array is a third
        # reader of the same port the two paths above already claim. Counting it
        # separately (R14a: one writer per vector, and this one is `_do_train`)
        # keeps §7.1's "read-first" law meaningful: with the predict read winning,
        # it is the train's RMW that defers, so the cost lands as update LATENCY,
        # never as prediction throughput. A census that filed the train under
        # writes alone reported a bank's read demand ~4% low on `median` and made
        # read-first sound vacuous.
        s._pending_rmw_reads = [0] * cfg.num_banks
        # R14a again, arriving the same way it did for `cell` vs `batch`: the
        # window fetch is a SECOND writer to the read side, so it gets its own
        # vector rather than sharing `_pending_batch_reads` with the accept leg.
        # They are also different facts — one is the accept path's parallel BTB
        # read at the live register, the other is §1.8's finalize read at the
        # window's carried image.
        s._pending_window_reads = [0] * cfg.num_banks
        s._pending_bank_writes = [0] * cfg.num_banks
        # ADR-0050 D3: DEMAND and LANDING are two different facts, and collapsing
        # them into one column is what would have made this package destroy the
        # number it exists to explain. `bank_writes` stays "write accesses asked
        # for", which is what R9/R10 measured and what `port_train_defers` is
        # computed FROM; `bank_writes_landed` is the new fact — the writes that
        # actually reached the cell in this cycle. A deferred train therefore
        # still shows up as demand (the port was asked) and stops showing up as a
        # landing, which is exactly the gap the census used to paper over by
        # writing the cell anyway.
        s._pending_bank_writes_landed = [0] * cfg.num_banks
        # R1's bypass hits, ONE VECTOR PER READ PATH. `_buf_lookup` cannot count
        # them itself: it runs inside a CalleeIfcCL, and R_FV05 forbids a callee
        # writing `_next_*` — the same wall the read censuses already work around by
        # charging `_pending_batch_reads`/`_pending_cell_reads`/`_pending_window_reads`
        # and paying them in `up_process` step 5. Three vectors rather than one
        # shared counter because R14a gives one pending variable one writer, and
        # these are three callees; it also keeps "which path saw buffered work"
        # answerable, which is the same reason the read vectors are split.
        s._pending_batch_hits = [0] * cfg.num_banks
        s._pending_cell_hits = [0] * cfg.num_banks
        s._pending_window_hits = [0] * cfg.num_banks
        s._state_bank_reads = [0] * cfg.num_banks
        s._state_bank_writes = [0] * cfg.num_banks
        s._next_bank_reads = [0] * cfg.num_banks
        s._next_bank_writes = [0] * cfg.num_banks
        s._state_bank_writes_landed = [0] * cfg.num_banks
        s._next_bank_writes_landed = [0] * cfg.num_banks
        # 2A.6 T7b B2b: a FILL is a THIRD writer on this array and it is not a train,
        # so it gets its own column and its own collision name. `bank_installs` counts
        # cells installed by §3.9's retry repair; `fill_train_collisions` counts the
        # cycles where a bank was asked for a fill AND for a train write — §3.9's
        # `fill -> update` priority, named at the bank that lost, exactly the way
        # `btb_l1_fill_port_lost` names it on the BTB. It is counted, not asserted:
        # one write port per bank, so a collision costs the update, permanently (D5).
        s._pending_bank_installs = [0] * cfg.num_banks
        s._state_bank_installs = [0] * cfg.num_banks
        s._next_bank_installs = [0] * cfg.num_banks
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
        # cell" into a DEFERRAL — and no count of either writer can tell those two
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
        s._state_port_rmw_reads = 0
        s._state_port_ops = 0
        s._state_port_train_defers = 0
        s._next_port_read_accesses = 0
        s._next_port_read_collisions = 0
        s._next_port_write_collisions = 0
        s._next_port_rw_conflicts = 0
        s._next_port_rmw_reads = 0
        s._next_port_ops = 0
        s._next_port_train_defers = 0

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
            # ADR-0050 R10: the access is the WINDOW, not the member list. The BTB
            # and cPred are read in parallel, so which slots hold branches is not
            # known when the counter read is issued; the hardware reads the window's
            # consecutive slots and the consumer selects afterwards. Charging only
            # `count` keys is what R6/R8/R9 measured, and it understates a bank's
            # read demand by the whole non-member part of the window — on `median`,
            # 2.7 cells asked instead of 16.
            #
            # Census-only: `taken_mask`/`sat_mask` are still built from the member
            # keys alone, so no slot the BTB did not name can influence a
            # prediction. The keys are supplied by the requester because the
            # last-2-byte rule is §1.6.2's, not the array's.
            if req.window_count and req.window_keys:
                for i in range(s._cfg_bl_max):
                    if i < req.window_count:
                        wbank = s._bank_of_index(
                            s._counter_index(req.window_keys[i], ghr)
                        )
                        s._pending_batch_reads[wbank] = (
                            s._pending_batch_reads[wbank] + 1
                        )
            for i in range(s._cfg_bl_max):
                if i < req.count:
                    idx = s._counter_index(req.keys[i], ghr)
                    bank = s._bank_of_index(idx)
                    if not (req.window_count and req.window_keys):
                        # Member-counted access: the keys ARE the charge. With a
                        # window charged, these same keys already sit inside it (a
                        # window-wide read covers every slot address in the range,
                        # and a member's last-2-byte key is one of them), so
                        # counting them again would double-book their banks.
                        s._pending_batch_reads[bank] = (
                            s._pending_batch_reads[bank] + 1
                        )
                    counter = s._buf_lookup(idx)
                    if s._buf_hit(idx, counter):
                        s._pending_batch_hits[bank] = (
                            s._pending_batch_hits[bank] + 1
                        )
                    taken = counter >= 2
                    if taken:
                        mask |= 1 << i
                    if sat_in_dir(counter, taken):
                        sat |= 1 << i
            return CPredBatchLookupResp(  # cl_check: allow=R32
                taken_mask=mask, sat_mask=sat
            )

        def _counter_at_method(key, ghr):
            """One cell, at an explicit image — debug/fv and the pre-R10 vetting read.

            Census-bearing for the same reason the batch read is: this is a port
            access, and D2's whole claim is that the port is per bank. ADR-0050 R10
            moved the armed L2 vetting to `window_at` (one window read, k
            selections), so a caller that reaches this method is asking for a
            single-cell access and it is charged as one — which is exactly why it
            stays a separate port rather than a convenience wrapper.
            """
            idx = s._counter_index(key, ghr)
            bank = s._bank_of_index(idx)
            s._pending_cell_reads[bank] = s._pending_cell_reads[bank] + 1
            value = s._buf_lookup(idx)
            if s._buf_hit(idx, value):
                s._pending_cell_hits[bank] = s._pending_cell_hits[bank] + 1
            return value

        def _window_at_method(keys: List[int], count: int, ghr: int,
                              path_mode: bool = False):
            """ADR-0050 R10: the WINDOW read at an explicit image — §1.8's L2 stage.

            BT4 (companion to T3-alpha): `path_mode` states TAGE's
            `window_at` tail on this surface too — the BPU's TAGE-accept
            call passes it positionally, and this engine's window read
            is image-addressed only, so the parameter is accepted and
            ignored (the same interchangeability law as the `ghr`
            argument on the bimodal surface).

            Same law as `batch_lookup_req` (which reads the window at the LIVE
            register because the accept leg owns that image), but the armed L2
            stage looks its window up at the in-flight record's `tag_image` — the
            H0 the window was predicted with (S3). One call per window; the mask
            bits are keyed by WINDOW SLOT position, so a member's direction is bit
            `(key - window_base) >> 1` and there is no per-member access to count.

            This is the access-shape change the port ruling required: with the BTB
            and cPred read in parallel, the L2 stage cannot read only the members
            either. Charging the window per member (`counter_at` in a k-loop) both
            inflated `cpred_l2_reads` and, as §1.8's own note says, pretended the
            L2 stage was k lookups rather than one.

            Signature follows `counter_at(key, ghr)`, not the batch request: the
            image is a positional argument here, so no field of
            `CPredBatchLookupReq` is repurposed to carry it.
            """
            # Per-slot VALUES, not masks: §1.8's vetting stage must test L2's cell
            # against the direction the ROW (L1) took — R5's conjunction — and a
            # `sat_mask` computed from this read's own direction cannot express the
            # disagreeing case, which is the one case the conjunction is about. A
            # 16-entry value list is also what makes the selection free: the access
            # happened here, once; the consumer indexes into it.
            values = [0] * s._cfg_bl_max
            for i in range(s._cfg_bl_max):
                if i >= count:
                    break
                idx = s._counter_index(keys[i], ghr)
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

        def _update_hist_req_method(req):
            """Buffer one speculative GHR push (I3); drained in order."""
            slot = s._pending_update_hist_count
            assert slot < s._cfg_max_pending_updates, (
                f"GshareV2CL: pending update_hist buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            s._pending_update_hist[slot] = req
            s._pending_update_hist_count = slot + 1

        def _advance_front_req_method(req):
            """Buffer one FRONT push (3.9's `advance front GHR`).

            Same payload type as `update_hist_req` (`CPredUpdateHistReqV2`: a tid
            and one bit), because the two views differ in WHEN they advance and who
            advances them, not in what an advance is. A SEPARATE port rather than a
            mode flag on `update_hist_req`: 1.8's table names the stage of every
            edge, and a flag would hide which cycle a bit belongs to -- and R14a
            gives one pending buffer one writer.
            """
            slot = s._pending_advance_front_count
            assert slot < s._cfg_max_pending_updates, (
                f"GshareV2CL: pending advance_front buffer full "
                f"(max={s._cfg_max_pending_updates})"
            )
            s._pending_advance_front[slot] = req
            s._pending_advance_front_count = slot + 1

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

        def _set_ghr_req_method(req: CPredSetGhrReq):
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

        def _retry_restore_req_method():
            """2A.6 T7b B2b — §3.9's `lookahead views <- front`, one LEVEL.

            The caller is the BPU's RETRY line, never a test and never the engine
            deciding for itself: the front view is only meaningful to the block that
            knows which window is finalizing.  It is a LEVEL rather than a counted
            array because 3.9 retries the OLDEST in-flight window only, so at most one
            restore can be issued per cycle, and a second one would be a statement that
            two windows of one thread finalized in one cycle — which is the transport
            law `up_process` already enforces.  Asserting here is what makes that a
            failure rather than a silently-coalesced pair.
            """
            assert not s._pending_retry_restore, (
                "GshareV2CL §3.9: a second retry_restore arrived in the cycle before "
                "the first was drained. finalize is one window per thread per cycle "
                "and a retry restores the OLDEST one, so two restores in one cycle "
                "means the transport's own ordering broke."
            )
            s._pending_retry_restore = True

        def _fill_req_method(req):
            """2A.6 T7b B2b — §3.9's `L1 <- L2 fill` on the counter array.

            Buffers one cell install; `up_process`'s fill leg applies it BEFORE the
            arbitration, which is what makes a same-cell pair compose onto this
            value instead of being overwritten by it (2A.6 T7d ruling 1).
            """
            slot = s._pending_fill_count
            assert slot < s._cfg_max_pending_updates, (
                f"GshareV2CL: pending fill buffer full "
                f"(max={s._cfg_max_pending_updates}) — a §3.9 fill is never "
                "droppable, so this is a sizing bug, not backpressure"
            )
            s._pending_fill_req[slot] = req
            s._pending_fill_count = slot + 1

        # --- The frozen §1.6.2 port surface ---

        # R20 waived: the pending vector this writes is a per-bank ACCUMULATOR,
        # not a bounded queue — one slot per bank, `+= 1` per arrival, drained and
        # zeroed by `up_process` every cycle.  There is no capacity to overflow and
        # therefore no guard that could say anything except `True`, which is the
        # same reasoning as the BTB banks' `window_req` waiver (#52).
        # cl_check: allow=R20
        s.batch_lookup_req = CalleeIfcCL(
            method=_batch_lookup_method,
            rdy=lambda: True,
            Type=CPredBatchLookupReq,
        )
        s.update_hist_req = CalleeIfcCL(
            method=_update_hist_req_method,
            rdy=lambda: s._pending_update_hist_count
            < len(s._pending_update_hist),
            Type=CPredUpdateHistReqV2,
        )
        s.advance_front_req = CalleeIfcCL(
            method=_advance_front_req_method,
            rdy=lambda: s._pending_advance_front_count
            < len(s._pending_advance_front),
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
            rdy=lambda: s._pending_squash_to_count
            < len(s._pending_squash_to_req),
            Type=CPredSquashToReqV2,
        )
        # 2A.6 T7b B2b: the two RETRY legs. Both are new surfaces, and §1.6.2's
        # freeze note is the same one T7b's B1 already crossed for
        # `advance_front_req` — the multi-cycle configuration post-dates the table,
        # and a port that names the edge is better than a mode flag on an old one.
        s.retry_restore_req = CalleeIfcCL(
            method=_retry_restore_req_method,
            rdy=lambda: not s._pending_retry_restore,
            Type=None,
        )
        s.fill_req = CalleeIfcCL(
            method=_fill_req_method,
            rdy=lambda: s._pending_fill_count < len(s._pending_fill_req),
            Type=CPredFillReqV2,
        )
        # ANB entry-alloc path (§3.1 entry): the stored image IS the value
        # passed — the LIVE register read at this cycle, H0 of the new BB (I1).
        # 2A.4' T6: allocation is the OWNER's event.  A shared reader exposes no
        # `chkpt_alloc` at all, so a second chain cannot be built by accident —
        # the call fails loudly instead of quietly double-listing the H0.
        if not cfg.shared_chkpt:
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
        s.curr_ghr = CalleeIfcCL(
            method=lambda tid: s._state_ghr[tid], rdy=lambda: True, Type=None
        )
        s.chkpt_ghr_at = CalleeIfcCL(
            method=lambda tid, idx: s._chkpt_ghr_at(tid, idx),
            rdy=lambda: True,
            Type=None,
        )
        # TAGE-6c.3b: the stored map at `idx` (None for a gshare/bimodal
        # entry, which carries only the ghr prefix).
        s.chkpt_payload_at = CalleeIfcCL(
            method=lambda tid, idx: s._chkpt_payload_at(tid, idx),
            rdy=lambda: True,
            Type=None,
        )
        # cl_check: allow=R20  (accumulator, as for `batch_lookup_req` above)
        s.counter_at = CalleeIfcCL(
            method=_counter_at_method, rdy=lambda: True, Type=None
        )
        # ADR-0050 R10: one WINDOW read per call, at the caller's image. Rdy is
        # True for the same reason `batch_lookup_req`'s is: the read accumulators
        # are per-bank counters drained every cycle, not bounded queues, so there
        # is no capacity for a read to overflow into.
        # cl_check: allow=R20
        s.window_at = CalleeIfcCL(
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
        # The two list-shape queries are the owner's too: with a shared reader
        # there is no list HERE to ask about (2A.4' T6).
        if not cfg.shared_chkpt:
            def _checkpoint_empty_req(tid: int) -> bool:
                return s.chkpt_is_empty(tid)

            s.checkpoint_empty_req = CalleeIfcCL(
                method=_checkpoint_empty_req,
                rdy=lambda: True,
                Type=None,
            )
            s.checkpoint_head_req = CalleeIfcCL(
                method=lambda tid: s.chkpt_head(tid),
                rdy=lambda: True,
                Type=None,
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
            # 2A.6 T7d: the fill ledger is a SAME-PASS fact, so it is emptied
            # here rather than carried — the fill leg refills it before the
            # arbitration reads it, and a pass that issued no fill must not
            # see the previous pass's cells. `_ledger_idx` needs no clearing:
            # every read of it is bounded by `_ledger_n[bank]`.
            for b in range(s._cfg_num_banks):
                s._ledger_n[b] = 0
            for tid in range(s._cfg_num_threads):
                s._next_ghr[tid] = s._state_ghr[tid]
                s._next_ghr_front[tid] = s._state_ghr_front[tid]
            # ADR-0050 D2: the port census follows the same shadow discipline as
            # the counters, so a cycle that never reaches step 5 cannot lose a
            # count and `up_gshare` stays a plain commit.
            for b in range(s._cfg_num_banks):
                s._next_bank_reads[b] = s._state_bank_reads[b]
                s._next_bank_writes[b] = s._state_bank_writes[b]
                s._next_bank_writes_landed[b] = s._state_bank_writes_landed[b]
                s._next_bank_installs[b] = s._state_bank_installs[b]
            s._next_fill_train_collisions = s._state_fill_train_collisions
            s._next_cpred_fills = s._state_cpred_fills
            s._next_fill_burst_peak = s._state_fill_burst_peak
            s._next_fill_train_composed = s._state_fill_train_composed
            s._next_fill_train_deferred = s._state_fill_train_deferred
            s._next_port_read_accesses = s._state_port_read_accesses
            s._next_port_read_collisions = s._state_port_read_collisions
            s._next_port_write_collisions = s._state_port_write_collisions
            s._next_port_rw_conflicts = s._state_port_rw_conflicts
            s._next_port_rmw_reads = s._state_port_rmw_reads
            s._next_port_ops = s._state_port_ops
            s._next_port_train_defers = s._state_port_train_defers
            # D3: the train buffer is ordinary state, so it follows the same
            # shadow discipline as the counters — `up_process` works on the copy,
            # `up_gshare` publishes it. That is also what makes R1's bypass
            # well-defined: a read in the combinational phase sees the queue as of
            # the PREVIOUS edge, never one half-rewritten by this pass (#42's
            # intra-cycle permutation is the failure this avoids).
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

            # 1. update_hist: k ordered 1-bit pushes (I3), applied in issue
            #    order, one bit each.
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_update_hist_count:
                    s._do_update_hist(s._pending_update_hist[i])
            s._pending_update_hist_count = 0

            # 1b. advance_front: 3.9's finalize-time push of the FINAL direction
            #     bits, in issue order, one bit each. A separate walk from the
            #     lookahead's on purpose -- the two views advance in different
            #     cycles, and folding them into one loop would make that
            #     unrepresentable.
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_advance_front_count:
                    s._do_advance_front(s._pending_advance_front[i])
            s._pending_advance_front_count = 0

            # 1c. retry_restore: 3.9's `lookahead views <- front`. It sits BELOW the
            #     lookahead's own drain (step 1) on purpose: a retry kills the window
            #     that pushed those bits THIS cycle along with every younger one, so the
            #     restore has to be the last writer of the cycle to be a RESTORE rather
            #     than a rewind. It sits ABOVE set_ghr (step 2) for the opposite reason:
            #     a corrective is commit-domain truth and outranks a speculative undo,
            #     and both views are moved there so the two agree again.
            if s._pending_retry_restore:
                s._pending_retry_restore = False
                for tid in range(s._cfg_num_threads):
                    s._next_ghr[tid] = s._state_ghr_front[tid]

            # 2. set_ghr: the corrective's absolute re-advanced image (§3.4-3).
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_set_ghr_count:
                    # Masked on the way in: `g' = (R.ckpt.ghr << (k+1)) | taken`
                    # (§3.4-2) can overflow the register width, and the state
                    # invariant is that both images are always masked.
                    s._next_ghr[s._cfg_tid_implicit] = (
                        s._pending_set_ghr[i].g & s._cfg_ghr_mask
                    )
                    # The corrective is a COMMIT-domain event, so the front view
                    # moves too and the lookahead follows it: after this cycle the
                    # two views agree again, which is what makes a later 3.9
                    # retry-restore a no-op rather than a rewind.
                    s._next_ghr_front[s._cfg_tid_implicit] = (
                        s._pending_set_ghr[i].g & s._cfg_ghr_mask
                    )
            s._pending_set_ghr_count = 0

            # 3. squash_to: dispatched into the StorageManager in Layer 1;
            #    nothing to do here — deliberately NO register write (F-6).
            s._pending_squash_to_count = 0

            # 4. fill: §3.9's `L1 <- L2` repair on the counter array, issued by a
            #    RETRY, and now BEFORE the arbitration — which is the whole content
            #    of §3.9's `fill -> update` priority on this array (2A.6 T7d, ruling
            #    1). It used to sit after step 4, where the ordering produced a
            #    silent overwrite: the train wrote `_next_counters[idx]` and the
            #    fill then rewrote the same cell with L2's value, discarding the
            #    step. Applying the fill first makes the arbitration SEE the filled
            #    cell as the base, so a same-cell pair composes into one write
            #    instead of the later writer winning by statement order.
            #    A fill still never queues and never waits: it is the one write on
            #    this array that §3.9 says may not be lost, and a fill that may sit
            #    in a buffer is a fill that may not land.
            for i in range(s._cfg_max_pending_updates):
                if i < s._pending_fill_count:
                    s._do_fill(s._pending_fill_req[i])
            s._pending_fill_count = 0

            # 5. train: the counter table, routed by port class (§3.3/D4/T7d).
            #    ADR-0050 D3: this is the ARBITRATION, not the write. On a shared
            #    port a train whose bank is serving a prediction does not touch the
            #    cell — it goes into that bank's buffer and is served later, read
            #    cycle then write cycle. A 2R1W bank defers nothing to a
            #    PREDICTION, and everything to a FILL (T7d ruling 2).
            s._train_arbitrate()
            s._pending_train_count = 0

            # 6. ADR-0050 D2: fold THIS cycle's port arrivals into the census.
            #    LAST, because step 5 is what buffers the writes; and the pending
            #    vectors are cleared HERE (the last consumer), not in `up_gshare`,
            #    which runs before this block in the CL schedule.
            #    `accesses` counts a bank ONCE per cycle however many cells it was
            #    asked for, so `reads == accesses + collisions` holds by
            #    construction — the identity the pins reconcile against, and the
            #    reason a bank that quietly stopped being counted cannot pass.
            for b in range(s._cfg_num_banks):
                # Two DIFFERENT read quantities, because read-first binds only one
                # of them. `pdrd` is the predict path's demand (window batch + L2
                # vetting cell); `rmw` is the train's own read of the cell it is
                # about to update. Both are read-port ops: a bank cannot tell a
                # requester from an internal step of another one. But a bank that
                # only ever trained in a cycle did not have a read/write CONFLICT,
                # it had one access doing both — hence `port_rw_conflicts` keys on
                # `pdrd`, or the column would count every train in the run.
                pdrd = (
                    s._pending_batch_reads[b]
                    + s._pending_cell_reads[b]
                    + s._pending_window_reads[b]
                )
                rmw = s._pending_rmw_reads[b]
                rd = pdrd + rmw
                wr = s._pending_bank_writes[b]
                # ADR-0050 R10: the PORT CLASS decides how much of this a bank can
                # serve in one cycle. `2R1W` (L1) serves two reads plus a write;
                # `1RW` (L2) serves ONE op total, and a train's RMW is two of them
                # (read, then write), so on the SRAM-shaped level the writes are
                # port traffic too and the predict wins the contention.
                #
                # `accesses` now counts SERVED port-cycles, so the conservation
                # identity keeps its shape — `ops == served + over-subscribed` —
                # and a bank that silently stopped being counted still cannot pass.
                if s._cfg_write_shares_port:
                    ops = rd + wr
                    served = 1 if ops > 0 else 0
                    over = ops - 1 if ops > 1 else 0
                    # On a shared port the write column is not a separate facility:
                    # `port_write_collisions` keeps its meaning (writes that wanted
                    # the same bank in the same cycle), while `over` is what the one
                    # port could not do at all.
                    wcoll = wr - 1 if wr > 1 else 0
                else:
                    ops = rd
                    served = (
                        s._cfg_read_ports if ops >= s._cfg_read_ports else ops
                    )
                    over = (
                        ops - s._cfg_read_ports
                        if ops > s._cfg_read_ports
                        else 0
                    )
                    wcoll = wr - 1 if wr > 1 else 0
                s._next_port_read_accesses = (
                    s._next_port_read_accesses + served
                )
                s._next_port_read_collisions = (
                    s._next_port_read_collisions + over
                )
                if (
                    wr > 0
                    and s._cfg_write_shares_port
                    and ops > s._cfg_read_ports
                ):
                    # Read-first on a shared port: the predict is served and the
                    # TRAIN is what waits. This is D3's buffer becoming reachable,
                    # counted rather than assumed.
                    s._next_port_train_defers = s._next_port_train_defers + (
                        ops - s._cfg_read_ports
                    )
                if wcoll:
                    s._next_port_write_collisions = (
                        s._next_port_write_collisions + wcoll
                    )
                if pdrd > 0 and wr > 0:
                    s._next_port_rw_conflicts = s._next_port_rw_conflicts + 1
                s._next_bank_reads[b] = s._next_bank_reads[b] + rd
                s._next_bank_writes[b] = s._next_bank_writes[b] + wr
                s._next_port_rmw_reads = s._next_port_rmw_reads + rmw
                s._next_port_ops = s._next_port_ops + ops
                s._pending_batch_reads[b] = 0
                s._pending_cell_reads[b] = 0
                s._pending_rmw_reads[b] = 0
                s._pending_window_reads[b] = 0
                s._pending_bank_writes[b] = 0
                # 2A.6 T7b B2b: the fill leg of the census. A fill is not a train, so
                # it never enters `bank_writes` / the D3 buffer columns, and the only
                # §3.9 fact it shares with a train is that both want the write port.
                inst = s._pending_bank_installs[b]
                s._next_bank_installs[b] = s._next_bank_installs[b] + inst
                s._next_cpred_fills = s._next_cpred_fills + inst
                if inst > s._next_fill_burst_peak:
                    s._next_fill_burst_peak = inst
                s._pending_bank_installs[b] = 0
                s._next_bank_writes_landed[b] = (
                    s._next_bank_writes_landed[b]
                    + s._pending_bank_writes_landed[b]
                )
                s._pending_bank_writes_landed[b] = 0
                # R1: the bypass counters are charged by callees into per-path
                # pending vectors and paid HERE, for the same reason the read
                # vectors are (R_FV05 — a callee may not write `_next_*`).
                s._next_bypass_hits = (
                    s._next_bypass_hits
                    + s._pending_batch_hits[b]
                    + s._pending_cell_hits[b]
                    + s._pending_window_hits[b]
                )
                s._pending_batch_hits[b] = 0
                s._pending_cell_hits[b] = 0
                s._pending_window_hits[b] = 0

            # T7d: the collision is counted at the OCCURRENCE now. B2b charged it at
            # the bank-cycle, which could not tell ruling 1's compose from ruling
            # 2's deferral — and the two are different fates for the same training
            # event, which is exactly what D5 says a name must not blur.
            s._next_fill_train_collisions = (
                s._next_fill_train_composed + s._next_fill_train_deferred
            )

        s.up_process = up_process

        # Constraint: up_process runs after the callee methods that buffer the
        # pending requests (CL error 14 — without this the schedule is random
        # and the pending_* reads above race the writes).  Same-cycle M -> U
        # edges only; the cross-cycle boundary is @update_ff's, not a
        # constraint's.
        s.add_constraints(
            M(s.update_hist_req) < U(up_process),
            M(s.advance_front_req) < U(up_process),
            M(s.retry_restore_req) < U(up_process),
            M(s.fill_req) < U(up_process),
            M(s.train_req) < U(up_process),
            M(s.set_ghr_req) < U(up_process),
            M(s.squash_to_req) < U(up_process),
        )

        # 2A.6 T7b B2b: the two retry legs are called from inside the BPU's
        # `up_process` (its `_do_finalize`), not from a test harness, so the edge that
        # matters is the one the BPU already declares — `U(bpu.up_process) <
        # U(cpred.up_process)`. Stated here too because a callee whose buffered write
        # can be drained before it is written is #42's defect class, and an
        # `advance_front_req` constraint was MISSING when B1 landed the port: with the
        # transport dark nothing ever called it, so nothing could show the gap.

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
                s._state_counters = [0] * cfg.num_counters
                s._next_counters = [0] * cfg.num_counters
                # §3.7: BOTH register images are seeded, or the first
                # `up_process` re-initialises `_next_ghr` from a stale
                # `_state_ghr` (v1 does this at `gshare_cl.py:548`).
                s._state_ghr = [0] * cfg.num_threads
                s._next_ghr = [0] * cfg.num_threads
                s._state_ghr_front = [0] * cfg.num_threads
                s._next_ghr_front = [0] * cfg.num_threads
                s._pending_update_hist = [None] * _max_pending_updates
                s._pending_update_hist_count = 0
                s._pending_advance_front = [None] * _max_pending_updates
                s._pending_advance_front_count = 0
                s._pending_train_req = [None] * _max_pending_updates
                s._pending_train_ghr = [None] * _max_pending_updates
                s._pending_train_count = 0
                s._pending_set_ghr = [None] * _max_pending_updates
                s._pending_set_ghr_count = 0
                s._pending_squash_to_req = [None] * _max_pending_updates
                s._pending_squash_to_count = 0
                # 2A.6 T7b B2b: R17 — the two retry legs' buffers mirror construct.
                s._pending_retry_restore = False
                s._pending_fill_req = [None] * _max_pending_updates
                s._pending_fill_count = 0
                # R17: the reset arm mirrors `construct` exactly, census included
                # — a port census that survives a reset would report a run that
                # never happened.
                s._pending_batch_reads = [0] * cfg.num_banks
                s._pending_cell_reads = [0] * cfg.num_banks
                s._pending_rmw_reads = [0] * cfg.num_banks
                s._pending_window_reads = [0] * cfg.num_banks
                s._pending_bank_writes = [0] * cfg.num_banks
                s._pending_bank_writes_landed = [0] * cfg.num_banks
                s._pending_batch_hits = [0] * cfg.num_banks
                s._pending_cell_hits = [0] * cfg.num_banks
                s._pending_window_hits = [0] * cfg.num_banks
                s._state_bank_writes_landed = [0] * cfg.num_banks
                s._next_bank_writes_landed = [0] * cfg.num_banks
                s._pending_bank_installs = [0] * cfg.num_banks
                s._state_bank_installs = [0] * cfg.num_banks
                s._next_bank_installs = [0] * cfg.num_banks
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
                s._state_bank_reads = [0] * cfg.num_banks
                s._state_bank_writes = [0] * cfg.num_banks
                s._next_bank_reads = [0] * cfg.num_banks
                s._next_bank_writes = [0] * cfg.num_banks
                s._state_port_read_accesses = 0
                s._state_port_read_collisions = 0
                s._state_port_write_collisions = 0
                s._state_port_rw_conflicts = 0
                s._state_port_rmw_reads = 0
                s._state_port_ops = 0
                s._state_port_train_defers = 0
                s._next_port_read_accesses = 0
                s._next_port_read_collisions = 0
                s._next_port_write_collisions = 0
                s._next_port_rw_conflicts = 0
                s._next_port_rmw_reads = 0
                s._next_port_ops = 0
                s._next_port_train_defers = 0
                # D3: the train buffer is state, so a reset must EMPTY it, not
                # leave a queued write to land after the flush. A train that was
                # still in flight at the squash point belongs to path space the
                # reset has just discarded, and letting its write reach the table
                # would be the same class of defect as the #32 row leak — a stale
                # occurrence landing in a cleared world.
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
            else:
                for i in range(s._cfg_num_counters):
                    s._state_counters[i] = s._next_counters[i]
                for tid in range(s._cfg_num_threads):
                    s._state_ghr[tid] = s._next_ghr[tid]
                    s._state_ghr_front[tid] = s._next_ghr_front[tid]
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
                s._state_port_read_accesses = s._next_port_read_accesses
                s._state_port_read_collisions = s._next_port_read_collisions
                s._state_port_write_collisions = s._next_port_write_collisions
                s._state_port_rw_conflicts = s._next_port_rw_conflicts
                s._state_port_rmw_reads = s._next_port_rmw_reads
                s._state_port_ops = s._next_port_ops
                s._state_port_train_defers = s._next_port_train_defers
                # D3: the queue publishes with the counters it is waiting to
                # reach, from the same edge — which is what makes R1's bypass
                # ("any record at any age is visible to a lookup in that bank")
                # a property of the committed view rather than a race.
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
        """ADR-0018 / BAC §0.2(1) / ADR-0051: the contract's ONE rule, by another name.

        The arithmetic lives in `interfaces/bpu_btb_ifc_v2.last2byte_key`, shared by
        the BTB, the BPU and both cPred engines.  This wrapper stays only because
        callers and pins already reach it by name; a second COPY of the formula — in
        either direction — is the condition ADR-0051 exists to end.
        """
        return contract_last2byte_key(pc, inst_size)

    def _counter_index(s, key, ghr):
        """`index = ((group ^ slot_fold) ^ ghr) % cfg_num_counters` (§1.6.2),
        with the §10 bank partition applied when the table is banked.

        `group = key >> cfg_inst_shift` (4-byte granularity) and `slot_fold` is
        `s._cfg_slot_fold` when the key's 2-byte slot bit `key[1]` is set, else
        0 — S21: without the fold a 2B branch at offset 0 and one at offset 2 of
        the same 4-byte group share a counter, which resolve-time training and
        the L2 per-member prediction (S15) cannot tolerate.  Dropping the shift
        instead is not the fix — see §1.6.2's parity-hole note.

        2A.4' T6 (`cfg_num_banks > 1`): the LOW `bank_bits` index bits ARE the
        bank field, and the field is `bank_field()` from the contract — the 2-byte
        slot index XOR the 4-byte group index, raw PC bits only.  The fold (the
        SAME contract-owned `slot_fold_for()` term, never a second copy of the
        rule) and the path history are then applied STRICTLY ABOVE it: the hash is
        reduced into the WITHIN-BANK space (`% (N >> bank_bits)`) and shifted up
        into the bits above the field, so nothing but the PC ever writes a bank
        bit.  Reduce-then-shift rather than shift-then-reduce stays load-bearing
        and measured: discarding the hash's low `bank_bits` drops exactly the
        entropy that separates ADJACENT groups and aliased two members four bytes
        apart into one counter.

        RULINGS 2026-10-03, both on the record in ADR-0050 D2.  The field was
        first the 2-byte SLOT index (§10/S21b as written): for a 4-byte-aligned
        branch `key = (pc+3)&~1 ≡ 2 (mod 4)`, so bit 0 is CONSTANT 1 — set by
        instruction SIZE, not by position — and half the banks are unreachable
        (`rv64ui-p-add`: `bank_reads = [0, 25]` at 2 banks, `[0, 2, 0, 13, 0, 9,
        0, 1]` at 8).  It was then ruled to the GROUP index alone, which cleared
        the dead banks and cost more than it saved on compressed code (two 2-byte
        branches of one group share a bank: `median` vetting collisions 8937 ->
        12977 at the shipped 2 banks).  The XOR of the two is Grey code, so one
        bank bit answers to BOTH parities: 8942 @2 and 3180 @4 on `median`, and no
        dead bank on either program.

        What the XOR does NOT remove: Grey-code truncation is a bijection over 2^b
        CONSECUTIVE slots, not over arbitrary sets, so a window straddling a group
        boundary can still double-book a bank.  Counted (`port_read_collisions`),
        and it is a port collision — never an alias, because the fold keeps the two
        slots' counters distinct.

        No value of `ghr` or of the fold can move a member's bank, which is the
        property a pin holds.  At `bank_bits == 0` the expression below reduces to
        §1.6.2's rule verbatim, so a cPred-L1 instance is unchanged to the bit.
        """
        group = key >> s._cfg_inst_shift
        if (key >> 1) & 1:
            group ^= s._cfg_slot_fold
        group ^= ghr
        b = s._cfg_bank_bits
        if b == 0:
            return group % s._cfg_num_counters
        bank = bank_field(key, 1 << b, s._cfg_inst_shift)
        above = group % (s._cfg_num_counters >> b)
        return (above << b) | bank

    def _bank_of_index(s, idx):
        """ADR-0050 D2: which bank owns this index — the PORT's question.

        One expression, and it is a projection rather than a second hash:
        `_counter_index` puts the PC's slot-XOR-group field in the LOW
        `bank_bits` and applies the fold and the history strictly above it, so
        `idx & mask` recovers the bank and nothing else can. That identity is why
        the bank needs no lookup table and no arbiter, and why an unbanked table
        (`bank_bits == 0`, mask 0) answers "bank 0" for every cell — the same code
        path, one bank, all the traffic on it.
        """
        return idx & s._cfg_bank_mask

    # ------------------------------------------------------------------
    # ADR-0050 D3: the per-bank train buffer.
    # ------------------------------------------------------------------

    def _buf_slot(s, bank, j):
        """Flat slot for queue position `j` of bank `bank`."""
        return bank * s._cfg_train_buf_depth + j

    def _buf_count(s, bank):
        """Occupancy of one bank's queue, off the same-pass working copy.

        Entries are kept CONTIGUOUS from slot 0 (see `_buf_pop_head`), so this is a
        count of leading valid slots and not a search — which is also what makes
        "queue order" mean "slot order", the identity `_buf_base` folds along.
        """
        n = 0
        for j in range(s._cfg_train_buf_depth):
            if s._next_train_valid[s._buf_slot(bank, j)]:
                n = n + 1
        return n

    def _buf_base(s, bank, upto, idx):
        """D3 clause 2: the value occurrence `upto` composes ONTO.

        A LEFT FOLD over the committed cell and every OLDER queued occurrence to the
        same cell, in queue order — a phase-1 entry contributes the value its own
        read already composed (it has not reached the array yet, and this is the
        only place it can be seen), a phase-0 entry contributes one step.

        The fold and a net are NOT the same function, which is the difference D3
        calls load-bearing: two buffered "taken" trains on a base of 1 reach 3,
        while `+1 +1` with one clamp reports 2, and a `not-taken, taken` pair on a
        base of 3 reaches 3 while the net reaches 2. A counter that misses an update
        has no recovery path (D5), so silently losing half of a training burst is a
        correctness defect wearing a merge rule's clothes.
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
                value = s._buf_step(value, s._next_train_taken[e] == 1)
        return value

    def _buf_step(s, value, taken):
        """The saturating step, in ONE place so the fold and the write agree.

        Contract-owned (ADR-0050 D3 clause 2): the fold that produces a read's
        merged answer and the write that finally reaches the array call the SAME
        function, so "what the lookup saw" and "what the cell holds" cannot drift by
        one clamp.
        """
        return counter_step(value, taken)

    def _buf_lookup(s, idx):
        """R1's bypass: the value a read of `idx` returns while a train owns it.

        The committed cell merged with everything this bank's queue still owes, in
        queue order — the SAME fold `_buf_base` uses for a train's own read, against
        the same rule, so a requester and the update path can never disagree about
        what a cell holds.

        It reads `_state_train_*` and nothing else. The alternative — `_pending_*` or
        `_next_*` — would make `taken_mask` depend on the intra-cycle permutation of
        `train_req` against `batch_lookup_req`, which is #42's defect class, and the
        CL schedule gives no order between two callee methods in one cycle. Reading
        the committed queue means an occurrence enqueued at N is visible from N+1,
        which is exactly ADR-0021 §7's install-visibility gate: R1's point is that
        the BYPASS is what restores it once a record can sit longer than one cycle,
        so visibility comes from the merge and not from the depth being 1.

        This is where §7.1's read rows stop meaning "a read of the array". A lookup
        that appears to read committed state and does not is a trap for the next
        reader, which is why the sentence belongs in the spec and not only here.
        """
        committed = s._state_counters[idx]
        bank = s._bank_of_index(idx)
        value = committed
        for j in range(s._cfg_train_buf_depth):
            e = s._buf_slot(bank, j)
            if not s._state_train_valid[e]:
                continue
            if s._state_train_idx[e] != idx:
                continue
            if s._state_train_phase[e] == 1:
                value = s._state_train_value[e]
            else:
                value = s._buf_step(value, s._state_train_taken[e] == 1)
        return value

    def _buf_hit(s, idx, value):
        """True when the merged answer differs from the committed cell.

        The read paths call this and charge THEIR OWN pending hit vector, because a
        callee may not write `_next_*` (R_FV05) and R14a will not let three of them
        share one pending counter. `up_process` step 5 pays the three into
        `bypass_hits`.
        """
        return value != s._state_counters[idx]

    def _buf_enqueue(s, bank, idx, taken, phase, value):
        """Park one occurrence at the tail of its bank's queue.

        Full is an ASSERT and never a drop (D5). The census is bumped BEFORE the
        assert so a run that reaches the line reports the number in the same place
        it failed, and the harness's `overflow == 0` identity then measures
        reachability instead of claiming it.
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
                "BPredUnitV2CL §7.1/D3: bank "
                f"{bank}'s train buffer is full at depth "
                f"{s._cfg_train_buf_depth}. A dropped training update has no "
                "recovery path (D5), so this is a refusal to represent the access "
                "pattern, not a backpressure state. The rate law behind it: an "
                "occurrence costs its bank TWO port-cycles (R9: a train is an RMW) "
                "and read-first gives it only cycles the predict left, so a bank "
                "needs at least two idle cycles per arrival. That is what "
                "R10's bank count buys — 2 x the window's slots leaves half the "
                "banks idle every cycle — AND what an ADVANCING window base buys, "
                "because a stationary window covers the SAME 16 banks forever and "
                "starves them at any bank count (measured: overflow at depth+1 "
                "arrivals with 32 banks and a fixed covering window, versus "
                "asked==landed and peak==1 with the same count and moving bases). "
                "Raise `cpred_train_buf_depth` only if the pattern really is "
                "burstier; if it is a fixed window, the depth postpones this line "
                "rather than fixing the configuration."
            )
        s._next_train_valid[free] = True
        s._next_train_idx[free] = idx
        s._next_train_taken[free] = taken
        s._next_train_phase[free] = phase
        s._next_train_value[free] = value
        return free

    def _buf_pop_head(s, bank):
        """Retire the head and keep the queue contiguous.

        Only slot 0 is ever served, so a head-pop plus a shift is the whole
        dequeue. A circular buffer with a moving head pointer would let queue order
        stop being slot order, and `_buf_base` folds along slot order — the cost
        would be a composition that applies a younger train before an older one.
        """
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
        """The predict path's read demand on this bank, THIS cycle.

        Three vectors summed, because §1.6.2's three read ports are three facts
        (R14a forced them apart) and a single-port bank can only see the total.
        Read-first binds THIS against the maintenance read — not the maintenance
        against itself, which is why `_pending_rmw_reads` is deliberately absent.
        """
        return (
            s._pending_batch_reads[bank]
            + s._pending_cell_reads[bank]
            + s._pending_window_reads[bank]
        )

    def _train_index_of(s, req, slot):
        """The occurrence's `(index, bank)` pair — the CAM key and nothing else.

        Split out of `_do_train` so the arbitration can choose a bank BEFORE
        deciding whether the cell gets touched; that ordering is the difference
        between a buffer and a census. The image stays the CKPT at `ckpt_idx`
        (I1 / the H0 reader rule), never the live register, and the fallbacks are
        unchanged and still load-bearing: for a SHARED READER "the live register"
        is the OWNER's, because this instance's own register never advances.
        """
        ghr = s._pending_train_ghr[slot]
        if ghr is None:
            if s._cfg_shared_chkpt:
                ghr = s.ghr_reader(s._cfg_tid_implicit)
            else:
                ghr = s._state_ghr[s._cfg_tid_implicit]
        idx = s._counter_index(req.key, ghr)
        return idx, s._bank_of_index(idx)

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
                    "GshareV2CL: bank "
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
                s._next_counters[head_idx] = s._buf_step(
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
                s._next_train_value[e] = s._buf_step(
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
            idx, bank = s._train_index_of(req, i)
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
                s._next_counters[idx] = s._buf_step(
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
                        bank, idx, taken, 1, s._buf_step(base, taken == 1)
                    )
                s._next_train_buf_enqueued = s._next_train_buf_enqueued + 1
                continue
            if s._cfg_write_shares_port:
                # The bank is free: this cycle is the RMW's READ. Compose over the
                # cell plus everything older in the queue, park the entry at phase
                # 1, and let the next served cycle write it.
                base = s._buf_base(bank, s._buf_count(bank), idx)
                s._buf_enqueue(
                    bank, idx, taken, 1, s._buf_step(base, taken == 1)
                )
                port_busy[bank] = True
                continue
            # 2R1W with its write port free: the occurrence applies in full in the
            # cycle it arrives, exactly as before D3. `_do_train` charges the landing
            # and nothing else, because the two demand lines above already did.
            s._do_train(req, i)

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

    def get_perf(s):
        """ADR-0050 D2: the array's own port census, on the ARRAY.

        Same shape as `BTBBankV2CL`'s per-bank vectors (#52): the per-bank load is
        reported as a vector, and the derived totals are recomputed here rather
        than stored a third time, so there is one place that can be wrong.
        `port_reads` is the number of CELLS asked for; `port_read_accesses` is the
        number of bank-reads that demands at 1R per bank per cycle; the difference
        is `port_read_collisions`, and it is the quantity a bank-count sweep exists
        to drive to zero.

        `port_reads` INCLUDES `port_rmw_reads`: a train reads the cell it updates,
        and the read port cannot tell that access from a requester's. Exposing the
        term separately is what lets a sweep say how much of a bank's read demand
        is prediction and how much is maintenance — read-first binds those two
        differently, so one number for both would report a collision the law says
        cannot cost anything.
        """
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
            # D3: `port_writes` is the DEMAND (what the banks were asked to write)
            # and `port_writes_landed` is what reached a cell. They were the same
            # number until the queue existed; the difference IS the deferral, so
            # `enqueued == port_writes - port_writes_landed` is pinned rather than
            # left to a reader who has to know two columns used to be one.
            "bank_writes_landed": list(s._state_bank_writes_landed),
            "port_writes_landed": landed,
            # 2A.6 T7b B2b: the §3.9 fill leg. `bank_installs` is a per-bank vector of
            # cells REWRITTEN by a retry (never a train), `cpred_fills` its total, and
            # `fill_train_collisions` counts the banks that were asked for a fill and a
            # train write in the same cycle — §3.9's `fill -> update` priority, named at
            # the loser the way `btb_l1_fill_port_lost` names it on the BTB. It is NOT
            # in D5's train identity: a fill has no resolve behind it, so folding it into
            # `writes + law_skipped + skid_full == resolve_train - filtered` would make
            # that sum depend on an event it says nothing about.
            "bank_installs": list(s._state_bank_installs),
            "cpred_fills": s._state_cpred_fills,
            "fill_burst_peak": s._state_fill_burst_peak,
            "fill_train_composed": s._state_fill_train_composed,
            "fill_train_deferred": s._state_fill_train_deferred,
            "fill_train_collisions": s._state_fill_train_collisions,
            "port_rmw_reads": s._state_port_rmw_reads,
            "port_ops": s._state_port_ops,
            "port_train_defers": s._state_port_train_defers,
            "port_class": s._cfg_port_class,
            "read_ports": s._cfg_read_ports,
            # ADR-0050 D3: what the deferral COST, as opposed to the demand that
            # caused it. `port_train_defers` is the R10 column (a count of
            # oversubscribed cycles) and is kept so the sweep stays comparable;
            # these are the columns that only exist now that a deferred train is a
            # thing that happened rather than a thing that was counted.
            "train_buf_depth": s._cfg_train_buf_depth,
            "train_buf_enqueued": s._state_train_buf_enqueued,
            "train_buf_requeued": s._state_train_buf_requeued,
            "train_buf_drained": s._state_train_buf_drained,
            "train_buf_overflow": s._state_train_buf_overflow,
            "train_buf_residual": s._state_train_buf_residual,
            "train_buf_peak": s._state_train_buf_peak,
            "bypass_hits": s._state_bypass_hits,
            "port_read_accesses": s._state_port_read_accesses,
            "port_read_collisions": s._state_port_read_collisions,
            "port_write_collisions": s._state_port_write_collisions,
            "port_rw_conflicts": s._state_port_rw_conflicts,
        }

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
        return s.chkpt_alloc_sm(
            s._cfg_tid_implicit,
            BPChkptEntry(valid=True, ghr=ghr & s._cfg_ghr_mask),
        )

    def _do_chkpt_write(s, idx, data):
        """Complete an allocated checkpoint entry (TAGE terminal/path map).

        The entry keeps `(valid, ghr, map)` so `_chkpt_ghr_at` — and every
        gshare/bimodal consumer — reads exactly the value the alloc stored.
        """
        assert s.chkpt_write_sm.rdy(), (
            "GshareV2CL: the checkpoint write buffer refused a finalize field "
            "update; the store's cfg_max_write_entries is under-sized"
        )
        return s.chkpt_write_sm(idx, data)

    def _chkpt_payload_at(s, tid, idx):
        """The TAGE map stored at `idx`, or None (gshare/bimodal entry).

        Only the TAGE finalize appends a map; every other entry is the
        `(valid, ghr)` pair, so the reader is total over both shapes.
        """
        if s._cfg_shared_chkpt:
            return s.chkpt_payload_reader(tid, idx)
        if 0 <= idx < s.chkpt_depth():
            entry = s.chkpt_get_by_index(idx)
            if entry is not None and entry.valid and entry.ckpt is not None:
                return entry.ckpt
        return None

    def _chkpt_ghr_at(s, tid, idx) -> Optional[int]:
        """Stored H0 image at `idx`, or None when the slot is not live.

        2A.4' T6: with a shared reader this returns the OWNER's image at the
        same index — the same list, so the two counter tables train at the same
        H0 a lookup consulted (I1), and there is nothing here to keep in sync.
        """
        if s._cfg_shared_chkpt:
            return s.chkpt_ghr_reader(tid, idx)
        if 0 <= idx < s.chkpt_depth():
            entry = s.chkpt_get_by_index(idx)
            if entry is not None and entry.valid:
                return entry.ghr
        return None

    def _do_update_hist(s, req):
        """One speculative GHR push: `_next_ghr = (_next_ghr << 1) | bit`."""
        s._next_ghr[s._cfg_tid_implicit] = (
            (s._next_ghr[s._cfg_tid_implicit] << 1)
            | (1 if req.taken_bit else 0)
        ) & s._cfg_ghr_mask

    def _do_advance_front(s, req):
        """One FRONT push: `_next_ghr_front = (_next_ghr_front << 1) | bit`.

        The bit is a FINAL direction (a finalized window's own), not a speculative
        prediction -- that distinction is the whole content of the two views, and
        it is why this is a separate port and register rather than a second call
        to `_do_update_hist`.
        """
        s._next_ghr_front[s._cfg_tid_implicit] = (
            (s._next_ghr_front[s._cfg_tid_implicit] << 1)
            | (1 if req.taken_bit else 0)
        ) & s._cfg_ghr_mask

    def _do_fill(s, req):
        """2A.6 T7b B2b: install ONE cell from cPred-L2's value.

        A fill is a WRITE, not a read-modify-write (ruled 2026-10-07), which is the
        whole difference from `_do_train`: no RMW read is charged, no step is computed,
        and no place in D3's buffer is needed. The value is the L2 stage's own cell,
        carried by the requester from the window read it had already performed, so this
        is §3.9's "no 2nd lookup" honoured rather than a new access pattern.

        The index is computed from `req.ghr` — the retried window's carried `tag_image`
        — and never from the live register. That is the H0-reader rule (§0) moved from a
        train to a fill, and it is load-bearing twice over: it is the same expression the
        accept leg uses, so the repaired cell is the cell the re-issued predict will read;
        and after §3.9's `lookahead <- front` the live register holds that very image
        again, so a fill at the live register would happen to agree — which is exactly the
        kind of coincidence that stops holding the day the restore moves a cycle.
        """
        idx = s._counter_index(req.key, req.ghr)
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
            f"GshareV2CL: bank {bank} fill ledger full at {n} \u2014 the "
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

    def _do_train(s, req, slot):
        """Apply one training occurrence to the counter shadow.

        [ADR-0048 R2] There is exactly one train caller in the model — the BPU's
        `_do_resolve` — and a branch resolves once, so one write per occurrence is
        structural.  The line this replaced was
        `if (mode == "squash") != req.squashed: return`, which silently DISCARDED
        every counter write whose flag disagreed with the configured mode; leaving
        it in place would have made the resolve-time train a no-op that no
        correctness test could see.  The mode knob and the flag are both gone, so
        nothing here routes.

        The image is the CKPT at `ckpt_idx` (I1 / the H0 reader rule), never the
        live register: by the time a member trains, the register has advanced past
        its BB.

        ADR-0050 D2: the write is a port access too, and it is censused at the
        bank the index names.  `IssueWidth_Branch = 1` bounds the write side at one
        per cycle, so `port_write_collisions` is expected to read zero — which is
        exactly why it is counted rather than assumed: the bound is a property of
        the caller, and a table that cannot see the violation cannot report it.
        """
        ghr = s._pending_train_ghr[slot]
        if ghr is None:
            # No live ckpt at `ckpt_idx` (out-of-range / already released):
            # fall back to the live register, as v1 does (`gshare_cl.py:349`).
            # 2A.4' T6: for a SHARED READER "the live register" is the OWNER's —
            # this instance's own register is never advanced (the H0 list and the
            # history it belongs to are the owner's), so falling back to it would
            # silently train at 0.
            if s._cfg_shared_chkpt:
                ghr = s.ghr_reader(s._cfg_tid_implicit)
            else:
                ghr = s._state_ghr[s._cfg_tid_implicit]
        idx = s._counter_index(req.key, ghr)
        bank = s._bank_of_index(idx)
        # T7d: the DEMAND lines moved to `_train_arbitrate`'s arrival loop, which
        # charges them before it decides what the port does — a composed occurrence
        # and a deferred one both asked. What stays here is the landing, so
        # `port_writes - port_writes_landed` is still exactly the backlog.
        s._pending_bank_writes_landed[bank] = (
            s._pending_bank_writes_landed[bank] + 1
        )
        counter = s._next_counters[idx]
        s._next_counters[idx] = counter_step(counter, req.taken)
