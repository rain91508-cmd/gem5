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
  - l1d_pl2_load_req  (L1DPL2LoadReq)   rdy: a load accept slot is free.
    The response-token table is NOT part of `rdy()`: every accepted load owns
    exactly one response token until its response is emitted, and the table is
    sized (cfg_resp_slots) so the accepted-but-unanswered population cannot
    exceed it; exhaustion is therefore a bounded-capacity invariant enforced by
    an assert at `_stage_token`, not a backpressure source. (Header corrected
    2026-11-02: it previously claimed rdy included token headroom, which the
    code never implemented.)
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
push-queue upsert/send scan (8), waiter scans (8), response-token scans and
the byte-mask expansion (64, §3.5 kind 1) are bounded `for i in range(N)`
small-N parallel scans — intentional.

Drain writes (ADR 0045, spec §1.3 kind 1 / §3.5): `line_mask != 0` on the
store channel marks the Sbuffer's masked cacheline write — fire-and-forget
(NO `l1d_pl2_store_resp`, NO refill push; pushes are load-driven only).
`line_mask == all` is a full-line overwrite with NO memory fetch (the
generalized R3 ZERO form); a partial mask byte-merges on hit and allocates
ONE STORE-class fetch-merge MSHR on miss whose `{mask, data}` merge
payloads coalesce (I5 same-class) and merge at install in arrival order.
A fetch-merge fill error installs nothing and lands in
`state_drain_err_sticky` (the `state_wb_err_sticky` pattern, §3.9) — there
is no response to carry it.  The legacy scalar store branch (former §3.5
kind 4, scalar NONE/ZERO cacheable stores) is DELETED (dead-path deletion
ruling 2026-11-08): a `line_mask == 0` cacheable store beat is now a
protocol violation asserted at intake (§3.5 step 4); scalar beats are
legal only as kind 2 (cbo maintenance) or kind 3 (NC/IO).

Internal record data structures are `@dataclass` (R28) with fixed-size
pre-allocated arrays (R24).  Implementation-only bookkeeping fields (beyond
the spec §2.2/§2.4/§2.5 field lists) are: waiter `accept_cycle` (I7 floor)
and `drain_mask` (ADR 0045 drain-write merge payload marker — `data` then
carries the 512-bit payload, `phys_addr` the line address; never resp-bound),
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
from typing import Any, Dict, List, Optional, Tuple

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
    # ADR 0045 (§3.5 kind 1): drain-write merge payload marker.  When
    # non-zero this record is NOT a resp-bound waiter — `data` carries the
    # 512-bit masked payload, `phys_addr` the line address; it merges at
    # install like a store waiter and produces no response (§1.4).
    drain_mask: int = 0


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
    # ADR 0045 span echo (gap ruling 2026-11-08, G-span; §1.2): the
    # request's phys_addr/size ride the response so the L1D can map the
    # payload onto line bytes for its freshest-view relay overlay (L1D
    # §3.5).  Hit tokens carry them here; waiter/NC responses echo from
    # those records (the cflow_hint echo pattern).
    phys_addr: int = 0
    size: int = 0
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
        # Full-line byte-valid mask in the §1.3 line_mask domain (64 bits —
        # one bit per CacheBlkSize byte): `line_mask == all` = overwrite.
        s._cfg_full_line_mask = (1 << cfg_cache_line_width) - 1

        # Response-token table capacity (bounded, R24): in-flight hit
        # tokens + maintenance completions.
        s._cfg_resp_slots = (
            (s._cfg_read_ports + s._cfg_write_ports)
            * (cfg_l2_hit_lat + 2)
            + cfg_num_wb_entries
            + 4
        )

        # Per-tick staging capacities (R23/R24: fixed arrays + counts, one
        # array per writing @update_once block).  `intake_slots` bounds the
        # data-channel requests processed in one tick; `req_events` adds the
        # control-plane slot and bounds every event array one request may
        # stage (response token, cbo reaction, push suppression).
        s._cfg_intake_slots = s._cfg_read_ports + s._cfg_write_ports
        s._cfg_req_events = s._cfg_intake_slots + 1
        # The fill block stages one install push plus one deferred-retry
        # upsert per resident MSHR (R2 backpressure).
        s._cfg_push_upsert_fill_slots = cfg_num_mshrs + 1
        s._cfg_mshr_pushenq_slots = cfg_num_mshrs + 1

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
        def _make_wb_capture(line_addr, line_data):
            """Occupied writeback entry capturing `line_data` of `line_addr`."""
            return _WbEntry(
                valid=True,
                line_addr=line_addr,
                line_data=line_data,
                mem_id=0,
                issued=False,
            )

        # cl_check: const_func
        def _make_mem_req(paddr, size, is_write, data, id, memory_type):
            return PL2MemReq(
                paddr=paddr,
                size=size,
                is_write=is_write,
                data=data,
                id=id,
                memory_type=memory_type,
            )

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
        def _make_nc_slot_occupied(
            idx,
            is_frag1,
            cflow_hint,
            is_load,
            phys_addr,
            size,
            data,
            memory_type,
        ):
            """Occupied NC/IO slot for one accepted uncached access (I4)."""
            slot = _NcSlot()
            slot.valid = True
            slot.idx = idx
            slot.is_frag1 = is_frag1
            slot.cflow_hint = cflow_hint
            slot.is_load = is_load
            slot.phys_addr = phys_addr
            slot.size = size
            slot.data = data
            slot.memory_type = memory_type
            return slot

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

        # Request-payload factories for the Layer 2/4 blocks (R32).  The
        # per-request response tokens, MSHR waiters and interface payloads
        # are built here so no update block calls a module-level class.
        # cl_check: const_func
        def _make_store_tok(idx, is_frag1, ready_cycle):
            """TOK_STORE response token gated on `ready_cycle` (§4.2)."""
            return _RespToken(
                kind=TOK_STORE,
                idx=idx,
                is_frag1=is_frag1,
                ready_cycle=ready_cycle,
            )

        # cl_check: const_func
        def _make_load_tok(
            idx, is_frag1, cflow_hint, data, phys_addr, size, ready_cycle
        ):
            """TOK_LOAD response token carrying the fetched bytes (§4.2)."""
            return _RespToken(
                kind=TOK_LOAD,
                idx=idx,
                is_frag1=is_frag1,
                cflow_hint=cflow_hint,
                data=data,
                phys_addr=phys_addr,
                size=size,
                ready_cycle=ready_cycle,
            )

        # cl_check: const_func
        def _make_ack_tok(tag, ready_cycle):
            """TOK_ACK token echoing a CacheCtrl command tag (§1.8)."""
            return _RespToken(
                kind=TOK_ACK,
                data=tag,
                ready_cycle=ready_cycle,
            )

        # cl_check: const_func
        def _make_load_waiter(
            idx,
            is_frag1,
            cflow_hint,
            want_refill,
            memory_type,
            phys_addr,
            size,
            accept_cycle,
        ):
            """Load-class MSHR waiter accepted at `accept_cycle` (§2.2)."""
            return _Waiter(
                idx=idx,
                is_frag1=is_frag1,
                cflow_hint=cflow_hint,
                want_refill=want_refill,
                memory_type=memory_type,
                is_load=True,
                phys_addr=phys_addr,
                size=size,
                accept_cycle=accept_cycle,
            )

        # cl_check: const_func
        def _make_drain_waiter(
            line_addr,
            line_mask,
            line_data,
            accept_cycle,
        ):
            """Drain-write merge payload `{mask, data}` (§3.5 kind 1).

            NOT a resp-bound waiter (§3.4, ADR 0045): it merges at install
            in arrival order like a store waiter but produces no response
            and never drives a push (fire-and-forget).
            """
            return _Waiter(
                want_refill=False,
                memory_type=MemoryType.CACHEABLE.value,
                is_load=False,
                phys_addr=line_addr,
                size=s._cfg_cache_line_width,
                data=line_data,
                cbo_type=CboType.NONE.value,
                accept_cycle=accept_cycle,
                drain_mask=line_mask,
            )

        # cl_check: const_func
        def _make_load_resp(idx, is_frag1, data, fault, cflow_hint, phys_addr, size):
            """L1D load response echoing `cflow_hint` and the request span
            (`phys_addr`/`size`, the G-span ruling 2026-11-08) per §1.2."""
            return L1DPL2LoadResp(
                idx=idx,
                is_frag1=is_frag1,
                data=data,
                fault=fault,
                cflow_hint=cflow_hint,
                phys_addr=phys_addr,
                size=size,
            )

        # cl_check: const_func
        def _make_store_resp(idx, is_frag1, fault):
            """L1D store completion for `idx` (§1.4 / §1.11)."""
            return L1DPL2StoreResp(idx=idx, is_frag1=is_frag1, fault=fault)

        # cl_check: const_func
        def _make_ctrl_ack(tag):
            """CacheCtrl command completion echoing `tag` (§1.8)."""
            return CacheCtrlAck(tag=tag)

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
        # ADR 0045 (§3.9): fetch-merge fill error of a drain write — no
        # response carries the fault, so it lands here (sticky debug flag).
        s._state_drain_err_sticky = False
        s._state_cycle = 0

        # Occupancy counters, maintained incrementally by up_ff_commit (the
        # sole mutator).  They replace the per-request set/dict
        # comprehensions the free-slot helpers used to build (R8) and give
        # the writeback-priority arbitration its occupancy (spec §3.10).
        s._state_mshr_occ = 0
        s._state_wb_occ = 0
        s._state_nc_occ = 0
        s._state_tok_occ = 0
        s._state_push_occ = 0
        # Rotating allocation cursor over the response-token table: the next
        # free slot is found by walking forward from here, so allocation is
        # amortised O(1) instead of a 60-entry scan per token (R8).
        s._state_tok_ptr = 0

        # ---------------------------------------------------------------
        # Layer-1 accept buffers (spec §2.6)
        # ---------------------------------------------------------------
        s._pending_load_reqs = _make_pending(s._cfg_read_ports)
        s._pending_store_reqs = _make_pending(s._cfg_write_ports)
        s._pending_ctrl_cmd = None
        s._pending_mem_resp = None

        # ---------------------------------------------------------------
        # next_* staging (each array written by exactly ONE @update_once,
        # consumed/committed by up_ff_commit).  Fixed arrays + explicit
        # counts (R23/R24); at most one staging entry per accepted request,
        # so the capacities above are hard bounds.  Cross-block reads follow
        # the chain intake -> fill -> memport -> push -> resp only.
        # ---------------------------------------------------------------
        # intake
        s._next_mshr_new = _make_pending(s._cfg_intake_slots)
        s._next_mshr_new_count = 0
        s._next_mshr_coalesce = _make_pending(s._cfg_intake_slots)
        s._next_mshr_coalesce_count = 0
        s._next_merge = _make_pending(s._cfg_intake_slots)
        s._next_merge_count = 0
        s._next_arr_valid_clear = _make_pending(s._cfg_req_events)
        s._next_arr_valid_clear_count = 0
        s._next_arr_dirty_clear = _make_pending(s._cfg_req_events)
        s._next_arr_dirty_clear_count = 0
        s._next_plru_touch_intake = _make_pending(s._cfg_intake_slots)
        s._next_plru_touch_intake_count = 0
        s._next_push_upsert_intake = _make_pending(s._cfg_intake_slots)
        s._next_push_upsert_intake_count = 0
        s._next_push_new_intake = 0
        s._next_push_suppress = _make_pending(s._cfg_req_events)
        s._next_push_suppress_count = 0
        s._next_tok_new = _make_pending(s._cfg_req_events)
        s._next_tok_new_count = 0
        s._next_nc_new = _make_pending(s._cfg_intake_slots)
        s._next_nc_new_count = 0
        s._next_wb_cbo = _make_pending(s._cfg_req_events)
        s._next_wb_cbo_count = 0
        # fill
        s._next_mshr_fillset = None  # (slot, fill_data, to_state, is_arrival)
        s._next_mshr_fault = -1  # slot (fill error, §3.9)
        s._next_mshr_pushenq = _make_pending(s._cfg_mshr_pushenq_slots)
        s._next_mshr_pushenq_count = 0
        s._next_arr_install = None  # (index, way, tag, data, dirty)
        s._next_wb_fill = None  # (slot, _WbEntry) dirty-eviction capture
        s._next_wb_free = -1  # slot (writeback retired by mem resp)
        s._next_push_upsert_fill = _make_pending(
            s._cfg_push_upsert_fill_slots
        )
        s._next_push_upsert_fill_count = 0
        s._next_push_new_fill = 0
        s._next_nc_done = None  # (slot, resp_data, error)
        s._next_wb_err = False
        s._next_drain_err = False  # fetch-merge fill error (ADR 0045 §3.9)
        # memport
        s._next_wb_issue = None  # (slot, mem_id)
        s._next_mshr_issue = None  # (slot, mem_id)
        s._next_nc_issue = None  # (slot, mem_id)
        s._next_mem_id_alloc = 0
        s._next_rr_ptr = 0
        # memport per-line occupancy snapshots (one bounded pass per array,
        # R8: no per-candidate allocation and no O(N^2) nested scan).
        s._next_mp_mshr_line = _make_pending(s._cfg_num_mshrs)
        s._next_mp_mshr_line_count = 0
        s._next_mp_issued_line = _make_pending(s._cfg_num_mshrs)
        s._next_mp_issued_line_count = 0
        s._next_mp_wb_line = _make_pending(s._cfg_num_wb_entries)
        s._next_mp_wb_line_count = 0
        # push
        s._next_push_send = -1  # slot (sent, freed)
        s._next_push_accept = None  # (line_addr, cycle) or None
        # resp
        s._next_tok_ptr = 0
        s._next_tok_free = _make_pending(s._cfg_req_events)
        s._next_tok_free_count = 0
        s._next_waiter_issued = _make_pending(s._cfg_intake_slots)
        s._next_waiter_issued_count = 0
        s._next_mshr_free = _make_pending(s._cfg_num_mshrs)
        s._next_mshr_free_count = 0
        s._next_nc_free = _make_pending(s._cfg_num_nc_slots)
        s._next_nc_free_count = 0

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

        def _line_mask_to_bits(byte_mask):
            """Expand the §1.3 byte-valid mask to bit form: byte *i* (bits
            [8i+7:8i]) enabled iff bit *i* of `byte_mask` is set."""
            bits = 0
            for i in range(s._cfg_cache_line_width):
                if (byte_mask >> i) & 1:
                    bits |= 0xFF << (8 * i)
            return bits

        def _merge_masked(line, byte_mask, data):
            """Byte-merge the `byte_mask`-enabled bytes of `data` into `line`
            (§3.5 kind 1 drain write; byte *i* at bits [8i+7:8i])."""
            bits = _line_mask_to_bits(byte_mask)
            return (line & ~bits) | (data & bits)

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

        def _free_mshr_slot():
            """Free MSHR slot, or -1 when the table is full.

            Occupancy is the maintained counter plus the slot array itself
            (R8: no per-request set/dict construction, no growing state).
            """
            if (
                s._state_mshr_occ + s._next_mshr_new_count
                >= s._cfg_num_mshrs
            ):
                return -1
            for k in range(s._cfg_num_mshrs):
                if s._state_mshr[k].valid:
                    continue
                taken = False
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_mshr_new_count:
                        break
                    if s._next_mshr_new[i][0] == k:
                        taken = True
                        break
                if not taken:
                    return k
            return -1

        def _free_wb_slot():
            """Free writeback-buffer slot (R8: no per-request set build)."""
            staged = s._next_wb_cbo_count
            if s._next_wb_fill is not None:
                staged += 1
            if s._state_wb_occ + staged >= s._cfg_num_wb_entries:
                return -1
            for k in range(s._cfg_num_wb_entries):
                if s._state_wb_buf[k].valid:
                    continue
                taken = False
                for i in range(s._cfg_req_events):
                    if i >= s._next_wb_cbo_count:
                        break
                    if s._next_wb_cbo[i][0] == k:
                        taken = True
                        break
                if s._next_wb_fill is not None and s._next_wb_fill[0] == k:
                    taken = True
                if not taken:
                    return k
            return -1

        def _free_nc_slot():
            """Free NC/IO slot (R8: no per-request set build)."""
            if s._state_nc_occ + s._next_nc_new_count >= s._cfg_num_nc_slots:
                return -1
            for k in range(s._cfg_num_nc_slots):
                if s._state_nc_slot[k].valid:
                    continue
                taken = False
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_nc_new_count:
                        break
                    if s._next_nc_new[i][0] == k:
                        taken = True
                        break
                if not taken:
                    return k
            return -1

        def _free_tok_slot():
            """Free response-token slot, walked from the allocation cursor.

            R8: the table has `cfg_resp_slots` entries and is sparsely
            occupied, so starting at the maintained cursor and stopping at
            the first unused, unstaged entry is O(1) amortised instead of a
            full-table scan per accepted request.
            """
            if s._state_tok_occ + s._next_tok_new_count >= s._cfg_resp_slots:
                return -1
            for n in range(s._cfg_resp_slots):
                k = s._next_tok_ptr + n
                if k >= s._cfg_resp_slots:
                    k -= s._cfg_resp_slots
                if s._state_resp_tok[k].valid:
                    continue
                taken = False
                for i in range(s._cfg_req_events):
                    if i >= s._next_tok_new_count:
                        break
                    if s._next_tok_new[i][0] == k:
                        taken = True
                        break
                if taken:
                    continue
                s._next_tok_ptr = k + 1
                if s._next_tok_ptr >= s._cfg_resp_slots:
                    s._next_tok_ptr = 0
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
        s._merge_masked = _merge_masked
        s._line_mask_to_bits = _line_mask_to_bits
        s._is_zero_block = _is_zero_block

        def _store_waiter_overlay(line_addr, line):
            """Overlay the unmerged STORE-class waiter bytes of `line_addr`.

            Bounded (R8): one comparison per MSHR slot — only entries of
            `line_addr` reach the waiter walk, and each walk stops at that
            entry's `num_waiters` (at most one STORE-class MSHR per line,
            §3.2/I5) — plus this tick's staged coalesces.  Store waiters
            are drain payloads only (the legacy scalar waiter is deleted
            with the kind-4 branch — dead-path deletion 2026-11-08).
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
                    if w.drain_mask != 0:
                        line = _merge_masked(line, w.drain_mask, w.data)
            for i in range(s._cfg_intake_slots):
                if i >= s._next_mshr_coalesce_count:
                    break
                (ck, cw, _cb) = s._next_mshr_coalesce[i]
                if cw.is_load:
                    continue
                if s._state_mshr[ck].line_addr != line_addr:
                    continue
                if cw.drain_mask != 0:
                    line = _merge_masked(line, cw.drain_mask, cw.data)
            return line

        def _store_overlay(line_addr, line):
            """Overlay every PENDING store-merge for `line_addr` on `line`.

            R3 (2026-11-01, merges-win-at-response-time): committed/pending
            merges — including ZERO — always win over in-flight fill data, so
            waiter responses and refill-push content are computed from the
            freshest merge state at response/send time.  Pending = STORE-class
            MSHR waiters (committed entries + this tick's staged coalesces),
            this tick's staged intake hit merges, and store requests still in
            the intake slots.  Walks only the occupied staging slots and the
            touched ways (R8).
            """
            line = _store_waiter_overlay(line_addr, line)
            index = _index_of(line_addr)
            for i in range(s._cfg_intake_slots):
                if i >= s._next_merge_count:
                    break
                (mi, mw, mask, value) = s._next_merge[i]
                if mi == index and _line_of_way(mi, mw) == line_addr:
                    line = (line & ~mask) | value
            for i in range(s._cfg_write_ports):
                req = s._pending_store_reqs[i]
                if req is None or req.memory_type != MemoryType.CACHEABLE.value:
                    continue
                if req.line_mask != 0:
                    # ADR 0045 drain write (§3.5 kind 1): masked cacheline
                    # bytes — freshest-wins like any pending store (R3).
                    if _line_addr_of(req.phys_addr) != line_addr:
                        continue
                    line = _merge_masked(line, req.line_mask, req.line_data)
                    continue
                # Scalar beats carry no cacheable store bytes (kind 2/3
                # only — §3.5 step 4; the legacy scalar overlay arm is
                # deleted with the kind-4 branch).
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
            for i in range(s._cfg_req_events):
                if i >= s._next_push_suppress_count:
                    break
                (eline, ecyc) = s._next_push_suppress[i]
                if eline == line_addr and gate_cycle < ecyc:
                    return True
            return False

        def _push_committed_hit(line_addr):
            """Committed push-queue slot already holding `line_addr`, else -1."""
            for k in range(s._cfg_push_queue_depth):
                e = s._state_push_q[k]
                if e.valid and e.line_addr == line_addr:
                    return k
            return -1

        def _push_staged_hit(line_addr):
            """True when this tick already staged an upsert for `line_addr`."""
            for i in range(s._cfg_intake_slots):
                if i >= s._next_push_upsert_intake_count:
                    break
                if s._next_push_upsert_intake[i][0] == line_addr:
                    return True
            for i in range(s._cfg_push_upsert_fill_slots):
                if i >= s._next_push_upsert_fill_count:
                    break
                if s._next_push_upsert_fill[i][0] == line_addr:
                    return True
            return False

        def _push_upsert_ok(line_addr):
            """R2 backpressure predicate (spec §3.6.3, ruling R2).

            An upsert for `line_addr` may be staged when the line is already
            queued (content update, no entry needed) or when the queue still
            has a free entry.  False means the producer must stall and retry:
            no path may drop a push.
            """
            if _push_committed_hit(line_addr) >= 0:
                return True
            if _push_staged_hit(line_addr):
                return True
            return (
                s._state_push_occ
                + s._next_push_new_intake
                + s._next_push_new_fill
            ) < s._cfg_push_queue_depth

        # cl_check: const_func
        def _make_refill_push(line_addr, line_data):
            return PL2RefillPush(line_addr=line_addr, line_data=line_data)

        def _push_suppressed_now(line_addr):
            """P8: a cbo reaction staged this tick suppresses `line_addr`."""
            for i in range(s._cfg_req_events):
                if i >= s._next_push_suppress_count:
                    break
                if s._next_push_suppress[i][0] == line_addr:
                    return True
            return False

        def _push_upsert_slot(line_addr):
            """Queue slot an upsert for `line_addr` lands in (read-only).

            Existing entry first (content update), else a free entry, else
            -1.  Used only by up_ff_commit, which stages an upsert only after
            `_push_upsert_ok` guaranteed a slot (R2).
            """
            for k in range(s._cfg_push_queue_depth):
                e = s._state_push_q[k]
                if e.valid and e.line_addr == line_addr:
                    return k
            for k in range(s._cfg_push_queue_depth):
                if not s._state_push_q[k].valid:
                    return k
            return -1

        def _stage_push_upsert_intake(line_addr, line_data):
            """Stage an intake push upsert (upsert by line, §2.3)."""
            if _push_committed_hit(line_addr) < 0 and not _push_staged_hit(
                line_addr
            ):
                s._next_push_new_intake += 1
            for i in range(s._cfg_intake_slots):
                if i >= s._next_push_upsert_intake_count:
                    break
                if s._next_push_upsert_intake[i][0] == line_addr:
                    s._next_push_upsert_intake[i] = (line_addr, line_data)
                    return
            i = s._next_push_upsert_intake_count
            assert i < s._cfg_intake_slots, (
                "PL2CacheCL: intake push upsert staging overflow"
            )
            s._next_push_upsert_intake[i] = (line_addr, line_data)
            s._next_push_upsert_intake_count = i + 1

        def _stage_push_upsert_fill(line_addr, line_data):
            """Stage a fill-side push upsert (install or deferred retry)."""
            if _push_committed_hit(line_addr) < 0 and not _push_staged_hit(
                line_addr
            ):
                s._next_push_new_fill += 1
            for i in range(s._cfg_push_upsert_fill_slots):
                if i >= s._next_push_upsert_fill_count:
                    break
                if s._next_push_upsert_fill[i][0] == line_addr:
                    s._next_push_upsert_fill[i] = (line_addr, line_data)
                    return
            i = s._next_push_upsert_fill_count
            assert i < s._cfg_push_upsert_fill_slots, (
                "PL2CacheCL: fill push upsert staging overflow"
            )
            s._next_push_upsert_fill[i] = (line_addr, line_data)
            s._next_push_upsert_fill_count = i + 1

        def _stage_token(tok):
            slot = _free_tok_slot()
            assert slot >= 0, "PL2CacheCL: response token table overflow"
            tok.valid = True
            i = s._next_tok_new_count
            assert i < s._cfg_req_events, (
                "PL2CacheCL: response token staging overflow"
            )
            s._next_tok_new[i] = (slot, tok)
            s._next_tok_new_count = i + 1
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
            for i in range(s._cfg_read_ports):
                if s._pending_load_reqs[i] is None:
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
            for i in range(s._cfg_write_ports):
                if s._pending_store_reqs[i] is None:
                    return True
            return False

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
            for i in range(s._cfg_intake_slots):
                if i >= s._next_mshr_coalesce_count:
                    break
                if s._next_mshr_coalesce[i][0] == slot:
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
                    i = s._next_mshr_coalesce_count
                    assert i < s._cfg_intake_slots, (
                        "PL2CacheCL: MSHR coalesce staging overflow"
                    )
                    s._next_mshr_coalesce[i] = (
                        k, waiter, waiter.want_refill and not m.push_needed
                    )
                    s._next_mshr_coalesce_count = i + 1
                    return True
            for i in range(s._cfg_intake_slots):
                if i >= s._next_mshr_new_count:
                    break
                (k, e) = s._next_mshr_new[i]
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
            # ADR 0045 (§3.5 kind 1): a full-mask drain write is this form
            # generalized — install/refresh as `line_data`, dirty, NO fetch.
            if (
                waiter.drain_mask == s._cfg_full_line_mask
                or (
                    waiter.cbo_type == CboType.ZERO.value
                    and waiter.size == s._cfg_cache_line_width
                )
            ):
                entry.fill_data = 0
                entry.state = ST_FILL_DONE
                entry.fill_done_cycle = s._state_cycle
            i = s._next_mshr_new_count
            assert i < s._cfg_intake_slots, (
                "PL2CacheCL: MSHR allocation staging overflow"
            )
            s._next_mshr_new[i] = (slot, entry)
            s._next_mshr_new_count = i + 1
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
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_merge_count:
                        break
                    (mi, mw, mmask, mval) = s._next_merge[i]
                    if mi == index and mw == way:
                        merged = (merged & ~mmask) | mval
                        dirty_now = True

            need_wb = dirty_now and (is_clean or is_flush)
            wb_slot = -1
            if need_wb:
                wb_slot = _free_wb_slot()
                if wb_slot < 0:
                    return False  # writeback buffer full: retry next cycle

            # P8: INVAL/FLUSH suppress queued refill pushes for the line.
            if is_inval or is_flush:
                i = s._next_push_suppress_count
                assert i < s._cfg_req_events, (
                    "PL2CacheCL: push suppress staging overflow"
                )
                s._next_push_suppress[i] = (line_addr, s._state_cycle)
                s._next_push_suppress_count = i + 1
                if way >= 0:
                    j = s._next_arr_valid_clear_count
                    assert j < s._cfg_req_events, (
                        "PL2CacheCL: valid-clear staging overflow"
                    )
                    s._next_arr_valid_clear[j] = (index, way)
                    s._next_arr_valid_clear_count = j + 1
            if need_wb:
                i = s._next_wb_cbo_count
                assert i < s._cfg_req_events, (
                    "PL2CacheCL: cbo writeback staging overflow"
                )
                s._next_wb_cbo[i] = (
                    wb_slot,
                    _make_wb_capture(
                        line_addr=line_addr, line_data=merged
                    ),
                )
                s._next_wb_cbo_count = i + 1
                j = s._next_arr_dirty_clear_count
                assert j < s._cfg_req_events, (
                    "PL2CacheCL: dirty-clear staging overflow"
                )
                s._next_arr_dirty_clear[j] = (index, way)
                s._next_arr_dirty_clear_count = j + 1
                tok.gate_wb = wb_slot
            _stage_token(tok)
            return True

        # ---------------------------------------------------------------
        # Layer 2: up_once_intake — decode, classify, MSHR CAM, cbo
        # ---------------------------------------------------------------

        @update_once
        def up_once_intake():
            s._next_mshr_new_count = 0
            s._next_mshr_coalesce_count = 0
            s._next_merge_count = 0
            s._next_arr_valid_clear_count = 0
            s._next_arr_dirty_clear_count = 0
            s._next_plru_touch_intake_count = 0
            s._next_push_upsert_intake_count = 0
            s._next_push_new_intake = 0
            s._next_push_suppress_count = 0
            s._next_tok_new_count = 0
            s._next_tok_ptr = s._state_tok_ptr
            s._next_nc_new_count = 0
            s._next_wb_cbo_count = 0

            # ---- store-channel requests (single slot) ------------------
            for i in range(s._cfg_write_ports):
                req = s._pending_store_reqs[i]
                if req is None:
                    continue
                paddr = req.phys_addr
                # (0) Sbuffer drain write — `line_mask != 0` (§1.3 kind 1,
                # §3.5; ADR 0045/P3).  Fire-and-forget masked cacheline
                # write: NO response (§1.4), NO push (P2 — load-driven only).
                if req.line_mask != 0:
                    assert (
                        (
                            paddr
                            & (s._cfg_cache_line_width - 1)
                        ) == 0
                        and req.size == s._cfg_cache_line_width
                        and req.memory_type == MemoryType.CACHEABLE.value
                    ), (
                        "PL2CacheCL: drain write must be {line_addr, "
                        "size=CacheBlkSize, CACHEABLE} (§1.3 kind 1)"
                    )
                    line_addr = _line_addr_of(paddr)
                    index = _index_of(line_addr)
                    way = _lookup(line_addr)
                    if way >= 0:
                        # hit: byte-merge the masked bytes (full mask =
                        # full-line overwrite), dirty at N+1, PLRU (§3.5).
                        mask = _line_mask_to_bits(req.line_mask)
                        s._next_merge[s._next_merge_count] = (
                            index,
                            way,
                            mask,
                            req.line_data & mask,
                        )
                        s._next_merge_count += 1
                        s._next_plru_touch_intake[
                            s._next_plru_touch_intake_count
                        ] = (index, way)
                        s._next_plru_touch_intake_count += 1
                        s._pending_store_reqs[i] = None
                        continue
                    # miss: `line_mask == all` installs with NO fetch (the
                    # generalized R3 ZERO form — _attach_miss); a partial
                    # mask fetches once and merges the masked bytes at
                    # install (§3.5 kind 1).  A later drain write for the
                    # line coalesces into the pending fetch-merge (I5).
                    if _attach_miss(
                        line_addr,
                        CLS_STORE,
                        _make_drain_waiter(
                            line_addr=line_addr,
                            line_mask=req.line_mask,
                            line_data=req.line_data,
                            accept_cycle=s._state_cycle,
                        ),
                    ):
                        s._pending_store_reqs[i] = None
                    continue
                # (4) Protocol violation (§3.5 step 4 — dead-path deletion
                # ruling 2026-11-08, supersedes the deleted kind-4 legacy
                # branch): since ADR 0045 the L1D emits regular stores only
                # as `line_mask != 0` drain writes; a scalar beat is legal
                # only as kind 2 (cbo maintenance) or kind 3 (NC/IO).  A
                # `line_mask == 0` cacheable store beat (NONE or the
                # scalar-ZERO legacy form) is asserted here.
                assert (
                    req.cbo_type
                    in (
                        CboType.INVAL.value,
                        CboType.CLEAN.value,
                        CboType.FLUSH.value,
                    )
                    or req.memory_type != MemoryType.CACHEABLE.value
                ), (
                    "PL2CacheCL: line_mask==0 cacheable store beat = "
                    "protocol violation (§3.5 step 4; scalar beats are "
                    "kind 2 cbo maintenance or kind 3 NC/IO only)"
                )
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
                            _make_store_tok(
                                idx=req.idx,
                                is_frag1=req.is_frag1,
                                ready_cycle=s._state_cycle,
                            )
                        )
                        s._pending_store_reqs[i] = None
                        continue
                    tok = _make_store_tok(
                        idx=req.idx,
                        is_frag1=req.is_frag1,
                        ready_cycle=s._state_cycle,
                    )
                    if _maint_react(cbo, _line_addr_of(paddr), tok):
                        s._pending_store_reqs[i] = None
                    continue

                # (2) NC/IO one-shot (§3.8, I4)
                if req.memory_type != MemoryType.CACHEABLE.value:
                    slot = _free_nc_slot()
                    if slot < 0:
                        continue  # backpressure: retry
                    j = s._next_nc_new_count
                    s._next_nc_new[j] = (
                        slot,
                        _make_nc_slot_occupied(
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
                    s._next_nc_new_count = j + 1
                    s._pending_store_reqs[i] = None
                    continue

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
                    j = s._next_nc_new_count
                    s._next_nc_new[j] = (
                        slot,
                        _make_nc_slot_occupied(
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
                    s._next_nc_new_count = j + 1
                    s._pending_load_reqs[i] = None
                    continue

                line_addr = _line_addr_of(paddr)
                index = _index_of(line_addr)
                off = _byte_off_of(paddr)
                way = _lookup(line_addr)
                if way >= 0:
                    # R2: the refresh push needs a queue entry; while the
                    # queue is full the request retries (spec §3.6.3).
                    if req.want_refill and not _push_upsert_ok(line_addr):
                        continue
                    data = _extract_bytes(
                        s._state_data[index][way], off, req.size
                    )
                    _stage_token(
                        _make_load_tok(
                            idx=req.idx,
                            is_frag1=req.is_frag1,
                            cflow_hint=req.cflow_hint,
                            data=data,
                            phys_addr=paddr,
                            size=req.size,
                            ready_cycle=s._state_cycle + s._cfg_l2_hit_lat,
                        )
                    )
                    s._next_plru_touch_intake[
                        s._next_plru_touch_intake_count
                    ] = (index, way)
                    s._next_plru_touch_intake_count += 1
                    if req.want_refill:
                        # L1D missed but PL2 hit: refresh push, ungated (§3.1)
                        _stage_push_upsert_intake(
                            line_addr, s._state_data[index][way]
                        )
                    s._pending_load_reqs[i] = None
                    continue

                waiter = _make_load_waiter(
                    idx=req.idx,
                    is_frag1=req.is_frag1,
                    cflow_hint=req.cflow_hint,
                    want_refill=req.want_refill,
                    memory_type=req.memory_type,
                    phys_addr=paddr,
                    size=req.size,
                    accept_cycle=s._state_cycle,
                )
                if _attach_miss(line_addr, CLS_LOAD, waiter):
                    s._pending_load_reqs[i] = None

            # ---- control-plane commands (§1.8 / §3.7 dual trigger) -----
            cmd = s._pending_ctrl_cmd
            if cmd is not None:
                tok = _make_ack_tok(
                    tag=cmd.tag, ready_cycle=s._state_cycle
                )
                if _maint_react(cmd.op, cmd.line_addr, tok):
                    s._pending_ctrl_cmd = None

        # ---------------------------------------------------------------
        # Layer 3: up_once_fill — mem resp intake, install, victim WB
        # ---------------------------------------------------------------

        def _mshr_has_drain(k, m):
            """True when MSHR `k` carries a drain-write merge payload
            (committed waiters + this tick's staged coalesces)."""
            for wi in range(s._cfg_max_waiters):
                if wi >= m.num_waiters:
                    break
                if m.waiters[wi].drain_mask != 0:
                    return True
            for i in range(s._cfg_intake_slots):
                if i >= s._next_mshr_coalesce_count:
                    break
                (ck, cw, _cb) = s._next_mshr_coalesce[i]
                if ck == k and cw.drain_mask != 0:
                    return True
            return False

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
                    s._next_mshr_fault = k
                    # ADR 0045 (§3.5/§3.9): a fetch-merge fill error of a
                    # drain write has no response to carry the fault — the
                    # sticky debug flag (state_wb_err_sticky pattern).
                    if _mshr_has_drain(k, m):
                        s._next_drain_err = True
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
            for i in range(s._cfg_intake_slots):
                if i >= s._next_merge_count:
                    break
                (mi, mw, _mask, _val) = s._next_merge[i]
                if mi == index and mw == victim:
                    conflict = True
            for i in range(s._cfg_req_events):
                if i >= s._next_arr_valid_clear_count:
                    break
                (mi, mw) = s._next_arr_valid_clear[i]
                if mi == index and mw == victim:
                    conflict = True
            for i in range(s._cfg_req_events):
                if i >= s._next_arr_dirty_clear_count:
                    break
                (mi, mw) = s._next_arr_dirty_clear[i]
                if mi == index and mw == victim:
                    conflict = True
            victim_dirty = (
                existing < 0
                and s._state_valid[index][victim]
                and s._state_dirty[index][victim]
            )
            wb_slot = -1
            if victim_dirty:
                wb_slot = _free_wb_slot()
            if conflict or (victim_dirty and wb_slot < 0):
                # Hold in FILL_DONE (fill_data latched), retry next tick.
                s._next_mshr_fillset = (
                    k, fill_data, ST_FILL_DONE, is_arrival
                )
                return False

            # Capture dirty victim BEFORE the install overwrites the way (I6).
            if victim_dirty:
                s._next_wb_fill = (
                    wb_slot,
                    _make_wb_capture(
                        _line_of_way(index, victim),
                        s._state_data[index][victim],
                    ),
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
                    if w.drain_mask != 0:
                        # Drain payload (§3.5 kind 1): masked bytes merge
                        # in arrival order like scalar store bytes.
                        merged = _merge_masked(merged, w.drain_mask, w.data)
                    else:
                        merged = _merge_bytes(
                            merged, _byte_off_of(w.phys_addr), w.size, w.data
                        )
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_mshr_coalesce_count:
                        break
                    (ck, cw, _cb) = s._next_mshr_coalesce[i]
                    if ck == k and not cw.is_load:
                        if cw.drain_mask != 0:
                            merged = _merge_masked(
                                merged, cw.drain_mask, cw.data
                            )
                        else:
                            merged = _merge_bytes(
                                merged,
                                _byte_off_of(cw.phys_addr),
                                cw.size,
                                cw.data,
                            )
            install_dirty = m.access_class == CLS_STORE
            if existing >= 0:
                install_dirty = install_dirty or s._state_dirty[index][victim]
            s._next_arr_install = (index, victim, m.tag, merged, install_dirty)
            if m.push_needed:
                # R2: the upsert is emitted only when the queue can hold it;
                # otherwise the MSHR stays in PUSH_PENDING and the retry
                # loop below enqueues it once a slot frees (never dropped).
                if _push_upsert_ok(m.line_addr):
                    _stage_push_upsert_fill(m.line_addr, merged)
                    j = s._next_mshr_pushenq_count
                    s._next_mshr_pushenq[j] = k
                    s._next_mshr_pushenq_count = j + 1
            s._next_mshr_fillset = (k, fill_data, ST_PUSH_PENDING, is_arrival)
            return True

        @update_once
        def up_once_fill():
            s._next_mshr_fillset = None
            s._next_mshr_fault = -1
            s._next_mshr_pushenq_count = 0
            s._next_arr_install = None
            s._next_wb_fill = None
            s._next_wb_free = -1
            s._next_push_upsert_fill_count = 0
            s._next_push_new_fill = 0
            s._next_nc_done = None
            s._next_wb_err = False
            s._next_drain_err = False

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
                            s._next_wb_free = k
                            break
                if not matched:
                    for k in range(s._cfg_num_nc_slots):
                        nc = s._state_nc_slot[k]
                        if nc.valid and nc.issued and nc.mem_id == resp.id:
                            matched = True
                            s._next_nc_done = (
                                k, resp.data, bool(resp.error)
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

            # ---- R2: deferred push upserts (queue was full at install) --
            # The producer MSHR already sits in PUSH_PENDING; it is re-queued
            # here as soon as the push queue has a free entry (spec §3.6.3:
            # pushes are never dropped).  Committed state is read, so the
            # entry installed this tick is not staged twice.
            for k in range(s._cfg_num_mshrs):
                m = s._state_mshr[k]
                if (
                    not m.valid
                    or m.state != ST_PUSH_PENDING
                    or not m.push_needed
                    or m.push_done
                    or m.push_enq_cycle != _PUSH_ENQ_NONE
                ):
                    continue
                if not _push_upsert_ok(m.line_addr):
                    continue
                _stage_push_upsert_fill(
                    m.line_addr, _fresh_line(m.line_addr, m.fill_data)
                )
                j = s._next_mshr_pushenq_count
                s._next_mshr_pushenq[j] = k
                s._next_mshr_pushenq_count = j + 1

        # ---------------------------------------------------------------
        # Layer 4a: up_once_memport — arbitration (spec §3.10)
        # ---------------------------------------------------------------

        @update_once
        def up_once_memport():
            s._next_wb_issue = None
            s._next_mshr_issue = None
            s._next_nc_issue = None
            s._next_mem_id_alloc = s._state_mem_id_alloc
            s._next_rr_ptr = s._state_rr_ptr
            s._next_mp_mshr_line_count = 0
            s._next_mp_issued_line_count = 0
            s._next_mp_wb_line_count = 0

            # ---- one bounded pass per array: per-line occupancy -------
            # R8: the per-line predicates below (I5 same-line MSHR, I6
            # writeback/fill ordering) read these compact snapshots instead
            # of rescanning the whole table for every candidate.  An empty
            # array costs nothing (occupancy is a maintained counter), so
            # an idle cycle walks neither table.
            has_alloc = False
            if s._state_mshr_occ > 0:
                want_issued = s._state_wb_occ > 0
                for k in range(s._cfg_num_mshrs):
                    m = s._state_mshr[k]
                    if not m.valid:
                        continue
                    s._next_mp_mshr_line[s._next_mp_mshr_line_count] = (
                        m.line_addr
                    )
                    s._next_mp_mshr_line_count += 1
                    if m.state == ST_MEM_ISSUED:
                        # Only the writeback I6 predicate reads this list.
                        if want_issued:
                            s._next_mp_issued_line[
                                s._next_mp_issued_line_count
                            ] = m.line_addr
                            s._next_mp_issued_line_count += 1
                    elif m.state == ST_ALLOCATED:
                        has_alloc = True
            # The writeback-line snapshot is only read by the FILL I6 check,
            # so it is skipped when no fill can be issued.
            if s._state_wb_occ > 0 and has_alloc:
                for k in range(s._cfg_num_wb_entries):
                    wbe = s._state_wb_buf[k]
                    if wbe.valid:
                        s._next_mp_wb_line[s._next_mp_wb_line_count] = (
                            wbe.line_addr
                        )
                        s._next_mp_wb_line_count += 1

            # ---- candidates (single pass each, first slot in index order)
            wb_first = -1
            if s._state_wb_occ > 0:
                for k in range(s._cfg_num_wb_entries):
                    wbe = s._state_wb_buf[k]
                    if not wbe.valid or wbe.issued or wb_first >= 0:
                        continue
                    # I6: a WB for L is not issued after a FILL for L was
                    # issued.
                    busy = False
                    for i in range(s._cfg_num_mshrs):
                        if i >= s._next_mp_issued_line_count:
                            break
                        if s._next_mp_issued_line[i] == wbe.line_addr:
                            busy = True
                            break
                    if busy:
                        continue
                    wb_first = k

            fill_first = -1
            if s._state_mshr_occ > 0:
                for k in range(s._cfg_num_mshrs):
                    m = s._state_mshr[k]
                    if (
                        not m.valid
                        or m.state != ST_ALLOCATED
                        or fill_first >= 0
                    ):
                        continue
                    # I5: one outstanding transaction per line; a second
                    # MSHR for a tracked line waits for the predecessor to
                    # retire.  Stop at the second match — only uniqueness
                    # matters.
                    same = 0
                    for i in range(s._cfg_num_mshrs):
                        if i >= s._next_mp_mshr_line_count:
                            break
                        if s._next_mp_mshr_line[i] == m.line_addr:
                            same += 1
                            if same > 1:
                                break
                    if same > 1:
                        continue
                    # I6: writeback-before-refill per line.
                    blocked = False
                    for i in range(s._cfg_num_wb_entries):
                        if i >= s._next_mp_wb_line_count:
                            break
                        if s._next_mp_wb_line[i] == m.line_addr:
                            blocked = True
                            break
                    if blocked:
                        continue
                    fill_first = k

            nc_first = -1
            if s._state_nc_occ > 0:
                for k in range(s._cfg_num_nc_slots):
                    nc = s._state_nc_slot[k]
                    if nc.valid and not nc.issued and nc_first < 0:
                        nc_first = k

            # Class choice: WB credit priority, else round-robin (§3.10).
            chosen = -1  # 0=WB 1=FILL 2=NCIO
            if wb_first >= 0 and s._state_wb_occ >= s._cfg_wb_prio_threshold:
                chosen = 0
            else:
                for step in range(3):
                    cls = (s._state_rr_ptr + step) % 3
                    if cls == 0 and wb_first >= 0:
                        chosen = 0
                    elif cls == 1 and fill_first >= 0:
                        chosen = 1
                    elif cls == 2 and nc_first >= 0:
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
                wbe = s._state_wb_buf[wb_first]
                s.pl2_mem_req(
                    _make_mem_req(
                        paddr=wbe.line_addr,
                        size=s._cfg_cache_line_width,
                        is_write=True,
                        data=wbe.line_data,
                        id=mem_id,
                        memory_type=MemoryType.CACHEABLE.value,
                    )
                )
                s._next_wb_issue = (wb_first, mem_id)
            elif chosen == 1:
                m = s._state_mshr[fill_first]
                s.pl2_mem_req(
                    _make_mem_req(
                        paddr=m.line_addr,
                        size=s._cfg_cache_line_width,
                        is_write=False,
                        data=0,
                        id=mem_id,
                        memory_type=MemoryType.CACHEABLE.value,
                    )
                )
                s._next_mshr_issue = (fill_first, mem_id)
            else:
                nc = s._state_nc_slot[nc_first]
                s.pl2_mem_req(
                    _make_mem_req(
                        paddr=nc.phys_addr,
                        size=nc.size,
                        is_write=not nc.is_load,
                        data=0 if nc.is_load else nc.data,
                        id=mem_id,
                        memory_type=nc.memory_type,
                    )
                )
                s._next_nc_issue = (nc_first, mem_id)

        # ---------------------------------------------------------------
        # Layer 4b: up_once_push — refill-push send (spec §3.6)
        # ---------------------------------------------------------------

        @update_once
        def up_once_push():
            s._next_push_send = -1
            s._next_push_accept = None

            best = -1
            best_cycle = 0
            for k in range(s._cfg_push_queue_depth):
                e = s._state_push_q[k]
                # P8: a suppressed entry (latched, or staged this tick) is
                # never sent; up_ff_commit drops it.
                if (
                    not e.valid
                    or e.suppress
                    or _push_suppressed_now(e.line_addr)
                ):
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
                _make_refill_push(
                    line_addr=e.line_addr,
                    line_data=_fresh_line(e.line_addr, e.line_data),
                )
            )
            s._next_push_send = best
            s._next_push_accept = (e.line_addr, s._state_cycle)

        # ---------------------------------------------------------------
        # Layer 4c: up_once_resp — response emission (spec §3.4/§4.2)
        # ---------------------------------------------------------------

        def _waiter_issued_now(k, wi):
            """The (MSHR slot, waiter) pair was answered earlier this tick."""
            for i in range(s._cfg_intake_slots):
                if i >= s._next_waiter_issued_count:
                    break
                (sk, swi) = s._next_waiter_issued[i]
                if sk == k and swi == wi:
                    return True
            return False

        def _tok_ready(t):
            if s._state_cycle < t.ready_cycle:
                return False
            if t.gate_wb >= 0:
                if t.gate_ok:
                    return True
                issue = s._next_wb_issue
                # Same-tick writeback issue satisfies the gate (a single
                # issue per tick, so no scan is needed).
                return issue is not None and issue[0] == t.gate_wb
            if t.gate_line >= 0:
                return t.gate_ok or _push_event_match(
                    t.gate_line, t.gate_cycle
                )
            return True

        @update_once
        def up_once_resp():
            s._next_tok_free_count = 0
            s._next_waiter_issued_count = 0
            s._next_mshr_free_count = 0
            s._next_nc_free_count = 0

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
                    s.cache_ctrl_ack(_make_ctrl_ack(tag=t.data))
                    ack_budget -= 1
                elif t.kind == TOK_LOAD:
                    if load_budget == 0 or not s.l1d_pl2_load_resp.rdy():
                        continue
                    s.l1d_pl2_load_resp(
                        _make_load_resp(
                            idx=t.idx,
                            is_frag1=t.is_frag1,
                            data=t.data,
                            fault=t.fault,
                            cflow_hint=t.cflow_hint,
                            phys_addr=t.phys_addr,
                            size=t.size,
                        )
                    )
                    load_budget -= 1
                else:
                    if store_budget == 0 or not s.l1d_pl2_store_resp.rdy():
                        continue
                    s.l1d_pl2_store_resp(
                        _make_store_resp(
                            idx=t.idx, is_frag1=t.is_frag1, fault=t.fault
                        )
                    )
                    store_budget -= 1
                s._next_tok_free[s._next_tok_free_count] = k
                s._next_tok_free_count += 1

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
                        _make_load_resp(
                            idx=nc.idx,
                            is_frag1=nc.is_frag1,
                            data=data,
                            fault=fault,
                            cflow_hint=nc.cflow_hint,
                            phys_addr=nc.phys_addr,
                            size=nc.size,
                        )
                    )
                    load_budget -= 1
                else:
                    if store_budget == 0 or not s.l1d_pl2_store_resp.rdy():
                        continue
                    s.l1d_pl2_store_resp(
                        _make_store_resp(
                            idx=nc.idx, is_frag1=nc.is_frag1, fault=fault
                        )
                    )
                    store_budget -= 1
                s._next_nc_free[s._next_nc_free_count] = k
                s._next_nc_free_count += 1

            # (3) MSHR waiter responses (FIFO within an entry, §11.2)
            for k in range(s._cfg_num_mshrs):
                m = s._state_mshr[k]
                if not m.valid or m.state < ST_FILL_DONE:
                    continue
                # R3 fresh-line view is constant within the tick, so it is
                # computed once per entry and shared by its waiters (R8).
                fresh = None
                for wi in range(s._cfg_max_waiters):
                    if wi >= m.num_waiters:
                        break
                    w = m.waiters[wi]
                    if w.drain_mask != 0:
                        # Drain payload (§3.5 kind 1): fire-and-forget — no
                        # response rides it (§1.4/§3.4, ADR 0045).
                        continue
                    if w.resp_issued or _waiter_issued_now(k, wi):
                        continue
                    ready = max(
                        w.accept_cycle + s._cfg_l2_hit_lat,
                        m.fill_done_cycle + 1,
                    )
                    if s._state_cycle < ready:
                        continue
                    fault = m.fault
                    # Only load waiters are resp-bound (§3.4, ADR 0045):
                    # the legacy scalar-store completion path is DELETED
                    # with the kind-4 branch (dead-path deletion 2026-11-08);
                    # drain payloads never reach here (skipped above).
                    if load_budget == 0 or not s.l1d_pl2_load_resp.rdy():
                        continue
                    # R3 (2026-11-01): answer the FRESH line content —
                    # committed/pending store merges (incl. ZERO) win over
                    # the in-flight fill data (a coalesced load that fills
                    # from stale memory must answer post-merge bytes).
                    if fresh is None:
                        fresh = _fresh_line(m.line_addr, m.fill_data)
                    data = 0 if fault else _extract_bytes(
                        fresh,
                        _byte_off_of(w.phys_addr),
                        w.size,
                    )
                    s.l1d_pl2_load_resp(
                        _make_load_resp(
                            idx=w.idx,
                            is_frag1=w.is_frag1,
                            data=data,
                            fault=fault,
                            cflow_hint=w.cflow_hint,
                            phys_addr=w.phys_addr,
                            size=w.size,
                        )
                    )
                    load_budget -= 1
                    s._next_waiter_issued[
                        s._next_waiter_issued_count
                    ] = (k, wi)
                    s._next_waiter_issued_count += 1

            # (4) MSHR retirement (all resp_issued and push done)
            for k in range(s._cfg_num_mshrs):
                m = s._state_mshr[k]
                if not m.valid:
                    continue
                all_issued = True
                for wi in range(s._cfg_max_waiters):
                    if wi >= m.num_waiters:
                        break
                    if m.waiters[wi].drain_mask != 0:
                        # Drain payloads are never resp-bound (§3.4) —
                        # their effect IS the install merge, so the entry
                        # frees only after it (§6.1: FREE is a PUSH_PENDING
                        # transition).
                        if m.state < ST_PUSH_PENDING:
                            all_issued = False
                            break
                        continue
                    if not (
                        m.waiters[wi].resp_issued
                        or _waiter_issued_now(k, wi)
                    ):
                        all_issued = False
                        break
                push_ok = (
                    not m.push_needed
                    or m.push_done
                    or _push_event_match(m.line_addr, m.push_enq_cycle)
                )
                if all_issued and push_ok:
                    s._next_mshr_free[s._next_mshr_free_count] = k
                    s._next_mshr_free_count += 1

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
                s._state_drain_err_sticky = False
                s._state_cycle = 0
                s._state_mshr_occ = 0
                s._state_wb_occ = 0
                s._state_nc_occ = 0
                s._state_tok_occ = 0
                s._state_push_occ = 0
                s._state_tok_ptr = 0
                s._pending_load_reqs = _make_pending(s._cfg_read_ports)
                s._pending_store_reqs = _make_pending(s._cfg_write_ports)
                s._pending_ctrl_cmd = None
                s._pending_mem_resp = None
                s._next_mshr_new = _make_pending(s._cfg_intake_slots)
                s._next_mshr_new_count = 0
                s._next_mshr_coalesce = _make_pending(s._cfg_intake_slots)
                s._next_mshr_coalesce_count = 0
                s._next_merge = _make_pending(s._cfg_intake_slots)
                s._next_merge_count = 0
                s._next_arr_valid_clear = _make_pending(s._cfg_req_events)
                s._next_arr_valid_clear_count = 0
                s._next_arr_dirty_clear = _make_pending(s._cfg_req_events)
                s._next_arr_dirty_clear_count = 0
                s._next_plru_touch_intake = _make_pending(s._cfg_intake_slots)
                s._next_plru_touch_intake_count = 0
                s._next_push_upsert_intake = _make_pending(s._cfg_intake_slots)
                s._next_push_upsert_intake_count = 0
                s._next_push_new_intake = 0
                s._next_push_suppress = _make_pending(s._cfg_req_events)
                s._next_push_suppress_count = 0
                s._next_tok_new = _make_pending(s._cfg_req_events)
                s._next_tok_new_count = 0
                s._next_nc_new = _make_pending(s._cfg_intake_slots)
                s._next_nc_new_count = 0
                s._next_wb_cbo = _make_pending(s._cfg_req_events)
                s._next_wb_cbo_count = 0
                s._next_mshr_fillset = None
                s._next_mshr_fault = -1
                s._next_mshr_pushenq = _make_pending(s._cfg_mshr_pushenq_slots)
                s._next_mshr_pushenq_count = 0
                s._next_arr_install = None
                s._next_wb_fill = None
                s._next_wb_free = -1
                s._next_push_upsert_fill = _make_pending(
                    s._cfg_push_upsert_fill_slots
                )
                s._next_push_upsert_fill_count = 0
                s._next_push_new_fill = 0
                s._next_nc_done = None
                s._next_wb_err = False
                s._next_drain_err = False
                s._next_wb_issue = None
                s._next_mshr_issue = None
                s._next_nc_issue = None
                s._next_mem_id_alloc = 0
                s._next_rr_ptr = 0
                s._next_mp_mshr_line = _make_pending(s._cfg_num_mshrs)
                s._next_mp_mshr_line_count = 0
                s._next_mp_issued_line = _make_pending(s._cfg_num_mshrs)
                s._next_mp_issued_line_count = 0
                s._next_mp_wb_line = _make_pending(s._cfg_num_wb_entries)
                s._next_mp_wb_line_count = 0
                s._next_push_send = -1
                s._next_push_accept = None
                s._next_tok_ptr = 0
                s._next_tok_free = _make_pending(s._cfg_req_events)
                s._next_tok_free_count = 0
                s._next_waiter_issued = _make_pending(s._cfg_intake_slots)
                s._next_waiter_issued_count = 0
                s._next_mshr_free = _make_pending(s._cfg_num_mshrs)
                s._next_mshr_free_count = 0
                s._next_nc_free = _make_pending(s._cfg_num_nc_slots)
                s._next_nc_free_count = 0
            else:
                # ---- cursors / flags ----------------------------------
                s._state_mem_id_alloc = s._next_mem_id_alloc
                s._state_rr_ptr = s._next_rr_ptr
                s._state_tok_ptr = s._next_tok_ptr
                if s._next_wb_err:
                    s._state_wb_err_sticky = True
                if s._next_drain_err:
                    s._state_drain_err_sticky = True

                # ---- array writes (§4.4(5): install commits first) ----
                if s._next_arr_install is not None:
                    (inst_i, inst_w, inst_tag, inst_data, inst_dirty) = (
                        s._next_arr_install
                    )
                    s._state_valid[inst_i][inst_w] = True
                    s._state_tag[inst_i][inst_w] = inst_tag
                    s._state_data[inst_i][inst_w] = inst_data
                    s._state_dirty[inst_i][inst_w] = inst_dirty
                    s._state_repl_bits[inst_i] = _plru_touch_bits(
                        s._state_repl_bits[inst_i], inst_w
                    )
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_merge_count:
                        break
                    (mi, mw, mask, value) = s._next_merge[i]
                    s._state_data[mi][mw] = (
                        s._state_data[mi][mw] & ~mask
                    ) | value
                    s._state_dirty[mi][mw] = True
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_plru_touch_intake_count:
                        break
                    (ti, tw) = s._next_plru_touch_intake[i]
                    s._state_repl_bits[ti] = _plru_touch_bits(
                        s._state_repl_bits[ti], tw
                    )
                for i in range(s._cfg_req_events):
                    if i >= s._next_arr_dirty_clear_count:
                        break
                    (di, dw) = s._next_arr_dirty_clear[i]
                    s._state_dirty[di][dw] = False
                for i in range(s._cfg_req_events):
                    if i >= s._next_arr_valid_clear_count:
                        break
                    (vi, vw) = s._next_arr_valid_clear[i]
                    s._state_valid[vi][vw] = False

                # ---- MSHR table ---------------------------------------
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_mshr_new_count:
                        break
                    (slot, entry) = s._next_mshr_new[i]
                    s._state_mshr[slot] = entry
                    s._state_mshr_occ += 1
                if s._next_mshr_fillset is not None:
                    (fslot, fill_data, to_state, is_arrival) = (
                        s._next_mshr_fillset
                    )
                    m = s._state_mshr[fslot]
                    m.fill_data = fill_data
                    m.state = to_state
                    if is_arrival:
                        m.fill_done_cycle = s._state_cycle
                if s._next_mshr_fault >= 0:
                    m = s._state_mshr[s._next_mshr_fault]
                    m.fault = 1
                    m.push_needed = False
                    m.push_done = True
                    m.state = ST_PUSH_PENDING
                    m.fill_done_cycle = s._state_cycle
                if s._next_mshr_issue is not None:
                    (issue_slot, issue_id) = s._next_mshr_issue
                    m = s._state_mshr[issue_slot]
                    m.state = ST_MEM_ISSUED
                    m.mem_id = issue_id
                for i in range(s._cfg_mshr_pushenq_slots):
                    if i >= s._next_mshr_pushenq_count:
                        break
                    s._state_mshr[
                        s._next_mshr_pushenq[i]
                    ].push_enq_cycle = s._state_cycle
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_mshr_coalesce_count:
                        break
                    (cslot, waiter, push_bump) = s._next_mshr_coalesce[i]
                    m = s._state_mshr[cslot]
                    if push_bump:
                        m.push_needed = True
                    m.waiters[m.num_waiters] = waiter
                    m.num_waiters += 1
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_waiter_issued_count:
                        break
                    (wslot, wi) = s._next_waiter_issued[i]
                    s._state_mshr[wslot].waiters[wi].resp_issued = True
                # push-gate events (accept / P8 suppression release)
                if s._next_push_accept is not None:
                    (eline, ecyc) = s._next_push_accept
                    for k in range(s._cfg_num_mshrs):
                        m = s._state_mshr[k]
                        if (
                            m.valid
                            and m.line_addr == eline
                            and m.push_needed
                            and m.push_enq_cycle < ecyc
                        ):
                            m.push_done = True
                for i in range(s._cfg_req_events):
                    if i >= s._next_push_suppress_count:
                        break
                    (eline, ecyc) = s._next_push_suppress[i]
                    for k in range(s._cfg_num_mshrs):
                        m = s._state_mshr[k]
                        if (
                            m.valid
                            and m.line_addr == eline
                            and m.push_needed
                            and m.push_enq_cycle < ecyc
                        ):
                            m.push_done = True
                for i in range(s._cfg_num_mshrs):
                    if i >= s._next_mshr_free_count:
                        break
                    s._state_mshr[s._next_mshr_free[i]] = _make_mshr_entry()
                    s._state_mshr_occ -= 1

                # ---- writeback buffer ---------------------------------
                if s._next_wb_free >= 0:
                    s._state_wb_buf[s._next_wb_free] = _make_wb_entry()
                    s._state_wb_occ -= 1
                if s._next_wb_fill is not None:
                    (wslot, wbe) = s._next_wb_fill
                    s._state_wb_buf[wslot] = wbe
                    s._state_wb_occ += 1
                for i in range(s._cfg_req_events):
                    if i >= s._next_wb_cbo_count:
                        break
                    (wslot, wbe) = s._next_wb_cbo[i]
                    s._state_wb_buf[wslot] = wbe
                    s._state_wb_occ += 1
                if s._next_wb_issue is not None:
                    (wslot, wbe_id) = s._next_wb_issue
                    wbe = s._state_wb_buf[wslot]
                    wbe.issued = True
                    wbe.mem_id = wbe_id

                # ---- NC slots ------------------------------------------
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_nc_new_count:
                        break
                    (nslot, nc) = s._next_nc_new[i]
                    s._state_nc_slot[nslot] = nc
                    s._state_nc_occ += 1
                if s._next_nc_issue is not None:
                    (nslot, nc_id) = s._next_nc_issue
                    nc = s._state_nc_slot[nslot]
                    nc.issued = True
                    nc.mem_id = nc_id
                if s._next_nc_done is not None:
                    (nslot, rdata, rerr) = s._next_nc_done
                    nc = s._state_nc_slot[nslot]
                    nc.done = True
                    nc.resp_data = rdata
                    nc.resp_error = rerr
                for i in range(s._cfg_num_nc_slots):
                    if i >= s._next_nc_free_count:
                        break
                    s._state_nc_slot[s._next_nc_free[i]] = _make_nc_slot()
                    s._state_nc_occ -= 1

                # ---- push queue (frees first, then upserts) -----------
                if s._next_push_send >= 0:
                    s._state_push_q[s._next_push_send] = _make_push_entry()
                    s._state_push_occ -= 1
                for k in range(s._cfg_push_queue_depth):
                    e = s._state_push_q[k]
                    if not e.valid:
                        continue
                    for i in range(s._cfg_req_events):
                        if i >= s._next_push_suppress_count:
                            break
                        (eline, _ecyc) = s._next_push_suppress[i]
                        if eline == e.line_addr:
                            e.suppress = True
                            s._state_push_q[k] = _make_push_entry()  # P8
                            s._state_push_occ -= 1
                            break
                for i in range(s._cfg_push_upsert_fill_slots):
                    if i >= s._next_push_upsert_fill_count:
                        break
                    (line_addr, line_data) = s._next_push_upsert_fill[i]
                    k = _push_upsert_slot(line_addr)
                    assert k >= 0, (
                        "PL2CacheCL: push upsert with a full queue (R2)"
                    )
                    e = s._state_push_q[k]
                    if e.valid:
                        e.line_data = line_data
                        e.upd_cycle = s._state_cycle
                    else:
                        e = _make_push_entry()
                        e.valid = True
                        e.line_addr = line_addr
                        e.line_data = line_data
                        e.enq_cycle = s._state_cycle
                        e.upd_cycle = s._state_cycle
                        s._state_push_q[k] = e
                        s._state_push_occ += 1
                for i in range(s._cfg_intake_slots):
                    if i >= s._next_push_upsert_intake_count:
                        break
                    (line_addr, line_data) = s._next_push_upsert_intake[i]
                    k = _push_upsert_slot(line_addr)
                    assert k >= 0, (
                        "PL2CacheCL: push upsert with a full queue (R2)"
                    )
                    e = s._state_push_q[k]
                    if e.valid:
                        e.line_data = line_data
                        e.upd_cycle = s._state_cycle
                    else:
                        e = _make_push_entry()
                        e.valid = True
                        e.line_addr = line_addr
                        e.line_data = line_data
                        e.enq_cycle = s._state_cycle
                        e.upd_cycle = s._state_cycle
                        s._state_push_q[k] = e
                        s._state_push_occ += 1

                # ---- response tokens ----------------------------------
                for i in range(s._cfg_req_events):
                    if i >= s._next_tok_new_count:
                        break
                    (tslot, tok) = s._next_tok_new[i]
                    s._state_resp_tok[tslot] = tok
                    s._state_tok_occ += 1
                if s._next_push_accept is not None:
                    (eline, ecyc) = s._next_push_accept
                    for k in range(s._cfg_resp_slots):
                        t = s._state_resp_tok[k]
                        if (
                            t.valid
                            and t.gate_line == eline
                            and t.gate_cycle < ecyc
                        ):
                            t.gate_ok = True
                for i in range(s._cfg_req_events):
                    if i >= s._next_push_suppress_count:
                        break
                    (eline, ecyc) = s._next_push_suppress[i]
                    for k in range(s._cfg_resp_slots):
                        t = s._state_resp_tok[k]
                        if (
                            t.valid
                            and t.gate_line == eline
                            and t.gate_cycle < ecyc
                        ):
                            t.gate_ok = True
                if s._next_wb_issue is not None:
                    (wslot, _wmid) = s._next_wb_issue
                    for k in range(s._cfg_resp_slots):
                        t = s._state_resp_tok[k]
                        if t.valid and t.gate_wb == wslot:
                            t.gate_ok = True
                for i in range(s._cfg_req_events):
                    if i >= s._next_tok_free_count:
                        break
                    s._state_resp_tok[s._next_tok_free[i]] = _make_resp_token()
                    s._state_tok_occ -= 1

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

        Cost (R8): one compare per occupied staging slot, the assoc-wide
        tag CAM, and one compare per MSHR slot — the waiter walk only runs
        for STORE-class entries of this line and stops at `num_waiters`, so
        it never touches the 16 x 8 MSHR/waiter matrix.
        """
        la = line_addr & ~(s._cfg_cache_line_width - 1)
        index = (la >> s._cfg_block_offset_width) & (
            (1 << s._cfg_index_width) - 1
        )
        tag = la >> (s._cfg_block_offset_width + s._cfg_index_width)
        line = None
        way = -1
        # Staged fill install supersedes the arrays (freshest commit).
        if s._next_arr_install is not None:
            (inst_i, inst_w, inst_tag, inst_data, _inst_dirty) = (
                s._next_arr_install
            )
            if inst_i == index and inst_tag == tag:
                line = inst_data
                way = inst_w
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
        for i in range(s._cfg_intake_slots):
            if i >= s._next_merge_count:
                break
            (mi, mw, mask, value) = s._next_merge[i]
            if mi == index and mw == way:
                line = (line & ~mask) | value
        # (b) store requests accepted into the intake slots, unprocessed.
        for k in range(s._cfg_write_ports):
            req = s._pending_store_reqs[k]
            if req is None:
                continue
            if req.line_mask != 0:
                # Drain write (§3.5 kind 1): masked cacheline bytes.
                if (req.phys_addr & ~(s._cfg_cache_line_width - 1)) != la:
                    continue
                line = s._merge_masked(line, req.line_mask, req.line_data)
                continue
            # Scalar beats carry no cacheable store bytes (kind 2/3 only —
            # §3.5 step 4; the legacy scalar overlay arm is deleted with
            # the kind-4 branch).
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
                if w.drain_mask != 0:
                    line = s._merge_masked(line, w.drain_mask, w.data)
        return line

    def peek_fresh(s, line_addr: int) -> Optional[Tuple[int, int]]:
        """Return ``(data, cover_mask)`` — the per-byte-lane freshest view
        of `line_addr` (byte *i* at bits [8i+7:8i]) INCLUDING
        non-resident pending-store bytes (P3R point-of-walk-read
        composition contract, revision round 1).

        Unlike ``peek_line`` (which answers None for a line the arrays do
        not hold), this view covers every store byte the block holds:
        STORE-class MSHR waiters (committed + this tick's staged
        coalesces), store requests still in the intake slots, and this
        tick's staged intake hit merges — on a non-resident line as a
        PARTIAL cover over a zero base (the uncovered lanes fall through
        to the next-freshest source, memory in the walker's PTE-read
        chain).  ``cover_mask`` has bits 8i..8i+7 set for every byte lane
        whose ``data`` byte is authoritative.  Returns None when the
        block holds zero knowledge of the line.

        Pending-store bytes apply in AGE order (oldest first, freshest
        wins per lane): MSHR waiters -> intake slots -> staged merges.
        Callers order this block's ``up_once_intake`` before the peek so
        the staged arms are this-tick-fresh and the age order is sound
        (the same U-ordering rule the walker's peek chain declares).
        """
        la = line_addr & ~(s._cfg_cache_line_width - 1)
        index = (la >> s._cfg_block_offset_width) & (
            (1 << s._cfg_index_width) - 1
        )
        tag = la >> (s._cfg_block_offset_width + s._cfg_index_width)
        line = None
        way = -1
        # Staged fill install supersedes the arrays (freshest commit) —
        # same base rule as peek_line.
        if s._next_arr_install is not None:
            (inst_i, inst_w, inst_tag, inst_data, _inst_dirty) = (
                s._next_arr_install
            )
            if inst_i == index and inst_tag == tag:
                line = inst_data
                way = inst_w
        if line is None:
            for w in range(s._cfg_assoc):
                if (
                    s._state_valid[index][w]
                    and s._state_tag[index][w] == tag
                ):
                    line = s._state_data[index][w]
                    way = w
                    break
        full = (1 << (s._cfg_cache_line_width * 8)) - 1
        data = line if line is not None else 0
        cover = full if line is not None else 0

        def _apply(byte_mask, line_data):
            nonlocal data, cover
            if byte_mask == 0:
                return
            bits = s._line_mask_to_bits(byte_mask)
            data = (data & ~bits) | (line_data & bits)
            cover |= bits

        # (c) STORE-class MSHR waiters (accepted; merged at install) —
        # the OLDEST pending store bytes; later sources win per lane.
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
                _apply(w.drain_mask, w.data)
        # (c') this tick's staged coalesces into those waiters.
        for i in range(s._cfg_intake_slots):
            if i >= s._next_mshr_coalesce_count:
                break
            (ck, cw, _cb) = s._next_mshr_coalesce[i]
            if cw.is_load:
                continue
            if s._state_mshr[ck].line_addr != la:
                continue
            _apply(cw.drain_mask, cw.data)
        # (b) store requests accepted into the intake slots, unprocessed.
        for k in range(s._cfg_write_ports):
            req = s._pending_store_reqs[k]
            if req is None or req.memory_type != MemoryType.CACHEABLE.value:
                continue
            if req.line_mask != 0 and (
                req.phys_addr & ~(s._cfg_cache_line_width - 1)
            ) == la:
                _apply(req.line_mask, req.line_data)
        # (a) this tick's staged intake hit merges — the NEWEST bytes.
        if way >= 0:
            for i in range(s._cfg_intake_slots):
                if i >= s._next_merge_count:
                    break
                (mi, mw, mask, value) = s._next_merge[i]
                if mi == index and mw == way:
                    data = (data & ~mask) | value
                    cover |= mask
        return (data, cover) if cover else None
