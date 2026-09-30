"""BTB_v2 — window-organized BTB (CL level), v2 frontend.

Spec reference: BPredUnit_CL_v2_Block_Spec.md §3.6 (storage — primary),
§1.2 (`btb_window_req / resp`), §1.6.1 (sub-block ports), §7 (parameters).
Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §4 (Layer 1).

Storage model (spec §3.6)::

    ways/set/index: entries[S_n] x cfg_ways; entry = {valid, tag, records[16]}
    record (per 2B slot i): {valid, target_slot(4b), br_type(3b),
                             is_call, is_return, is_indirect, is_uncond,
                             inst_size(1b)}          # pc = wbase + 2i (derived)
    per SET shared slot pool: targets[16] (addresses); record.target_slot -> pool

Indexing (spec §3.6)::

    wbase = align_down(pc, FT_SIZE)
    win   = wbase >> log2(cfg_ft_size)
    index = win % num_sets          # NOT (wbase >> 1) % num_sets
    tag   = (win >> log2(num_sets)) & ((1 << cfg_tag_bits) - 1)

Indexing an aligned base with v1's `(base >> 1) % sets` collapses *every*
window into set 0 (the A1/F1 defect); the window NUMBER is what is indexed.

Target-slot pool (§3.6 / ADR-0047 §1): the pool is per SET and shared by all
ways of that set.  Slot consumers are the direct-target branches (conds and
direct unconds, including direct calls); **returns and indirects ride record
metadata only** and consume no slot — their targets come from the RAS / iPred
at predict time.

`inst_size` is 1 bit with the single house convention: 0 = 2 bytes (RVC),
1 = 4 bytes.  `pc` is DERIVED (`wbase + 2*offset`) and is not a record field.

CL layering (pymtl3-modeling skill, 5-layer pattern):
  * Layer 1 (CalleeIfcCL: `window_req`, `update_req`, `flush_req`) writes only
    `s._pending_*` and reads committed `s._state_*`; the read response is a pure
    function of committed state.
  * Layer 2 (`up_load`, @update_once) copies `_state_*` into `_next_*`.
  * Layer 3 (`up_process`, @update_once) applies the pending requests, writing
    `_next_*` only.
  * Layer 5 (`up_commit`, @update_ff) commits `_next_*` -> `_state_*` and is the
    only writer of `_state_*`.

The install visibility contract is one cycle after acceptance, exactly as in
the landed v1 BTB: a request buffered in cycle N is applied by that cycle's
`up_process` and becomes readable once cycle N's `up_commit` has run, i.e. on
the DUT's clock edge into cycle N+1.
"""

from dataclasses import (
    dataclass,
    field,
)

from pymtl3 import *

from .interfaces.bpu_btb_ifc_v2 import (
    BTBWindowRecord,
    BTBWindowReq,
    BTBWindowResp,
)
from .interfaces.types import BranchType
from .params import O3Params as P

# ---------------------------------------------------------------------------
# Window geometry (spec §7): slots = FT_SIZE / minInstSize, with minInstSize = 2
# (the 2B granularity at which BTB records are keyed).
# ---------------------------------------------------------------------------
BTB_V2_MIN_INST_SIZE = 2

# ---------------------------------------------------------------------------
# Branch-type encoding (BPU v2 §1.6.2, "Branch-type encoding (F-26r,
# normative)"): `br_type` everywhere in v2 is the landed `BranchType` enum
# (`bpred_unit_cl.py`).  The names below are the v2 BTB's vocabulary for the
# five types it stores; they are ALIASES, never a private numbering — an
# earlier private table here collided with the landed enum on every value
# (its 0 was "conditional" while the landed 0 is `NoBranch`, and so on), which
# silently mis-selected the slot-consumer set.
#
# Slot-consumer rule (§1.6.2): consumers are `DirectCond`, `DirectUncond` and
# `CallDirect`; `Return` and ALL indirects (including `CallIndirect`) ride
# record metadata only.
# ---------------------------------------------------------------------------
BTB_V2_TYPE_COND = BranchType.DirectCond
BTB_V2_TYPE_DIRECT = BranchType.DirectUncond
BTB_V2_TYPE_CALL = BranchType.CallDirect
BTB_V2_TYPE_INDIRECT = BranchType.CallIndirect
BTB_V2_TYPE_RETURN = BranchType.Return


@dataclass
class BTBWindowRecord:
    """One 2B-slot record of a BTB window (spec §3.6 record / §1.2 resp).

    `pc = window_base + 2*offset` is DERIVED, never stored.

    `target` is the RESOLVED address: the record stores a reference into the
    per-set shared slot pool and the address itself lives in the pool (§3.6).
    `slot == 0` is the null slot — the reference a metadata-only record (return
    or indirect) holds, which reads back as address 0.
    """

    valid: bool = False
    offset: int = 0  # absolute window slot, 0..(FT_SIZE/2 - 1)
    target: int = 0  # slot-resolved branch target
    is_valid: bool = False  # target slot in use, storing `target`
    slot: int = 0  # reference into the per-set shared slot pool
    br_type: int = 0  # BranchTypeWidth = 3
    is_call: bool = False
    is_return: bool = False
    is_indirect: bool = False
    is_uncond: bool = False
    inst_size: int = 0  # 1 bit: 0 = 2 bytes (RVC), 1 = 4 bytes


@dataclass
class BTBWayV2:
    """One BTB way of a set: a validity bit, a tag, and the window's records."""

    valid: bool = False
    tag: int = 0


@dataclass
class BTBInstallV2:
    """One buffered per-branch install (`btb_update_req`, spec §1.6.1)."""

    valid: bool = False
    pc: int = 0
    target: int = 0
    tid: int = 0
    br_type: int = 0
    is_call: bool = False
    is_return: bool = False
    is_indirect: bool = False
    is_uncond: bool = False
    inst_size: int = 1


class BTBv2CL(Component):
    """Window-organized BTB (v2).

    Ports (spec §1.2/§1.6.1):
      * `window_req(BTBWindowReq{start_pc, tid}) -> BTBWindowResp` — one aligned
        window read per FT, plus AT MOST ONE buffered MRU update per call.
      * `update_req(BTBUpdateReqV2)` — per-branch install (<= 8/cycle); installs
        of one window coalesce into one merged window write per pass.
      * `flush_req(BTBFlushReq)` — invalidate all ways.

    Layout: every state array is FLAT and every element is a distinct object
    (constructed with a `[factory()] * N` template followed by a de-aliasing
    loop), so no two array elements ever share mutable state:

        _state_ways   [set * cfg_ways + way]
        _state_records[((set * cfg_ways) + way) * cfg_slots + offset]
        _state_targets[set * (cfg_slots + 1) + slot]      # slot 0 = null slot
        _state_lru    [set][i]                            # MRU -> LRU per set
    """

    def construct(
        s,
        cfg_num_sets=16,
        cfg_ways=4,
        cfg_tag_bits=16,
        cfg_ft_size=32,
        cfg_num_threads=1,
    ):
        s._cfg_num_sets = cfg_num_sets
        s._cfg_ways = cfg_ways
        s._cfg_tag_bits = cfg_tag_bits
        s._cfg_ft_size = cfg_ft_size
        s._cfg_num_threads = cfg_num_threads

        # Install buffer depth (spec §1.6.1: `btb_update_req` is <= 8/cycle
        # pending), also the pending-order loop bound for admission.
        s._cfg_update_pending = 8

        # FT_SIZE must define a whole number of 2B slots (spec §7: slots = 16
        # at the default FT_SIZE=32, minInstSize=2).
        assert (
            cfg_ft_size > 0 and cfg_ft_size % BTB_V2_MIN_INST_SIZE == 0
        ), f"BTBv2CL: cfg_ft_size={cfg_ft_size} must be a positive multiple of 2"

        # Slots per window = FT_SIZE / minInstSize.  The per-set shared slot
        # pool is exactly that deep (§3.6/A-4), so it must be a power of two
        # for a record's slot reference to be an index.
        s._cfg_slots = cfg_ft_size // BTB_V2_MIN_INST_SIZE
        assert s._cfg_slots > 0 and (s._cfg_slots & (s._cfg_slots - 1)) == 0, (
            f"BTBv2CL: slots per window = cfg_ft_size/minInstSize = "
            f"{s._cfg_slots} must be a power of 2"
        )

        # num_sets MUST be a power of 2 (spec §3.6 indexing uses % / log2).
        assert (
            cfg_num_sets > 0 and (cfg_num_sets & (cfg_num_sets - 1)) == 0
        ), f"BTBv2CL: cfg_num_sets={cfg_num_sets} is not a power of 2"

        # Window-number shift (spec §3.6 `win = pc >> log2(FT_SIZE)`) and
        # set-index shift (spec §3.6 `index = win % num_sets`), derived by
        # explicit division so both are plain compile-time constants.
        s._cfg_ft_shift = 0
        t = cfg_ft_size
        for _i in range(32):
            if t > 1:
                s._cfg_ft_shift = s._cfg_ft_shift + 1
                t = t // 2
        s._cfg_set_shift = 0
        t = cfg_num_sets
        for _i in range(32):
            if t > 1:
                s._cfg_set_shift = s._cfg_set_shift + 1
                t = t // 2

        # Pool depth in slots, including the null slot at index 0.
        s._cfg_pool = s._cfg_slots + 1
        s._cfg_tag_mask = (1 << cfg_tag_bits) - 1

        # ------------------------------------------------------------------
        # Constant factories and pure helpers (construct-local, so they are
        # usable from the blocks and from the reset branch).
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_rec():
            return BTBWindowRecord(valid=False)

        # cl_check: const_func
        def _make_way():
            return BTBWayV2(valid=False)

        # cl_check: const_func
        def _make_install():
            return BTBInstallV2(valid=False)

        # cl_check: const_func
        def _make_lru_row():
            return list(range(cfg_ways))

        # cl_check: const_func
        def _make_record(
            offset,
            slot,
            is_valid,
            target,
            br_type,
            is_call,
            is_return,
            is_indirect,
            is_uncond,
            inst_size,
        ):
            """A live record (external call confined to a const factory)."""
            return BTBWindowRecord(
                valid=True,
                offset=offset,
                slot=slot,
                is_valid=is_valid,
                target=target,
                br_type=br_type,
                is_call=is_call,
                is_return=is_return,
                is_indirect=is_indirect,
                is_uncond=is_uncond,
                inst_size=inst_size,
            )

        # cl_check: const_func
        def _make_window_resp(window_base, records, count):
            """A window read response (spec §1.2 `resp`)."""
            return BTBWindowResp(
                window_base=window_base, records=records, count=count
            )

        # cl_check: const_func
        def _make_slot_target(target):
            """A live pool slot holding one address (spec §3.6 `targets[16]`)."""
            return BTBWindowRecord(valid=True, is_valid=True, target=target)

        # ------------------------------------------------------------------
        # Storage.  Template + de-aliasing loop: every element is a distinct
        # object, so an in-place record update can never alias another element.
        # ------------------------------------------------------------------
        s._state_ways = [_make_way()] * (s._cfg_num_sets * s._cfg_ways)
        s._state_records = [_make_rec()] * (
            s._cfg_num_sets * s._cfg_ways * s._cfg_slots
        )
        s._state_targets = [_make_rec()] * (s._cfg_num_sets * s._cfg_pool)
        s._next_ways = [_make_way()] * (s._cfg_num_sets * s._cfg_ways)
        s._next_records = [_make_rec()] * (
            s._cfg_num_sets * s._cfg_ways * s._cfg_slots
        )
        s._next_targets = [_make_rec()] * (s._cfg_num_sets * s._cfg_pool)
        for i in range(s._cfg_num_sets * s._cfg_ways):
            s._state_ways[i] = _make_way()
            s._next_ways[i] = _make_way()
        for i in range(s._cfg_num_sets * s._cfg_ways * s._cfg_slots):
            s._state_records[i] = _make_rec()
            s._next_records[i] = _make_rec()
        for i in range(s._cfg_num_sets * s._cfg_pool):
            s._state_targets[i] = _make_rec()
            s._next_targets[i] = _make_rec()

        # LRU order per set: a permutation of the set's way indices, MRU first.
        # Nested (one row per set) so the permutation invariant R_FV10 checks is
        # a real property of each row.
        s._state_lru = [_make_lru_row()] * s._cfg_num_sets
        s._next_lru = [_make_lru_row()] * s._cfg_num_sets
        for set_idx in range(s._cfg_num_sets):
            s._state_lru[set_idx] = _make_lru_row()
            s._next_lru[set_idx] = _make_lru_row()

        # ------------------------------------------------------------------
        # Layer 1 — pending_* (written only by the CalleeIfcCL methods below).
        # ------------------------------------------------------------------
        s._pending_read = None  # BTBWindowReq — this cycle's window read
        s._pending_mru = False  # bool — exactly one buffered MRU update
        s._pending_mru_set = 0
        s._pending_mru_way = 0
        s._pending_flush = False
        s._pending_installs = [_make_install()] * s._cfg_update_pending
        for i in range(s._cfg_update_pending):
            s._pending_installs[i] = _make_install()

        # ------------------------------------------------------------------
        # Layer 1 — the callee ports.
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _align_down(pc):
            """align_down(pc, FT_SIZE) — the window base (spec §1.2 resp)."""
            return pc - (pc % cfg_ft_size)

        def _check_slot_claim(set_idx, rec):
            """SHOULD-NEVER-FIRE assertion (plan-set 2026-09-24 §RESOLVED
            2026-09-25, ruling 2): a record whose CLASS consumes a target slot
            must actually HOLD a slot claim.

            The ghost that steered the four `-v-` ELFs into their `fail:` label
            was exactly the opposite shape — `valid=1 br_type=IndirectUncond
            is_valid=0 slot=0 target=0` — and because class 7 is always taken,
            `predict_ft` read it as a taken terminal with no target.  Occupancy
            is recomputed from live records (§3.6), so a record that wants a
            slot and holds none is not merely untidy: it is a record nothing
            ever accounted for.

            The gate is the CONSUMPTION CLASS, not the target value.  A
            metadata-only record (return / indirect) legitimately carries
            `slot == 0` and `target == 0` (§1.6.2), and a slot-consuming record
            whose pool entry holds address 0 is a caller-supplied target of 0,
            not a missing claim — both read cleanly here.
            """
            if not rec.valid:
                return
            if not s._wants_slot(rec):
                return
            assert rec.is_valid and rec.slot >= 1, (
                "BTBv2CL: a slot-consuming record holds no slot claim in set "
                f"{set_idx} (offset {rec.offset}, br_type {rec.br_type}, "
                f"is_valid {rec.is_valid}, slot {rec.slot}) — should never "
                "fire; see plan-set 2026-09-24 RESOLVED 2026-09-25 ruling 2"
            )

        def _window_req(req):
            """Spec §1.2: read the aligned window of `req.start_pc`.

            A PURE READ of committed state — the response must not depend on
            pending state, or the caller's same-cycle chain would observe an
            update that only lands on the next edge.  A hit BUFFERS one MRU
            update; `rdy()` reports the depth-1 slot free, so exactly one MRU
            update per call is structurally enforceable.  A multi-hit scan that
            buffered per hit would silently drop all but the last (the
            ADR-0019 defect).
            """
            wbase = _align_down(req.start_pc)
            set_idx = s._win_index(wbase)
            tag = s._win_tag(wbase)
            way = s._find_way_state(s._state_ways, set_idx, tag)
            if way < 0:
                return _make_window_resp(wbase, [], 0)
            s._pending_mru = True
            s._pending_mru_set = set_idx
            s._pending_mru_way = way
            count = s._read_way_count(s._state_records, set_idx, way)
            offs = s._read_offsets_of_num(
                s._state_records, set_idx, way, count
            )
            recs = s._read_slot_records(
                s._state_records, set_idx, way, offs, count
            )
            # Resolve one pooled slot at a time (one SRAM read per record).
            for k in range(s._cfg_slots):
                if k < count:
                    recs[k].target = s._read_target_at(
                        s._state_targets, set_idx, recs[k].slot
                    )
                    # Ruling 2: the window read is the one place every record
                    # handed to the predictor passes, so the slot-claim
                    # invariant is checked here rather than at each consumer.
                    _check_slot_claim(set_idx, recs[k])
            return _make_window_resp(wbase, s._read_trim(recs, count), count)

        def _buffer_update(req):
            """Buffer one per-branch install into the first free pending slot."""
            for i in range(s._cfg_update_pending):
                if not s._pending_installs[i].valid:
                    s._pending_installs[i].valid = True
                    s._pending_installs[i].pc = req.pc
                    s._pending_installs[i].target = req.target
                    s._pending_installs[i].tid = req.tid
                    s._pending_installs[i].br_type = req.br_type
                    s._pending_installs[i].is_call = req.is_call
                    s._pending_installs[i].is_return = req.is_return
                    s._pending_installs[i].is_indirect = req.is_indirect
                    s._pending_installs[i].is_uncond = req.is_uncond
                    s._pending_installs[i].inst_size = req.inst_size
                    break

        def _buffer_flush(req):
            """Buffer an invalidate-all (§1.6.1: reset / SMC path)."""
            s._pending_flush = True

        # The rdy() guard is the depth-1 MRU slot (`_pending_mru`); `_pending_mru_set`
        # and `_pending_mru_way` are that slot's payload and carry no separate
        # availability, so the guard covers them.
        # cl_check: allow=R20
        s.window_req = CalleeIfcCL(
            method=_window_req,
            rdy=lambda: not s._pending_mru,
            Type=BTBWindowResp,
        )
        s.update_req = CalleeIfcCL(
            method=_buffer_update,
            rdy=lambda: s._installs_free(),
            Type=None,
        )
        s.flush_req = CalleeIfcCL(
            method=_buffer_flush,
            rdy=lambda: not s._pending_flush,
            Type=None,
        )

        # ------------------------------------------------------------------
        # Layers 2-3 — one @update_once: load the _next_ shadow from committed
        # state, then apply this pass's pending requests to it (§3.6 "all in
        # up_process, `_next_*` writes only").  Splitting the load into a
        # second block would make `_next_*` multi-writer.
        # ------------------------------------------------------------------

        @update_once
        def up_process():
            # Layer 2 — _next_ starts as a copy of committed state.
            s._next_ways = list(s._state_ways)
            s._next_records = list(s._state_records)
            s._next_targets = list(s._state_targets)
            s._next_lru = s._state_lru
            # `flush` = clear all ways (§3.6).  The body is written out here
            # rather than factored into a helper: a helper call that assigns
            # whole state arrays proved not to take effect from inside a block
            # in this model, and the two sites must stay bit-identical anyway.
            if s._pending_flush:
                s._next_ways = [_make_way()] * (s._cfg_num_sets * s._cfg_ways)
                s._next_records = [_make_rec()] * (
                    s._cfg_num_sets * s._cfg_ways * s._cfg_slots
                )
                s._next_targets = [_make_rec()] * (
                    s._cfg_num_sets * s._cfg_pool
                )
                s._next_lru = [_make_lru_row()] * s._cfg_num_sets
                s._pending_read = None
                s._pending_mru = False
                s._pending_installs = [_make_install()] * s._cfg_update_pending
                for i in range(s._cfg_update_pending):
                    s._pending_installs[i] = _make_install()
                s._pending_flush = False
                return

            # Installs BEFORE the read's MRU update: the victim choice must not
            # see this cycle's MRU promotion (v1 ordering, btb_cl.py).
            if s._installs_pending():
                s._apply_installs()

            if s._pending_mru:
                s._pending_mru = False
                s._mru_update_next(s._pending_mru_set, s._pending_mru_way)

            # The read itself is pure; clearing the pending slot releases
            # `window_req.rdy()` for the next cycle.
            s._pending_read = None

        s.up_process = up_process

        s.add_constraints(
            M(s.window_req) < U(up_process),
            M(s.window_req.rdy) < U(up_process),
            M(s.update_req) < U(up_process),
            M(s.update_req.rdy) < U(up_process),
            M(s.flush_req) < U(up_process),
            M(s.flush_req.rdy) < U(up_process),
        )

        # ------------------------------------------------------------------
        # Layer 5 — commit _next_* -> _state_* (the only _state_* writer).
        # ------------------------------------------------------------------

        @update_ff
        def up_commit():
            if s.reset:
                s._state_ways = [_make_way()] * (s._cfg_num_sets * s._cfg_ways)
                s._state_records = [_make_rec()] * (
                    s._cfg_num_sets * s._cfg_ways * s._cfg_slots
                )
                s._state_targets = [_make_rec()] * (
                    s._cfg_num_sets * s._cfg_pool
                )
                s._next_ways = [_make_way()] * (s._cfg_num_sets * s._cfg_ways)
                s._next_records = [_make_rec()] * (
                    s._cfg_num_sets * s._cfg_ways * s._cfg_slots
                )
                s._next_targets = [_make_rec()] * (
                    s._cfg_num_sets * s._cfg_pool
                )
                for i in range(s._cfg_num_sets * s._cfg_ways):
                    s._state_ways[i] = _make_way()
                    s._next_ways[i] = _make_way()
                for i in range(s._cfg_num_sets * s._cfg_ways * s._cfg_slots):
                    s._state_records[i] = _make_rec()
                    s._next_records[i] = _make_rec()
                for i in range(s._cfg_num_sets * s._cfg_pool):
                    s._state_targets[i] = _make_rec()
                    s._next_targets[i] = _make_rec()
                s._state_lru = [_make_lru_row()] * s._cfg_num_sets
                s._next_lru = [_make_lru_row()] * s._cfg_num_sets
                for set_idx in range(s._cfg_num_sets):
                    s._state_lru[set_idx] = _make_lru_row()
                    s._next_lru[set_idx] = _make_lru_row()
                s._pending_read = None
                s._pending_mru = False
                s._pending_mru_set = 0
                s._pending_mru_way = 0
                s._pending_flush = False
                s._pending_installs = [_make_install()] * s._cfg_update_pending
                for i in range(s._cfg_update_pending):
                    s._pending_installs[i] = _make_install()
                return

            # One whole-array copy per state array: a single assignment per
            # array keeps the commit atomic and the block's dataflow obvious.
            s._state_ways = list(s._next_ways)
            s._state_records = list(s._next_records)
            s._state_targets = list(s._next_targets)
            s._state_lru = s._next_lru

        s.up_commit = up_commit

        # ------------------------------------------------------------------
        # Read helpers (spec §1.2/§3.6).  `_read_way_records` is the window
        # read: it resolves each record's pooled slot into an address.
        # ------------------------------------------------------------------

        def _read_slot_records(recs_src, set_idx, way, offs, count):
            """The records of a way at `offs`, each with its target SLOT index.

            `resp.records` carries the slot reference rather than the address
            (the two views are equivalent — `_read_target_at` resolves a record
            one at a time, which is the per-record pool read an RTL translation
            needs).  `pc = window_base + 2*offset` is DERIVED (spec §3.6).
            """
            base = (set_idx * s._cfg_ways + way) * s._cfg_slots
            out = [
                _make_record(0, 0, False, 0, 0, False, False, False, False, 0)
            ] * s._cfg_slots
            for k in range(s._cfg_slots):
                if k >= count:
                    continue
                off = offs[k]
                rec = recs_src[base + off]
                out[k] = _make_record(
                    off,
                    rec.slot,
                    rec.is_valid,
                    0,
                    rec.br_type,
                    rec.is_call,
                    rec.is_return,
                    rec.is_indirect,
                    rec.is_uncond,
                    rec.inst_size,
                )
            return out

        def _read_target_at(tgts_src, set_idx, slot):
            """Resolve one pool slot of a set into its address (spec §3.6)."""
            if slot < 1 or slot >= s._cfg_pool:
                return 0
            return tgts_src[set_idx * s._cfg_pool + slot].target

        def _read_trim(recs, count):
            """The `count` live records of a read, in window order."""
            return recs[:count]

        def _read_offsets_of_num(recs_src, set_idx, way, count):
            """The `count` leading window offsets of a way's valid records."""
            base = (set_idx * s._cfg_ways + way) * s._cfg_slots
            n = 0
            out = [0] * s._cfg_slots
            for off in range(s._cfg_slots):
                if recs_src[base + off].valid:
                    if n < count:
                        out[n] = off
                    n = n + 1
            return out

        def _read_way_count(recs_src, set_idx, way):
            """Number of valid records in a way (spec §1.2 `resp.count`)."""
            base = (set_idx * s._cfg_ways + way) * s._cfg_slots
            n = 0
            for off in range(s._cfg_slots):
                if recs_src[base + off].valid:
                    n = n + 1
            return n

        def _installs_free():
            """`update_req.rdy()` — is a pending install slot free (spec §1.6.1)."""
            n = 0
            for i in range(s._cfg_update_pending):
                if not s._pending_installs[i].valid:
                    n = n + 1
            return n > 0

        def _installs_pending():
            """True when at least one buffered install is waiting."""
            n = 0
            for i in range(s._cfg_update_pending):
                if s._pending_installs[i].valid:
                    n = n + 1
            return n > 0

        # ------------------------------------------------------------------
        # Admission (§3.6 admission 1-4).
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _slot_type(rec):
            """The effective branch type of a record or install.

            `br_type` is authoritative; the legacy boolean flags are honoured
            for a caller that encodes a type by flags alone.
            """
            if rec.is_return:
                return BTB_V2_TYPE_RETURN
            if rec.br_type == BTB_V2_TYPE_COND:
                return BTB_V2_TYPE_COND
            if rec.is_indirect:
                return BTB_V2_TYPE_INDIRECT
            if rec.is_call:
                return BTB_V2_TYPE_CALL
            return rec.br_type

        # cl_check: const_func
        def _wants_slot(rec):
            """Does this record consume a per-set target slot? (§3.6/ADR-0047)

            Slot consumers are the direct-target branches: conds, direct
            unconds and direct calls.  RETURNS and INDIRECTS (including
            indirect calls) ride record metadata only — their targets come from
            the RAS / iPred at predict time, so they take no slot.
            """
            rt = _slot_type(rec)
            if rt == BTB_V2_TYPE_RETURN:
                return False
            if rt == BTB_V2_TYPE_INDIRECT:
                return False
            return True

        # cl_check: const_func
        def _first_free_slot(set_idx):
            """Pool slot of a set that no live record claims, 0 = none free.

            Occupancy is RECOMPUTED from the live records of `_next_*` on every
            call (§3.6): no reference counts exist, so eviction, overwrite and
            flush release slots with no bookkeeping.  The null slot (pool index
            0) is never handed out.
            """
            free = 1
            for j in range(1, s._cfg_pool):
                free = 1
                for way in range(s._cfg_ways):
                    base = (set_idx * s._cfg_ways + way) * s._cfg_slots
                    for off in range(s._cfg_slots):
                        rec = s._next_records[base + off]
                        if not rec.valid:
                            continue
                        if not rec.is_valid:
                            continue
                        if rec.slot != j:
                            continue
                        if not _wants_slot(rec):
                            continue
                        free = 0
                if free == 1:
                    return j
            return 0

        # cl_check: const_func
        def _free_slot_count(set_idx):
            """Free pool slots of a set, recomputed from the live records."""
            n = 0
            for j in range(1, s._cfg_pool):
                taken = 0
                for way in range(s._cfg_ways):
                    base = (set_idx * s._cfg_ways + way) * s._cfg_slots
                    for off in range(s._cfg_slots):
                        rec = s._next_records[base + off]
                        if not rec.valid:
                            continue
                        if not rec.is_valid:
                            continue
                        if rec.slot != j:
                            continue
                        if not _wants_slot(rec):
                            continue
                        taken = 1
                if taken == 0:
                    n = n + 1
            return n

        # cl_check: const_func
        def _group_leader(i, set_idx, tag):
            """Is pending install `i` the first of its (set, tag) group?"""
            inst = s._pending_installs[i]
            if not inst.valid:
                return False
            wb = _align_down(inst.pc)
            if s._win_index(wb) != set_idx or s._win_tag(wb) != tag:
                return False
            for j in range(s._cfg_update_pending):
                if j < i and s._same_window(j, set_idx, tag):
                    return False
            return True

        # cl_check: const_func
        def _same_window(i, set_idx, tag):
            """Is pending install `i` a member of the window (set_idx, tag)?

            The §3.6 coalescing predicate: same-window member trainings become
            one merged window write per pass.
            """
            inst = s._pending_installs[i]
            if not inst.valid:
                return False
            wb = _align_down(inst.pc)
            return s._win_index(wb) == set_idx and s._win_tag(wb) == tag

        # cl_check: const_func
        def _cell_offset(i):
            """Window slot (0 .. cfg_slots-1) of pending install `i`."""
            inst = s._pending_installs[i]
            wb = _align_down(inst.pc)
            if wb == inst.pc:
                return 0
            return (inst.pc - wb) // BTB_V2_MIN_INST_SIZE

        # cl_check: const_func
        def _holds_slot(set_idx, way, off):
            """Does the target way already hold a slot-consuming record there?

            Such a member reuses the existing slot, so it adds nothing to
            `needed` (§3.6 admission 4).
            """
            if way < 0:
                return False
            rec = s._next_records[
                (set_idx * s._cfg_ways + way) * s._cfg_slots + off
            ]
            if not rec.valid:
                return False
            if not rec.is_valid:
                return False
            return _wants_slot(rec)

        # cl_check: const_func
        def _group_need(set_idx, tag, way):
            """§3.6 admission 4: `needed` for one (set, tag) group.

            Counts the group's slot-requiring records that do not already hold a
            slot in the target way.  The per-set pool is exactly as deep as the
            window, so `needed <= cfg_slots` always holds — a hard failure is an
            assert, never a dropped install.
            """
            need = 0
            for j in range(s._cfg_update_pending):
                if not s._same_window(j, set_idx, tag):
                    continue
                off = s._cell_offset(j)
                if off >= s._cfg_slots:
                    continue
                if not _wants_slot(s._pending_installs[j]):
                    continue
                if _holds_slot(set_idx, way, off):
                    continue
                need = need + 1
            return need

        def _record_agrees(old, inst, set_idx, tgts_src=None):
            """§3.5 condition 5b: does the live cell already say what this install says?

            The test lives in the ARRAY because it is the only holder of the
            record.  The BB row is pointer-only (BPU v2 §2.1) — it carries
            `ft_wbase`/`ft_bitmap`, never a target or a branch class — so a
            resolve could not compare without taking a second read of an array the
            design declares 1R1W (ADR-0049 §9), for a value the predict read
            cycles earlier.

            Per cell this decides only whether the cell is rewritten; the same
            predicate drives `_group_agrees`, and that is the one that removes the
            admission and LRU side effects.  A mismatch is the REPAIR ruling S6
            exists to allow: residency alone must never block it.

            `tgts_src` (2A.4' T5): the target-pool VIEW the held address is read
            from.  It defaults to `_next_targets`, which is what an admission pass
            must consult; `None` therefore changes nothing for any existing caller.
            `_agrees_committed` passes `_state_targets` so the SAME predicate can be
            asked of settled state (the `L1 ⊆ L2` invariant is a statement about
            what the two arrays hold, not about a pending pass). One rule, two
            views — deliberately NOT a second copy of the comparison.
            """
            if tgts_src is None:
                tgts_src = s._next_targets
            if not old.valid:
                return False
            if (
                old.br_type != inst.br_type
                or old.is_call != inst.is_call
                or old.is_return != inst.is_return
                or old.is_indirect != inst.is_indirect
                or old.is_uncond != inst.is_uncond
                or old.inst_size != inst.inst_size
            ):
                return False
            if _wants_slot(inst):
                # Slot consumers keep the address in the per-set pool.
                if not old.is_valid or old.slot == 0:
                    return False
                held = tgts_src[set_idx * s._cfg_pool + old.slot]
                return int(held.target) == int(inst.target)
            # Metadata-only incoming record (return / indirect): the class fields
            # above are its whole payload.
            return True

        def _committed_window(start_pc):
            """2A.4' T5 diagnostic: the window as COMMITTED, with NO MRU side effect.

            `_window_req` is the port and it BUFFERS one MRU promotion per call
            (§1.2), which is correct for a predictor read and wrong for an
            invariant check: a check that perturbs replacement state would make
            the run it inspects a different run.  This is the same pure read of
            `_state_*` with the buffered update removed, built from the read
            helpers that already take an explicit source array.  It is READ-ONLY:
            nothing here is a writer of `_next_*` or `_pending_*`.
            """
            wbase = _align_down(start_pc)
            set_idx = s._win_index(wbase)
            tag = s._win_tag(wbase)
            way = s._find_way_state(s._state_ways, set_idx, tag)
            if way < 0:
                return _make_window_resp(wbase, [], 0)
            count = s._read_way_count(s._state_records, set_idx, way)
            offs = s._read_offsets_of_num(
                s._state_records, set_idx, way, count
            )
            recs = s._read_slot_records(
                s._state_records, set_idx, way, offs, count
            )
            for k in range(s._cfg_slots):
                if k < count:
                    recs[k].target = s._read_target_at(
                        s._state_targets, set_idx, recs[k].slot
                    )
            return _make_window_resp(wbase, s._read_trim(recs, count), count)

        def _agrees_committed(inst):
            """Does the COMMITTED cell at `inst.pc` already say exactly `inst`?

            2A.4' T5 point 3: this is the update-if-disagreeing admission rule the
            array applies to every install, asked of settled state instead of the
            in-flight pass.  The `L1 ⊆ L2` check asks L2 this question for each of
            L1's live records, so the invariant and the admission rule cannot
            drift apart — they are the same predicate (`_record_agrees`) with the
            same target view (`_state_targets`).
            """
            wbase = _align_down(inst.pc)
            set_idx = s._win_index(wbase)
            tag = s._win_tag(wbase)
            way = s._find_way_state(s._state_ways, set_idx, tag)
            if way < 0:
                return False
            if wbase == inst.pc:
                off = 0
            else:
                off = (inst.pc - wbase) // BTB_V2_MIN_INST_SIZE
            if off >= s._cfg_slots:
                return False
            old = s._state_records[
                (set_idx * s._cfg_ways + way) * s._cfg_slots + off
            ]
            return _record_agrees(old, inst, set_idx, s._state_targets)

        def _write_cell(i, set_idx, way, off):
            """Write one install into a way cell, claiming a pool slot if needed.

            ADR-0047 §6/§8 corrective-update rule (plan-set 2026-09-24, grill
            consensus item 4): when the target cell ALREADY holds a live
            slot-consuming record and the incoming record also consumes a slot,
            the write is IN PLACE — the existing slot is reused and only its
            target payload is rewritten.  `_first_free_slot` is called only when
            the consumption class changes (empty / metadata-only -> slot
            consumer) or the cell is new.

            This is what keeps the §3.6 `needed <= cfg_slots` bound true:
            `_holds_slot`/`_group_need` already treat an already-slotted cell as
            needing nothing, so claiming a *second* slot here made admission
            and consumption disagree — a full pool then raised the exhaustion
            assert on a plain re-install (`rv64uziccid-p-ziccid`), and the
            abandoned slot leaked out of the pool's recomputed occupancy.
            """
            inst = s._pending_installs[i]
            old = s._next_records[
                (set_idx * s._cfg_ways + way) * s._cfg_slots + off
            ]
            if _record_agrees(old, inst, set_idx):
                return
            newrec = _make_record(
                off,
                0,
                False,
                0,
                inst.br_type,
                inst.is_call,
                inst.is_return,
                inst.is_indirect,
                inst.is_uncond,
                inst.inst_size,
            )
            if _wants_slot(newrec):
                reuse = False
                if old.valid and old.is_valid and _wants_slot(old):
                    reuse = True
                if reuse:
                    newrec.slot = old.slot
                    newrec.is_valid = True
                    s._next_targets[set_idx * s._cfg_pool + old.slot] = (
                        _make_slot_target(inst.target)
                    )
                else:
                    slot = _first_free_slot(set_idx)
                    assert slot > 0, (
                        "BTBv2CL: target-slot pool exhausted — needed <= cfg_slots "
                        "is an invariant of §3.6 admission"
                    )
                    newrec.slot = slot
                    newrec.is_valid = True
                    s._next_targets[set_idx * s._cfg_pool + slot] = (
                        _make_slot_target(inst.target)
                    )
            s._next_records[
                (set_idx * s._cfg_ways + way) * s._cfg_slots + off
            ] = newrec

        def _evict_way_next(set_idx, way):
            """Destroy a way: invalidate it and drop its records.

            Dropping the records is what releases their pool slots — occupancy
            is recomputed from live records, so no reference counting is needed
            (§3.6 "may destroy dense siblings").
            """
            s._next_ways[set_idx * s._cfg_ways + way] = _make_way()
            base = (set_idx * s._cfg_ways + way) * s._cfg_slots
            for off in range(s._cfg_slots):
                s._next_records[base + off] = _make_rec()

        def _choose_victim_next(set_idx, needed):
            """§3.6 admission 3: invalid way first, then LRU until it fits.

            `needed` is the number of the group's slot-requiring records that
            still lack a pool slot.  Ways are evicted LRU -> MRU until the set's
            recomputed free-slot count can host them; with no eviction needed,
            an invalid way is preferred (it costs no slots at all) and the LRU
            way is the fallback.
            """
            free = _free_slot_count(set_idx)
            way = -1
            for k in range(s._cfg_ways):
                if free >= needed:
                    break
                way = s._next_lru[set_idx][s._cfg_ways - 1 - k]
                s._evict_way_next(set_idx, way)
                free = _free_slot_count(set_idx)
            assert free >= needed, (
                "BTBv2CL: evict-to-admit failed — free_slots < needed after "
                "evicting every way of the set (§3.6: needed <= 16 = S)"
            )
            if way < 0:
                way = s._next_lru[set_idx][s._cfg_ways - 1]
                for w in range(s._cfg_ways):
                    if not s._next_ways[set_idx * s._cfg_ways + w].valid:
                        way = w
            return way

        def _mark_way_live(set_idx, way, tag):
            """Validate (or re-tag) a way of the `_next_` shadow.

            WAY EXCLUSIVITY (plan-set 2026-09-24 §"RESOLVED (2026-09-25 grill)
            — P4 v-mode ghost record", ruling 1): assigning a way a NEW window
            tag destroys its 16 per-offset record cells — and therefore their
            pool-slot claims — IN THIS SAME CYCLE, whether or not admission
            needed an eviction for slot pressure.

            The way's record cells live at `(set*ways + way)*slots` and are
            keyed by the WAY, not by the tag, so a re-tag without a destroy
            leaves the previous tenant's records readable under the new tag.
            `_choose_victim_next` takes exactly that path whenever
            `free >= needed` on its first test: it breaks out with `way < 0`
            and falls through to the LRU way, which is still occupied by the
            old window.  The ghost that killed the four `-v-` ELFs
            (`valid=1 br_type=7 is_valid=0 slot=0 target=0`) was such a
            leftover.

            Destroying the cells IS the slot release: §3.6 recomputes pool
            occupancy from live records on every pass, so there is no second
            accounting structure to update here (or anywhere).

            A re-tag of the way that ALREADY carries `tag` is not a new
            assignment and must keep its records — that is the in-place
            corrective update of §3.6/ADR-0047 §6 (`_write_cell`'s slot reuse,
            the `rv64uziccid-p-ziccid` fix).
            """
            old = s._next_ways[set_idx * s._cfg_ways + way]
            if not old.valid or old.tag != tag:
                s._evict_way_next(set_idx, way)
            s._next_ways[set_idx * s._cfg_ways + way] = BTBWayV2(
                valid=True, tag=tag
            )

        def _mru_update_next(set_idx, way):
            """One MRU promotion: move `way` to the head of its set's order.

            Named `_mru_update_*` because the LRU order is a permutation array
            whose only legal writers are the recognized update helpers.
            """
            lru = s._next_lru[set_idx]
            idx = 0
            for i in range(s._cfg_ways):
                if lru[i] == way:
                    idx = i
            # Rebuild the row one element at a time (one whole-row write).
            row = [0] * s._cfg_ways
            for j in range(s._cfg_ways):
                if j == 0:
                    row[j] = way
                elif j <= idx:
                    row[j] = lru[j - 1]
                else:
                    row[j] = lru[j]
            s._next_lru[set_idx] = row

        def _drop_group(set_idx, tag):
            """Invalidate every pending install of the given window group."""
            for j in range(s._cfg_update_pending):
                if _same_window(j, set_idx, tag):
                    s._pending_installs[j].valid = False

        def _group_agrees(set_idx, way, tag):
            """Does the way already hold EVERY member of this group, unchanged?

            Uses the same per-cell test as `_write_cell`, so a group that
            pre-admission-drops and a cell that `_write_cell` skips can never
            disagree about what "already says this" means.
            """
            for j in range(s._cfg_update_pending):
                if not _same_window(j, set_idx, tag):
                    continue
                off = _cell_offset(j)
                if off >= s._cfg_slots:
                    continue
                old = s._next_records[
                    (set_idx * s._cfg_ways + way) * s._cfg_slots + off
                ]
                if not _record_agrees(old, s._pending_installs[j], set_idx):
                    return False
            return True

        def _apply_installs():
            """§3.6 admission 1-4 for this pass's pending installs."""
            for i in range(s._cfg_update_pending):
                if not s._pending_installs[i].valid:
                    continue
                wbase = _align_down(s._pending_installs[i].pc)
                set_idx = s._win_index(wbase)
                tag = s._win_tag(wbase)

                # (1) group by (set, tag); the first pending member leads, so
                # each group is processed exactly once, in pending order.
                if not _group_leader(i, set_idx, tag):
                    continue

                # (2) way hit -> per-record overwrite/insert, siblings untouched.
                way = s._find_way_next(set_idx, tag)
                needed = _group_need(set_idx, tag, way)

                # (3) else victim = first invalid way; else LRU -> MRU
                # accumulate evictions until free_slots >= needed.  A group that
                # hits a way whose siblings fill the pool is itself the dense
                # sibling set to rebuild, so that way is destroyed and re-created
                # from the group.
                # S6 pre-admission no-op: a group whose every member already
                # lives in a matching way with matching content is not a write at
                # all.  Dropping it BEFORE the admission work matters: an install
                # request is not free -- it re-marks the way live and promotes it
                # in the LRU -- so a hot loop branch that re-installs its own
                # identical record every iteration would perturb replacement state
                # for the whole set.  Measured on rv64ua-p-lrsc: suppressing only
                # the cell write (inside `_write_cell`) cost +1874 cycles exactly
                # because that churn stayed.
                if way >= 0 and _group_agrees(set_idx, way, tag):
                    _drop_group(set_idx, tag)
                    continue
                if way < 0 or _free_slot_count(set_idx) < needed:
                    if way >= 0:
                        s._evict_way_next(set_idx, way)
                        way = -1
                        needed = _group_need(set_idx, tag, -1)
                    way = _choose_victim_next(set_idx, needed)
                _mark_way_live(set_idx, way, tag)

                # One merged window write: every member of the group lands in
                # the same way, so the last install for a cell is what commits.
                for j in range(s._cfg_update_pending):
                    if not _same_window(j, set_idx, tag):
                        continue
                    off = _cell_offset(j)
                    if off < s._cfg_slots:
                        _write_cell(j, set_idx, way, off)
                    s._pending_installs[j].valid = False
                _mru_update_next(set_idx, way)

        def _find_way_state(ways_src, set_idx, tag):
            """Way of a set whose tag matches in `ways_src`, or -1.

            Called with committed `_state_ways` by the window read (which must
            see only committed state) and with `_next_ways` by admission.
            """
            for way in range(s._cfg_ways):
                w = ways_src[set_idx * s._cfg_ways + way]
                if w.valid and w.tag == tag:
                    return way
            return -1

        def _find_way_next(set_idx, tag):
            """Way of a set in the `_next_` shadow whose tag matches, or -1."""
            return s._find_way_state(s._next_ways, set_idx, tag)

        def _win_index(pc):
            """§3.6: `index = (align_down(pc) >> log2(FT_SIZE)) % num_sets`."""
            aligned = _align_down(pc)
            win = aligned >> s._cfg_ft_shift
            return win % s._cfg_num_sets

        def _win_tag(pc):
            """§3.6: `tag = ((pc >> log2(FT_SIZE)) >> log2(num_sets)) & mask`."""
            aligned = _align_down(pc)
            win = aligned >> s._cfg_ft_shift
            tag = win >> s._cfg_set_shift
            return tag & s._cfg_tag_mask

        # Private accessors used by the tests to pin the §3.6 keying directly.
        def _index(pc):
            return s._win_index(pc)

        def _tag(pc):
            return s._win_tag(pc)

        def _find_way(set_idx, tag):
            return s._find_way_state(s._state_ways, set_idx, tag)

        # Bind the construct-local helpers on `s`: PyMTL3 resolves every
        # `s.<name>` written inside a block or method to a component attribute,
        # so a closure-local helper is invisible to the AST passes otherwise.
        s._align_down = _align_down
        s._check_slot_claim = _check_slot_claim
        s._make_rec = _make_rec
        s._make_way = _make_way
        s._make_install = _make_install
        s._make_record = _make_record
        s._make_slot_target = _make_slot_target
        s._make_window_resp = _make_window_resp
        s._slot_type = _slot_type
        s._wants_slot = _wants_slot
        s._first_free_slot = _first_free_slot
        s._free_slot_count = _free_slot_count
        s._group_leader = _group_leader
        s._same_window = _same_window
        s._cell_offset = _cell_offset
        s._holds_slot = _holds_slot
        s._group_need = _group_need
        s._write_cell = _write_cell
        s._evict_way_next = _evict_way_next
        s._choose_victim_next = _choose_victim_next
        s._mark_way_live = _mark_way_live
        s._mru_update_next = _mru_update_next
        s._apply_installs = _apply_installs
        s._find_way_state = _find_way_state
        s._find_way_next = _find_way_next
        s._win_index = _win_index
        s._win_tag = _win_tag
        s._read_slot_records = _read_slot_records
        s._read_target_at = _read_target_at
        s._read_trim = _read_trim
        s._read_offsets_of_num = _read_offsets_of_num
        s._read_way_count = _read_way_count
        s._installs_free = _installs_free
        s._installs_pending = _installs_pending
        s._index = _index
        s._tag = _tag
        s._find_way = _find_way
        # 2A.4' T5: the two committed-state queries the `L1 ⊆ L2` invariant needs
        # (a pure window read with no MRU side effect, and the array's OWN
        # update-if-disagreeing predicate asked of settled state).  Bound on `s`
        # like every other construct-local helper so the AST passes resolve them.
        s.committed_window = _committed_window
        s.agrees_committed = _agrees_committed
