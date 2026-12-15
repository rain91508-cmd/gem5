"""BTB_v2 — window-organized BTB (CL level), v2 frontend.

Spec reference: BPredUnit_CL_v2_Block_Spec.md §3.6 (storage — primary),
§1.2 (`btb_window_req / resp`), §1.6.1 (sub-block ports), §7 (parameters).
Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §4 (Layer 1).

Storage model (spec §3.6)::

    ways/set/index: entries[S_n] x cfg_ways; entry = {valid, tag, records[16]}
    record (per 2B slot i): {valid, target_slot(4b), br_type(3b),
                             is_call, is_return, is_indirect, is_uncond,
                              # key = wbase + 2i (BAC §0.2(1)); WP1b deleted
                             # inst_size — a record stores no length, so it cannot disagree with one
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

ADR-0051's WP1b ruling removed `inst_size` from the record: after BAC §0.2(2) no
range endpoint, key or index reads an instruction length, so the field had no
consumer left.  A length still travels on the messages that name an instruction by
its START (`BranchResolve`, the corrective), where `last2byte_key` converts once.
The record's slot IS the branch's LAST-2-BYTE key
    (`key = wbase + 2*offset`, BAC §0.2(1)/ADR-0051); the branch START is
    `key - (sz - 2)` and is not a field, not stored, and not used by BAC at all.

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

from typing import Optional

from pymtl3 import *

from .interfaces.bpu_btb_ifc_v2 import (
    BTBWindowRecord,
    BTBWindowReq,
    BTBWindowResp,
)
from .interfaces.bpu_btb_ifc_v2 import (
    BTBWindowRecord as WireBTBWindowRecord,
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

    The record's key is `window_base + 2*offset` (BAC §0.2(1)); neither the key
    nor the start is stored — the slot is the address.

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


@dataclass
class BTBWayV2:
    """One BTB way of a set: a validity bit, a tag, and the window's records."""

    valid: bool = False
    tag: int = 0


@dataclass
class BTBInstallV2:
    """One buffered per-branch install (`btb_update_req`, spec §1.6.1)."""

    valid: bool = False
    key: int = 0  # the record's LAST-2-BYTE address (BAC §0.2(1), ADR-0051)
    target: int = 0
    tid: int = 0
    br_type: int = 0
    is_call: bool = False
    is_return: bool = False
    is_indirect: bool = False
    is_uncond: bool = False


@dataclass(frozen=True)
class BTBBankV2Cfg:
    num_sets: int = 16
    ways: int = 4
    tag_bits: int = 16
    ft_size: int = 32
    num_threads: int = 1
    num_banks: int = 1
    bank_id: int = 0
    pool_evict_debug: bool = False


class BTBBankV2CL(Component):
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

    def construct(s, cfg: BTBBankV2Cfg = BTBBankV2Cfg()):
        s._cfg_pool_evict_debug = cfg.pool_evict_debug
        s._cfg_num_sets_global = cfg.num_sets
        s._cfg_ways = cfg.ways
        s._cfg_tag_bits = cfg.tag_bits
        s._cfg_ft_size = cfg.ft_size
        s._cfg_num_threads = cfg.num_threads
        # ADR-0050 D1: the bank boundary is the SET INDEX, so a bank owns whole
        # sets.  It cannot be finer: the target pool, the per-set LRU row and the
        # slot claims are all set-local, and a sub-set bank would put two banks
        # inside one pool and re-couple exactly what banking exists to separate.
        assert (
            cfg.num_banks > 0 and (cfg.num_banks & (cfg.num_banks - 1)) == 0
        ), f"BTBBankV2CL: cfg_num_banks={cfg.num_banks} must be a power of 2"
        assert cfg.num_banks <= cfg.num_sets, (
            f"BTBBankV2CL: cfg_num_banks={cfg.num_banks} exceeds cfg_num_sets="
            f"{cfg.num_sets}; every bank must own at least one whole set"
        )
        s._cfg_num_banks = cfg.num_banks
        # A bank owns a CONTIGUOUS-IN-LOCAL-INDEX subset of the array's sets:
        # `global_set = win % cfg_num_sets`, `bank = global_set & (num_banks-1)`,
        # and this instance stores it at `local = global_set >> log2(num_banks)`.
        # The whole bank split is this index translation plus the ownership assert
        # in `_win_index` — every other line in this file addresses sets locally
        # and does not know a global index exists.
        assert cfg.num_sets % cfg.num_banks == 0, (
            f"BTBBankV2CL: cfg_num_sets={cfg.num_sets} not divisible by "
            f"cfg_num_banks={cfg.num_banks}; a bank owns whole sets, so the "
            "partition must be exact"
        )
        s._cfg_bank_id = cfg.bank_id
        s._cfg_bank_sets = cfg.num_sets // cfg.num_banks
        assert cfg.bank_id < cfg.num_banks, (
            f"BTBBankV2CL: cfg_bank_id={cfg.bank_id} outside num_banks="
            f"{cfg.num_banks}"
        )
        s._cfg_bank_shift = 0
        t = cfg.num_banks
        for _i in range(32):
            if t > 1:
                s._cfg_bank_shift = s._cfg_bank_shift + 1
                t = t // 2

        # Install buffer depth (spec §1.6.1: `btb_update_req` is <= 8/cycle
        # pending), also the pending-order loop bound for admission.
        s._cfg_update_pending = 8

        # FT_SIZE must define a whole number of 2B slots (spec §7: slots = 16
        # at the default FT_SIZE=32, minInstSize=2).
        assert (
            cfg.ft_size > 0 and cfg.ft_size % BTB_V2_MIN_INST_SIZE == 0
        ), f"BTBBankV2CL: cfg_ft_size={cfg.ft_size} must be a positive multiple of 2"

        # Slots per window = FT_SIZE / minInstSize.  The per-set shared slot
        # pool is exactly that deep (§3.6/A-4), so it must be a power of two
        # for a record's slot reference to be an index.
        s._cfg_slots = cfg.ft_size // BTB_V2_MIN_INST_SIZE
        assert s._cfg_slots > 0 and (s._cfg_slots & (s._cfg_slots - 1)) == 0, (
            f"BTBBankV2CL: slots per window = cfg_ft_size/minInstSize = "
            f"{s._cfg_slots} must be a power of 2"
        )

        # ADR-0050 D5 / §3.9: a FILL is never droppable (a record L1 lacks is
        # invisible to L1 forever) while a dropped *update* is recovered by the
        # next mismatch.  Those cannot share one pool sized for the weaker class,
        # and they cannot share one pending VARIABLE either -- R14a allows a
        # pending array exactly one writer method, which is why this is a second
        # array with its own port rather than a slice of the first.
        #
        # R3 counts this buffer's entries as WHOLE WINDOWS (a fill is one merged
        # write, so a partial reservation has no meaning), while the array itself
        # is record-flat: one window claims `_cfg_slots` consecutive entries, the
        # largest fill there is.  Depth 1 therefore means "exactly one fill may be
        # in flight", and `_fills_free()` has to test the whole reservation rather
        # than a single slot, or a second fill could interleave into the first
        # window's group and inherit a placement the port cannot honor.
        s._cfg_fill_buf_depth = 1
        s._cfg_fill_pending = s._cfg_fill_buf_depth * s._cfg_slots

        # num_sets MUST be a power of 2 (spec §3.6 indexing uses % / log2).
        assert (
            cfg.num_sets > 0 and (cfg.num_sets & (cfg.num_sets - 1)) == 0
        ), f"BTBBankV2CL: cfg_num_sets={cfg.num_sets} is not a power of 2"

        # Window-number shift (spec §3.6 `win = pc >> log2(FT_SIZE)`) and
        # set-index shift (spec §3.6 `index = win % num_sets`), derived by
        # explicit division so both are plain compile-time constants.
        s._cfg_ft_shift = 0
        t = cfg.ft_size
        for _i in range(32):
            if t > 1:
                s._cfg_ft_shift = s._cfg_ft_shift + 1
                t = t // 2
        s._cfg_set_shift = 0
        t = cfg.num_sets
        for _i in range(32):
            if t > 1:
                s._cfg_set_shift = s._cfg_set_shift + 1
                t = t // 2

        # Pool depth in slots, including the null slot at index 0.
        s._cfg_pool = s._cfg_slots + 1
        s._cfg_tag_mask = (1 << cfg.tag_bits) - 1
        s._cfg_bank_mask = cfg.num_banks - 1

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
            return list(range(cfg.ways))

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
        ):
            """A live record (external call confined to a const factory).

            Nine fields, not ten: WP1b deleted the record's `inst_size`.
            """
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
            )

        # cl_check: const_func
        def _make_window_resp(window_base, records, count):
            """A window read response (spec §1.2 `resp`).

            BT2-3 (M1): the records cross the port in the
            §1.2 WIRE form (8 fields); the bank's §3.6
            storage records stay inside the bank. The
            conversion is a field copy - the read path has
            already resolved each record's `target` from
            its pool slot before this point (see
            _window_req / _committed_window).
            """
            wire = []
            for r in records:
                wire.append(
                    WireBTBWindowRecord(
                        valid=r.valid,
                        offset=r.offset,
                        target=r.target,
                        br_type=r.br_type,
                        is_call=r.is_call,
                        is_return=r.is_return,
                        is_indirect=r.is_indirect,
                        is_uncond=r.is_uncond,
                    )
                )
            return BTBWindowResp(
                window_base=window_base, records=wire, count=count
            )

        # cl_check: const_func
        def _make_slot_target(target):
            """A live pool slot holding one address (spec §3.6 `targets[16]`)."""
            return BTBWindowRecord(valid=True, is_valid=True, target=target)

        # ------------------------------------------------------------------
        # Storage.  Template + de-aliasing loop: every element is a distinct
        # object, so an in-place record update can never alias another element.
        # ------------------------------------------------------------------
        s._state_ways = [_make_way()] * (s._cfg_bank_sets * s._cfg_ways)
        s._state_records = [_make_rec()] * (
            s._cfg_bank_sets * s._cfg_ways * s._cfg_slots
        )
        s._state_targets = [_make_rec()] * (s._cfg_bank_sets * s._cfg_pool)
        s._next_ways = [_make_way()] * (s._cfg_bank_sets * s._cfg_ways)
        s._next_records = [_make_rec()] * (
            s._cfg_bank_sets * s._cfg_ways * s._cfg_slots
        )
        s._next_targets = [_make_rec()] * (s._cfg_bank_sets * s._cfg_pool)
        for i in range(s._cfg_bank_sets * s._cfg_ways):
            s._state_ways[i] = _make_way()
            s._next_ways[i] = _make_way()
        for i in range(s._cfg_bank_sets * s._cfg_ways * s._cfg_slots):
            s._state_records[i] = _make_rec()
            s._next_records[i] = _make_rec()
        for i in range(s._cfg_bank_sets * s._cfg_pool):
            s._state_targets[i] = _make_rec()
            s._next_targets[i] = _make_rec()

        # LRU order per set: a permutation of the set's way indices, MRU first.
        # Nested (one row per set) so the permutation invariant R_FV10 checks is
        # a real property of each row.
        s._state_lru = [_make_lru_row()] * s._cfg_bank_sets
        s._next_lru = [_make_lru_row()] * s._cfg_bank_sets
        for set_idx in range(s._cfg_bank_sets):
            s._state_lru[set_idx] = _make_lru_row()
            s._next_lru[set_idx] = _make_lru_row()

        # ------------------------------------------------------------------
        # Layer 1 — pending_* (written only by the CalleeIfcCL methods below).
        # ------------------------------------------------------------------
        # cl_check: const_func
        def _make_pending_read() -> Optional[BTBWindowReq]:
            """This cycle's window-read slot: empty (None) until
            a window_req lands its request. The annotation
            declares the payload type the None seed cannot."""
            return None

        s._pending_read = _make_pending_read()
        # ADR-0050 D1, and the finding that makes this step more than a rename:
        # this was ONE array-wide triple gating `window_req.rdy()`, so reads were
        # serialized across the whole array no matter how many banks existed --
        # bank the writes and leave this shared and the design buys no read
        # throughput at all.  The slot belongs to the bank.
        s._pending_mru = False
        s._pending_mru_set = 0
        s._pending_mru_way = 0
        s._pending_flush = False
        s._pending_installs = [_make_install()] * s._cfg_update_pending
        for i in range(s._cfg_update_pending):
            s._pending_installs[i] = _make_install()
        # Its own array, its own writer (R14a), sized to a whole window so the
        # never-droppable fill can never be refused by install traffic.
        s._pending_fills = [_make_install()] * s._cfg_fill_pending
        for i in range(s._cfg_fill_pending):
            s._pending_fills[i] = _make_install()
        # Port censuses.  A deferral is neither a drop nor a queue refusal: it is
        # the port being busy, which is the third thing §3.9/D5 insists on naming
        # separately.  Split by class because a fill waiting is a different fact
        # from an install queueing behind a sibling.
        s._state_port_defer_cycles = 0
        s._next_port_defer_cycles = 0
        s._state_fill_port_defer_cycles = 0
        s._next_fill_port_defer_cycles = 0
        # #76 ruling: the way a write is going into is never the victim of that
        # write.  Under pool pressure a WAY HIT now takes its slots from OTHER
        # ways, and this counts how often it had to.  It is the successor to a
        # branch that destroyed the window being written and rebuilt it from the
        # pending group alone — a loss that had no name, which is why it surfaced
        # as #76 (`L1 ⊄ L2`) instead of as a number.
        s._state_way_hit_evictions = 0
        s._next_way_hit_evictions = 0

        # ------------------------------------------------------------------
        # Layer 1 — the callee ports.
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _align_down(pc):
            """align_down(pc, FT_SIZE) — the window base (spec §1.2 resp)."""
            return pc - (pc % cfg.ft_size)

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
                "BTBBankV2CL: a slot-consuming record holds no slot claim in set "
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
                    s._pending_installs[i].key = req.key
                    s._pending_installs[i].target = req.target
                    s._pending_installs[i].tid = req.tid
                    s._pending_installs[i].br_type = req.br_type
                    s._pending_installs[i].is_call = req.is_call
                    s._pending_installs[i].is_return = req.is_return
                    s._pending_installs[i].is_indirect = req.is_indirect
                    s._pending_installs[i].is_uncond = req.is_uncond
                    break

        def _buffer_fill(resp):
            """Buffer ONE whole window read out of L2, as its own pending group.

            ADR-0050 D1/R3: `btb_fill_buf_depth` counts entries in units of a
            whole window, because the fill is the one producer whose records are
            a single merged write (§3.6).  This is the ONLY writer of
            `_pending_fills` (R14a) and the only reason the fill needs its own
            array: `_buffer_update` must not be able to refuse it, and the two
            methods must not write one variable.

            The records keep their window identity by construction — every entry
            gets a `pc` inside `resp.window_base`, so the §3.6 `(set, tag)` group
            the admission pass forms here is exactly this window, and it can never
            merge with an install's group because installs live in the other array.
            A partial buffer is a caller bug, not backpressure: `rdy()` reserved
            the whole window before this was called.
            """
            wbase = resp.window_base
            placed = 0
            for i in range(s._cfg_fill_pending):
                if placed >= resp.count:
                    break
                if not s._pending_fills[i].valid:
                    rec = resp.records[placed]
                    s._pending_fills[i].valid = True
                    # ADR-0051: a window record's slot address IS its key, so the
                    # fill converts nothing.  The install converts once at the edge;
                    # a second `last2byte_key` here would double-round for every
                    # 32-bit branch, which is the one way these two producers could
                    # put the same branch in two different cells.
                    s._pending_fills[i].key = (
                        wbase + BTB_V2_MIN_INST_SIZE * rec.offset
                    )
                    s._pending_fills[i].target = rec.target
                    s._pending_fills[i].br_type = rec.br_type
                    s._pending_fills[i].is_call = rec.is_call
                    s._pending_fills[i].is_return = rec.is_return
                    s._pending_fills[i].is_indirect = rec.is_indirect
                    s._pending_fills[i].is_uncond = rec.is_uncond
                    placed = placed + 1
            assert placed == resp.count, (
                "BTBBankV2CL §3.9/D1: a fill placed only "
                f"{placed} of {resp.count} records of window 0x{wbase:x} — the "
                "fill buffer refused a window it had reserved.  A fill is never "
                "droppable, so this is a failure, not backpressure."
            )

        def _buffer_flush(req):
            """Buffer an invalidate-all (§1.6.1: reset / SMC path)."""
            s._pending_flush = True

        # Exact, not a reduction: this port IS one bank, so `not _pending_mru` is
        # the per-bank truth and there is no "some bank has room" to weaken it to.
        def _mru_slot_free():
            return not s._pending_mru

        # The guard covers the whole slot triple: the set/way payload carries no
        # separate availability.
        # cl_check: allow=R20
        s.window_req = CalleeIfcCL(
            method=_window_req,
            rdy=_mru_slot_free,
            Type=BTBWindowResp,
        )
        s.update_req = CalleeIfcCL(
            method=_buffer_update,
            rdy=lambda: s._installs_free(),
            Type=None,
        )
        # ADR-0050 D1/R3: the `L1 <- L2` fill port — one whole window per call,
        # its own buffer and its own writer.  Two arrays because R14a and §3.9
        # together require it, NOT because a fill has its own physical port: §7.1
        # declares this array 1R1W **per bank**, so one write port per bank is
        # shared by both classes.  "L1 ADDITIONALLY one window-wide write per bank
        # per cycle" describes what that port can CARRY -- a whole window in one
        # cycle, which is what makes a fill a single operation rather than 16 --
        # not a second port.  The fill leg is admitted FIRST, so §3.9's
        # `fill -> update` priority is an order of application on the shared port
        # and an install that lands in an already-claimed bank waits its turn
        # instead of being dropped.  Only L1 is ever asked to fill (§3.9), so this
        # port is dark on L2.
        s.fill_req = CalleeIfcCL(
            method=_buffer_fill,
            rdy=lambda: s._fills_free(),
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
            s._next_port_defer_cycles = s._state_port_defer_cycles
            s._next_fill_port_defer_cycles = s._state_fill_port_defer_cycles
            s._next_way_hit_evictions = s._state_way_hit_evictions
            # `flush` = clear all ways (§3.6).  The body is written out here
            # rather than factored into a helper: a helper call that assigns
            # whole state arrays proved not to take effect from inside a block
            # in this model, and the two sites must stay bit-identical anyway.
            if s._pending_flush:
                s._next_ways = [_make_way()] * (s._cfg_bank_sets * s._cfg_ways)
                s._next_records = [_make_rec()] * (
                    s._cfg_bank_sets * s._cfg_ways * s._cfg_slots
                )
                s._next_targets = [_make_rec()] * (
                    s._cfg_bank_sets * s._cfg_pool
                )
                s._next_lru = [_make_lru_row()] * s._cfg_bank_sets
                s._pending_read = None
                s._pending_mru = False
                s._pending_mru_set = 0
                s._pending_mru_way = 0
                s._pending_installs = [_make_install()] * s._cfg_update_pending
                for i in range(s._cfg_update_pending):
                    s._pending_installs[i] = _make_install()
                s._pending_fills = [_make_install()] * s._cfg_fill_pending
                for i in range(s._cfg_fill_pending):
                    s._pending_fills[i] = _make_install()
                s._pending_flush = False
                return

            # Installs BEFORE the read's MRU update: the victim choice must not
            # see this cycle's MRU promotion (v1 ordering, btb_cl.py).
            if s._installs_pending():
                s._apply_write_pass()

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
                s._state_ways = [_make_way()] * (
                    s._cfg_bank_sets * s._cfg_ways
                )
                s._state_records = [_make_rec()] * (
                    s._cfg_bank_sets * s._cfg_ways * s._cfg_slots
                )
                s._state_targets = [_make_rec()] * (
                    s._cfg_bank_sets * s._cfg_pool
                )
                s._next_ways = [_make_way()] * (s._cfg_bank_sets * s._cfg_ways)
                s._next_records = [_make_rec()] * (
                    s._cfg_bank_sets * s._cfg_ways * s._cfg_slots
                )
                s._next_targets = [_make_rec()] * (
                    s._cfg_bank_sets * s._cfg_pool
                )
                for i in range(s._cfg_bank_sets * s._cfg_ways):
                    s._state_ways[i] = _make_way()
                    s._next_ways[i] = _make_way()
                for i in range(s._cfg_bank_sets * s._cfg_ways * s._cfg_slots):
                    s._state_records[i] = _make_rec()
                    s._next_records[i] = _make_rec()
                for i in range(s._cfg_bank_sets * s._cfg_pool):
                    s._state_targets[i] = _make_rec()
                    s._next_targets[i] = _make_rec()
                s._state_lru = [_make_lru_row()] * s._cfg_bank_sets
                s._next_lru = [_make_lru_row()] * s._cfg_bank_sets
                for set_idx in range(s._cfg_bank_sets):
                    s._state_lru[set_idx] = _make_lru_row()
                    s._next_lru[set_idx] = _make_lru_row()
                s._pending_read = _make_pending_read()
                s._pending_mru = False
                s._pending_mru_set = 0
                s._pending_mru_way = 0
                s._pending_flush = False
                s._pending_installs = [_make_install()] * s._cfg_update_pending
                for i in range(s._cfg_update_pending):
                    s._pending_installs[i] = _make_install()
                s._pending_fills = [_make_install()] * s._cfg_fill_pending
                for i in range(s._cfg_fill_pending):
                    s._pending_fills[i] = _make_install()
                s._state_port_defer_cycles = 0
                s._next_port_defer_cycles = 0
                s._state_fill_port_defer_cycles = 0
                s._next_fill_port_defer_cycles = 0
                s._state_way_hit_evictions = 0
                s._next_way_hit_evictions = 0
                return

            # One whole-array copy per state array: a single assignment per
            # array keeps the commit atomic and the block's dataflow obvious.
            s._state_ways = list(s._next_ways)
            s._state_records = list(s._next_records)
            s._state_targets = list(s._next_targets)
            s._state_lru = s._next_lru
            s._state_port_defer_cycles = s._next_port_defer_cycles
            s._state_fill_port_defer_cycles = s._next_fill_port_defer_cycles
            s._state_way_hit_evictions = s._next_way_hit_evictions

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
            needs).  The cell's key is `window_base + 2*offset` (spec §3.6, BAC
            §0.2(1)).
            """
            base = (set_idx * s._cfg_ways + way) * s._cfg_slots
            out = [
                _make_record(0, 0, False, 0, 0, False, False, False, False)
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

        def _fills_free():
            """`fill_req.rdy()` — can the whole window a fill carries be reserved?

            Reads only the fill array, and `update_req.rdy()` reads only the
            install array, which is the whole point of two arrays: a saturated
            install queue cannot make a never-droppable fill wait, so §3.9's law
            is a property of the buffers rather than of an assert downstream.

            The test is a COUNT against the window reservation, not "some slot is
            free": a fill is one merged write, so admitting it into a partly
            occupied array would split one window across two groups and put the
            second half in a port cycle the caller was told nothing about.
            """
            n_free = 0
            for i in range(s._cfg_fill_pending):
                if not s._pending_fills[i].valid:
                    n_free = n_free + 1
            return n_free >= s._cfg_slots

        def _installs_pending():
            """True when ANY pending record waits, in either array.

            Scanning only the install array would leave a buffered fill
            unserviceable until some unrelated install happened to wake the pass —
            a reservation is only real if the walk covers it.
            """
            for i in range(s._cfg_update_pending):
                if s._pending_installs[i].valid:
                    return True
            for i in range(s._cfg_fill_pending):
                if s._pending_fills[i].valid:
                    return True
            return False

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
            """Is pending install `i` the first of its (set, tag) group?

            Install-only, and deliberately not shared with the fill leg: §3.6's
            grouping merges records that HAPPEN to belong to one window, which is
            the install case; a fill arrives AS a window (R3 sizes its buffer in
            whole windows), so it has nothing to discover.  Naming one walk after
            the other would make the second look like a special case of a law it
            does not obey.
            """
            inst = s._pending_installs[i]
            if not inst.valid:
                return False
            wb = _align_down(inst.key)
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
            wb = _align_down(inst.key)
            return s._win_index(wb) == set_idx and s._win_tag(wb) == tag

        # cl_check: const_func
        def _slot_of_key(key):
            """The window slot (0 .. cfg_slots-1) holding a record keyed at `key`.

            One definition, shared by BOTH write classes and by the agreement test,
            so no consumer reaches into the other's pending array — and, after
            ADR-0051, so the ROW and the SLOT cannot be derived from different
            addresses.  That pair is the whole placement law: `key` is the
            last-2-byte address (BAC §0.2(1)), the row is `align_down(key)`, the slot
            is this function, both from the same value.

            Out of range is not a legal record, it is a caller that fed a START
            instead of a key or double-rounded an already-keyed address — the two
            ways to move a 32-bit branch out of its own window.  It used to be
            `return 0` ("costs nothing"), which dropped such an install silently;
            ADR-0051 makes that a failure instead of a lost record.
            """
            wb = _align_down(key)
            if wb == key:
                return 0
            off = (key - wb) // BTB_V2_MIN_INST_SIZE
            assert off < s._cfg_slots, (
                "BTBBankV2CL §0.2(1)/ADR-0051: an address keyed outside its own "
                f"window (0x{key:x} -> slot {off} of a {s._cfg_slots}-slot window). "
                "A key is always inside the window it indexes, so this is a caller "
                "feeding a branch START (or re-keying an address that is already a "
                "key) rather than converting once at the domain edge.  Before "
                "ADR-0051 the value fell through a `return 0` and the install was "
                "simply lost."
            )
            return off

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
        def _cell_need(set_idx, way, inst):
            """§3.6 admission 4 for ONE record: 1 if it needs a slot it lacks.

            The per-record half of `needed`, shared by the install group walk and
            the fill walk so the two classes cannot disagree about what a record
            costs.  A key outside its own window is an assertion in `_slot_of_key`,
            never a zero-cost record.
            """
            off = _slot_of_key(inst.key)
            if not _wants_slot(inst):
                return 0
            if _holds_slot(set_idx, way, off):
                return 0
            return 1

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
                need = need + _cell_need(set_idx, way, s._pending_installs[j])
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
            ):
                # No `inst_size` term: ADR-0051's unification (ruled 2026-10-09)
                # removed size from the comparison because it removed size from the
                # record. It used to be compared because it was LOAD-BEARING — the
                # FT end and the return address were `pc + size`, so a record that
                # agreed on class and target but disagreed on size handed BAC a wrong
                # `end_pc`. Neither is true now: the end is `key + 2` for both sizes
                # (§0.2(2)) and the key is the slot (§0.2(1)), so the payload that
                # remains comparable is exactly class + target.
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

        # BT4 (companion to T3-alpha): the parameter's record is
        # declared on the def.  In a composed tree the harvest's
        # shape union for this chain is over-broad (it admits an
        # unrelated fill record that lacks the fields the predicate
        # reads), and an undeclared parameter takes the union's
        # first claim; the declaration states the one record the
        # array's boundary restatement actually delivers.
        def _agrees_committed(inst: BTBInstallV2):
            """Does the COMMITTED cell at `inst.key` already say exactly `inst`?

            2A.4' T5 point 3: this is the update-if-disagreeing admission rule the
            array applies to every install, asked of settled state instead of the
            in-flight pass.  The `L1 ⊆ L2` check asks L2 this question for each of
            L1's live records, so the invariant and the admission rule cannot
            drift apart — they are the same predicate (`_record_agrees`) with the
            same target view (`_state_targets`).
            """
            wbase = _align_down(inst.key)
            set_idx = s._win_index(wbase)
            tag = s._win_tag(wbase)
            way = s._find_way_state(s._state_ways, set_idx, tag)
            if way < 0:
                return False
            # The same helper the write path uses: the invariant check and the
            # admission rule must not own two derivations of one cell.
            off = _slot_of_key(inst.key)
            old = s._state_records[
                (set_idx * s._cfg_ways + way) * s._cfg_slots + off
            ]
            return _record_agrees(old, inst, set_idx, s._state_targets)

        def _write_cell(inst, set_idx, way, off):
            """Write one pending record into a way cell, claiming a slot if needed.

            Takes the RECORD, not a pending-array index: installs and fills are
            two arrays (R14a), and this is the law both of them share.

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
                        "BTBBankV2CL: target-slot pool exhausted — needed <= cfg_slots "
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
                "BTBBankV2CL: evict-to-admit failed — free_slots < needed after "
                "evicting every way of the set (§3.6: needed <= 16 = S)"
            )
            if way < 0:
                way = s._next_lru[set_idx][s._cfg_ways - 1]
                for w in range(s._cfg_ways):
                    if not s._next_ways[set_idx * s._cfg_ways + w].valid:
                        way = w
            return way

        def _evict_other_ways_next(set_idx, keep_way, needed):
            """#76 ruling: take pool slots from OTHER ways, never from `keep_way`.

            A way hit — an install or a fill going into a way that already carries
            this window's tag — must not destroy the window it is writing.  §3.6
            rule 2 said "siblings untouched" and the admission path contradicted
            it: under pool pressure the code evicted the way being written and
            rebuilt it from the pending group alone, so installing one branch
            deleted the window's other branches.  That is the mechanism behind
            #76, and through §3.9's merge-only fill behind #75's retry livelock:
            L2 (8 ways on a 16-slot pool) reached `free = 0` and lost records, L1
            (4 ways) kept them, and the two arrays — fed by ONE atomic install for
            exactly this reason — disagreed about a window's shape with no repair
            that could remove it.

            Unreachability of the assert is arithmetic, not hope: `needed` counts
            the group's slot-requiring records that do NOT already hold a slot in
            `keep_way`, so the way's own slot-holders plus `needed` are bounded by
            the window's `cfg_slots` cells, which is exactly the usable pool.
            Evicting every OTHER way therefore always suffices.

            The eviction still destroys whole windows, which the ruling accepts as
            ordinary capacity behavior — but a whole-window loss in L2 while L1
            keeps the window is the one shape §3.9 cannot refill (L2 empty, L1 not:
            `bpred_unit_v2_cl.py`'s retry comment names it), so
            `l1_subset_violation` stays a should-never-fire tripwire for it.
            """
            free = _free_slot_count(set_idx)
            for k in range(s._cfg_ways):
                if free >= needed:
                    break
                victim = s._next_lru[set_idx][s._cfg_ways - 1 - k]
                if victim == keep_way:
                    continue

                if s._cfg_pool_evict_debug:
                    # R24: no dynamic allocation even inside a diagnostic — the
                    # list is pre-allocated to the way's cell count and indexed.
                    lost = [""] * s._cfg_slots
                    n_lost = 0
                    base_lost = (set_idx * s._cfg_ways + victim) * s._cfg_slots
                    for off in range(s._cfg_slots):
                        rec = s._next_records[base_lost + off]
                        if rec.valid and rec.is_valid:
                            lost[n_lost] = f"off={off}:slot={rec.slot}"
                            n_lost = n_lost + 1
                    lost_text = ""
                    for k_lost in range(s._cfg_slots):
                        if k_lost >= n_lost:
                            break
                        if k_lost > 0:
                            lost_text = lost_text + ","
                        lost_text = lost_text + lost[k_lost]
                    if n_lost == 0:
                        lost_text = "-"
                    print(
                        "[BTB_POOL_EVICT] victim_way=%d keep=%d set=%d "
                        "sets=%d ways=%d needed=%d free=%d lost=%s"
                        % (
                            victim,
                            keep_way,
                            set_idx,
                            s._cfg_num_sets_global,
                            s._cfg_ways,
                            needed,
                            free,
                            lost_text,
                        ),
                        flush=True,
                    )
                s._evict_way_next(set_idx, victim)
                free = _free_slot_count(set_idx)
            assert free >= needed, (
                "BTBBankV2CL: a way hit could not be admitted even after evicting "
                f"every other way of set {set_idx} (needed={needed}, "
                f"free={free}, keep={keep_way}) — the §3.6 bound "
                "`own slot-holders + needed <= cfg_slots` was violated, which "
                "means a window holds more slot-consuming records than it has "
                "cells"
            )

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

        def _cell_agrees(set_idx, way, inst):
            """Does the target way's cell for this record ALREADY say it?

            The per-record half of the S6 pre-admission no-op.  Every record has a
            cell — a key is inside the window it indexes by construction — so there
            is no trivially-agreeing out-of-window case.
            """
            off = _slot_of_key(inst.key)
            old = s._next_records[
                (set_idx * s._cfg_ways + way) * s._cfg_slots + off
            ]
            return _record_agrees(old, inst, set_idx)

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
                if not _cell_agrees(set_idx, way, s._pending_installs[j]):
                    return False
            return True

        def _clear_fills():
            """Invalidate the whole fill reservation (one window, prefix-anchored)."""
            for j in range(s._cfg_fill_pending):
                s._pending_fills[j].valid = False

        def _fills_pending():
            for j in range(s._cfg_fill_pending):
                if s._pending_fills[j].valid:
                    return True
            return False

        def _apply_fills(taken):
            """The pending window-wide fill write, if its bank's port is free.

            ADR-0050 D1: this is the write that makes L1's per-bank port
            "window-wide" — one whole window in one cycle, which is why the fill
            needs no `(set, tag)` discovery pass.  `_fills_free()` reserved the
            whole array for it and `_buffer_fill` places a window as a prefix, so
            at most one window is ever buffered (R3's depth-1 entry) and the walk
            is over ITS records, not over a group someone else happens to join.

            The port claim happens BEFORE any `_next_*` mutation, and a refusal
            leaves the reservation intact for the next cycle: a fill waits, which
            is not the same thing as a fill being dropped (§3.9 forbids the
            second) and is not the same thing as the buffer refusing one (which
            is why the refusal is counted here rather than asserted).

            Returns True when the fill was deferred by port pressure.
            """
            if not _fills_pending():
                return False
            wbase = _align_down(s._pending_fills[0].key)
            set_idx = s._win_index(wbase)
            tag = s._win_tag(wbase)
            way = s._find_way_next(set_idx, tag)
            needed = 0
            for j in range(s._cfg_fill_pending):
                if s._pending_fills[j].valid:
                    needed = needed + _cell_need(
                        set_idx, way, s._pending_fills[j]
                    )
            # The same no-op rule as an install: a fill whose records all already
            # live in a matching way writes nothing, so it neither claims the port
            # nor promotes the way.  `L1 <- L2` fires on an L1 MISS, so today this
            # is the empty case; it is here because the law is one law and the
            # admit path below would otherwise be the only place it held.
            no_op = True
            if way >= 0:
                for j in range(s._cfg_fill_pending):
                    if not s._pending_fills[j].valid:
                        continue
                    if not _cell_agrees(set_idx, way, s._pending_fills[j]):
                        no_op = False
                if no_op:
                    _clear_fills()
                    return False
            bank = set_idx & s._cfg_bank_mask
            if taken[bank]:
                return True
            taken[bank] = True
            # The same way-hit law as an install (#76 ruling): a fill into a way
            # that already carries this window must not destroy the window it is
            # writing.  It never did any good here either — the old code freed the
            # way's slots, then re-derived `needed` against the now-empty way and
            # wrote the whole window anyway, so the only observable effect was the
            # loss of records this fill does not carry.
            if way < 0:
                way = _choose_victim_next(set_idx, needed)
            elif _free_slot_count(set_idx) < needed:
                _evict_other_ways_next(set_idx, way, needed)
                s._next_way_hit_evictions = s._next_way_hit_evictions + 1
            _mark_way_live(set_idx, way, tag)
            for j in range(s._cfg_fill_pending):
                if not s._pending_fills[j].valid:
                    continue
                off = _slot_of_key(s._pending_fills[j].key)
                if off < s._cfg_slots:
                    _write_cell(s._pending_fills[j], set_idx, way, off)
            _clear_fills()
            _mru_update_next(set_idx, way)
            return False

        def _apply_installs(taken):
            """§3.6 admission 1-4 for this pass's pending installs.

            `taken` is the cycle's per-bank write-port vector, shared with
            `_apply_fills` and filled first: §7.1 gives this array one write port
            per bank, so a second group in an already-claimed bank waits for the
            next cycle rather than being dropped.
            """
            deferred = False
            for i in range(s._cfg_update_pending):
                if not s._pending_installs[i].valid:
                    continue
                wbase = _align_down(s._pending_installs[i].key)
                set_idx = s._win_index(wbase)
                tag = s._win_tag(wbase)

                # (1) group by (set, tag); the first pending member leads, so
                # each group is processed exactly once, in pending order.
                if not _group_leader(i, set_idx, tag):
                    continue

                # (2) way hit -> per-record overwrite/insert, siblings untouched.
                way = s._find_way_next(set_idx, tag)
                needed = _group_need(set_idx, tag, way)

                # S6 pre-admission no-op: a group whose every member already
                # lives in a matching way with matching content is not a write at
                # all, so it claims no port and perturbs no replacement state.
                # Dropping it BEFORE the admission work matters: an install
                # request is not free -- it re-marks the way live and promotes it
                # in the LRU -- so a hot loop branch that re-installs its own
                # identical record every iteration would churn the whole set.
                # Suppressing only the cell write (inside `_write_cell`) left that
                # churn in place and cost cycles; the delta is run-dependent (the
                # two `lrsc` modes in the 2A plan differ), which is why it is
                # stated as a mechanism and not as a number.
                if way >= 0 and _group_agrees(set_idx, way, tag):
                    _drop_group(set_idx, tag)
                    continue

                # (3) one merged window write per bank per cycle: the second
                # group in a claimed bank waits, still pending.
                bank = set_idx & s._cfg_bank_mask
                if taken[bank]:
                    deferred = True
                    continue
                taken[bank] = True

                # (4) way MISS -> victim = first invalid way, else LRU -> MRU,
                # accumulating evictions until free_slots >= needed.  A WAY HIT
                # takes its slots from OTHER ways (#76 ruling 2026-10-08): the
                # window being written is never the victim of its own write, so
                # rule 2's "siblings untouched" is absolute.  `needed` is not
                # recomputed after the eviction, because the way's own
                # slot-holders are no longer being freed — the old code destroyed
                # them first and then re-derived `needed` against an empty way,
                # which is what turned one install into a window amputation.
                if way < 0:
                    way = _choose_victim_next(set_idx, needed)
                elif _free_slot_count(set_idx) < needed:
                    _evict_other_ways_next(set_idx, way, needed)
                    s._next_way_hit_evictions = s._next_way_hit_evictions + 1
                _mark_way_live(set_idx, way, tag)

                # One merged window write: every member of the group lands in
                # the same way, so the last install for a cell is what commits.
                for j in range(s._cfg_update_pending):
                    if not _same_window(j, set_idx, tag):
                        continue
                    off = _slot_of_key(s._pending_installs[j].key)
                    if off < s._cfg_slots:
                        _write_cell(s._pending_installs[j], set_idx, way, off)
                    s._pending_installs[j].valid = False
                _mru_update_next(set_idx, way)
            return deferred

        def _apply_write_pass():
            """Both write classes against one per-bank port, fills first (§3.9).

            Order is the mechanism: the fill leg claims its bank first, so an
            install of the SAME window coalesces onto the cells the fill just
            wrote and an install of a DIFFERENT window in that bank finds the
            port claimed and waits.  ADR-0049 §9's `fill -> update` priority is
            therefore an order of application on a shared port, not a second
            port — §7.1 says 1R1W per bank and this keeps that true.
            """
            taken = [False] * s._cfg_num_banks
            if _apply_fills(taken):
                s._next_fill_port_defer_cycles = (
                    s._next_fill_port_defer_cycles + 1
                )
            if _apply_installs(taken):
                s._next_port_defer_cycles = s._next_port_defer_cycles + 1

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

        def _global_set_of(pc):
            """§3.6's set index in the ARRAY's numbering: `(win) % num_sets`."""
            win = _align_down(pc) >> s._cfg_ft_shift
            return win % s._cfg_num_sets_global

        def _win_index(pc):
            """This bank's LOCAL row for `pc`, raising on a request that is not ours.

            §3.6 keys the array by `index = win % num_sets`; the bank split takes
            the low bits as the bank number and the high bits as the local set, so
            `local = global >> bank_shift`.

            The assert is the point of the whole restructure. A CL `rdy()` takes no
            argument, so a shared port cannot tell WHICH bank it has room in, and a
            record routed to a bank that is full was dropped silently — the §1(a)
            failure. Per-bank ports move the routing to the caller, which knows the
            address, and this assert makes any misrouting a named failure instead of
            a wrong answer two cycles later.
            """
            gset = _global_set_of(pc)
            assert (gset & s._cfg_bank_mask) == s._cfg_bank_id, (
                f"BTBBankV2CL bank {s._cfg_bank_id}: asked for set {gset} of "
                f"{pc:#x}, which belongs to bank "
                f"{gset & s._cfg_bank_mask} — a misrouted request"
            )
            return gset >> s._cfg_bank_shift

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
        s._holds_slot = _holds_slot
        s._group_need = _group_need
        s._write_cell = _write_cell
        s._evict_way_next = _evict_way_next
        s._choose_victim_next = _choose_victim_next
        s._evict_other_ways_next = _evict_other_ways_next
        s._mark_way_live = _mark_way_live
        s._mru_update_next = _mru_update_next
        s._apply_write_pass = _apply_write_pass
        s._find_way_state = _find_way_state
        s._find_way_next = _find_way_next
        s._global_set_of = _global_set_of
        s._win_index = _win_index
        s._win_tag = _win_tag
        s._read_slot_records = _read_slot_records
        s._read_target_at = _read_target_at
        s._read_trim = _read_trim
        s._read_offsets_of_num = _read_offsets_of_num
        s._read_way_count = _read_way_count
        s._installs_free = _installs_free
        s._fills_free = _fills_free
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
