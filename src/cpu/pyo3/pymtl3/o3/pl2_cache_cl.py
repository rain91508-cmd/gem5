"""PL2CacheCL — cycle-level private write-back L2 cache (D-side).

Spec reference: docs/block_spec_cl/PL2_Block_Spec.md (self-contained; §0
invariants I1–I8 + shared protocol rules P1–P8 are normative).  Plan:
docs/superpowers/dcache_pl2_cl/2026-10-31-dcache-pl2-cl.md Tasks 4/5.
This module SUPERSEDES the legacy `pymtl3/pl2_cache.py` (spec §11.3); the
legacy module and its importers are untouched this round (§10).

Purpose
-------
PL2 sits below the read-only, write-through L1D and above one generic CL
memory port.  It owns the tag/data arrays, dirty bits, tree-PLRU, the
coalescing MSHR table, the refill-push queue, the writeback engine and the
uncached (NC/IO) transaction slots.  It is the SOLE owner of D-side miss
tracking and dirty state; the only mechanism that fills L1D is the
post-fill/post-merge refill push on `pl2_refill_push` (P2/P3).

Interface contract (spec §1)
----------------------------
CalleeIfcCL (Layer 1, buffered into `pending_*`; `rdy()` = accept slot free):
  - l1d_pl2_load_req  (L1DPL2LoadReq)   rdy: a load accept slot is free and
    response-token headroom exists (hit responses are committed at accept)
  - l1d_pl2_store_req (L1DPL2StoreReq)  rdy: the store accept slot is free
  - pl2_mem_resp      (PL2MemResp)      rdy: the single resp slot is free
  - cache_ctrl_cmd    (CacheCtrlCmd)    rdy: the ctrl slot is free
CallerIfcCL (Layers 2–4 only, never from `@update_ff`):
  - l1d_pl2_load_resp (L1DPL2LoadResp)  ≤ DcacheReadPorts per cycle
  - l1d_pl2_store_resp(L1DPL2StoreResp) ≤ DcacheWritePorts (1) per cycle
  - pl2_refill_push   (PL2RefillPush)   1 per cycle, rdy()-backpressured
  - pl2_mem_req       (PL2MemReq)       1 per cycle (arbitration §3.10)
  - cache_ctrl_ack    (CacheCtrlAck)    ≤ 1 per cycle
Reserved, NOT implemented this round (spec §1.10, R29 document-only):
  - ifetch_pl2_req / ifetch_pl2_resp — the future instruction-side client
    ports; no fetch buffers or machinery exist here (D-side only).

State invariants (spec §0.3)
----------------------------
I1  dirty state exists only in `state_dirty`; dirty eviction = exactly one
    64B writeback, clean victim = dropped with no memory traffic.
I2  every cacheable access miss has an MSHR waiter from accept to response;
    the refill push is the only L1D fill mechanism.
I3  pushed `line_data` equals the post-fill/post-merge line content as of
    push-enqueue time (store bytes merged in arrival order).
I4  NC/IO: exactly one access-sized mem request, no MSHR/array write/push,
    exactly one response; `want_refill` must be False at intake (asserted).
I5  coalescing is same-line AND same-access-class only; at most one
    unanswered memory transaction per `line_addr`.
I6  dirty victim data captured to the writeback buffer BEFORE the fill
    overwrites the way; writeback accepted before any later refill of the
    same line.
I7  every cacheable response is emitted no earlier than accept +
    L2_HIT_LAT; a hit responds at exactly accept + L2_HIT_LAT; construct
    enforces L2_HIT_LAT >= L1_HIT_LAT.
I8  every store merges before its response; no store buffer exists.

CL structure (5-layer, PL2 spec §3.11 / CL_MODELING_CHECKLIST.md)
-----------------------------------------------------------------
Layer 1     CalleeIfcCL methods buffer ONLY into `pending_*`; `rdy()`
            checks slot availability (R19/R20).  The consuming update block
            clears each `pending_*` slot after processing (last consumer
            clears — checklist §1 "clear consumed entries immediately").
Layers 2–4  `@update_once` blocks in fixed chain order
            intake -> fill -> memport -> push -> resp.  They read committed
            `state_*` plus same-cycle `next_*` staged earlier in the chain,
            write `next_*`, and make ALL CallerIfcCL calls (R18).
Layer 5     `@update_ff` is the sole state mutator and makes no interface
            calls (R14/R16/R18).  Full synchronous reset branch (R17).

Parallel-scan exception (checklist §2, spec §2.2/§8): the MSHR CAM (16),
push-queue upsert/send scan (8), waiter scans (8) and response-token scans
are bounded `for i in range(N)` small-N parallel scans — intentional.

Internal record data structures are `@dataclass` (R28) with fixed-size
pre-allocated arrays (R24).  Implementation-only bookkeeping fields (beyond
the spec §2.2/§2.4/§2.5 field lists) are: waiter `accept_cycle` (I7 floor),
MSHR `push_enq_cycle`/`fill_done_cycle` (gate/ordering math), NC slot
`data`/`memory_type`/`done`/`resp_*` (payload + response staging, freed
on response emission) and the
response-token table `state_resp_tok` (hit/maintenance response tokens
waiting for their I7 floor or completion gate — the spec §4.2 pipeline).

Judgment calls on spec ambiguities (each also listed in the task report):
  1. Maintenance completion timing: no-writeback INVAL/CLEAN/FLUSH
     completes one cycle after the trigger (the local array effects commit
     at the next edge, §3.7 "when the local drop is committed"); ops that
     capture a writeback complete when the writeback is ACCEPTED on
     `pl2_mem_req` (§3.7/§1.9 — the ack does not wait for the response).
  2. Push suppression (P8) RELEASES the store-completion/MSHR push gates of
     the suppressed push (otherwise a suppressed push deadlocks its
     producers forever).  The cbo's invalidation supersedes P3's "L1D is
     offered the line" ordering for that copy.
  3. Push-gate identity: a producer's gate is satisfied by a push ACCEPT of
     its line with accept_cycle STRICTLY greater than the producer's
     upsert/enqueue cycle, so a stale-content send can never satisfy a gate
     whose merge is not yet in the pushed content.
  4. Coalescing is allowed only into MSHRs in ALLOCATED/MEM_ISSUED (the
     §6.1 transition-table rows); a request arriving while the MSHR is in
     FILL_DONE/PUSH_PENDING retries (its accept slot stays occupied) and
     typically resolves as an array hit once the install commits.
  5. Mem-port arbitration (§3.10): WB class wins outright while
     writeback-buffer occupancy >= WB_PRIO_THRESHOLD (NumWBEntries/2);
     otherwise a round-robin cursor over WB/FILL/NCIO (>= 1 grant per
     3-cycle window per backlogged class).  A FILL for line L waits while
     any writeback entry for L is outstanding (I6); a second MSHR for a
     line already tracked by another MSHR waits until that entry retires
     (I5, per plan Open question 6's normative prose).
  6. Maintenance ops are processed in the store-accept slot AFTER ordinary
     stores of the same tick; a cbo writeback capture merges same-tick
     staged store bytes so CLEAN/FLUSH writebacks are never stale, and the
     cbo clear ops commit after the merge ops.
  7. A fill install whose PLRU victim way is targeted by a same-tick staged
     store merge or cbo clear defers one tick (FILL_DONE hold) so no merge
     or drop is lost (spec §4.4(5) priority rule).
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .interfaces.cache_ctrl_ifc import CacheCtrlAck, CacheCtrlCmd
from .interfaces.l1d_pl2_ifc import (
    L1DPL2LoadReq,
    L1DPL2LoadResp,
    L1DPL2StoreReq,
    L1DPL2StoreResp,
    PL2RefillPush,
)
from .interfaces.lsq_dcache_ifc import CboType, MemoryType
from .interfaces.types import _u64, _uLine
from .params import O3Params as P


# ---------------------------------------------------------------------------
# Memory-port dataclasses (PL2 spec §1.6–§1.7; plan Open question 5 homes
# them in this module — no separate pl2_mem_ifc.py this round).
# ---------------------------------------------------------------------------


@dataclass
class PL2MemReq:
    """PL2 → memory request (spec §1.6).  One per cycle.

    `paddr` is the line address for fills/writebacks and the exact access
    address for NC/IO; `size` is 64 for fills/writebacks and the access size
    for NC/IO; `data` is the write payload (full line / access bytes in the
    low bytes) and 0 on reads; `id` is unique among outstanding requests;
    `memory_type` is the MemoryType of the originating access (CACHEABLE for
    fills/writebacks).
    """

    paddr: int = 0
    size: int = 64
    is_write: bool = False
    data: int = 0
    id: int = 0
    memory_type: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "paddr": _u64(self.paddr),
            "size": self.size,
            "is_write": bool(self.is_write),
            "data": _uLine(self.data),
            "id": self.id,
            "memory_type": self.memory_type,
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PL2MemReq":
        return cls(
            paddr=d.get("paddr", 0),
            size=d.get("size", 64),
            is_write=d.get("is_write", False),
            data=d.get("data", 0),
            id=d.get("id", 0),
            memory_type=d.get("memory_type", 0),
        )


@dataclass
class PL2MemResp:
    """Memory → PL2 response (spec §1.7).  Matched to a request by `id`.

    `data` carries the 64B line for fills, the `size` low bytes for NC/IO
    reads, and 0 on error or for writes; `error` propagates as `fault=1`.
    """

    id: int = 0
    data: int = 0
    error: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "data": _uLine(self.data),
            "error": bool(self.error),
        }

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "PL2MemResp":
        return cls(
            id=d.get("id", 0),
            data=d.get("data", 0),
            error=d.get("error", False),
        )


# ---------------------------------------------------------------------------
# Internal records (R28 dataclasses; fixed-size pre-allocated arrays, R24).
# ---------------------------------------------------------------------------

# Per-MSHR FSM states (spec §6.1).
ST_ALLOCATED = 0
ST_MEM_ISSUED = 1
ST_FILL_DONE = 2
ST_PUSH_PENDING = 3

# Access classes (I5 coalescing key component).
CLS_LOAD = 0
CLS_STORE = 1

# Response-token kinds.
TOK_LOAD = 0
TOK_STORE = 1
TOK_ACK = 2

# Push-enqueue not yet happened: no push ACCEPT can satisfy the gate.
_PUSH_ENQ_NONE = 1 << 62


@dataclass
class _Waiter:
    """One upstream access attached to an MSHR (spec §2.2 waiter fields).

    Each coalesced waiter keeps its OWN idx/is_frag1/cflow_hint/want_refill/
    memory_type (the response echoes the per-waiter cflow_hint, §1.2).
    `accept_cycle` is implementation bookkeeping for the I7 floor.
    """

    idx: int = 0
    is_frag1: bool = False
    cflow_hint: int = 0
    want_refill: bool = False
    memory_type: int = 0
    is_load: bool = True
    phys_addr: int = 0
    size: int = 4
    data: int = 0
    cbo_type: int = 0
    resp_issued: bool = False
    accept_cycle: int = 0


@dataclass
class _MSHREntry:
    """Miss-status holding register (spec §2.2).  CAM key: `line_addr`."""

    valid: bool = False
    state: int = ST_ALLOCATED
    line_addr: int = 0
    index: int = 0
    tag: int = 0
    access_class: int = CLS_LOAD
    mem_id: int = 0
    wb_pending: bool = False
    fill_data: int = 0
    fault: int = 0
    push_needed: bool = False
    push_done: bool = False
    # Implementation bookkeeping (gate/ordering math, see module header).
    push_enq_cycle: int = _PUSH_ENQ_NONE
    fill_done_cycle: int = 0
    num_waiters: int = 0
    waiters: List[_Waiter] = field(default_factory=list)


@dataclass
class _WbEntry:
    """Writeback buffer entry (spec §2.4)."""

    valid: bool = False
    line_addr: int = 0
    line_data: int = 0
    mem_id: int = 0
    issued: bool = False


@dataclass
class _NcSlot:
    """Uncached (NC/IO) transaction slot (spec §2.5) — one-shot (I4).

    `data`/`memory_type` stage the access payload for the mem request;
    `done`/`resp_data`/`resp_error` stage the single response (the slot
    frees when the response is emitted).
    """

    valid: bool = False
    mem_id: int = 0
    idx: int = 0
    is_frag1: bool = False
    cflow_hint: int = 0
    is_load: bool = True
    phys_addr: int = 0
    size: int = 4
    data: int = 0
    memory_type: int = 0
    issued: bool = False
    done: bool = False
    resp_data: int = 0
    resp_error: bool = False


@dataclass
class _PushEntry:
    """Refill-push queue entry (spec §2.3) — upsert by `line_addr`."""

    valid: bool = False
    line_addr: int = 0
    line_data: int = 0
    suppress: bool = False
    enq_cycle: int = 0  # first-enqueue cycle (FIFO order among distinct lines)
    upd_cycle: int = 0  # last upsert cycle (content version)


@dataclass
class _RespToken:
    """Response-pipeline token (spec §4.2) awaiting its I7 floor / gate.

    kind: TOK_LOAD / TOK_STORE responses on the L1D channels, TOK_ACK for
    CacheCtrl completion (`data` carries the ack tag).  gate_line/gate_cycle
    gate store tokens on a refill-push accept strictly later than the
    producer's upsert cycle; gate_wb gates maintenance tokens on writeback
    issue; gate_ok latches a past gate event.
    """

    valid: bool = False
    kind: int = TOK_LOAD
    idx: int = 0
    is_frag1: bool = False
    cflow_hint: int = 0
    data: int = 0
    fault: int = 0
    ready_cycle: int = 0
    gate_line: int = -1
    gate_cycle: int = 0
    gate_wb: int = -1
    gate_ok: bool = False


class PL2CacheCL(Component):
    """Private write-back L2 cache (D-side).  See module docstring."""

    def construct(
        s,
        cfg_pl2_size=512 * 1024,
        cfg_assoc=8,
        cfg_cache_line_width=P.CacheBlkSize,
        cfg_num_mshrs=16,
        cfg_max_waiters=8,
        cfg_num_wb_entries=8,
        cfg_num_nc_slots=4,
        cfg_push_queue_depth=8,
        cfg_l2_hit_lat=P.L2_HIT_LAT,
        cfg_addr_width=P.AddrWidth,
        cfg_fault_width=P.FaultCodeWidth,
    ):
        # ---------------------------------------------------------------
        # Derived parameters (spec §1 notation, §2.1 geometry)
        # ---------------------------------------------------------------
        s._cfg_pl2_size = cfg_pl2_size
        s._cfg_assoc = cfg_assoc
        s._cfg_cache_line_width = cfg_cache_line_width
        s._cfg_num_mshrs = cfg_num_mshrs
        s._cfg_max_waiters = cfg_max_waiters
        s._cfg_num_wb_entries = cfg_num_wb_entries
        s._cfg_num_nc_slots = cfg_num_nc_slots
        s._cfg_push_queue_depth = cfg_push_queue_depth
        s._cfg_l2_hit_lat = cfg_l2_hit_lat
        s._cfg_addr_width = cfg_addr_width
        s._cfg_fault_width = cfg_fault_width

        s._cfg_read_ports = P.DcacheReadPorts
        s._cfg_write_ports = P.DcacheWritePorts
        s._cfg_num_sets = cfg_pl2_size // (cfg_assoc * cfg_cache_line_width)
        s._cfg_block_offset_width = (cfg_cache_line_width - 1).bit_length()
        s._cfg_index_width = (s._cfg_num_sets - 1).bit_length()
        s._cfg_tag_width = (
            cfg_addr_width - s._cfg_index_width - s._cfg_block_offset_width
        )
        s._cfg_assoc_levels = (cfg_assoc - 1).bit_length()
        s._cfg_id_pool = cfg_num_mshrs + cfg_num_wb_entries + cfg_num_nc_slots
        s._cfg_mem_id_width = max(1, (s._cfg_id_pool - 1).bit_length())
        s._cfg_wb_prio_threshold = cfg_num_wb_entries // 2

        # Response-token table capacity (bounded, R24): in-flight hit
        # tokens + maintenance completions.
        s._cfg_resp_slots = (
            (s._cfg_read_ports + s._cfg_write_ports)
            * (cfg_l2_hit_lat + 2)
            + cfg_num_wb_entries
            + 4
        )

        # ---------------------------------------------------------------
        # Construct-time validation (spec §7.1, I7)
        # ---------------------------------------------------------------
        assert cfg_cache_line_width == 64, "CacheBlkSize must be 64 (§7.1)"
        assert (
            cfg_l2_hit_lat >= P.L1_HIT_LAT
        ), "I7: L2_HIT_LAT >= L1_HIT_LAT must hold (§7.1)"
        assert (
            s._cfg_num_sets * cfg_assoc * cfg_cache_line_width == cfg_pl2_size
        ), "PL2Size must equal NumSets * Assoc * CacheBlkSize (§7.1)"
        assert (
            s._cfg_num_sets & (s._cfg_num_sets - 1)
        ) == 0, "NumSets must be a power of two (§7.1)"
        assert (
            cfg_assoc & (cfg_assoc - 1)
        ) == 0 and cfg_assoc >= 1, "Assoc must be a power of two (§7.1)"
        for name, n in (
            ("NumMSHRs", cfg_num_mshrs),
            ("NumWBEntries", cfg_num_wb_entries),
            ("NumNCSlots", cfg_num_nc_slots),
            ("RefillPushQueueDepth", cfg_push_queue_depth),
        ):
            assert n >= 2 and (n & (n - 1)) == 0, (
                f"{name} must be a power of two >= 2"
            )
        assert cfg_max_waiters >= P.DcacheReadPorts + P.DcacheWritePorts, (
            "MaxWaiters must cover a full-cycle intake (§7.1)"
        )
        assert P.DcacheWritePorts == 1, "DcacheWritePorts must be 1 (§7.1)"

        # ---------------------------------------------------------------
        # Const factories for initializers (checker-compliant)
        # ---------------------------------------------------------------

        # cl_check: const_func
        def _make_way_row(z):
            return [z] * cfg_assoc

        # cl_check: const_func
        def _make_set_array(z):
            result = [None] * s._cfg_num_sets
            for i in range(s._cfg_num_sets):
                result[i] = _make_way_row(z)
            return result

        # cl_check: const_func
        def _make_waiter():
            return _Waiter()

        # cl_check: const_func
        def _make_mshr_entry():
            entry = _MSHREntry()
            entry.waiters = [None] * cfg_max_waiters
            for i in range(cfg_max_waiters):
                entry.waiters[i] = _make_waiter()
            return entry

        # cl_check: const_func
        def _make_mshrs():
            result = [None] * cfg_num_mshrs
            for i in range(cfg_num_mshrs):
                result[i] = _make_mshr_entry()
            return result

        # cl_check: const_func
        def _make_wb_entry():
            return _WbEntry()

        # cl_check: const_func
        def _make_wb_buf():
            result = [None] * cfg_num_wb_entries
            for i in range(cfg_num_wb_entries):
                result[i] = _make_wb_entry()
            return result

        # cl_check: const_func
        def _make_nc_slot():
            return _NcSlot()

        # cl_check: const_func
        def _make_nc_slots():
            result = [None] * cfg_num_nc_slots
            for i in range(cfg_num_nc_slots):
                result[i] = _make_nc_slot()
            return result

        # cl_check: const_func
        def _make_push_entry():
            return _PushEntry()

        # cl_check: const_func
        def _make_push_q():
            result = [None] * cfg_push_queue_depth
            for i in range(cfg_push_queue_depth):
                result[i] = _make_push_entry()
            return result

        # cl_check: const_func
        def _make_resp_token():
            return _RespToken()

        # cl_check: const_func
        def _make_resp_toks():
            result = [None] * s._cfg_resp_slots
            for i in range(s._cfg_resp_slots):
                result[i] = _make_resp_token()
            return result

        # cl_check: const_func
        def _make_pending(n):
            return [None] * n

        # ---------------------------------------------------------------
        # State (spec §2; mutated ONLY in up_ff_commit, Layer 5)
        # ---------------------------------------------------------------
        s._state_valid = _make_set_array(False)
        s._state_tag = _make_set_array(0)
        s._state_data = _make_set_array(0)
        s._state_dirty = _make_set_array(False)
        s._state_repl_bits = [0] * s._cfg_num_sets

        s._state_mshr = _make_mshrs()
        s._state_wb_buf = _make_wb_buf()
        s._state_nc_slot = _make_nc_slots()
        s._state_push_q = _make_push_q()
        s._state_resp_tok = _make_resp_toks()

        s._state_mem_id_alloc = 0
        s._state_rr_ptr = 0
        s._state_wb_err_sticky = False
        s._state_cycle = 0

        # ---------------------------------------------------------------
        # Layer-1 accept buffers (spec §2.6)
        # ---------------------------------------------------------------
        s._pending_load_reqs = _make_pending(s._cfg_read_ports)
        s._pending_store_reqs = _make_pending(s._cfg_write_ports)
        s._pending_ctrl_cmd = None
        s._pending_mem_resp = None

        # ---------------------------------------------------------------
        # next_* staging wires (each written by exactly ONE @update_once,
        # consumed/committed by up_ff_commit).  Cross-block reads follow
        # the chain intake -> fill -> memport -> push -> resp only.
        # ---------------------------------------------------------------
        # intake
        s._next_mshr_new = []  # (slot, _MSHREntry)
        s._next_mshr_coalesce = []  # (slot, _Waiter, push_bump)
        s._next_merge = []  # (index, way, mask, value) store hit merges
        s._next_arr_valid_clear = []  # (index, way) cbo INVAL/FLUSH
        s._next_arr_dirty_clear = []  # (index, way) cbo CLEAN/FLUSH
        s._next_plru_touch_intake = []  # (index, way)
        s._next_push_upsert_intake = []  # (line_addr, line_data, cycle)
        s._next_push_suppress = []  # (line_addr, cycle) P8
        s._next_tok_new = []  # (slot, _RespToken)
        s._next_nc_new = []  # (slot, _NcSlot)
        s._next_wb_cbo = []  # (slot, _WbEntry) cbo CLEAN/FLUSH captures
        # fill
        s._next_mshr_fillset = []  # (slot, fill_data, to_state, is_arrival)
        s._next_mshr_fault = []  # slot (fill error, §3.9)
        s._next_mshr_pushenq = []  # slot (push upserted at install, I3)
        s._next_arr_install = []  # (index, way, tag, data, dirty)
        s._next_wb_fill = []  # (slot, _WbEntry) dirty-eviction captures
        s._next_wb_free = []  # slot (writeback retired by mem resp)
        s._next_push_upsert_fill = []  # (line_addr, line_data, cycle)
        s._next_nc_done = []  # (slot, resp_data, error)
        s._next_wb_err = False
        # memport
        s._next_wb_issue = []  # (slot, mem_id)
        s._next_mshr_issue = []  # (slot, mem_id)
        s._next_nc_issue = []  # (slot, mem_id)
        s._next_mem_id_alloc = 0
        s._next_rr_ptr = 0
        # push
        s._next_push_send = []  # slot (sent, freed)
        s._next_push_accept = None  # (line_addr, cycle) or None
        # resp
        s._next_tok_free = []  # slot
        s._next_waiter_issued = []  # (mshr_slot, waiter_index)
        s._next_mshr_free = []  # slot
        s._next_nc_free = []  # slot

        # ---------------------------------------------------------------
        # Pure helpers (no state mutation, no interface calls)
        # ---------------------------------------------------------------

        def _line_addr_of(paddr):
            return paddr & ~(s._cfg_cache_line_width - 1)

        def _index_of(line_addr):
            return (line_addr >> s._cfg_block_offset_width) & (
                (1 << s._cfg_index_width) - 1
            )

        def _tag_of(line_addr):
            return line_addr >> (
                s._cfg_block_offset_width + s._cfg_index_width
            )

        def _byte_off_of(paddr):
            return paddr & (s._cfg_cache_line_width - 1)

        def _byte_mask(size):
            return (1 << (size * 8)) - 1

        def _extract_bytes(line, off, size):
            """`size` bytes at byte `off`, little-endian, zero-extended."""
            return (line >> (off * 8)) & _byte_mask(size)

        def _merge_bytes(line, off, size, data):
            mask = _byte_mask(size) << (off * 8)
            return (line & ~mask) | ((data & _byte_mask(size)) << (off * 8))

        def _plru_walk(bits):
            """Tree-PLRU victim way (ICache_Block_Spec §3.7 algorithm)."""
            node = 0
            for _ in range(s._cfg_assoc_levels):
                bit = (bits >> node) & 1
                node = node * 2 + 1 + bit
            return node - (s._cfg_assoc - 1)

        def _plru_touch_bits(bits, accessed_way):
            way = 0
            for level in range(s._cfg_assoc_levels):
                bit = (accessed_way >> (s._cfg_assoc_levels - 1 - level)) & 1
                bits &= ~(1 << way)
                bits |= (1 - bit) << way
                way = way * 2 + 1 + bit
            return bits

        def _lookup(line_addr):
            """Tag compare over committed arrays.  Returns way or -1."""
            index = _index_of(line_addr)
            tag = _tag_of(line_addr)
            for w in range(cfg_assoc):
                if s._state_valid[index][w] and s._state_tag[index][w] == tag:
                    return w
            return -1

        def _line_of_way(index, way):
            return (s._state_tag[index][way] << (
                s._cfg_block_offset_width + s._cfg_index_width
            )) | (index << s._cfg_block_offset_width)

        def _mshr_same_line(line_addr):
            out = []
            for k in range(cfg_num_mshrs):
                m = s._state_mshr[k]
                if m.valid and m.line_addr == line_addr:
                    out.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            return out

        def _wb_same_line(line_addr):
            out = []
            for k in range(cfg_num_wb_entries):
                wbe = s._state_wb_buf[k]
                if wbe.valid and wbe.line_addr == line_addr:
                    out.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            return out

        def _free_mshr_slot():
            used = {slot for (slot, _e) in s._next_mshr_new}
            for k in range(cfg_num_mshrs):
                if not s._state_mshr[k].valid and k not in used:
                    return k
            return -1

        def _free_wb_slot(extra_used):
            used = {slot for (slot, _e) in s._next_wb_cbo}
            used |= {slot for (slot, _e) in s._next_wb_fill}
            used |= set(extra_used)
            for k in range(cfg_num_wb_entries):
                if not s._state_wb_buf[k].valid and k not in used:
                    return k
            return -1

        def _free_nc_slot():
            used = {slot for (slot, _e) in s._next_nc_new}
            for k in range(cfg_num_nc_slots):
                if not s._state_nc_slot[k].valid and k not in used:
                    return k
            return -1

        def _free_tok_slot():
            used = {slot for (slot, _t) in s._next_tok_new}
            for k in range(s._cfg_resp_slots):
                if not s._state_resp_tok[k].valid and k not in used:
                    return k
            return -1

        def _size_ok(paddr, size):
            # R1 (2026-11-01): any line-contained size 1..8 is legal — the
            # L1D's 2-frag line split yields non-scalar pieces (e.g. lw@+61
            # -> 3+1).  Line containment is still mandatory.
            return (
                1 <= size <= 8
                and _byte_off_of(paddr) + size <= s._cfg_cache_line_width
            )

        def _is_zero_block(req):
            # cbo.zero block form (size == CacheBlkSize): zeroes the block
            # CONTAINING phys_addr (base = phys_addr & ~(CacheBlkSize-1)),
            # payload ignored (block size == line width here).
            return (
                req.cbo_type == CboType.ZERO.value
                and req.size == s._cfg_cache_line_width
            )

        # Exposed for block-test white-box helpers (icache_cl precedent).
        s._line_addr_of = _line_addr_of
        s._index_of = _index_of
        s._tag_of = _tag_of
        s._byte_off_of = _byte_off_of
        s._plru_walk = _plru_walk
        s._extract_bytes = _extract_bytes
        s._merge_bytes = _merge_bytes
        s._is_zero_block = _is_zero_block

        def _store_overlay(line_addr, line):
            """Overlay every PENDING store-merge for `line_addr` on `line`.

            R3 (2026-11-01, merges-win-at-response-time): committed/pending
            merges — including ZERO — always win over in-flight fill data, so
            waiter responses and refill-push content are computed from the
            freshest merge state at response/send time.  Pending = STORE-class
            MSHR waiters (committed entries + this tick's staged coalesces),
            this tick's staged intake hit merges, and store requests still in
            the intake slots.  Bounded scans over the fixed MSHR/waiter/staging
            arrays (cl_check note, module header).
            """
            for k in range(s._cfg_num_mshrs):
                m = s._state_mshr[k]
                if (
                    not m.valid
                    or m.access_class != CLS_STORE
                    or m.line_addr != line_addr
                ):
                    continue
                for wi in range(s._cfg_max_waiters):
                    if wi >= m.num_waiters:
                        break
                    w = m.waiters[wi]
                    line = _merge_bytes(
                        line, _byte_off_of(w.phys_addr), w.size, w.data
                    )
                for (ck, cw, _cb) in s._next_mshr_coalesce:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    if ck == k:
                        line = _merge_bytes(
                            line, _byte_off_of(cw.phys_addr), cw.size, cw.data
                        )
            index = _index_of(line_addr)
            for (mi, mw, mask, value) in s._next_merge:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                if mi == index and _line_of_way(mi, mw) == line_addr:
                    line = (line & ~mask) | value
            for req in s._pending_store_reqs:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                if req is None or req.memory_type != MemoryType.CACHEABLE.value:
                    continue
                if req.cbo_type not in (
                    CboType.NONE.value,
                    CboType.ZERO.value,
                ):
                    continue
                _ea = req.phys_addr
                _ed = req.data
                if _is_zero_block(req):
                    _ea = _line_addr_of(req.phys_addr)
                    _ed = 0
                if _line_addr_of(_ea) != line_addr:
                    continue
                line = _merge_bytes(line, _byte_off_of(_ea), req.size, _ed)
            return line

        def _fresh_line(line_addr, fallback):
            """Freshest content for `line_addr` at response/send time (R3).

            The committed arrays / staged install carry the merged-into state;
            `fallback` (fill data / queued push content) is used only when the
            block does not know the line, and is itself overlaid with the
            pending merges.  Mirrors peek_line's view.
            """
            line = s.peek_line(line_addr)
            if line is not None:
                return line
            return _store_overlay(line_addr, fallback)

        def _push_event_match(line_addr, gate_cycle):
            """Same-tick push accept/suppress visible to the gate check."""
            acc = s._next_push_accept
            if acc is not None and acc[0] == line_addr and gate_cycle < acc[1]:
                return True
            for (eline, ecyc) in s._next_push_suppress:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                if eline == line_addr and gate_cycle < ecyc:
                    return True
            return False

        def _stage_push_upsert(target, line_addr, line_data):
            target.append((line_addr, line_data, s._state_cycle))  # cl_check: allow=R24  (bounded per-tick staging, see module header)

        def _stage_token(tok):
            slot = _free_tok_slot()
            assert slot >= 0, "PL2CacheCL: response token table overflow"
            tok.valid = True
            s._next_tok_new.append((slot, tok))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            return slot

        # ---------------------------------------------------------------
        # Layer 1: CalleeIfcCL methods (buffer only, R19/R20)
        # ---------------------------------------------------------------

        def _load_req_recv(req: L1DPL2LoadReq):
            for i in range(s._cfg_read_ports):
                if s._pending_load_reqs[i] is None:
                    s._pending_load_reqs[i] = req
                    return
            raise AssertionError(
                "PL2CacheCL: l1d_pl2_load_req called without rdy() (slot full)"
            )

        def _load_req_rdy():
            for x in s._pending_load_reqs:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                if x is None:
                    return True
            return False

        def _store_req_recv(req: L1DPL2StoreReq):
            for i in range(s._cfg_write_ports):
                if s._pending_store_reqs[i] is None:
                    s._pending_store_reqs[i] = req
                    return
            raise AssertionError(
                "PL2CacheCL: l1d_pl2_store_req called without rdy() (slot full)"
            )

        def _store_req_rdy():
            return any(x is None for x in s._pending_store_reqs)

        def _ctrl_cmd_recv(cmd: CacheCtrlCmd):
            assert cmd.op in (
                CboType.INVAL.value,
                CboType.CLEAN.value,
                CboType.FLUSH.value,
            ), "PL2CacheCL: cache_ctrl_cmd.op must be INVAL/CLEAN/FLUSH (§1.8)"
            if s._pending_ctrl_cmd is None:
                s._pending_ctrl_cmd = cmd
                return
            raise AssertionError(
                "PL2CacheCL: cache_ctrl_cmd called without rdy() (slot full)"
            )

        def _ctrl_cmd_rdy():
            return s._pending_ctrl_cmd is None

        def _mem_resp_recv(resp: PL2MemResp):
            if s._pending_mem_resp is None:
                s._pending_mem_resp = resp
                return
            raise AssertionError(
                "PL2CacheCL: pl2_mem_resp called without rdy() (slot full)"
            )

        def _mem_resp_rdy():
            return s._pending_mem_resp is None

        s.l1d_pl2_load_req = CalleeIfcCL(
            method=_load_req_recv, rdy=_load_req_rdy, Type=L1DPL2LoadReq
        )
        s.l1d_pl2_store_req = CalleeIfcCL(
            method=_store_req_recv, rdy=_store_req_rdy, Type=L1DPL2StoreReq
        )
        s.cache_ctrl_cmd = CalleeIfcCL(
            method=_ctrl_cmd_recv, rdy=_ctrl_cmd_rdy, Type=CacheCtrlCmd
        )
        s.pl2_mem_resp = CalleeIfcCL(
            method=_mem_resp_recv, rdy=_mem_resp_rdy, Type=PL2MemResp
        )

        s.l1d_pl2_load_resp = CallerIfcCL(Type=L1DPL2LoadResp)
        s.l1d_pl2_store_resp = CallerIfcCL(Type=L1DPL2StoreResp)
        s.pl2_refill_push = CallerIfcCL(Type=PL2RefillPush)
        s.pl2_mem_req = CallerIfcCL(Type=PL2MemReq)
        s.cache_ctrl_ack = CallerIfcCL(Type=CacheCtrlAck)

        # ---------------------------------------------------------------
        # MSHR allocation / same-class coalescing (spec §3.2, I5)
        # ---------------------------------------------------------------

        def _staged_waiters(slot):
            n = 0
            for (k, _w, _b) in s._next_mshr_coalesce:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                if k == slot:
                    n += 1
            return n

        def _attach_miss(line_addr, access_class, waiter):
            """Coalesce into an ALLOCATED/MEM_ISSUED same-class MSHR, or
            allocate a new entry.  Returns False to backpressure (waiter
            overflow / no free entry / late coalesce) — the request stays in
            its accept slot and retries (§3.2)."""
            for k in range(s._cfg_num_mshrs):
                m = s._state_mshr[k]
                if (
                    m.valid
                    and m.line_addr == line_addr
                    and m.access_class == access_class
                    and m.state in (ST_ALLOCATED, ST_MEM_ISSUED)
                ):
                    if m.num_waiters + _staged_waiters(k) >= s._cfg_max_waiters:
                        return False  # waiter overflow: backpressure
                    s._next_mshr_coalesce.append(  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                        (k, waiter, waiter.want_refill and not m.push_needed)
                    )
                    return True
            for (k, e) in s._next_mshr_new:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                if e.line_addr == line_addr and e.access_class == access_class:
                    if e.num_waiters >= s._cfg_max_waiters:
                        return False
                    if waiter.want_refill:
                        e.push_needed = True
                    e.waiters[e.num_waiters] = waiter
                    e.num_waiters += 1
                    return True
            # Same-class entry exists but cannot take the waiter: retry.
            for k in range(s._cfg_num_mshrs):
                m = s._state_mshr[k]
                if (
                    m.valid
                    and m.line_addr == line_addr
                    and m.access_class == access_class
                ):
                    return False
            # Allocate.  A cross-class second MSHR on the line is legal; its
            # memory request waits for the predecessor to retire (I5).
            slot = _free_mshr_slot()
            if slot < 0:
                return False
            index = _index_of(line_addr)
            victim = _plru_walk(s._state_repl_bits[index])
            entry = _make_mshr_entry()
            entry.valid = True
            entry.state = ST_ALLOCATED
            entry.line_addr = line_addr
            entry.index = index
            entry.tag = _tag_of(line_addr)
            entry.access_class = access_class
            entry.wb_pending = bool(
                s._state_valid[index][victim] and s._state_dirty[index][victim]
            )
            entry.push_needed = waiter.want_refill
            entry.num_waiters = 1
            entry.waiters[0] = waiter
            # R3 (2026-11-01, ZERO is a full-line overwrite): a size-64
            # cbo.zero allocates/updates the line as zeros (dirty) with NO
            # memory fetch — a full-line write needs no fetch-then-merge.
            # Skip the memory transaction entirely: the entry goes straight
            # to the install-retry state with zero fill data (the generic
            # arrival-order waiter merge then yields zeros + any later stores'
            # bytes).  Coalesces into an ALREADY-fetching MSHR stay on the
            # normal path (the merge-at-install is equivalent).
            if (
                waiter.cbo_type == CboType.ZERO.value
                and waiter.size == s._cfg_cache_line_width
            ):
                entry.fill_data = 0
                entry.state = ST_FILL_DONE
                entry.fill_done_cycle = s._state_cycle
            s._next_mshr_new.append((slot, entry))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            return True

        # ---------------------------------------------------------------
        # cbo reaction engine (spec §3.7 / P8 — dual trigger)
        # ---------------------------------------------------------------

        def _maint_react(op, line_addr, tok):
            """Idempotent local reaction table over `line_addr`.

            `tok` is the completion token template (TOK_ACK or TOK_STORE);
            its gate binds to the writeback entry when one is captured.
            Returns False (nothing staged) when a required writeback cannot
            be buffered — the trigger retries next cycle."""
            assert (
                line_addr & (s._cfg_cache_line_width - 1)
            ) == 0, "PL2CacheCL: maintenance line_addr must be 64B-aligned (§1.8)"
            index = _index_of(line_addr)
            way = _lookup(line_addr)
            is_inval = op == CboType.INVAL.value
            is_flush = op == CboType.FLUSH.value
            is_clean = op == CboType.CLEAN.value

            # Same-tick staged store merges of this line (processed earlier
            # in this tick) extend the captured content and set dirty
            # (judgment call 6).
            merged = 0
            dirty_now = False
            if way >= 0:
                merged = s._state_data[index][way]
                dirty_now = s._state_dirty[index][way]
                for (mi, mw, mmask, mval) in s._next_merge:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    if mi == index and mw == way:
                        merged = (merged & ~mmask) | mval
                        dirty_now = True

            need_wb = dirty_now and (is_clean or is_flush)
            wb_slot = -1
            if need_wb:
                wb_slot = _free_wb_slot(())
                if wb_slot < 0:
                    return False  # writeback buffer full: retry next cycle

            # P8: INVAL/FLUSH suppress queued refill pushes for the line.
            if is_inval or is_flush:
                s._next_push_suppress.append((line_addr, s._state_cycle))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                if way >= 0:
                    s._next_arr_valid_clear.append((index, way))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            if need_wb:
                s._next_wb_cbo.append(  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                    (
                        wb_slot,
                        _WbEntry(
                            valid=True,
                            line_addr=line_addr,
                            line_data=merged,
                            mem_id=0,
                            issued=False,
                        ),
                    )
                )
                s._next_arr_dirty_clear.append((index, way))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                tok.gate_wb = wb_slot
            _stage_token(tok)
            return True

        # ---------------------------------------------------------------
        # Layer 2: up_once_intake — decode, classify, MSHR CAM, cbo
        # ---------------------------------------------------------------

        @update_once
        def up_once_intake():
            s._next_mshr_new = []
            s._next_mshr_coalesce = []
            s._next_merge = []
            s._next_arr_valid_clear = []
            s._next_arr_dirty_clear = []
            s._next_plru_touch_intake = []
            s._next_push_upsert_intake = []
            s._next_push_suppress = []
            s._next_tok_new = []
            s._next_nc_new = []
            s._next_wb_cbo = []

            # ---- store-channel requests (single slot) ------------------
            for i in range(s._cfg_write_ports):
                req = s._pending_store_reqs[i]
                if req is None:
                    continue
                paddr = req.phys_addr
                assert _size_ok(paddr, req.size) or _is_zero_block(req), (
                    "PL2CacheCL: store size must be 1-8 bytes and "
                    "line-contained (§7.1, R1 2026-11-01), or a cbo.zero "
                    "block op (§3.5)"
                )
                assert req.memory_type in (
                    MemoryType.CACHEABLE.value,
                    MemoryType.NC.value,
                    MemoryType.IO.value,
                ), "PL2CacheCL: bad memory_type"
                cbo = req.cbo_type
                # cbo.zero block form (§3.5 amended): the op zeroes the
                # CacheBlkSize block CONTAINING phys_addr.  Normalize to
                # (block base, size, 0) once here so every merge below (hit
                # merge / refill-merged push / NC one-shot / MSHR waiter)
                # applies the block semantics generically.
                size = req.size
                data = req.data
                if _is_zero_block(req):
                    paddr = _line_addr_of(paddr)
                    data = 0

                # (1) maintenance ops (§3.5 step 1 / §3.7 dual trigger)
                if cbo in (
                    CboType.INVAL.value,
                    CboType.CLEAN.value,
                    CboType.FLUSH.value,
                ):
                    if req.memory_type != MemoryType.CACHEABLE.value:
                        # maintenance on NC/IO is a no-op (§1.3/§3.7)
                        _stage_token(
                            _RespToken(
                                kind=TOK_STORE,
                                idx=req.idx,
                                is_frag1=req.is_frag1,
                                ready_cycle=s._state_cycle,
                            )
                        )
                        s._pending_store_reqs[i] = None
                        continue
                    tok = _RespToken(
                        kind=TOK_STORE,
                        idx=req.idx,
                        is_frag1=req.is_frag1,
                        ready_cycle=s._state_cycle,
                    )
                    if _maint_react(cbo, _line_addr_of(paddr), tok):
                        s._pending_store_reqs[i] = None
                    continue

                # (2) NC/IO one-shot (§3.8, I4)
                if req.memory_type != MemoryType.CACHEABLE.value:
                    assert not req.want_refill, (
                        "I4: want_refill must be False for NC/IO (§3.8 step 1)"
                    )
                    slot = _free_nc_slot()
                    if slot < 0:
                        continue  # backpressure: retry
                    s._next_nc_new.append(  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                        (
                            slot,
                            _NcSlot(
                                valid=True,
                                idx=req.idx,
                                is_frag1=req.is_frag1,
                                cflow_hint=0,
                                is_load=False,
                                phys_addr=paddr,
                                size=size,
                                data=data,
                                memory_type=req.memory_type,
                            ),
                        )
                    )
                    s._pending_store_reqs[i] = None
                    continue

                # (3) cacheable store (NONE/ZERO): hit merge / miss (§3.5)
                line_addr = _line_addr_of(paddr)
                index = _index_of(line_addr)
                off = _byte_off_of(paddr)
                way = _lookup(line_addr)
                if way >= 0:
                    mask = _byte_mask(size) << (off * 8)
                    value = (data & _byte_mask(size)) << (off * 8)
                    s._next_merge.append((index, way, mask, value))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                    s._next_plru_touch_intake.append((index, way))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                    tok = _RespToken(
                        kind=TOK_STORE,
                        idx=req.idx,
                        is_frag1=req.is_frag1,
                        ready_cycle=s._state_cycle + s._cfg_l2_hit_lat,
                    )
                    if req.want_refill:
                        # post-merge refresh push (I3): content includes
                        # this store's bytes; gate the response on accept.
                        merged = _merge_bytes(
                            s._state_data[index][way], off, size, data
                        )
                        _stage_push_upsert(
                            s._next_push_upsert_intake, line_addr, merged
                        )
                        tok.gate_line = line_addr
                        tok.gate_cycle = s._state_cycle
                    _stage_token(tok)
                    s._pending_store_reqs[i] = None
                    continue

                # miss: allocate-and-merge (P3) via STORE-class MSHR (§3.2)
                waiter = _Waiter(
                    idx=req.idx,
                    is_frag1=req.is_frag1,
                    cflow_hint=0,
                    want_refill=req.want_refill,
                    memory_type=req.memory_type,
                    is_load=False,
                    phys_addr=paddr,
                    size=size,
                    data=data,
                    cbo_type=cbo,
                    accept_cycle=s._state_cycle,
                )
                if _attach_miss(line_addr, CLS_STORE, waiter):
                    s._pending_store_reqs[i] = None

            # ---- load-channel requests (read_ports slots) --------------
            for i in range(s._cfg_read_ports):
                req = s._pending_load_reqs[i]
                if req is None:
                    continue
                paddr = req.phys_addr
                assert _size_ok(paddr, req.size), (
                    "PL2CacheCL: load size must be 1-8 bytes and "
                    "line-contained (§7.1, R1 2026-11-01)"
                )
                assert req.memory_type in (
                    MemoryType.CACHEABLE.value,
                    MemoryType.NC.value,
                    MemoryType.IO.value,
                ), "PL2CacheCL: bad memory_type"

                if req.memory_type != MemoryType.CACHEABLE.value:
                    assert not req.want_refill, (
                        "I4: want_refill must be False for NC/IO (§3.8 step 1)"
                    )
                    slot = _free_nc_slot()
                    if slot < 0:
                        continue
                    s._next_nc_new.append(  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                        (
                            slot,
                            _NcSlot(
                                valid=True,
                                idx=req.idx,
                                is_frag1=req.is_frag1,
                                cflow_hint=req.cflow_hint,
                                is_load=True,
                                phys_addr=paddr,
                                size=req.size,
                                data=0,
                                memory_type=req.memory_type,
                            ),
                        )
                    )
                    s._pending_load_reqs[i] = None
                    continue

                line_addr = _line_addr_of(paddr)
                index = _index_of(line_addr)
                off = _byte_off_of(paddr)
                way = _lookup(line_addr)
                if way >= 0:
                    data = _extract_bytes(
                        s._state_data[index][way], off, req.size
                    )
                    _stage_token(
                        _RespToken(
                            kind=TOK_LOAD,
                            idx=req.idx,
                            is_frag1=req.is_frag1,
                            cflow_hint=req.cflow_hint,
                            data=data,
                            ready_cycle=s._state_cycle + s._cfg_l2_hit_lat,
                        )
                    )
                    s._next_plru_touch_intake.append((index, way))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                    if req.want_refill:
                        # L1D missed but PL2 hit: refresh push, ungated (§3.1)
                        _stage_push_upsert(
                            s._next_push_upsert_intake,
                            line_addr,
                            s._state_data[index][way],
                        )
                    s._pending_load_reqs[i] = None
                    continue

                waiter = _Waiter(
                    idx=req.idx,
                    is_frag1=req.is_frag1,
                    cflow_hint=req.cflow_hint,
                    want_refill=req.want_refill,
                    memory_type=req.memory_type,
                    is_load=True,
                    phys_addr=paddr,
                    size=req.size,
                    accept_cycle=s._state_cycle,
                )
                if _attach_miss(line_addr, CLS_LOAD, waiter):
                    s._pending_load_reqs[i] = None

            # ---- control-plane commands (§1.8 / §3.7 dual trigger) -----
            cmd = s._pending_ctrl_cmd
            if cmd is not None:
                tok = _RespToken(
                    kind=TOK_ACK,
                    data=cmd.tag,
                    ready_cycle=s._state_cycle,
                )
                if _maint_react(cmd.op, cmd.line_addr, tok):
                    s._pending_ctrl_cmd = None

        # ---------------------------------------------------------------
        # Layer 3: up_once_fill — mem resp intake, install, victim WB
        # ---------------------------------------------------------------

        def _resolve_fill(k, m, resp):
            """Fill arrival + install attempt for MSHR `k` (spec §3.3).

            `resp` is the PL2MemResp on arrival, None on a FILL_DONE
            install retry.  Returns True when an install was staged this
            tick (one install per cycle, §2.1 port budget)."""
            is_arrival = resp is not None
            error = is_arrival and resp.error
            fill_data = m.fill_data
            if is_arrival:
                fill_data = 0 if error else resp.data
                if error:
                    # §3.9: fault all waiters, skip install, no push.
                    s._next_mshr_fault.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                    return False

            # Victim selection + install decision (§3.3 steps 3-4).
            index = m.index
            # R3 (2026-11-01, merges-win-over-fill): a fill arriving for a line
            # the arrays ALREADY hold must not clobber the fresher content —
            # the fill is the memory snapshot taken at issue time, older than
            # every merge already applied (a ZERO full-line overwrite
            # supersedes it entirely).  Refresh the existing way instead of
            # allocating a victim; no dirty victim can be displaced.
            existing = _lookup(m.line_addr)
            if existing >= 0:
                victim = existing
            else:
                victim = _plru_walk(s._state_repl_bits[index])
            # Judgment call 7: defer if a same-tick staged merge/clear
            # targets the victim way (§4.4(5): nothing may be lost).
            conflict = False
            for (mi, mw, _mask, _val) in s._next_merge:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                if mi == index and mw == victim:
                    conflict = True
            for lst in (s._next_arr_valid_clear, s._next_arr_dirty_clear):  # cl_check: allow=R23  (bounded parallel scan, see module header)
                for (mi, mw) in lst:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    if mi == index and mw == victim:
                        conflict = True
            victim_dirty = (
                existing < 0
                and s._state_valid[index][victim]
                and s._state_dirty[index][victim]
            )
            wb_slot = -1
            if victim_dirty:
                wb_slot = _free_wb_slot(())
            if conflict or (victim_dirty and wb_slot < 0):
                # Hold in FILL_DONE (fill_data latched), retry next tick.
                s._next_mshr_fillset.append(  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                    (k, fill_data, ST_FILL_DONE, is_arrival)
                )
                return False

            # Capture dirty victim BEFORE the install overwrites the way (I6).
            if victim_dirty:
                s._next_wb_fill.append(  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                    (
                        wb_slot,
                        _WbEntry(
                            valid=True,
                            line_addr=_line_of_way(index, victim),
                            line_data=s._state_data[index][victim],
                            mem_id=0,
                            issued=False,
                        ),
                    )
                )

            # Install + merge all STORE-class waiters in arrival order (I3):
            # committed waiters first, then this tick's staged coalesces.
            # R3 (2026-11-01): the install base is the FRESH line view —
            # committed/pending merges (incl. ZERO) win over the fill data.
            merged = _fresh_line(m.line_addr, fill_data)
            if m.access_class == CLS_STORE:
                for wi in range(s._cfg_max_waiters):
                    if wi >= m.num_waiters:
                        break
                    w = m.waiters[wi]
                    merged = _merge_bytes(
                        merged, _byte_off_of(w.phys_addr), w.size, w.data
                    )
                for (ck, cw, _cb) in s._next_mshr_coalesce:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    if ck == k and not cw.is_load:
                        merged = _merge_bytes(
                            merged,
                            _byte_off_of(cw.phys_addr),
                            cw.size,
                            cw.data,
                        )
            install_dirty = m.access_class == CLS_STORE
            if existing >= 0:
                install_dirty = install_dirty or s._state_dirty[index][victim]
            s._next_arr_install.append(  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                (index, victim, m.tag, merged, install_dirty)
            )
            if m.push_needed:
                _stage_push_upsert(s._next_push_upsert_fill, m.line_addr, merged)
                s._next_mshr_pushenq.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            s._next_mshr_fillset.append((k, fill_data, ST_PUSH_PENDING, is_arrival))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            return True

        @update_once
        def up_once_fill():
            s._next_mshr_fillset = []
            s._next_mshr_fault = []
            s._next_mshr_pushenq = []
            s._next_arr_install = []
            s._next_wb_fill = []
            s._next_wb_free = []
            s._next_push_upsert_fill = []
            s._next_nc_done = []
            s._next_wb_err = False

            did_install = False

            # ---- consume the buffered memory response (§1.7) -----------
            resp = s._pending_mem_resp
            if resp is not None:
                matched = False
                for k in range(s._cfg_num_mshrs):
                    m = s._state_mshr[k]
                    if (
                        m.valid
                        and m.state == ST_MEM_ISSUED
                        and m.mem_id == resp.id
                    ):
                        matched = True
                        did_install = _resolve_fill(k, m, resp)
                        break
                if not matched:
                    for k in range(s._cfg_num_wb_entries):
                        wbe = s._state_wb_buf[k]
                        if wbe.valid and wbe.issued and wbe.mem_id == resp.id:
                            matched = True
                            if resp.error:
                                # §3.9: sticky debug flag, flow continues.
                                s._next_wb_err = True
                            s._next_wb_free.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                            break
                if not matched:
                    for k in range(s._cfg_num_nc_slots):
                        nc = s._state_nc_slot[k]
                        if nc.valid and nc.issued and nc.mem_id == resp.id:
                            matched = True
                            s._next_nc_done.append(  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                                (k, resp.data, bool(resp.error))
                            )
                            break
                assert matched, (
                    f"PL2CacheCL: unmatched pl2_mem_resp id {resp.id} "
                    "(§1.7 hard error)"
                )
                s._pending_mem_resp = None

            # ---- retry installs held in FILL_DONE (one per tick) -------
            if not did_install:
                for k in range(s._cfg_num_mshrs):
                    m = s._state_mshr[k]
                    if m.valid and m.state == ST_FILL_DONE:
                        _resolve_fill(k, m, None)
                        break

        # ---------------------------------------------------------------
        # Layer 4a: up_once_memport — arbitration (spec §3.10)
        # ---------------------------------------------------------------

        @update_once
        def up_once_memport():
            s._next_wb_issue = []
            s._next_mshr_issue = []
            s._next_nc_issue = []
            s._next_mem_id_alloc = s._state_mem_id_alloc
            s._next_rr_ptr = s._state_rr_ptr

            # Candidate scans (bounded, small N).
            wb_cands = []
            for k in range(s._cfg_num_wb_entries):
                wbe = s._state_wb_buf[k]
                if not wbe.valid or wbe.issued:
                    continue
                # I6: a WB for L is not issued after a FILL for L was issued.
                if any(
                    s._state_mshr[j].valid
                    and s._state_mshr[j].line_addr == wbe.line_addr
                    and s._state_mshr[j].state == ST_MEM_ISSUED
                    for j in range(s._cfg_num_mshrs)
                ):
                    continue
                wb_cands.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)

            fill_cands = []
            for k in range(s._cfg_num_mshrs):
                m = s._state_mshr[k]
                if not m.valid or m.state != ST_ALLOCATED:
                    continue
                # I5: one outstanding transaction per line; a second MSHR
                # for a tracked line waits for the predecessor to retire.
                if len(_mshr_same_line(m.line_addr)) > 1:
                    continue
                # I6: writeback-before-refill per line.
                if _wb_same_line(m.line_addr):
                    continue
                fill_cands.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)

            nc_cands = []
            for k in range(s._cfg_num_nc_slots):
                nc = s._state_nc_slot[k]
                if nc.valid and not nc.issued:
                    nc_cands.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)

            wb_occ = sum(
                1 for k in range(s._cfg_num_wb_entries) if s._state_wb_buf[k].valid
            )

            # Class choice: WB credit priority, else round-robin (§3.10).
            chosen = -1  # 0=WB 1=FILL 2=NCIO
            if wb_cands and wb_occ >= s._cfg_wb_prio_threshold:
                chosen = 0
            else:
                for step in range(3):
                    cls = (s._state_rr_ptr + step) % 3
                    if cls == 0 and wb_cands:
                        chosen = 0
                    elif cls == 1 and fill_cands:
                        chosen = 1
                    elif cls == 2 and nc_cands:
                        chosen = 2
                    if chosen >= 0:
                        break
            if chosen < 0:
                return
            if not s.pl2_mem_req.rdy():
                return

            mem_id = s._state_mem_id_alloc
            s._next_mem_id_alloc = (mem_id + 1) & (
                (1 << s._cfg_mem_id_width) - 1
            )
            s._next_rr_ptr = (chosen + 1) % 3

            if chosen == 0:
                wbe = s._state_wb_buf[wb_cands[0]]
                s.pl2_mem_req(
                    PL2MemReq(
                        paddr=wbe.line_addr,
                        size=s._cfg_cache_line_width,
                        is_write=True,
                        data=wbe.line_data,
                        id=mem_id,
                        memory_type=MemoryType.CACHEABLE.value,
                    )
                )
                s._next_wb_issue.append((wb_cands[0], mem_id))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            elif chosen == 1:
                m = s._state_mshr[fill_cands[0]]
                s.pl2_mem_req(
                    PL2MemReq(
                        paddr=m.line_addr,
                        size=s._cfg_cache_line_width,
                        is_write=False,
                        data=0,
                        id=mem_id,
                        memory_type=MemoryType.CACHEABLE.value,
                    )
                )
                s._next_mshr_issue.append((fill_cands[0], mem_id))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            else:
                nc = s._state_nc_slot[nc_cands[0]]
                s.pl2_mem_req(
                    PL2MemReq(
                        paddr=nc.phys_addr,
                        size=nc.size,
                        is_write=not nc.is_load,
                        data=0 if nc.is_load else nc.data,
                        id=mem_id,
                        memory_type=nc.memory_type,
                    )
                )
                s._next_nc_issue.append((nc_cands[0], mem_id))  # cl_check: allow=R24  (bounded per-tick staging, see module header)

        # ---------------------------------------------------------------
        # Layer 4b: up_once_push — refill-push send (spec §3.6)
        # ---------------------------------------------------------------

        @update_once
        def up_once_push():
            s._next_push_send = []
            s._next_push_accept = None

            # Suppressed-this-tick entries must not be sent (P8).
            suppress_lines = set()
            for (eline, _ecyc) in s._next_push_suppress:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                suppress_lines.add(eline)

            best = -1
            best_cycle = 0
            for k in range(s._cfg_push_queue_depth):
                e = s._state_push_q[k]
                if not e.valid or e.suppress or e.line_addr in suppress_lines:
                    continue
                if best < 0 or e.enq_cycle < best_cycle:
                    best = k
                    best_cycle = e.enq_cycle
            if best < 0:
                return
            e = s._state_push_q[best]
            if not s.pl2_refill_push.rdy():
                return  # backpressure: queue holds (§5.8)
            # R3 (2026-11-01): the pushed content reflects the store-merge
            # state at SEND time (merges, incl. ZERO, win over fill data).
            s.pl2_refill_push(
                PL2RefillPush(
                    line_addr=e.line_addr,
                    line_data=_fresh_line(e.line_addr, e.line_data),
                )
            )
            s._next_push_send.append(best)  # cl_check: allow=R24  (bounded per-tick staging, see module header)
            s._next_push_accept = (e.line_addr, s._state_cycle)

        # ---------------------------------------------------------------
        # Layer 4c: up_once_resp — response emission (spec §3.4/§4.2)
        # ---------------------------------------------------------------

        def _tok_ready(t):
            if s._state_cycle < t.ready_cycle:
                return False
            if t.gate_wb >= 0:
                if t.gate_ok:
                    return True
                for (slot, _mid) in s._next_wb_issue:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    if slot == t.gate_wb:
                        return True
                return False
            if t.gate_line >= 0:
                return t.gate_ok or _push_event_match(
                    t.gate_line, t.gate_cycle
                )
            return True

        @update_once
        def up_once_resp():
            s._next_tok_free = []
            s._next_waiter_issued = []
            s._next_mshr_free = []
            s._next_nc_free = []

            load_budget = s._cfg_read_ports
            store_budget = s._cfg_write_ports
            ack_budget = 1

            # (1) response tokens: hit responses + maintenance completions
            for k in range(s._cfg_resp_slots):
                t = s._state_resp_tok[k]
                if not t.valid or not _tok_ready(t):
                    continue
                if t.kind == TOK_ACK:
                    if ack_budget == 0 or not s.cache_ctrl_ack.rdy():
                        continue
                    s.cache_ctrl_ack(CacheCtrlAck(tag=t.data))
                    ack_budget -= 1
                elif t.kind == TOK_LOAD:
                    if load_budget == 0 or not s.l1d_pl2_load_resp.rdy():
                        continue
                    s.l1d_pl2_load_resp(
                        L1DPL2LoadResp(
                            idx=t.idx,
                            is_frag1=t.is_frag1,
                            data=t.data,
                            fault=t.fault,
                            cflow_hint=t.cflow_hint,
                        )
                    )
                    load_budget -= 1
                else:
                    if store_budget == 0 or not s.l1d_pl2_store_resp.rdy():
                        continue
                    s.l1d_pl2_store_resp(
                        L1DPL2StoreResp(
                            idx=t.idx, is_frag1=t.is_frag1, fault=t.fault
                        )
                    )
                    store_budget -= 1
                s._next_tok_free.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)

            # (2) NC/IO single responses (I4: exactly one per request)
            for k in range(s._cfg_num_nc_slots):
                nc = s._state_nc_slot[k]
                if not (nc.valid and nc.done):
                    continue
                fault = 1 if nc.resp_error else 0
                if nc.is_load:
                    if load_budget == 0 or not s.l1d_pl2_load_resp.rdy():
                        continue
                    data = 0 if nc.resp_error else (
                        nc.resp_data & _byte_mask(nc.size)
                    )
                    s.l1d_pl2_load_resp(
                        L1DPL2LoadResp(
                            idx=nc.idx,
                            is_frag1=nc.is_frag1,
                            data=data,
                            fault=fault,
                            cflow_hint=nc.cflow_hint,
                        )
                    )
                    load_budget -= 1
                else:
                    if store_budget == 0 or not s.l1d_pl2_store_resp.rdy():
                        continue
                    s.l1d_pl2_store_resp(
                        L1DPL2StoreResp(
                            idx=nc.idx, is_frag1=nc.is_frag1, fault=fault
                        )
                    )
                    store_budget -= 1
                s._next_nc_free.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)

            # (3) MSHR waiter responses (FIFO within an entry, §11.2)
            local_issued = set()
            for k in range(s._cfg_num_mshrs):
                m = s._state_mshr[k]
                if not m.valid or m.state < ST_FILL_DONE:
                    continue
                for wi in range(s._cfg_max_waiters):
                    if wi >= m.num_waiters:
                        break
                    w = m.waiters[wi]
                    if w.resp_issued or (k, wi) in local_issued:
                        continue
                    ready = max(
                        w.accept_cycle + s._cfg_l2_hit_lat,
                        m.fill_done_cycle + 1,
                    )
                    if s._state_cycle < ready:
                        continue
                    # Store completions wait for push ACCEPT (P3); load
                    # responses are NOT gated on push (§3.4).
                    if (not w.is_load) and w.want_refill and not (
                        m.push_done
                        or _push_event_match(m.line_addr, m.push_enq_cycle)
                    ):
                        continue
                    fault = m.fault
                    if w.is_load:
                        if load_budget == 0 or not s.l1d_pl2_load_resp.rdy():
                            continue
                        # R3 (2026-11-01): answer the FRESH line content —
                        # committed/pending store merges (incl. ZERO) win over
                        # the in-flight fill data (a coalesced load that fills
                        # from stale memory must answer post-merge bytes).
                        data = 0 if fault else _extract_bytes(
                            _fresh_line(m.line_addr, m.fill_data),
                            _byte_off_of(w.phys_addr),
                            w.size,
                        )
                        s.l1d_pl2_load_resp(
                            L1DPL2LoadResp(
                                idx=w.idx,
                                is_frag1=w.is_frag1,
                                data=data,
                                fault=fault,
                                cflow_hint=w.cflow_hint,
                            )
                        )
                        load_budget -= 1
                    else:
                        if store_budget == 0 or not s.l1d_pl2_store_resp.rdy():
                            continue
                        s.l1d_pl2_store_resp(
                            L1DPL2StoreResp(
                                idx=w.idx, is_frag1=w.is_frag1, fault=fault
                            )
                        )
                        store_budget -= 1
                    s._next_waiter_issued.append((k, wi))  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                    local_issued.add((k, wi))

            # (4) MSHR retirement (all resp_issued and push done)
            for k in range(s._cfg_num_mshrs):
                m = s._state_mshr[k]
                if not m.valid:
                    continue
                all_issued = True
                for wi in range(s._cfg_max_waiters):
                    if wi >= m.num_waiters:
                        break
                    if not (m.waiters[wi].resp_issued or (k, wi) in local_issued):
                        all_issued = False
                        break
                push_ok = (
                    not m.push_needed
                    or m.push_done
                    or _push_event_match(m.line_addr, m.push_enq_cycle)
                )
                if all_issued and push_ok:
                    s._next_mshr_free.append(k)  # cl_check: allow=R24  (bounded per-tick staging, see module header)

        # ---------------------------------------------------------------
        # Layer 5: up_ff_commit — the sole state mutator (R14/R16/R18)
        # ---------------------------------------------------------------

        @update_ff
        def up_ff_commit():
            if s.reset:
                s._state_valid = _make_set_array(False)
                s._state_tag = _make_set_array(0)
                s._state_data = _make_set_array(0)
                s._state_dirty = _make_set_array(False)
                s._state_repl_bits = [0] * s._cfg_num_sets
                s._state_mshr = _make_mshrs()
                s._state_wb_buf = _make_wb_buf()
                s._state_nc_slot = _make_nc_slots()
                s._state_push_q = _make_push_q()
                s._state_resp_tok = _make_resp_toks()
                s._state_mem_id_alloc = 0
                s._state_rr_ptr = 0
                s._state_wb_err_sticky = False
                s._state_cycle = 0
                s._pending_load_reqs = _make_pending(s._cfg_read_ports)
                s._pending_store_reqs = _make_pending(s._cfg_write_ports)
                s._pending_ctrl_cmd = None
                s._pending_mem_resp = None
                s._next_mshr_new = []
                s._next_mshr_coalesce = []
                s._next_merge = []
                s._next_arr_valid_clear = []
                s._next_arr_dirty_clear = []
                s._next_plru_touch_intake = []
                s._next_push_upsert_intake = []
                s._next_push_suppress = []
                s._next_tok_new = []
                s._next_nc_new = []
                s._next_wb_cbo = []
                s._next_mshr_fillset = []
                s._next_mshr_fault = []
                s._next_mshr_pushenq = []
                s._next_arr_install = []
                s._next_wb_fill = []
                s._next_wb_free = []
                s._next_push_upsert_fill = []
                s._next_nc_done = []
                s._next_wb_err = False
                s._next_wb_issue = []
                s._next_mshr_issue = []
                s._next_nc_issue = []
                s._next_mem_id_alloc = 0
                s._next_rr_ptr = 0
                s._next_push_send = []
                s._next_push_accept = None
                s._next_tok_free = []
                s._next_waiter_issued = []
                s._next_mshr_free = []
                s._next_nc_free = []
            else:
                # ---- cursors / flags ----------------------------------
                s._state_mem_id_alloc = s._next_mem_id_alloc
                s._state_rr_ptr = s._next_rr_ptr
                if s._next_wb_err:
                    s._state_wb_err_sticky = True

                # ---- array writes (§4.4(5): install commits first) ----
                for (index, way, tag, data, dirty) in s._next_arr_install:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_valid[index][way] = True
                    s._state_tag[index][way] = tag
                    s._state_data[index][way] = data
                    s._state_dirty[index][way] = dirty
                    s._state_repl_bits[index] = _plru_touch_bits(
                        s._state_repl_bits[index], way
                    )
                for (index, way, mask, value) in s._next_merge:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_data[index][way] = (
                        s._state_data[index][way] & ~mask
                    ) | value
                    s._state_dirty[index][way] = True
                for (index, way) in s._next_plru_touch_intake:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_repl_bits[index] = _plru_touch_bits(
                        s._state_repl_bits[index], way
                    )
                for (index, way) in s._next_arr_dirty_clear:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_dirty[index][way] = False
                for (index, way) in s._next_arr_valid_clear:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_valid[index][way] = False

                # ---- MSHR table ---------------------------------------
                for (slot, entry) in s._next_mshr_new:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_mshr[slot] = entry
                for (slot, fill_data, to_state, is_arrival) in s._next_mshr_fillset:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    m = s._state_mshr[slot]
                    m.fill_data = fill_data
                    m.state = to_state
                    if is_arrival:
                        m.fill_done_cycle = s._state_cycle
                for slot in s._next_mshr_fault:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    m = s._state_mshr[slot]
                    m.fault = 1
                    m.push_needed = False
                    m.push_done = True
                    m.state = ST_PUSH_PENDING
                    m.fill_done_cycle = s._state_cycle
                for (slot, mem_id) in s._next_mshr_issue:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    m = s._state_mshr[slot]
                    m.state = ST_MEM_ISSUED
                    m.mem_id = mem_id
                for slot in s._next_mshr_pushenq:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_mshr[slot].push_enq_cycle = s._state_cycle
                for (slot, waiter, push_bump) in s._next_mshr_coalesce:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    m = s._state_mshr[slot]
                    if push_bump:
                        m.push_needed = True
                    m.waiters[m.num_waiters] = waiter
                    m.num_waiters += 1
                for (slot, wi) in s._next_waiter_issued:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_mshr[slot].waiters[wi].resp_issued = True
                # push-gate events (accept / P8 suppression release)
                gate_events = []
                if s._next_push_accept is not None:
                    gate_events.append(s._next_push_accept)  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                gate_events.extend(s._next_push_suppress)  # cl_check: allow=R24  (bounded per-tick staging, see module header)
                for (eline, ecyc) in gate_events:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    for k in range(s._cfg_num_mshrs):
                        m = s._state_mshr[k]
                        if (
                            m.valid
                            and m.line_addr == eline
                            and m.push_needed
                            and m.push_enq_cycle < ecyc
                        ):
                            m.push_done = True
                for slot in s._next_mshr_free:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_mshr[slot] = _make_mshr_entry()

                # ---- writeback buffer ---------------------------------
                for slot in s._next_wb_free:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_wb_buf[slot] = _make_wb_entry()
                for (slot, wbe) in s._next_wb_fill:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_wb_buf[slot] = wbe
                for (slot, wbe) in s._next_wb_cbo:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_wb_buf[slot] = wbe
                for (slot, mem_id) in s._next_wb_issue:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    wbe = s._state_wb_buf[slot]
                    wbe.issued = True
                    wbe.mem_id = mem_id

                # ---- NC slots ------------------------------------------
                for (slot, nc) in s._next_nc_new:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_nc_slot[slot] = nc
                for (slot, mem_id) in s._next_nc_issue:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    nc = s._state_nc_slot[slot]
                    nc.issued = True
                    nc.mem_id = mem_id
                for (slot, rdata, rerr) in s._next_nc_done:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    nc = s._state_nc_slot[slot]
                    nc.done = True
                    nc.resp_data = rdata
                    nc.resp_error = rerr
                for slot in s._next_nc_free:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_nc_slot[slot] = _make_nc_slot()

                # ---- push queue (frees first, then upserts) -----------
                for slot in s._next_push_send:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_push_q[slot] = _make_push_entry()
                for k in range(s._cfg_push_queue_depth):
                    e = s._state_push_q[k]
                    if e.valid:
                        for (eline, _ecyc) in s._next_push_suppress:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                            if eline == e.line_addr:
                                e.suppress = True
                                s._state_push_q[k] = _make_push_entry()  # dropped (P8)
                for (line_addr, line_data, cyc) in (  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._next_push_upsert_fill + s._next_push_upsert_intake
                ):
                    hit = -1
                    for k in range(s._cfg_push_queue_depth):
                        e = s._state_push_q[k]
                        if e.valid and e.line_addr == line_addr:
                            hit = k
                            break
                    if hit >= 0:
                        e = s._state_push_q[hit]
                        e.line_data = line_data
                        e.upd_cycle = cyc
                    else:
                        for k in range(s._cfg_push_queue_depth):
                            if not s._state_push_q[k].valid:
                                e = _make_push_entry()
                                e.valid = True
                                e.line_addr = line_addr
                                e.line_data = line_data
                                e.enq_cycle = cyc
                                e.upd_cycle = cyc
                                s._state_push_q[k] = e
                                break

                # ---- response tokens ----------------------------------
                for (slot, tok) in s._next_tok_new:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_resp_tok[slot] = tok
                for (eline, ecyc) in gate_events:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    for k in range(s._cfg_resp_slots):
                        t = s._state_resp_tok[k]
                        if (
                            t.valid
                            and t.gate_line == eline
                            and t.gate_cycle < ecyc
                        ):
                            t.gate_ok = True
                for (slot, _mid) in s._next_wb_issue:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    for k in range(s._cfg_resp_slots):
                        t = s._state_resp_tok[k]
                        if t.valid and t.gate_wb == slot:
                            t.gate_ok = True
                for slot in s._next_tok_free:  # cl_check: allow=R23  (bounded parallel scan, see module header)
                    s._state_resp_tok[slot] = _make_resp_token()

                # ---- cycle counter ------------------------------------
                s._state_cycle = s._state_cycle + 1

        # ---------------------------------------------------------------
        # Scheduling constraints (same-cycle data flow only)
        # ---------------------------------------------------------------
        s.add_constraints(
            M(s.l1d_pl2_load_req) < U(up_once_intake),
            M(s.l1d_pl2_store_req) < U(up_once_intake),
            M(s.cache_ctrl_cmd) < U(up_once_intake),
            M(s.pl2_mem_resp) < U(up_once_fill),
            U(up_once_intake) < U(up_once_fill),
            U(up_once_fill) < U(up_once_memport),
            U(up_once_memport) < U(up_once_push),
            U(up_once_push) < U(up_once_resp),
        )

        # Expose blocks so test harnesses can add scheduling constraints.
        s.up_once_intake = up_once_intake
        s.up_once_fill = up_once_fill
        s.up_once_memport = up_once_memport
        s.up_once_push = up_once_push
        s.up_once_resp = up_once_resp

    # ==================================================================
    # TB observation API (spec §1.12) — a CL method call, NOT a port.
    # ==================================================================

    def peek_line(s, line_addr: int) -> Optional[int]:
        """Return the freshest 512-bit line content this block will commit
        for `line_addr` (byte *i* at bits [8i+7:8i]), or None if the block
        does not currently know the line (spec §1.12).

        Read-only: no PLRU touch, no state change.  Base: a valid array
        line (including a staged fill install — the freshest version the
        block will commit).  Overlaid: pending/unmerged store merges the
        block has accepted (staged intake merges, store requests buffered
        in the intake slots, STORE-class MSHR waiters) — i.e. what the
        line will be at rest.  The TB checks L1D BEFORE PL2 (§0 note);
        at rest the two peeks agree.
        """
        la = line_addr & ~(s._cfg_cache_line_width - 1)
        index = (la >> s._cfg_block_offset_width) & (
            (1 << s._cfg_index_width) - 1
        )
        tag = la >> (s._cfg_block_offset_width + s._cfg_index_width)
        line = None
        way = -1
        # Staged fill install supersedes the arrays (freshest commit).
        for (i, w, t, data, _dirty) in s._next_arr_install:  # cl_check: allow=R23  (bounded parallel scan, see module header)
            if i == index and t == tag:
                line = data
                way = w
                break
        if line is None:
            # Parallel scan: OK for small N (Assoc-way CAM tag compare)
            for w in range(s._cfg_assoc):
                if (
                    s._state_valid[index][w]
                    and s._state_tag[index][w] == tag
                ):
                    line = s._state_data[index][w]
                    way = w
                    break
        if line is None:
            return None
        # (a) staged intake hit merges (accepted, unmerged).
        for (i, w, mask, value) in s._next_merge:  # cl_check: allow=R23  (bounded parallel scan, see module header)
            if i == index and w == way:
                line = (line & ~mask) | value
        # (b) store requests accepted into the intake slots, unprocessed.
        for k in range(s._cfg_write_ports):
            req = s._pending_store_reqs[k]
            if req is None:
                continue
            if req.cbo_type not in (
                CboType.NONE.value,
                CboType.ZERO.value,
            ):
                continue
            if req.memory_type != MemoryType.CACHEABLE.value:
                continue
            if (req.phys_addr & ~(s._cfg_cache_line_width - 1)) != la:
                continue
            _ea = req.phys_addr
            _ed = req.data
            if s._is_zero_block(req):
                _ea = s._line_addr_of(req.phys_addr)
                _ed = 0
            off = _ea & (s._cfg_cache_line_width - 1)
            mask = ((1 << (req.size * 8)) - 1) << (off * 8)
            line = (line & ~mask) | (
                (_ed & ((1 << (req.size * 8)) - 1)) << (off * 8)
            )
        # (c) STORE-class MSHR waiters (accepted; merged at install).
        for k in range(s._cfg_num_mshrs):
            m = s._state_mshr[k]
            if (
                not m.valid
                or m.line_addr != la
                or m.access_class != CLS_STORE
            ):
                continue
            for wi in range(s._cfg_max_waiters):
                if wi >= m.num_waiters:
                    break
                w = m.waiters[wi]
                off = w.phys_addr & (s._cfg_cache_line_width - 1)
                mask = ((1 << (w.size * 8)) - 1) << (off * 8)
                line = (line & ~mask) | (
                    (w.data & ((1 << (w.size * 8)) - 1)) << (off * 8)
                )
        return line
