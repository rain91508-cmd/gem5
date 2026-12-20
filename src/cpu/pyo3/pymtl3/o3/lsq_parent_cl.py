"""LSQParentCL — Top-level LSQ wiring DTLBProbeCL + SQStoreCL + LQCoreCL + StoreSetCL.

Spec reference: LSQ_Block_Spec.md (top-level), ADR 0024 Decision 2

Instantiates the 4 LSQ sub-blocks and wires them together:
  - DTLBProbeCL: DTLB translation + VIPT speculative L1 probe
  - SQStoreCL: SQ entries + forwarding CAM + store buffer
  - LQCoreCL: LQ entries + violation detector + D-Cache response
  - StoreSetCL: SSIT/LFST/storeList predictor (ADR 0024 D2 — replaces
    the deleted MemDepUnitCL; LSQ-private, no CallerIfcCL outputs)

External interfaces:
  - execute_load CalleeIfcCL (from ReadOperand)
  - execute_store CalleeIfcCL (from ReadOperand)
  - lsq_execute_resp CallerIfcCL (to WriteBack)
  - commit_stores CalleeIfcCL (from Commit) — ADR 0021 C6: two-stage pipeline
  - violation_signal CallerIfcCL (to IEWControl)

Features implemented (Round 7-10):
  - Split/unaligned access (ADR 0005, ADR 0021 C10)
  - SC/LL/LR/AMO (LSQ_Block_Spec.md §3.9)
  - Barrier/FENCE (LSQ_Block_Spec.md §1.13/§3.12)
  - TLBI integration (ADR 0013)
  - Multi-thread support (MaxThreads ≥ 1)
"""

import os
import sys
_C = {"checks": 0, "seq_older": 0, "slot_older": 0, "mismatch": 0}


_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    Bits1,
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    InPort,
    M,
    U,
    update_ff,
    update_once,
)

from typing import List, Optional

from dataclasses import dataclass, field

from .interfaces.compute_result_ifc import VecValue


@dataclass
class InsertLoadSlot:
    """R-5 (B.3): the typed form of a buffered insert_load request
    (was a free-form dict in pending_insert_load_slots)."""

    lq_idx: int = 0
    seqnum: int = 0
    tid: int = 0
    pc: int = 0
    strictly_ordered: bool = False
    is_atomic: bool = False
    mem_size: int = 0
    is_lr: bool = False
    is_signed: bool = False
    is_data_prefetch: bool = False
    is_acquire: bool = False
    sq_idx: int = 0
    force_virt: bool = False
    dest_phys_reg: int = 0
    dest_valid: bool = True
    rob_idx: int = 0
    alloc_no: int = 0
    dispatch_slot: int = -1
    sre_id: int = 0
    producer_sq_idx: int = 0
    sq_snap: int = 0
    processed: bool = False


@dataclass
class InsertStoreSlot:
    """R-5 (B.3): the typed form of a buffered insert_store request
    (was a free-form dict in pending_insert_store_slots)."""

    sq_idx: int = 0
    seqnum: int = 0
    tid: int = 0
    pc: int = 0
    is_atomic: bool = False
    mem_size: int = 0
    is_sc: bool = False
    is_release: bool = False
    dest_phys_reg: int = 0
    dest_valid: bool = True
    amo_op: str = ""
    is_fence_store: bool = False
    is_barrier: bool = False
    force_virt: bool = False
    rob_idx: int = 0
    alloc_no: int = 0
    dispatch_slot: int = -1
    ssid: int = 0
    non_spec: bool = False
    cache_maintenance: bool = False
    cbo_type: int = 0
    producer_seq: int = 0
    producer_sq_idx: int = 0
    processed: bool = False

@dataclass
class PendingExecSlot:
    """BT2-2: the typed form of a buffered execute-fields slot
    (was a free-form dict in pending_exec_load_slots /
    pending_exec_store_addr / pending_exec_store_data /
    pending_exec_vec_load_slots / pending_exec_vec_store_slots;
    the five births carry per-flow key subsets - the union
    lives here, with the .get-era defaults)."""

    lq_idx: int = 0
    sq_idx: int = 0
    vaddr: int = 0
    data: int = 0
    eff_addrs: Optional[List[int]] = None
    elem_size: int = 0
    old_vd: VecValue = 0
    vec_store_data: Optional[List[int]] = None
    tid: int = 0
    squashed: bool = False
    predicated: bool = False
    cluster_id: int = 0
    iq_local_id: int = 0
    seqnum: int = 0
    store_uop: str = ""
    processed: bool = False


@dataclass
class VecWalker:
    """BT2-2: the typed form of one vector load walker's state
    (was the 14-key dict born at the walker claim in
    up_process; dc_fault carries the DCache fault CODE (int),
    matching its birth and LoadDCacheResp.fault)."""

    lq_idx: int = 0
    tid: int = 0
    eff_addrs: List[int] = field(default_factory=list)
    elem_size: int = 0
    cursor: int = 0
    assembled: VecValue = 0
    cluster_id: int = 0
    iq_local_id: int = 0
    seqnum: int = 0
    phase: str = ""
    xlate_inflight: bool = False
    paddr: int = 0
    dc_data: int = 0
    dc_fault: int = 0


from .dtlb_probe_cl import (
    DTLBProbeCL,
    DTLBProbeCfg,
    DTLBProbeResult,
)
from .interfaces.lsq_types import SplitRecord
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.fu_complete_ifc import (
    LSQExecuteRespBundle,
    VecLsuPayload,
)
from .interfaces.lsq_dcache_ifc import (
    CboType,
    LoadDCacheResp,
    LoadToDCacheReq,
    StoreDCacheResp,
    VAProbeResp,
)
from .interfaces.types import (
    FaultInfo,
    as_fault_info,
)
from .lq_core_cl import LQCoreCL, LQCoreCfg
from .params import O3Params as P
from .sq_store_cl import SQStoreCL, SQStoreCfg
from .store_set_cl import StoreSetCL, StoreSetCfg



# V-3b: cflow_hint marker for walker-issued load requests
# (LoadDCacheResp echoes it; scalar hints are entry indices,
# far below this base).  hint = base + walker slot.
_VEC_WALKER_HINT_BASE = 1 << 30

@dataclass(frozen=True)
class LSQParentCfg:
    lq_size: int = P.LQSize
    sq_size: int = P.SQSize
    max_threads: int = P.MaxThreads
    load_ports: int = P.LoadPorts
    store_addr_ports: int = P.storeAddrPorts
    store_data_ports: int = P.storeDataPorts
    load_insert_ports: int = P.LoadInsertPorts
    store_insert_ports: int = P.StoreInsertPorts
    LSQDepCheckShift: int = 0
    ISS_LAT: int = P.ISS_LAT
    L1_HIT_LAT: int = P.L1_HIT_LAT
    L2_HIT_LAT: int = P.L2_HIT_LAT
    ResponseBufferDepth: int = P.ResponseBufferDepth
    DcacheReadPorts: int = P.DcacheReadPorts
    l1_shift_depth_override: int = -1
    l2_shift_depth_override: int = -1
    lrsc_reservation_set_size_exp: int = P.LRSCReservationSetSizeExp


class LSQParentCL(Component):
    """LSQ Parent: wires DTLBProbeCL + SQStoreCL + LQCoreCL."""

    def _insert_load(s,
        seqnum,
        tid,
        pc,
        strictly_ordered=False,
        is_atomic=False,
        mem_size=0,
        is_lr=False,
        is_data_prefetch=False,
        # ADR 0041: is_fence_load (ADR 0029) removed — FENCE no
        # longer allocates an LQ entry at all.
        dest_phys_reg=0,
        # ACT4 x0-poison fix (ruled (a)): dest-existence bit,
        # stamped by Dispatch from the renamed dest list.
        # Default True = legacy callers (block tests) that pass a
        # dest_phys_reg without the bit keep today's writeback
        # behavior; Dispatch always stamps it explicitly.
        dest_valid=True,
        is_signed=False,
        is_acquire=False,  # rv64ua: aq acquire barrier (Tier-2)
        sq_idx=-1,  # rv64ua: paired AMO SQ entry / ADR 0041: for a
        # plain aq load, the SQ barrier placeholder's sq_idx (the
        # AMO-pair analogy — the disable fires from this handle).
        force_virt=False,  # Hypervisor: hlv/hsv two-stage walk
        rob_idx=0,  # P1: ROB slot index (identity key for WB/ROB)
        alloc_no=0,  # P7: alloc position (range-check key)
        # Design C: within-bundle program-order slot
        # (Dispatch's view_idx). -1 = not supplied (loud error
        # if a same-cycle pair is ever evaluated with it).
        dispatch_slot=-1,
        # SRE-cancel (B): the load's SRE id (Dispatch threads it from
        # the rename bundle; -1 = not supplied).
        sre_id=-1,
    ):
        # LSQ refactor (batch 3): per-thread capacity hard-raise —
        # the exact enforcement.  #122 rev 2: the base term is the
        # EXACT committed count (cap - lq_core.state_lq_count), not a
        # register sampled at the edge, so the guard is exact even
        # under same-cycle bursts once _outstanding is folded in.
        _outstanding = sum(
            1
            for _sl in s.pending_insert_load_slots
            if _sl is not None and _sl.tid == tid
        )
        _free = s.free_lq_entries(tid)
        if _free - _outstanding < 1:
            raise RuntimeError(
                "insert_load: LQ per-thread capacity exceeded "
                f"(tid={tid} "
                f"free={_free} "
                f"outstanding={_outstanding}) — Dispatch must gate "
                "inserts on the bc_free_lq_entries broadcast"
            )
        _slot_p = None
        for _p in range(s.cfg_load_insert_ports):
            if s.pending_insert_load_slots[_p] is None:
                _slot_p = _p
                break
        if _slot_p is None:
            raise RuntimeError(
                "insert_load: no free pending slot though rdy() "
                "claimed one (caller ignored rdy)"
            )
        # Batch3-fix: same-cycle multi-insert offset — several
        # inserts may be buffered this cycle before
        # state_lq_alloc commits in up_clear; without the shift
        # they would all compute the SAME lq_idx.
        lq_idx = tid * s.cfg_lq_per_thread + (
            s.state_lq_alloc[tid] + _outstanding
        ) % s.cfg_lq_per_thread
        # C2: StoreSet prediction at dispatch (Spec §1.1, ADR 0024 D2).
        # check_inst is a plain method (combinational SSIT+LFST read),
        # NOT a CalleeIfcCL — called directly, returns 3-tuple
        # (valid, ssid, producer_sq_idx) per ADR 0024 D5 REVERSAL
        # (3rd return is now sq_idx, was seqnum).  The load needs the
        # producer_sq_idx (for set_dependent direct-index); the producer
        # seqnum (recycle-guard tag) is snapshotted in up_process from
        # sq[producer_sq_idx].seqnum (producer guaranteed alive: LFST
        # valid ⟺ not translated).  The ssid is used by insert_store
        # → populate_lfst at dispatch.
        valid, _ssid, producer_sq_idx = s.store_set.check_inst(pc)
        s.pending_insert_load_slots[_slot_p] = InsertLoadSlot(
            lq_idx=lq_idx,
            seqnum=seqnum,
            tid=tid,
            pc=pc,
            strictly_ordered=strictly_ordered,
            is_atomic=is_atomic,  # H4: ADR 0024 D3
            mem_size=mem_size,  # N2: ADR 0024 D6
            is_lr=is_lr,  # N2: ADR 0024 D6
            is_signed=is_signed,
            is_data_prefetch=is_data_prefetch,  # GAP-R3-2
            is_acquire=is_acquire,  # rv64ua
            sq_idx=sq_idx,  # rv64ua
            force_virt=force_virt,  # Hypervisor
            dest_phys_reg=dest_phys_reg,  # Bug 5
            dest_valid=dest_valid,  # ACT4 x0-poison fix
            rob_idx=rob_idx,  # P1
            alloc_no=alloc_no,  # P7
            dispatch_slot=dispatch_slot,  # Design C
            sre_id=sre_id,  # SRE-cancel (B)
            producer_sq_idx=producer_sq_idx if valid else 0,
            sq_snap=0,  # Design B; computed in up_process
            processed=False,
        )
        return lq_idx


    def _insert_store(s,
        seqnum,
        tid,
        pc,
        is_atomic=False,
        mem_size=0,
        is_sc=False,
        is_fence_store=False,
        cache_maintenance=False,
        cbo_type=0,
        is_release=False,  # rv64ua: aq/rl release barrier (Tier-2)
        barrier=False,  # ADR 0041: SQ barrier anchor bit (FENCE/aq
        # placeholder: with is_fence_store=True; rl store: on the
        # real entry — no extra placeholder).
        dest_phys_reg=0,  # rv64ua: SC result dest (0/1) writeback
        # ACT4 x0-poison fix (ruled (a)): SC result dest-existence
        # bit (see insert_load's twin).  Default True = legacy
        # callers; Dispatch stamps it explicitly (False for
        # non-SC stores and for an x0-dest SC).
        dest_valid=True,
        amo_op="",  # rv64ua: AMO op (from mnemonic at dispatch)
        force_virt=False,  # Hypervisor: hlv/hsv two-stage walk
        rob_idx=0,  # P1: ROB slot index (identity key for WB/ROB)
        alloc_no=0,  # P7: alloc position (range-check key)
        # Design C: within-bundle program-order slot
        # (Dispatch's view_idx). -1 = not supplied (loud error
        # if a same-cycle pair is ever evaluated with it).
        dispatch_slot=-1,
    ):
        # LSQ refactor (batch 3): per-thread capacity hard-raise
        # (see insert_load; #122 rev 2: exact committed base term).
        _outstanding = sum(
            1
            for _sl in s.pending_insert_store_slots
            if _sl is not None and _sl.tid == tid
        )
        _free = s.free_sq_entries(tid)
        if _free - _outstanding < 1:
            raise RuntimeError(
                "insert_store: SQ per-thread capacity exceeded "
                f"(tid={tid} "
                f"free={_free} "
                f"outstanding={_outstanding}) — Dispatch must gate "
                "inserts on the bc_free_sq_entries broadcast"
            )
        _slot_p = None
        for _p in range(s.cfg_store_insert_ports):
            if s.pending_insert_store_slots[_p] is None:
                _slot_p = _p
                break
        if _slot_p is None:
            raise RuntimeError(
                "insert_store: no free pending slot though rdy() "
                "claimed one (caller ignored rdy)"
            )
        # Batch3-fix: same-cycle multi-insert offset (see the
        # insert_load twin comment).
        sq_idx = tid * s.cfg_sq_per_thread + (
            s.state_sq_alloc[tid] + _outstanding
        ) % s.cfg_sq_per_thread
        # C2: StoreSet prediction at dispatch (Spec §1.1, ADR 0024 D2).
        # check_inst is a plain method (combinational SSIT+LFST read),
        # NOT a CalleeIfcCL — called directly, returns 3-tuple
        # (valid, ssid, producer_sq_idx) per ADR 0024 D5 REVERSAL
        # (3rd return is now sq_idx, was seqnum).  The store needs its
        # OWN ssid (for populate_lfst at dispatch + clear_lfst at
        # translation); the producer_sq_idx is informational (stores
        # don't stall on StoreSet predictions — only loads do).
        valid, ssid, _producer_sq_idx = s.store_set.check_inst(pc)
        # SQ entry's predicted_producer_seq is informational-only (not
        # read by any mechanism); check_inst no longer returns a seqnum,
        # so this stays 0.  The producer_sq_idx is captured for the SQ
        # entry's predicted_producer_sq_idx field (debug).
        # ADR 0024 D5 REVERSAL: store the SSID regardless of valid
        # (the SSID is needed by clear_lfst at translation even if
        # LFST is not currently populated — a prior same-SSID store
        # may have populated it).  ssid=0 means no SSIT entry for this
        # PC (no prediction possible → populate/clear skipped).
        # rv64ua (D2): PLAIN atomics are SPECULATIVE — drop the blanket
        # non_spec. Only SC (dest 0/1 produced at writeback => canWB must
        # not wait for commit) and fences keep the commit-gated path.
        s.pending_insert_store_slots[_slot_p] = InsertStoreSlot(
            sq_idx=sq_idx,
            seqnum=seqnum,
            tid=tid,
            pc=pc,
            is_atomic=is_atomic,
            mem_size=mem_size,  # N2: ADR 0024 D6,
            is_sc=is_sc,  # N2: ADR 0024 D6,
            is_release=is_release,  # rv64ua,
            dest_phys_reg=dest_phys_reg,  # rv64ua SC,
            dest_valid=dest_valid,  # ACT4 x0-poison fix,
            # R33: AMO-op name is a string protocol token shared across
            # dispatch_cl -> this slot -> sq_store_cl.  cl_check: allow=R33
            amo_op=amo_op,  # rv64ua,
            is_fence_store=is_fence_store,  # ADR 0029,
            is_barrier=barrier,  # ADR 0041,
            force_virt=force_virt,  # Hypervisor,
            rob_idx=rob_idx,  # P1,
            alloc_no=alloc_no,  # P7,
            dispatch_slot=dispatch_slot,  # Design C,
            ssid=ssid,  # ADR 0024 D5 (N1),
            non_spec=is_sc or is_fence_store,  # C4 / D2,
            cache_maintenance=cache_maintenance,  # ADR 0018,
            cbo_type=cbo_type,  # ADR 0018,
            producer_seq=0,  # C2 (informational, stays 0),
            producer_sq_idx=_producer_sq_idx if valid else 0,
            processed=False,
        )
        return sq_idx


    def construct(s, cfg: LSQParentCfg = LSQParentCfg()):
        s.cfg_lq_size = cfg.lq_size
        s.cfg_sq_size = cfg.sq_size
        s.cfg_max_threads = cfg.max_threads
        # ADR 0033 §12 Q15: speculation timing params forwarded to LQCoreCL.
        s.cfg_ISS_LAT = cfg.ISS_LAT
        s.cfg_L1_HIT_LAT = cfg.L1_HIT_LAT
        s.cfg_L2_HIT_LAT = cfg.L2_HIT_LAT
        s.cfg_ResponseBufferDepth = cfg.ResponseBufferDepth
        s.cfg_DcacheReadPorts = cfg.DcacheReadPorts  # Batch 6
        # H2 (Spec §1.2): per-port execute pending arrays indexed
        # [0..LoadPorts-1] / [0..storeAddrPorts-1] so the IQ may issue up to
        # LoadPorts/storeAddrPorts memory ops per cycle.  Each slot is None (free)
        # or a dict with all execute fields.  rdy() checks "any slot is None".
        s.cfg_load_ports = cfg.load_ports
        s.cfg_store_addr_ports = cfg.store_addr_ports
        s.cfg_store_data_ports = cfg.store_data_ports
        # LSQ refactor (batch 3): multi-slot insert buffer widths.
        s.cfg_load_insert_ports = cfg.load_insert_ports
        s.cfg_store_insert_ports = cfg.store_insert_ports
        # ADR 0022: bit-field tag encoding [is_sq:1][is_frag1:1][idx:N].
        # N = ceil(log2(max(LQSize, SQSize))) — 5 for size=32.
        s.cfg_tag_n = max(1, (max(cfg.lq_size, cfg.sq_size) - 1).bit_length())
        # Per-thread partition sizes (Spec §2.1)
        if cfg.max_threads > 0:
            s.cfg_lq_per_thread = cfg.lq_size // cfg.max_threads
            s.cfg_sq_per_thread = cfg.sq_size // cfg.max_threads
        else:
            s.cfg_lq_per_thread = cfg.lq_size
            s.cfg_sq_per_thread = cfg.sq_size

        # --- Sub-blocks (real components) ---
        # P1 R30 (2026-08-11): every sub-block CalleeIfcCL port is now
        # exposed at parent level via checker-recognized forms (//= or
        # s.X = s.child.port 1-level aliases) — the per-instantiation
        # allow=R30 suppressions are removed.
        s.dtlb_probe = DTLBProbeCL(
            cfg=DTLBProbeCfg(
                lq_size=cfg.lq_size,
                sq_size=cfg.sq_size,
                max_threads=cfg.max_threads,
                DTLBPorts=P.DTLBPorts,
            )
        )
        # ADR 0028: cfg_done_notify_gate removed (C5 fu_or_lsq_done scan eliminated).
        # Batch 8: pass the INDEPENDENT DependentBroadcastWidth to bound
        # up_once_dependents_broadcast (decoupled from cfg_load_ports).
        s.sq_store = SQStoreCL(
            cfg=SQStoreCfg(
                sq_size=cfg.sq_size,
                max_threads=cfg.max_threads,
                sq_complete_pop_width=P.SQCompletePopWidth,
                lq_size=P.LQSize,
                DependentBroadcastWidth=P.DependentBroadcastWidth,
                DcacheWritePorts=P.DcacheWritePorts,
                lrsc_reservation_set_size_exp=(
                    cfg.lrsc_reservation_set_size_exp
                ),
            )
        )
        s.lq_core = LQCoreCL(
            cfg=LQCoreCfg(
                lq_size=cfg.lq_size,
                max_threads=cfg.max_threads,
                cache_block_size=64,
                sq_size=cfg.sq_size,
                LSQDepCheckShift=cfg.LSQDepCheckShift,
                ResponseBufferDepth=cfg.ResponseBufferDepth,
                DcacheReadPorts=cfg.DcacheReadPorts,
                ISS_LAT=cfg.ISS_LAT,
                L1_HIT_LAT=cfg.L1_HIT_LAT,
                L2_HIT_LAT=cfg.L2_HIT_LAT,
                l1_shift_depth_override=cfg.l1_shift_depth_override,
                l2_shift_depth_override=cfg.l2_shift_depth_override,
            )
        )
        # ADR 0024 Decision 2 (C2): StoreSetCL — 4th LSQ sub-block.
        # LSQ-private predictor (SSIT/LFST/storeList/clear-counter).
        # No CallerIfcCL outputs — purely reactive.  Trained by
        # s.ss_violation() (called from up_process on LQCoreCL
        # violation detection), queried combinationally by check_inst(pc)
        # at dispatch time (plain method, not CalleeIfcCL), and squashed
        # by s.ss_squash() on ic_squash.
        s.store_set = StoreSetCL(
            cfg=StoreSetCfg(
                SSITSize=P.SSITSize,
                SSITAssoc=P.SSITAssoc,
                LFSTSize=P.LFSTSize,
                store_set_clear_period=P.store_set_clear_period,
                sq_size=cfg.sq_size,
                sq_per_thread=s.cfg_sq_per_thread,
            )
        )  # cl_check: allow=R30

        # --- #122 rev 2: sq_store's has-stores level, routed same-cycle ---
        # The free LQ/SQ counts are NOT routed: they are exact committed-state
        # reads, computed on demand (free_lq_entries / free_sq_entries
        # below).  Only the aggregate `has_stores_to_wb` needs routing,
        # because it ORs sq_store's OWN pendings (pending_commit_stores /
        # pending_store_complete) that this parent cannot read at the edge.
        # sq_store.up_once_publish_status computes the aggregate from its own
        # committed state + own pendings and sends it through
        # status_to_parent into this always-ready setter.
        s._pending_has_wb = False  # construct init; a LEVEL, never a latch

        def _sq_status_method(has_wb):
            # Layer 1: store the fresh level only (R19).  This is a LEVEL
            # refreshed EVERY cycle by sq_store.up_once_publish_status; its
            # reader (up_bc_contribute) does not clear it, and no edge block
            # writes it.
            s._pending_has_wb = has_wb

        s.sq_status_in = CalleeIfcCL(  # cl_check: allow=R20  (a level
            # refreshed every cycle by the child's publish: there is no
            # buffer whose availability rdy could report.)
            method=_sq_status_method, rdy=lambda: True
        )

        # --- Cross-component //= wiring ---
        # #122 rev 2: sq_store publishes its has-stores level
        # (CallerIfcCL -> parent CalleeIfcCL).
        s.sq_store.status_to_parent //= s.sq_status_in
        # LQ queries SQ for forwarding (LQ CallerIfcCL -> SQ CalleeIfcCL)
        s.lq_core.forward_query //= s.sq_store.forward_query
        # SQ triggers violation scan on LQ (SQ CallerIfcCL -> LQ CalleeIfcCL)
        s.sq_store.violation_check //= s.lq_core.violation_check
        # C1: SQ notifies LQ when a store completes its D-Cache writeback
        # (SQ CallerIfcCL -> LQ CalleeIfcCL).  LQ un-stalls loads waiting
        # on a partial-forwarding store that has now completed (Spec §3.6).
        s.sq_store.store_complete_notify //= s.lq_core.store_complete_notify
        # Design B (2026-09-26, plan §14): SQStoreCL pushes (tid, alloc_idx)
        # whenever its per-thread sq_oldest_unscanned changes; LQCoreCL uses
        # it to derive the commit hold (replaces the retired Revision-6b
        # clear_youngest_pointer CAM broadcast).
        s.sq_store.oldest_unscanned_update //= s.lq_core.oldest_unscanned_update
        # C3: SQ broadcasts dependents bit vector to LQ when a store reaches
        # fsm='executed' (SQ CallerIfcCL -> LQ CalleeIfcCL).  LQ decrements
        # pending_producers on matching entries and un-stalls when 0
        # (Spec §1.13, §3.6, ADR 0024 D3).
        s.sq_store.dependents_broadcast //= s.lq_core.dependents_update
        # ADR 0024 D5 REVERSAL (2026-08-05): SQ fires clear_lfst (ssid, sq_idx)
        # to StoreSetCL.clear_lfst when a store enters fsm='translated' (PA
        # known).  This invalidates the LFST entry for that SSID (guard: this
        # sq_idx is still the LFST entry) and removes the storeList entry, so
        # future check_inst calls no longer steer loads at a store whose PA is
        # already known.  Replaces the removed store_executed → issue_store
        # wiring (populate now happens at dispatch via parent_ss_populate_lfst).
        s.sq_store.clear_lfst //= s.store_set.clear_lfst
        # G4: LL/SC reservation clear on snoop ReExec (Spec §3.7, ADR 0021 C4).
        # LQCoreCL fires ll_sc_clear_reservation on snoop hit of is_lr load;
        # SQStoreCL clears its reservation state via clear_reservation.
        # P1 R30: moved out of the `if hasattr` block to top-level so the
        # checker-recognized //= exposure is visible (SQStoreCL always has
        # the clear_reservation port).
        s.lq_core.ll_sc_clear_reservation //= s.sq_store.clear_reservation
        # GAP-4A: LR completion sets reservation
        s.lq_core.set_reservation //= s.sq_store.set_reservation
        # rv64ua (D4): AMO LQ completion → SQStore RMW write-data update.
        s.lq_core.set_amo_data //= s.sq_store.set_amo_data
        # C3: Sub-blocks re-issue DTLB for stale re-translation (Spec §1.11,
        # ADR 0021 C3).  Both wire to dtlb_probe.translate_req (same target
        # as parent_translate_req for initial translation).
        # BT3-B (latent): the wiring was conditional on the sub-block
        # having the port (a C3-implementation-era guard); both
        # sub-blocks have declared `translate_req` unconditionally
        # since C3 landed, so the guard is vacuous -- and the
        # conditional form is not a wiring the generated engine
        # carries (the port dropped out of the child mirrors,
        # leaving the scan's call sites attributeless).  The
        # unconditional form is the same connection in Python.
        s.lq_core.translate_req //= s.dtlb_probe.translate_req
        # G7: SQStoreCL C3 re-translation also wires to DTLB probe.
        s.sq_store.translate_req //= s.dtlb_probe.translate_req

        # R26: CallerIfcCL ports for cross-component calls (replaces direct s.sub.method())
        s.lq_squash_entry = CallerIfcCL(Type=None)
        s.sq_squash_entry = CallerIfcCL(Type=None)
        s.ss_violation = CallerIfcCL(Type=None)
        s.ss_squash = CallerIfcCL(Type=None)
        s.lq_tlbi_inv = CallerIfcCL(Type=None)
        s.sq_tlbi_inv = CallerIfcCL(Type=None)
        s.lq_squash_entry //= s.lq_core.squash_entry
        s.sq_squash_entry //= s.sq_store.squash_entry
        # lsq_execute_resp is an output→output alias (both CallerIfcCL); //= is
        # invalid. Use the C8 alias s.lsq_execute_resp = s.lq_core.lsq_execute_resp
        # (declared below in External CallerIfcCL outputs section).
        s.ss_violation //= s.store_set.violation
        s.ss_squash //= s.store_set.squash
        s.lq_tlbi_inv //= s.lq_core.tlbi_inv
        s.sq_tlbi_inv //= s.sq_store.tlbi_inv

        # --- Parent CallerIfcCL ports //= connected to sub-block CalleeIfcCL ---
        # These let the parent forward requests to sub-blocks without direct
        # method calls (R26 compliant — cl_checker treats //= as connection).
        s.parent_translate_req = CallerIfcCL()
        s.parent_translate_req //= s.dtlb_probe.translate_req

        # Gap 1: translation-epoch bump (serialize-after squash / fence) —
        # fired from the ic_squash handler so pre-squash in-flight
        # translation responses become stale-epoch responses.
        s.dtlb_epoch_bump = CallerIfcCL(Type=None)
        s.dtlb_epoch_bump //= s.dtlb_probe.epoch_bump

        s.parent_lq_insert = CallerIfcCL()
        s.parent_lq_insert //= s.lq_core.insert

        s.parent_sq_insert = CallerIfcCL()
        s.parent_sq_insert //= s.sq_store.insert

        # R26: has_stale CallerIfcCL ports — combinational read-only query
        # returns True if any LQ/SQ entry for tid has has_stale_translation.
        # Wired via //= so parent calls go through CallerIfcCL, not direct
        # sub-component method calls.
        s.lq_has_stale = CallerIfcCL()
        s.lq_has_stale //= s.lq_core.has_stale

        s.sq_has_stale = CallerIfcCL()
        s.sq_has_stale //= s.sq_store.has_stale

        # ADR 0021 C6: commit_stores is a direct-forward CalleeIfcCL (matching
        # commit_loads pattern) → s.sq_store.commit_stores.  The prior wiring
        # (parent_sq_commit //= s.sq_store.store_writeback) bypassed the canWB
        # gate and TSO serialization (storesInFlight).  Spec §3.5/§3.6.
        # commit_stores is defined below in Layer 1 (direct-forward, no pending).

        # DTLB completion path: translate_result -> set_phys_addr on LQ/SQ
        s.parent_lq_set_phys_addr = CallerIfcCL()
        s.parent_lq_set_phys_addr //= s.lq_core.set_phys_addr

        # R2 (2026-11-01, deferred violation repair): the parent's
        # translate_result path re-checks a scan-skipped load against older
        # stores and reports a hit here; LQCoreCL raises the scan's own repair
        # path (sticky+ack, violation_signal with the load as squash target).
        s.parent_lq_deferred_violation = CallerIfcCL()
        s.parent_lq_deferred_violation //= s.lq_core.deferred_violation

        s.parent_sq_set_phys_addr = CallerIfcCL()
        s.parent_sq_set_phys_addr //= s.sq_store.set_phys_addr

        # C3 (R15/R26 fix): CallerIfcCL ports for StoreSet predicted producer
        # dependents/pending_producers setup.  Replaces direct parent writes to
        # s.sq_store.state_sq[...].dependents[...] and
        # s.lq_core.state_lq[...].pending_producers in up_process.
        # Children now own their state writes via CalleeIfcCL methods.
        # ADR 0024 D5 REVERSAL: parent_sq_set_dependent now wires to
        # s.sq_store.set_dependent (direct-index + in-flight check, returns
        # bool); was s.sq_store.set_dependent_by_seq (CAM scan by seqnum).
        s.parent_sq_set_dependent = CallerIfcCL()
        s.parent_sq_set_dependent //= s.sq_store.set_dependent

        s.parent_lq_set_pending_producers = CallerIfcCL()
        s.parent_lq_set_pending_producers //= s.lq_core.set_pending_producers

        # ADR 0024 D5 REVERSAL: CallerIfcCL for populate_lfst — fired at
        # dispatch (up_process processing pending_insert_store_slots) to
        # populate
        # LFST[ssid]=sq_idx + add to storeList.  Replaces the removed
        # store_executed → issue_store firing at fsm='executed'.
        s.parent_ss_populate_lfst = CallerIfcCL()
        s.parent_ss_populate_lfst //= s.store_set.populate_lfst

        # R26: CallerIfcCL for force_complete — routes through an interface
        # port instead of a direct s.lq_core.force_complete(...) sub-component
        # call (5-layer pattern). Used in the squashed-bypass and predicated-
        # false LDA fast paths in up_process. Wired via //= so the call goes
        # through the interface, not a direct child method. The child buffers
        # to pending_force_complete and commits in its own @update_ff
        # (1-cycle deferral safe — load already short-circuited via
        # lsq_execute_resp in the same up_process).
        s.parent_lq_force_complete = CallerIfcCL()
        s.parent_lq_force_complete //= s.lq_core.force_complete

        # P1 class F/G: execute-load fields (vaddr + mem-IQ identity + split)
        # routed through the child's set_execute_fields CalleeIfcCL.
        s.parent_lq_set_execute_fields = CallerIfcCL()
        s.parent_lq_set_execute_fields //= s.lq_core.set_execute_fields
        # P1 class I: execute-store ADDR fields + DATA routed through the
        # child's set_execute_fields / set_store_data CalleeIfcCLs.
        s.parent_sq_set_execute_fields = CallerIfcCL()
        s.parent_sq_set_execute_fields //= s.sq_store.set_execute_fields
        s.parent_sq_set_store_data = CallerIfcCL()
        # V-3b: the vec payload channel into SQStore (the
        # SQ entry gains the list payload - pricing SS3.4).
        s.parent_sq_set_vec_payload = CallerIfcCL()
        s.parent_sq_set_vec_payload //= s.sq_store.set_vec_payload
        s.parent_sq_set_store_data //= s.sq_store.set_store_data
        # P1 class H: squashed-store bypass completion routed through the
        # child's force_complete CalleeIfcCL (mirrors parent_lq_force_complete).
        s.parent_sq_force_complete = CallerIfcCL()
        s.parent_sq_force_complete //= s.sq_store.force_complete
        # Pair-atomicity of AMOs (2026-11-08, lrsc-deadlock fix; spec note in
        # SQStoreCL_SubBlock_Spec.md §3.12): pair-kill hook — when the LQ half
        # takes the C6 squashed-bypass, the paired SQ half resolves the same
        # way (all-or-nothing AMO).
        s.parent_sq_pair_kill = CallerIfcCL()
        s.parent_sq_pair_kill //= s.sq_store.pair_kill
        # P5 trap-carrier LSQ release (option A): the full-credit kill for
        # the carrier's SQ entry (rides SQStoreCL's pending_squash_entries).
        s.parent_sq_trap_release = CallerIfcCL()
        s.parent_sq_trap_release //= s.sq_store.trap_release
        # P1 class B: nonSpecInstReady release routed through the child's
        # non_spec_release CalleeIfcCL (CAM search + non_spec clear + SC
        # canWB + storesToWB increment all owned by SQStoreCL).
        s.parent_sq_non_spec_release = CallerIfcCL()
        s.parent_sq_non_spec_release //= s.sq_store.non_spec_release
        # ADR 0041: the fence_complete caller chain is DELETED (the seqnum
        # CAM is removed; the placeholder is disabled by its trigger's
        # completion event).  The aq disable is routed through the child's
        # disable_barrier CalleeIfcCL instead (sq_idx-keyed).
        s.parent_sq_disable_barrier = CallerIfcCL()
        s.parent_sq_disable_barrier //= s.sq_store.disable_barrier
        # P1 class L: L1/L2 speculation shift-register pushes routed through
        # the child's push_l1_spec / push_l2_spec CalleeIfcCLs (+1 cycle).
        s.parent_lq_push_l1_spec = CallerIfcCL()
        s.parent_lq_push_l1_spec //= s.lq_core.push_l1_spec
        s.parent_lq_push_l2_spec = CallerIfcCL()
        s.parent_lq_push_l2_spec //= s.lq_core.push_l2_spec

        # --- VIPT speculative L1 DTLB/D-Cache ports (LSQP-1 fix, ADR 0015) ---
        # CallerIfcCL outputs: DTLBProbeCL drives these → parent aliases.
        s.dtlb_req = (
            s.dtlb_probe.dtlb_req
        )  # → external DTLB translation request
        s.dcache_va_probe_req = (
            s.dtlb_probe.dcache_va_probe_req
        )  # → L1 VA-indexed probe
        s.dcache_va_probe_pa = (
            s.dtlb_probe.dcache_va_probe_pa
        )  # → L1 PA for tag compare
        # ADR 0059 cancel leg (scoped to LSQ v1 / current implementation):
        # cancelled-probe pair completion (non-PA) → L1D.
        s.dcache_va_probe_cancel = (
            s.dtlb_probe.dcache_va_probe_cancel
        )  # → L1 probe cancellation
        # CalleeIfcCL inputs: direct-forward methods defined below (Layer 1).
        # dtlb_resp, dcache_va_probe_resp — see Layer 1 section.
        # LSQP-1: VIPT speculative L1 path now complete parent→DTLBProbe→external.

        # --- External CallerIfcCL outputs ---
        # C8: Sub-block-driven outputs are aliased to sub-block ports so
        # external callers connect directly to the source. Parent-driven
        # outputs (mdu_violation, tlbi_sync_comp, violation_signal)
        # remain as parent CallerIfcCLs.
        s.lsq_execute_resp = (
            s.lq_core.lsq_execute_resp
        )  # C8: alias to sub-block
        s.dcache_load_pa_req = (
            s.lq_core.dcache_load_pa_req
        )  # C8: alias to sub-block
        s.dcache_store_pa_req = (
            s.sq_store.dcache_store_pa_req
        )  # C8: alias to sub-block
        # C8: violation_signal is owned by LQCoreCL (the detector). Parent
        # aliases it; LQCoreCL fires directly at lines 282-287 (store-on-load)
        # and 342-347 (load-on-load snoop). Parent no longer re-fires.
        s.violation_signal = s.lq_core.violation_signal
        # ADR 0033 §9 Q13 + §10: fu_real_complete — LSQ owns LDA completion.
        # C8 alias to sub-block: LQCoreCL fires at D-Cache response,
        # split-merge, and forward-hit sites. Parent's up_process fires at
        # Q13 squashed LDA fast path and translation-fault sites directly on
        # this aliased port (works because alias makes s.fu_real_complete IS
        # s.lq_core.fu_real_complete — same Python object).
        s.fu_real_complete = s.lq_core.fu_real_complete
        # ADR 0033 §10 Primary path: sb_setReg — LSQ owns sb_setReg for LDA
        # dest reg writes, fired at cycle N (same cycle as fu_real_complete).
        # C8 alias to sub-block: LQCoreCL fires at D-Cache response,
        # split-merge, and forward-hit sites. Parent's up_process fires at
        # translation-fault sites directly on this aliased port.
        # Q13 squashed LDA fast path SUPPRESSES sb_setReg (no dest write).
        s.sb_setReg = s.lq_core.sb_setReg
        # rv64ua: SC result + wakeup outputs (SC write dependency) — the SQStore
        # fires the SC 0/1 result to WriteBack and deallocs/wakes the SC's IQ
        # entry + scoreboard, mirroring the LQCore ports. Direct CallerIfcCL //=
        # CallerIfcCL is invalid (output→output); bridge each SQStore output via
        # a forwarding CalleeIfcCL that re-fires on the parent's shared ports.

        def _sq_store_resp_fwd(bundle):
            s.lsq_execute_resp(bundle)

        def _sq_store_fu_real_fwd(cluster_id, iq_local_id):
            s.fu_real_complete(cluster_id, iq_local_id)

        def _sq_store_sb_fwd(dest_phys_reg):
            s.sb_setReg(dest_phys_reg)

        # V-3b: SQStore's vec walk fires its per-element
        # translation requests through this bridge (the
        # resp-bridge pattern): the parent composes the SQ
        # tag + era record and fires parent_translate_req,
        # exactly as its own STA path does.
        def _sq_vec_translate_bridge_method():
            def method(sq_idx, vaddr, tid, rob_idx):
                tag = (1 << (s.cfg_tag_n + 1)) | sq_idx
                s.trans_req_era[tag] = s.state_trans_epoch[tid]
                s.trans_req_era_present[tag] = True
                s.parent_translate_req(
                    tag,
                    vaddr,
                    tid,
                    False,
                    ident=rob_idx,
                    era=s.trans_req_era[tag],
                )

            return method

        s.sq_store_vec_translate_bridge = CalleeIfcCL(
            method=_sq_vec_translate_bridge_method(),
            rdy=lambda: True,
        )
        s.sq_store.vec_translate_req //= (
            s.sq_store_vec_translate_bridge
        )

        s.sq_store_lsq_execute_resp_bridge = CalleeIfcCL(
            method=_sq_store_resp_fwd, rdy=lambda: True
        )
        s.sq_store_fu_real_complete_bridge = CalleeIfcCL(
            method=_sq_store_fu_real_fwd, rdy=lambda: True
        )
        s.sq_store_sb_setReg_bridge = CalleeIfcCL(
            method=_sq_store_sb_fwd, rdy=lambda: True
        )
        s.sq_store.lsq_execute_resp //= s.sq_store_lsq_execute_resp_bridge
        s.sq_store.fu_real_complete //= s.sq_store_fu_real_complete_bridge
        s.sq_store.sb_setReg //= s.sq_store_sb_setReg_bridge
        # ADR 0033 §12 Speculative Wakeup: fu_early_complete — fires at L1
        # hit (when load data returns). C8 alias to sub-block: LQCoreCL fires
        # at L1 hit sites. Parent fires at squashed LDA fast path (no-op —
        # squashed LDA suppresses early-ack since consumers were NACKed at
        # squash time per ADR 0033 §10 squashed-completion special case).
        # pymtl3 //= is 1-to-1, so IQ exposes a SECOND
        # fu_early_complete_from_lsq CalleeIfcCL for LSQ (mirrors
        # fu_real_complete_from_lsq pattern).
        s.fu_early_complete = s.lq_core.fu_early_complete
        # ADR 0033 §12 Speculative Wakeup: fu_nack — fires at L1 miss.
        # C8 alias to sub-block: LQCoreCL fires when L1 miss is detected.
        # Undoes the speculative wakeup: consumers must re-issue after the
        # cache line is refilled. LSQ only — FUPool never fires NACK.
        s.fu_nack = s.lq_core.fu_nack
        # ADR 0028: fu_or_lsq_done_idx removed (IQ entry freed at issue time).
        # ADR 0025: ro_inst_executed removed (completion arrival IS the executed signal).
        # squash_complete removed 2026-10-01 (zero consumers — dead-interface sweep).
        s.tlbi_sync_comp = CallerIfcCL(
            Type=int
        )  # @export (Spec §1.9, ADR 0013)

        # --- Status outputs (Spec §1.4) — #122 rev 2: NO status registers ---
        # The free LQ/SQ counts are exact committed-state computations, made
        # at every use: free_lq_entries(tid) / free_sq_entries(tid), defined
        # as public plain-Python methods at the bottom of this class (after
        # construct).  has_stores_to_wb() reads the same-cycle level sq_store
        # publishes into _pending_has_wb.  A register sample of either
        # quantity lags one edge (that is the #122 rev-1 defect class), and
        # the insert guards read their free count as exact.
        # M2 (Spec §1.4): update_next_cycle — 1-bit pulse, True on the cycle
        # the SQ head is popped (by sq_store.up_ff_store_complete).  Computed
        # in up_once_update_next_cycle (@update_once, which runs after all
        # @update_ff blocks) by comparing sq_store.state_store_head to the
        # last-cycle snapshot (state_sq_head_last).  Reset by up_clear on
        # s.reset.  Uses pending_* prefix (set in @update_once, cleared in
        # @update_ff) — the R_VAR pending-clear exception applies.
        s.pending_update_next_cycle = False
        s.state_sq_head_last = [0] * s.cfg_max_threads
        s.pending_next_sq_head_last = [None] * s.cfg_max_threads

        # --- Squash pending state ---
        s.pending_squash = False
        s.pending_squash_num = 0
        # P7: boundary alloc position (None = fixture/legacy seqnum path)
        s.pending_squash_pos = None
        s.pending_squash_tid = 0
        # ADR 0029: FENCE tracks via LSQ entries — SUPERSEDED by ADR 0041.
        # FENCE and plain-aq loads allocate ONE SQ barrier PLACEHOLDER
        # (is_fence_store=True, barrier=True) via insert_store; the dummy LQ
        # fence entry is removed.  The is_load_barred / is_store_barred
        # seqnum scans and the fence_complete CAM are deleted: younger loads
        # are held by the Revision-6b youngest-older-store mechanism (the
        # active placeholder is their youngest-older-store) and released at
        # the placeholder's disable event (FENCE: commit; aq: execute).
        # C4: pending flags for the nonSpecInstReady CalleeIfcCL method
        # (Layer 1 buffer; up_process consumes).
        s.pending_non_spec_ready = False
        # P2 (plan-set 2026-09-05): rob_idx-carrying release target (was
        # the seqnum) — children match entries on their rob_idx.
        s.pending_non_spec_ready_rob_idx = 0
        # P5 trap-carrier LSQ release (option A): buffered trap_release
        # (Layer 1; up_trap_release consumes).
        s.pending_trap_release = False
        s.pending_trap_release_tid = 0
        s.pending_trap_release_rob_idx = 0
        # C2: StoreSet squash — separate pending flag because up_clear
        # (@update_ff) clears pending_squash before up_process
        # (@update_once) can read it to call store_set.squash.  This flag
        # is set by ic_squash (Layer 1), read+cleared by up_squash_walk
        # (P5: the walk supplies the squashed run's positional bounds —
        # its youngest→oldest ring-descent offsets — so store_set needs
        # no seqnum).
        s.pending_store_set_squash = False

        # --- Pending requests from external callers ---
        # H2 (Spec §1.2): per-port arrays - each slot is None (free) or a dict
        # with execute-time fields (lq_idx/sq_idx, vaddr, tid, data,
        # squashed, processed).  N2 (ADR 0024 D6): size/is_lr/
        # is_sc are now insert-time fields, NOT in the slot dict.  rdy() returns True if any slot
        # is None.  up_process iterates all non-None slots; up_clear clears
        # processed slots.  Replaces the former single-entry scalar pending
        # state (pending_exec_load*, pending_exec_store*) which limited
        # throughput to 1 load + 1 store per cycle.
        s.pending_exec_load_slots = [None] * s.cfg_load_ports
        # LSQ refactor (batch 4): STA/STD INDEPENDENT slot pools
        # (ADR 0027 + spec §1.2 revision 2026-09-30) — an ADDR half
        # and a DATA half never contend for the same slot; their
        # arrival order is irrelevant.
        s.pending_exec_store_addr = [None] * s.cfg_store_addr_ports
        s.pending_exec_store_data = [None] * s.cfg_store_data_ports
        # V-3b: vec-LSU pending slots + load-walker state.
        # The walker owns a vec load's LQ entry from the
        # execute_vec_load claim until it completes the
        # instruction through the resp currency; vec_lq_owner
        # maps lq_idx -> walker slot for the translate
        # dispatch's vec branch and the DCache resp bridge.
        s.pending_exec_vec_load_slots = [None] * s.cfg_load_ports
        s.pending_exec_vec_store_slots = [
            None
        ] * s.cfg_store_addr_ports
        s.vec_walkers = [None] * s.cfg_load_ports
        s.vec_lq_owner = [-1] * s.cfg_lq_size

        # C3: pending TLBI invalidation (Spec §1.9, ADR 0013/0021).  Buffered
        # by tlbi_inv CalleeIfcCL; up_process forwards to both sub-blocks.
        s.pending_tlbi_inv = False
        s.pending_tlbi_inv_tid = 0
        # G7: Per-tid TLBI sync tracking (Spec §1.9).  Set when tlbi_inv(tid)
        # arrives; cleared when both sub-blocks report has_stale(tid)==False.
        s.pending_tlbi_sync = [False] * s.cfg_max_threads

        # ADR 0024 Decision 1 + LSQ refactor (2026-09-30, batch 3):
        # Dispatch-time LSQ allocation with combinational return, MULTI-SLOT.
        # insert_load/insert_store are CalleeIfcCL methods that compute
        # lq_idx/sq_idx from state_lq_alloc/state_sq_alloc BEFORE the
        # increment (combinational read of state_*), buffer the dispatch
        # fields into the FIRST FREE pending slot (per-slot dict), and RETURN
        # the idx.  rdy() = any slot free AND per-thread queue capacity room
        # (free entries minus outstanding uncommitted slots; exact for
        # MaxThreads=1, conservative otherwise).  up_process forwards every
        # buffered slot to LQCoreCL.insert/SQStoreCL.insert; up_clear commits
        # the alloc increment per processed slot and frees the slot.  This is
        # an acceptable CL 5-Layer violation (Layer 1 reads state_*) since
        # the method does not WRITE state_* — the write still happens in
        # @update_ff.  A per-thread capacity hard-raise inside the method is
        # the exact enforcement (Dispatch must consume the bc_free_*_entries
        # broadcast; ignoring rdy or overfilling raises loudly).
        # cl_check: const_func
        def _make_insert_load_slots() -> List[Optional[InsertLoadSlot]]:
            return [None] * s.cfg_load_insert_ports

        # cl_check: const_func
        def _make_insert_store_slots() -> List[Optional[InsertStoreSlot]]:
            return [None] * s.cfg_store_insert_ports

        s.pending_insert_load_slots = _make_insert_load_slots()
        s.pending_insert_store_slots = _make_insert_store_slots()
        # C3: Two-phase dependents setup QUEUE (LSQ refactor batch 3 — was a
        # single-slot scalar triple).  In Cycle N, up_process forwards each
        # insert to LQCoreCL, probes the producer's liveness at
        # sq[producer_sq_idx], and appends (lq_idx, producer_sq_idx) here for
        # every load with an alive predicted producer.  In Cycle N+1,
        # LQCoreCL.up_process processes the insert (resets pending_producers=0
        # for entry reuse safety), THEN up_process (constrained to run after
        # LQCoreCL.up_process) drains this queue: set_dependent(producer_sq_idx,
        # lq_idx) — P2: tagged by the producer's sq_idx (seqnum tag retired) —
        # which returns True only if the producer is still in-flight (not yet
        # translated); on True, set pending_producers=1 on the LQ entry.  This
        # avoids the parent's write being clobbered by LQCoreCL's insert
        # handler reset.
        s.pending_dependents_setups = []

        # LQ/SQ allocation (per-thread local index within partition, Spec §2.1)
        # Global tag for DTLB = tid * cfg_lq_per_thread + state_lq_alloc[tid]
        s.state_lq_alloc = [0] * s.cfg_max_threads
        s.state_sq_alloc = [0] * s.cfg_max_threads
        s.pending_lq_alloc_next = 0
        s.pending_sq_alloc_next = 0

        # translate_result from DTLBProbe (sets phys_addr on LQ/SQ entries)
        # Batch 5: dict queue replaces the single-slot scalars — up to
        # cfg_DTLBPorts results arrive per cycle from the multi-port
        # DTLBProbe result FIFO.  ADR 0033 §12 Q15: l1_hit=False triggers
        # fu_nack to undo the speculative fu_early_complete.
        # cl_check: const_func
        def _make_tag_int_map() -> List[int]:
            # Dict elimination F5: fixed array over the composed tag
            # space 2^(cfg_tag_n + 2); absence is carried by the
            # paired *_present arrays (the dict's None-on-.get).
            return [0] * (1 << (s.cfg_tag_n + 2))

        # cl_check: const_func
        def _make_tag_present_map() -> List[bool]:
            return [False] * (1 << (s.cfg_tag_n + 2))

        s.pending_translate_results = []
        # Gap 2 (revision round 2): per-tag record of the last discarded
        # fault's capture stamp ((ident, cgen) echoed on the request's
        # tlb_hint) — the fault re-validation loop's progress key.  Written
        # by up_process's translate_result gate; reset in up_clear.
        s.pending_fault_retry = _make_tag_int_map()
        s.pending_fault_retry_present = _make_tag_present_map()
        # Gap 1 (revision round 2): per-thread era mirror (bumped in
        # lockstep with the DTLBProbe counter at ic_squash) and the per-tag
        # issue-era record.  A response is dropped when its echoed epoch
        # does not match the era the entry's CURRENT request was issued
        # under — that response answers a prior incarnation's request
        # (rob_idx aliases across a squash; the era does not).
        s.state_trans_epoch = [1] * s.cfg_max_threads
        s.trans_req_era = _make_tag_int_map()
        s.trans_req_era_present = _make_tag_present_map()

        # --- Layer 1: execute_load CalleeIfcCL (ADR 0024 D1 refined) ---
        # Refined signature: takes lq_idx (dispatch-allocated by insert_load)
        # instead of seqnum.  No allocation — just fills execute-time fields
        # (vaddr) on the pre-allocated entry and triggers DTLB.  N2 (D6):
        # size/is_lr are insert-time fields (insert_load), NOT execute.
        # C6: squashed flag stored in the slot dict's "squashed" key so
        # up_process can take the squashed-bypass path (Spec §3.11).
        # H2 (Spec §1.2): per-port array — find first free (None) slot and
        # buffer the request as a dict.  rdy() returns True if any slot is
        # None.  Per spec, the caller (IQ) checks rdy() before calling, so a
        # free slot is guaranteed to exist when method() is invoked.
        def _exec_load_method():
            def method(
                lq_idx,
                vaddr,
                tid,
                squashed=False,
                predicated=False,  # GAP-R3-1: predicated-false fast path
                cluster_id=0,
                iq_local_id=0,
            ):  # ADR 0033 §10
                for p in range(s.cfg_load_ports):
                    if s.pending_exec_load_slots[p] is None:
                        s.pending_exec_load_slots[p] = PendingExecSlot(
                            lq_idx=lq_idx,  # ADR 0024 D1
                            vaddr=vaddr,
                            tid=tid,
                            squashed=squashed,  # C6
                            predicated=predicated,  # GAP-R3-1
                            cluster_id=cluster_id,  # ADR 0033 §10
                            iq_local_id=iq_local_id,  # ADR 0033 §10
                            # P3 H3 guard (plan-set 2026-09-05 round 4):
                            # capture the LQ entry's seqnum at call time —
                            # the load owns the entry now. If the entry is
                            # already invalid at processing time, the #6
                            # fire only proceeds when the entry's seqnum
                            # still matches (a recycled entry would carry a
                            # different seqnum).
                            seqnum=s.lq_core.state_lq[lq_idx].seqnum,
                            processed=False,
                        )
                        return
                # Should never reach here if rdy() was checked.

            return method

        s.execute_load = CalleeIfcCL(
            method=_exec_load_method(),
            rdy=lambda: any(
                slot is None for slot in s.pending_exec_load_slots
            ),
        )

        # --- Layer 1: execute_store_addr / execute_store_data (ADR 0027) ---
        # ADR 0027 (2026-07-10 grilling): the legacy unified execute_store
        # CalleeIfcCL is REMOVED.  Stores are ALWAYS decomposed into STA
        # (execute_store_addr) + STD (execute_store_data).  No backward compat.
        # STA: sets vaddr + triggers DTLB (from WriteBack/FUPool AddressCalcFU).
        # STD: sets store_data + data_valid (from ReadOperand, bypasses FUPool).
        # Batch 4: STA buffers to pending_exec_store_addr[storeAddrPorts]
        # (independent pool); STD to pending_exec_store_data[storeDataPorts].
        def _exec_store_addr_method():
            def method(
                sq_idx,
                vaddr,
                tid,
                squashed=False,
                cluster_id=0,  # rv64ua: SC entry fu_real_complete routing
                iq_local_id=0,  # rv64ua: SC entry fu_real_complete routing
            ):
                for p in range(s.cfg_store_addr_ports):
                    if s.pending_exec_store_addr[p] is None:
                        s.pending_exec_store_addr[p] = PendingExecSlot(
                            sq_idx=sq_idx,
                            vaddr=vaddr,
                            data=0,
                            tid=tid,
                            squashed=squashed,
                            cluster_id=cluster_id,
                            iq_local_id=iq_local_id,
                            store_uop="ADDR",  # ADR 0027
                            processed=False,
                        )
                        return

            return method

        s.execute_store_addr = CalleeIfcCL(
            method=_exec_store_addr_method(),
            rdy=lambda: any(
                slot is None for slot in s.pending_exec_store_addr
            ),
        )

        # ADR 0027: STD (Store Data) — data-only execute from ReadOperand
        def _exec_store_data_method():
            def method(sq_idx, data, tid, squashed=False):
                for p in range(s.cfg_store_data_ports):
                    if s.pending_exec_store_data[p] is None:
                        s.pending_exec_store_data[p] = PendingExecSlot(
                            sq_idx=sq_idx,
                            vaddr=0,
                            data=data,
                            tid=tid,
                            squashed=squashed,
                            store_uop="DATA",  # ADR 0027
                            processed=False,
                        )
                        return

            return method

        s.execute_store_data = CalleeIfcCL(
            method=_exec_store_data_method(),
            rdy=lambda: any(
                slot is None for slot in s.pending_exec_store_data
            ),
        )

        # --- Layer 1: execute_vec_load / execute_vec_store
        # (V-3b) ---
        # The vec siblings of execute_load / execute_store_addr
        # (ADR 0030's fire, list payload form): buffer into
        # pending slots in the same idiom; up_process claims a
        # walker (loads) or routes the payload onto the SQ
        # entry (stores - SQStore's own walk consumes it at
        # the commit-ready drain point).
        def _exec_vec_load_method():
            def method(
                lq_idx: int,
                payload: VecLsuPayload,
                tid: int,
                squashed: bool = False,
                cluster_id: int = 0,
                iq_local_id: int = 0,
            ):
                for p in range(s.cfg_load_ports):
                    if s.pending_exec_vec_load_slots[p] is None:
                        s.pending_exec_vec_load_slots[p] = PendingExecSlot(
                            lq_idx=lq_idx,
                            eff_addrs=list(payload.eff_addrs),
                            elem_size=payload.elem_size,
                            old_vd=payload.old_vd,
                            tid=tid,
                            squashed=squashed,
                            cluster_id=cluster_id,
                            iq_local_id=iq_local_id,
                            seqnum=s.lq_core.state_lq[lq_idx].seqnum,
                            processed=False,
                        )
                        return

            return method

        s.execute_vec_load = CalleeIfcCL(
            method=_exec_vec_load_method(),
            rdy=lambda: any(
                slot is None for slot in s.pending_exec_vec_load_slots
            ),
        )

        def _exec_vec_store_method():
            def method(
                sq_idx: int,
                payload: VecLsuPayload,
                tid: int,
                squashed: bool = False,
            ):
                for p in range(s.cfg_store_addr_ports):
                    if s.pending_exec_vec_store_slots[p] is None:
                        s.pending_exec_vec_store_slots[p] = PendingExecSlot(
                            sq_idx=sq_idx,
                            eff_addrs=list(payload.eff_addrs),
                            elem_size=payload.elem_size,
                            vec_store_data=list(
                                payload.store_data),
                            tid=tid,
                            squashed=squashed,
                            processed=False,
                        )
                        return

            return method

        s.execute_vec_store = CalleeIfcCL(
            method=_exec_vec_store_method(),
            rdy=lambda: any(
                slot is None
                for slot in s.pending_exec_vec_store_slots
            ),
        )

        # --- Layer 1: insert_load CalleeIfcCL (ADR 0024 Decision 1) ---
        # Dispatch-time LSQ allocation with COMBINATIONAL return of lq_idx.
        # Computes lq_idx = tid * cfg_lq_per_thread + state_lq_alloc[tid]
        # (read of state_* BEFORE increment — acceptable CL 5-Layer violation
        # since the method does not WRITE state_*), buffers dispatch fields to
        # pending_insert_load, and RETURNS lq_idx.  up_process forwards to
        # LQCoreCL.insert; up_clear commits the alloc increment.
        # sqIt (sq_head) is a dispatch-time field: youngest store at load
        # dispatch = tid * cfg_sq_per_thread + state_sq_alloc[tid].

        # LSQ refactor (batch 3): rdy = any slot free AND per-thread room
        # (exact committed free count minus outstanding uncommitted insert
        # slots; #122 rev 2 computes the base term from committed child
        # state, so only same-tick outstanding inserts remain to subtract).
        def _lq_insert_room():
            for _t in range(s.cfg_max_threads):
                _out = sum(
                    1
                    for _sl in s.pending_insert_load_slots
                    if _sl is not None and _sl.tid == _t
                )
                if s.free_lq_entries(_t) - _out < 1:
                    return False
            return True

        s.insert_load = CalleeIfcCL(
            method=s._insert_load,
            rdy=lambda: (
                any(_sl is None for _sl in s.pending_insert_load_slots)
                and _lq_insert_room()
            ),
        )

        # --- Layer 1: insert_store CalleeIfcCL (ADR 0024 Decision 1) ---
        # Dispatch-time SQ allocation with COMBINATIONAL return of sq_idx.
        # Computes sq_idx = tid * cfg_sq_per_thread + state_sq_alloc[tid]
        # (read of state_* BEFORE increment), buffers dispatch fields to
        # pending_insert_store, and RETURNS sq_idx.  up_process forwards to
        # SQStoreCL.insert; up_clear commits the alloc increment.

        # LSQ refactor (batch 3): multi-slot rdy (see insert_load).
        def _sq_insert_room():
            for _t in range(s.cfg_max_threads):
                _out = sum(
                    1
                    for _sl in s.pending_insert_store_slots
                    if _sl is not None and _sl.tid == _t
                )
                if s.free_sq_entries(_t) - _out < 1:
                    return False
            return True

        s.insert_store = CalleeIfcCL(
            method=s._insert_store,
            rdy=lambda: (
                any(_sl is None for _sl in s.pending_insert_store_slots)
                and _sq_insert_room()
            ),
        )

        # --- Layer 1: commit_stores CalleeIfcCL (Spec §1.6, §3.6, ADR 0021 C6) ---
        # P1 R30: 1-level alias to SQStoreCL.commit_stores (checker-recognized
        # exposure form).  commit_stores is the entry point for the two-stage
        # commit-writeback pipeline:
        #   Stage 1 (commit_stores): sets canWB=True for entries up to the
        #     retiring head's allocation position (P7; Spec §3.6 pre-P7
        #     spelling: seqnum <= youngest_seqnum).
        #   Stage 2 (up_once_writeback_stores): autonomously sends canWB
        #     stores to D-Cache in strict SQ program order, serialized by
        #     storesInFlight under TSO (Spec §3.10).
        # The prior wiring (parent_sq_commit //= sq_store.store_writeback)
        # bypassed the canWB gate and TSO serialization — fixed by ADR 0021 C6.
        # P1 R30: CallerIfcCL pass-throughs wired //= to the children's
        # CalleeIfcCLs (the checker-recognized exposure form).
        s.commit_stores = CallerIfcCL()
        s.commit_stores //= s.sq_store.commit_stores
        s.store_complete = CallerIfcCL()
        s.store_complete //= s.sq_store.store_complete

        # --- Layer 1: commit_loads CalleeIfcCL (Spec §1.3, C2) ---
        # P1 R30: CallerIfcCL pass-through to LQCoreCL.commit_loads (pop LQ
        # head entries at commit).
        s.commit_loads = CallerIfcCL()
        s.commit_loads //= s.lq_core.commit_loads

        # --- Layer 1: violation_ack CalleeIfcCL (Spec §1.1, §3.7, ADR 0003) ---
        # P1 R30: CallerIfcCL pass-through to LQCoreCL.violation_ack.
        # LQCoreCL owns the buffering (pending_violation_ack) and state
        # clearing (state_violation_valid) — see lq_core_cl.py lines 288-294,
        # 1048-1055.  The IEW Control→LSQ input clears the sticky violation
        # state so younger loads can proceed after a ReExec squash.
        s.violation_ack = CallerIfcCL()
        s.violation_ack //= s.lq_core.violation_ack

        # --- Layer 1: ic_squash CalleeIfcCL (Spec §1.3, §3.8) ---
        def _ic_squash_method():
            def method(squashed_num, tid=0, boundary_pos=None):
                s.pending_squash = True
                s.pending_squash_num = squashed_num
                s.pending_squash_pos = boundary_pos
                s.pending_squash_tid = tid
                # Gap 1 (plan-set 2026-11-11 revision round 2): bump the
                # translation epoch for this thread — every in-flight
                # translation response issued before this squash is now a
                # stale-epoch response and is discarded + re-translated by
                # the consumers (serialize-after squash / fence included;
                # the squash broadcast carries no source discriminator so
                # every squash bumps — a safe superset).
                s.dtlb_epoch_bump(tid)
                if 0 <= tid < s.cfg_max_threads:
                    s.state_trans_epoch[tid] = s.state_trans_epoch[tid] + 1
                # C2: StoreSet squash — separate pending flag (see comment
                # at pending_store_set_squash declaration above).
                # up_squash_walk reads this and calls s.ss_squash() with the
                # squashed run's positional bounds (P5).
                s.pending_store_set_squash = True
                # ADR 0033 §12 Q16: Force-early-complete on squash. Walk
                # LQ entries for tid with seqnum > squashed_num; for each,
                # fire fu_early_complete IMMEDIATELY (bypass L1/L2 shift
                # register natural pop timing). Lazy-squash principle
                # requires the squashed producer to ack so dependents'
                # pending_src_count decrements. The matching shift reg
                # slots are cleared by LQCoreCL.up_once_force_ack_clear
                # so the natural pop is silent (no redundant re-fire).
                # P1 R30: called through the parent-level 1-level alias.
                s.force_ack_squashed_speculation(
                    tid, squashed_num, boundary_pos
                )

            return method

        s.ic_squash = CalleeIfcCL(method=_ic_squash_method(), rdy=lambda: True)
        # P1 R30: CallerIfcCL pass-through exposing
        # LQCoreCL.force_ack_squashed_speculation at parent level (called from
        # _ic_squash_method above).
        s.force_ack_squashed_speculation = CallerIfcCL()
        s.force_ack_squashed_speculation //= (
            s.lq_core.force_ack_squashed_speculation
        )

        # ic_drain CalleeIfcCL REMOVED 2026-10-01 (dead-interface sweep):
        # the IEW drain broadcast FSM had no live trigger (stalls_drain on
        # the backward bus was never written) and no receiver ever read its
        # flag. See LSQ_Block_Spec.md §1.3 removal note.

        # --- Layer 1: tlbi_inv CalleeIfcCL (Spec §1.9, ADR 0013) ---
        # Full flush only (ADR 0020) — the addr argument is removed
        # (2026-10-01 dead-interface sweep): the controller fires tid-only
        # and ranged flush is deferred to a future ADR that would
        # reintroduce it at the controller→LSQ boundary.
        def _tlbi_inv_method():
            def method(tid=0):
                s.pending_tlbi_inv = True
                s.pending_tlbi_inv_tid = tid

            return method

        s.tlbi_inv = CalleeIfcCL(method=_tlbi_inv_method(), rdy=lambda: True)

        # ADR 0029: insert_fence CalleeIfcCL ELIMINATED.  ADR 0041: FENCE and
        # plain-aq loads allocate ONE SQ barrier placeholder via
        # insert_store(is_fence_store=True, barrier=True); FENCE allocates no
        # LQ entry, and an rl store anchors on its own real SQ entry.

        # --- Layer 1: nonSpecInstReady CalleeIfcCL (Spec §1.3, §1.13) ---
        # Commit signals an atomic/acquire/release is ready.  up_process
        # forwards the release to SQStoreCL, which finds the SQ entry by its
        # rob_idx (P2) and clears non_spec.
        def _non_spec_ready_method():
            def method(rob_idx):
                s.pending_non_spec_ready = True
                s.pending_non_spec_ready_rob_idx = rob_idx

            return method

        s.nonSpecInstReady = CalleeIfcCL(
            method=_non_spec_ready_method(),
            rdy=lambda: True,
        )

        # --- Layer 1: trap_release CalleeIfcCL (P5 trap-carrier LSQ release,
        # option A, 2026-11-19 grill ruling; plan-set 2026-11-18 P5) ---
        # Commit's fault-retire arm names the boundary carrier (tid, rob_idx).
        # The trap squash boundary (head-1) deliberately excludes the carrier
        # (it RETIRES), so its LQ/SQ entries would be orphaned forever — a
        # store-class carrier (e.g. the C-9 misaligned SC) wedges the
        # writeback engine and latches iew_has_stores (P5 deadlock).  The
        # parent CAM-searches both partitions for the live carrier entry
        # (rob_idx — the P1 identity key; equality on a live entry is
        # recycle-safe, same argument as non_spec_release) and releases it
        # through the squash-kill path EXTENDED to the boundary carrier: no
        # memory effect, FULL storesToWB credit, AMO/SC pair partner
        # included (SQStoreCL §3.12 pair-kill).
        def _trap_release_method():
            def method(tid, rob_idx):
                s.pending_trap_release = True
                s.pending_trap_release_tid = tid
                s.pending_trap_release_rob_idx = rob_idx

            return method

        s.trap_release = CalleeIfcCL(
            method=_trap_release_method(),
            rdy=lambda: True,
        )

        # ADR 0041: the fence_complete CalleeIfcCL and the is_load_barred /
        # is_store_barred seqnum scans (ADR 0029) are DELETED.  Ordering is
        # anchored by SQ barrier placeholders: younger loads are held through
        # the Revision-6b youngest-older-store mechanism (the active
        # placeholder IS their youngest-older-store, regardless of address)
        # and released by the placeholder's disable event (FENCE: commit;
        # aq: execute).  Younger stores need no extra gating — SQ program
        # order + the commit boundary (canWB set by commit_stores) already
        # serialize them behind the placeholder's commit.

        # ldstq_count(tid) REMOVED 2026-10-01 (dead-interface sweep): zero
        # consumers model-wide; the spec'd bc_ldstq_count backward-bus
        # routing (Issue 13) was never implemented. Free-entry counts reach
        # consumers via bc_contribution (§1.4).

        # --- Layer 1: translate_result CalleeIfcCL (from DTLBProbe) ---
        # DTLB completion: set phys_addr on the LQ/SQ entry identified by tag.
        # LSQP-1: translate_result IS connected internally (dtlb_probe.translate_result
        # //= s.translate_result), but the CALLEE ports on dtlb_probe (dtlb_resp,
        # dcache_va_probe_resp) need parent-level CalleeIfcCLs that forward to them.
        def _translate_result_method():
            # DECISION 1: fault is a FaultInfo descriptor (producers
            # send FaultInfo only — ADR 0025 / DECISION 1 producer
            # normalization, 2026-12-03).  Batch 5: append to the dict
            # queue.
            # Gap 1/Gap 2: the trailing stamps (epoch / hint / stale_epoch /
            # capture_stale) ride every real response (DTLBProbe composes
            # them from the echoed request stamps); legacy 5-arg block-test
            # injections leave them at their defaults (0/False = unstamped,
            # discipline checks skipped).
            def method(
                tag: int,
                paddr: int,
                fault: FaultInfo,
                l1_hit: bool,
                l1_data: int,
                epoch: int = 0,
                hint: int = 0,
                stale_epoch: bool = False,
                capture_stale: bool = False,
            ):
                # The parameters carry their contract types as
                # declarations: with DTLBProbe's kwargs-splat
                # call retired (dict elimination F8), the
                # translator types unannotated parameters from
                # the call sites and inferred fault: int (the
                # in-flight entry's bare code is the only int in
                # the chain) and l1_hit: int - both build-fatal
                # against the DECISION 1 FaultInfo contract and
                # the DTLBProbeResult field types.  The declared
                # annotations are the contract, per the
                # declared-width principle (type truth lives in
                # the model).
                s.pending_translate_results.append(
                    DTLBProbeResult(
                        tag=tag,
                        paddr=paddr,
                        fault=as_fault_info(fault),
                        l1_hit=l1_hit,
                        l1_data=l1_data,
                        epoch=epoch,
                        hint=hint,
                        stale_epoch=stale_epoch,
                        capture_stale=capture_stale,
                    )
                )

            return method

        s.translate_result = CalleeIfcCL(
            method=_translate_result_method(),
            rdy=lambda: True,
        )
        s.dtlb_probe.translate_result //= s.translate_result

        # --- LSQP-1: dtlb_resp (from external DTLB → LSQ) ---
        # ADR 0015: External DTLB sends translation response → DTLBProbeCL.dtlb_resp
        # for VIPT processing.  P1 R30: CallerIfcCL pass-through wired //= to
        # the child's CalleeIfcCL (the checker-recognized exposure form).
        s.dtlb_resp = CallerIfcCL()
        s.dtlb_resp //= s.dtlb_probe.dtlb_resp

        # --- LSQP-1: dcache_va_probe_resp (from L1 D-Cache → LSQ) ---
        # ADR 0015: L1 D-Cache returns VA probe result → DTLBProbeCL.dcache_va_probe_resp
        # for hit/miss + tag comparison.  P1 R30: CallerIfcCL pass-through.
        s.dcache_va_probe_resp = CallerIfcCL()
        s.dcache_va_probe_resp //= s.dtlb_probe.dcache_va_probe_resp

        # --- Layer 1: dcache_load_resp CalleeIfcCL (ADR 0022, ADR 0023 G6) ---
        # D-Cache → LQ load-data response.  P1 R30: was a
        # CallerIfcCL pass-through to lq_core.dcache_resp.
        # V-3b: it is now a bridge callee (the
        # sq_store_lsq_execute_resp_bridge pattern) - walker
        # responses (cflow_hint carries the walker marker)
        # divert into the walker slot; every other response
        # forwards unchanged to LQCore's dcache_resp through
        # the parent_lq_dcache_resp caller alias.
        s.parent_lq_dcache_resp = CallerIfcCL()
        s.parent_lq_dcache_resp //= s.lq_core.dcache_resp

        def _dcache_load_resp_bridge_method():
            def method(resp):
                hint = resp.cflow_hint
                if hint >= _VEC_WALKER_HINT_BASE:
                    wi = hint - _VEC_WALKER_HINT_BASE
                    if wi < len(s.vec_walkers):
                        walker = s.vec_walkers[wi]
                        if (
                            walker is not None
                            and walker.phase == "dcache_wait"
                        ):
                            walker.dc_data = resp.data
                            walker.dc_fault = resp.fault
                            walker.phase = "dcache_done"
                            return
                s.parent_lq_dcache_resp(resp)

            return method

        s.dcache_load_resp = CalleeIfcCL(
            method=_dcache_load_resp_bridge_method(),
            rdy=lambda: True,
        )

        # --- Layer 1: dcache_store_resp CalleeIfcCL (ADR 0022, ADR 0023 G6) ---
        # D-Cache → SQ store-completion response.  Routes to sq_store.store_complete.
        # tid is read from the SQ entry itself (multi-thread safe).
        # data/fault are carried in the dataclass for forward-compatibility but
        # currently ignored by the SQ (ADR 0023).  P1 R30: store_complete is
        # the parent-level 1-level alias of sq_store.store_complete (defined
        # in the R30 exposure section below).
        def _dcache_store_resp_method():
            def method(resp):
                if resp.idx < s.cfg_sq_size:
                    entry = s.sq_store.state_sq[resp.idx]
                    if entry.valid:
                        s.store_complete(entry.tid, resp.idx, resp.is_frag1)

            return method

        s.dcache_store_resp = CalleeIfcCL(
            method=_dcache_store_resp_method(),
            rdy=lambda: True,
        )

        # --- Layer 1: snoop_inv CalleeIfcCL (Spec §1.7, ADR 0016) ---
        # D-Cache snoop invalidation for in-flight loads.  P1 R30: 1-level
        # alias to LQCoreCL.snoop_inv (same pattern as commit_loads /
        # violation_ack).  LQCoreCL owns the snoop scan logic: scans
        # in-flight LQ entries for PA overlap, clears completed, sets
        # possible_load_violation, and re-issues dcache_load_pa_req with the
        # EXISTING PA (no DTLB re-trigger — Spec §1.7, project_memory
        # mandate).  LL/SC reservation is cleared via the internal
        # ll_sc_clear_reservation wire if the snoop-hit load is is_lr.
        # P1 R30: CallerIfcCL pass-through to LQCoreCL.snoop_inv.
        s.snoop_inv = CallerIfcCL()
        s.snoop_inv //= s.lq_core.snoop_inv

        # --- Gap 1/Gap 2: stale-result re-translation helper ---
        # R32: construct-local helper called from up_process's translate_result
        # loop.  Re-issues ONE translation request for a discarded (stale-
        # epoch / stale-capture) result, mirroring the execute-path request
        # shape for that fragment.  The fresh request re-captures fresh CSR
        # state at DTLBProbe emit (Gap 2) and carries the current epoch
        # (Gap 1); its response goes through the same consumer gates.
        def _retranslate_stale(tag, actual_idx, is_frag1, is_sq):
            # BT4 (companion to T3-beta): the entry's fields are
            # hoisted per queue, as at the identity-tie gate in
            # up_process — LQEntry and SQEntry are different records
            # carrying the same fields this re-issue reads, so no
            # one local holds either record.
            if is_sq:
                _sq = s.sq_store.state_sq[actual_idx]
                is_load = False
                _valid = _sq.valid
                vaddr = _sq.vaddr
                sp = _sq.split
                force_virt = _sq.force_virt
                ident = _sq.rob_idx
                _tid = _sq.tid
            else:
                _lq = s.lq_core.state_lq[actual_idx]
                # C3 translate-typing (2026-11-20 cluster ruling): a stale
                # AMO LQ half re-issues as STORE/AMO (is_load=False, the
                # v1 wire's store/AMO class — 15/7, W enforced); LR and
                # plain loads keep the LOAD class (13/5).  Must mirror the
                # execute-path presentation (up_process) or the re-issue
                # would re-enter under the wrong access type.
                is_load = not (
                    _lq.is_atomic
                    and not _lq.is_lr
                )
                _valid = _lq.valid
                vaddr = _lq.vaddr
                sp = _lq.split
                force_virt = _lq.force_virt
                ident = _lq.rob_idx
                _tid = _lq.tid
            if not _valid:
                return
            if is_frag1:
                if sp is None:
                    return  # frag1 result on a non-split entry: no-op
                vaddr = sp.frag1_vaddr
            # Gap 1: the re-issue starts a NEW request generation for the
            # tag — record its era so late responses of the discarded
            # request drop at the (2b) tie.
            s.trans_req_era[tag] = s.state_trans_epoch[_tid]
            s.trans_req_era_present[tag] = True
            # Gap 1 single-generation record: the record value rides the
            # request payload (era kwarg) — DTLBProbe stamps it into the
            # MMU request unchanged (never re-read at issue).
            if force_virt:
                s.parent_translate_req(
                    tag,
                    vaddr,
                    _tid,
                    is_load,
                    True,
                    ident,
                    era=s.trans_req_era[tag],
                )
            else:
                s.parent_translate_req(
                    tag,
                    vaddr,
                    _tid,
                    is_load,
                    ident=ident,
                    era=s.trans_req_era[tag],
                )

        # V-3b: vec load completion - the walker completes
        # the instruction through the EXISTING resp currency
        # (LSQExecuteRespBundle.create_load; the assembled
        # VecValue rides the split vec_result channel ->
        # WriteBack -> PRF), with
        # the LDA completion side effects the parent's own
        # fault_complete arm fires (fu_real_complete +
        # sb_setReg + force_complete marking the entry).
        # A fault completes with NO partial register
        # writeback beyond the fault resp itself.
        def _vec_load_complete(walker, fault_info):
            lq_idx = walker.lq_idx
            entry = s.lq_core.state_lq[lq_idx]
            if fault_info is not None:
                resp = LSQExecuteRespBundle.create_load(
                    entry.seqnum,
                    walker.tid,
                    0,
                    entry.dest_phys_reg,
                    is_async=False,
                    fault_info=fault_info,
                    rob_idx=entry.rob_idx,
                    alloc_no=entry.alloc_no,
                    dest_valid=entry.dest_valid,
                    cluster_id=walker.cluster_id,
                    iq_local_id=walker.iq_local_id,
                )
            else:
                resp = LSQExecuteRespBundle.create_load(
                    entry.seqnum,
                    walker.tid,
                    0,
                    entry.dest_phys_reg,
                    is_async=True,
                    rob_idx=entry.rob_idx,
                    alloc_no=entry.alloc_no,
                    dest_valid=entry.dest_valid,
                    cluster_id=walker.cluster_id,
                    iq_local_id=walker.iq_local_id,
                )
                # The split vector channel (a2): set on the
                # constructed bundle - create_load's plain
                # signature cannot carry the wide value (the
                # translator resolves the VecValue alias
                # only in dataclass field/constructor
                # positions, not in a plain method's
                # signature or defaults).
                resp.vec_result = walker.assembled
                resp.vec_result_valid = True
            s.lsq_execute_resp(resp)
            # ADR 0033 SS9: LSQ owns fu_real_complete for LDA.
            s.fu_real_complete(
                walker.cluster_id, walker.iq_local_id
            )
            if entry.dest_valid:
                s.sb_setReg(entry.dest_phys_reg)
            s.parent_lq_force_complete(lq_idx)
            wi = s.vec_lq_owner[lq_idx]
            s.vec_lq_owner[lq_idx] = -1
            if wi >= 0:
                s.vec_walkers[wi] = None

        # --- Layer 2-4: @update_once — forward to sub-blocks ---
        @update_once
        def up_process():
            # LSQP-2: Squash walk MOVED to up_squash_walk (P3 round-5, G1a).
            # The walk now runs in its own @update_once block constrained to
            # execute AFTER lq_core.up_process, so a same-tick D-Cache
            # completion's completed=True write (to the live next_lq_A buffer,
            # shallow-aliased with state_lq) is visible and the walk backs off
            # instead of double-firing fu_real_complete (the H2 window).
            # See up_squash_walk below.

            # C4: Process nonSpecInstReady — forward the release to SQStoreCL,
            # which finds the SQ entry matching pending_non_spec_ready_rob_idx
            # and clears non_spec (Spec §1.3, §1.13; P2: rob_idx-keyed).
            # Runs early so a same-cycle up_once_store_translated (if any)
            # sees the cleared flag.
            # P1 class B: the CAM search + non_spec clear + SC canWB +
            # storesToWB increment moved into SQStoreCL.non_spec_release
            # (buffered, applied in the child's up_process_insert before
            # up_once_store_translated; the storesToWB increment is applied
            # in the child's up_clear @update_ff).
            if s.pending_non_spec_ready:
                target_rob_idx = s.pending_non_spec_ready_rob_idx
                s.parent_sq_non_spec_release(target_rob_idx)
                s.pending_non_spec_ready = False
                s.pending_non_spec_ready_rob_idx = 0

            # ADR 0041: the fence_complete forwarding (ADR 0029) is DELETED —
            # the placeholder is disabled by its trigger's completion event
            # (FENCE: the skip-writeback commit path in SQStoreCL; aq: the
            # parent's execute processing firing disable_barrier), not by
            # seqnum CAM matching.

            # C3: Two-phase dependents setup — Cycle N+1 phase (Spec §1.13,
            # ADR 0024 D3 + D5 REVERSAL).  Runs BEFORE insert_load processing so
            # the setup for the PREVIOUS insert completes in this cycle.  This
            # runs AFTER LQCoreCL.up_process (constraint U(lq_core.up_process)
            # < U(up_process)), which has already processed the insert and
            # reset pending_producers=0 for entry reuse safety.
            #
            # ADR 0024 D5 REVERSAL: set_dependent now direct-indexes the producer
            # SQ entry by producer_sq_idx (P2: the sq_idx itself is the
            # recycle-guard tag) and returns True ONLY if the producer is
            # still in-flight (valid + NOT eff_addr_valid — dispatched but
            # not yet translated).  pending_producers=1 is set on the LQ
            # entry ONLY when set_dependent returns True; otherwise the load
            # proceeds via forward_query + waiting_sq_idx (ADR 0027) for
            # post-translation RAW.
            #
            # R15/R26 fix: uses CalleeIfcCL methods (parent_sq_set_dependent,
            # parent_lq_set_pending_producers) instead of directly writing
            # child state.  LQCoreCL buffers to pending_* and commits via
            # @update_ff (1-cycle delay; safe because load needs DTLB
            # translation before reaching load_translated).
            # LSQ refactor (batch 3): drain the dependents setup QUEUE
            # (one entry per load inserted last cycle with an alive predicted
            # producer).  Direct-index SQ + in-flight check (delegated to
            # SQStoreCL).  set_dependent returns True only if the producer is
            # still in-flight (not translated); on True, set
            # pending_producers=1 on the LQ entry (after LQCoreCL's insert
            # handler reset it to 0 in this cycle).  P2: tagged by the
            # producer's sq_idx (seqnum tag retired; recycle-safe per the P1
            # argument, plus the child's valid-bit checks).
            for _dq_lq_idx, _dq_prod in list(s.pending_dependents_setups):
                should_set = s.parent_sq_set_dependent(_dq_prod, _dq_lq_idx)
                if should_set:
                    s.parent_lq_set_pending_producers(_dq_lq_idx, 1)
            s.pending_dependents_setups = []

            # ADR 0024 Decision 1: Process insert_load — forward to LQCoreCL.insert
            # (dispatch-time allocation).  lq_idx was computed combinationally
            # in the CalleeIfcCL method; here we forward it + dispatch fields
            # to the sub-block.  sq_head (sqIt) = youngest store at load
            # dispatch = tid * cfg_sq_per_thread + state_sq_alloc[tid].
            #
            # Same-cycle store fix: if a store is being inserted in the same
            # cycle for the same thread, state_sq_alloc hasn't been incremented
            # yet (it's committed in up_clear @update_ff).  The load's sq_head
            # must include this store so forward_query can find it.  Without
            # this adjustment, the load would miss the store in the SQ CAM scan,
            # go to D-Cache, and read stale data.
            # LSQ refactor (batch 3): multi-slot insert forwarding.  For each
            # buffered load slot: Design C same-cycle older-store count
            # (pairwise checker generalizes to all same-tid pending pairs),
            # sq_head/sq_snap adjustment (Design B), producer liveness probe,
            # forward to LQCoreCL.insert, buffer dependents setup.
            for _li in range(s.cfg_load_insert_ports):
                lslot = s.pending_insert_load_slots[_li]
                if lslot is None or lslot.processed:
                    continue
                tid = lslot.tid
                _n_older = 0
                for sslot in s.pending_insert_store_slots:
                    if sslot is None or sslot.processed:
                        continue
                    if sslot.tid != tid:
                        continue
                    _c_ss = sslot.dispatch_slot
                    _c_ls = lslot.dispatch_slot
                    if _c_ss < 0 or _c_ls < 0:
                        raise RuntimeError(
                            "Design C: same-cycle load/store pair without a "
                            f"dispatch_slot (store={_c_ss} load={_c_ls}) — a "
                            "missing slot is a hard error (plan Ruling C)"
                        )
                    _c_slot = _c_ss < _c_ls
                    _c_seq = sslot.seqnum < lslot.seqnum
                    _C["checks"] += 1
                    if _c_seq:
                        _C["seq_older"] += 1
                    if _c_slot:
                        _C["slot_older"] += 1
                    # UNCONDITIONAL checker (not env-dependent): the dispatch
                    # slot decides the same-cycle age, and the seqnum verdict
                    # must agree.
                    if _c_slot != _c_seq:
                        _C["mismatch"] += 1
                        raise RuntimeError(
                            "Design C checker: dispatch_slot order disagrees "
                            "with seqnum order ("
                            f"slot {_c_ss}<{_c_ls} = {_c_slot}, seq "
                            f"{sslot.seqnum}<{lslot.seqnum} = {_c_seq})"
                        )
                    if _c_slot:
                        _n_older += 1
                # Same-cycle older pending stores are NOT committed to the SQ
                # counter yet (their inserts commit in up_clear), so shift the
                # sq_head/sq_snap by n_older (Design B/C — retires the
                # Revision-6b youngest_older_store_sq_idx walk).
                sq_head = (
                    tid * s.cfg_sq_per_thread
                    + s.state_sq_alloc[tid]
                    + _n_older
                )
                lslot.sq_snap = (
                    s.sq_store.state_sq_alloc_count[tid] + _n_older
                )
                # C2 + ADR 0024 D5 REVERSAL: snapshot the StoreSet predicted
                # producer's liveness (valid && not translated) at dispatch —
                # at dispatch the producer is guaranteed alive (LFST valid ⟺
                # not translated), and one cycle later (Cycle N) the slot is
                # still alive (translation doesn't free it).  P2: the tag IS
                # the sq_idx now, checked by the child at Cycle N+1.
                producer_sq_idx = lslot.producer_sq_idx
                producer_seqnum = 0
                producer_alive = False
                if producer_sq_idx != 0:
                    producer_entry = s.sq_store.state_sq[producer_sq_idx]
                    if (
                        producer_entry.valid
                        and not producer_entry.eff_addr_valid
                    ):
                        producer_alive = True
                        producer_seqnum = producer_entry.seqnum
                s.parent_lq_insert(
                    lslot.lq_idx,
                    lslot.seqnum,
                    rob_idx=lslot.rob_idx,  # P1
                    alloc_no=lslot.alloc_no,  # P7
                    sre_id=lslot.sre_id,  # SRE-cancel (B)
                    tid=tid,
                    pc=lslot.pc,
                    strictly_ordered=lslot.strictly_ordered,
                    sq_head=sq_head,
                    is_atomic=lslot.is_atomic,  # H4: ADR 0024 D3
                    is_acquire=lslot.is_acquire,  # rv64ua
                    sq_idx=lslot.sq_idx,  # rv64ua
                    # P1 class D: decode fields passed through the insert ifc
                    # (the child's insert handler sets them — the parent no
                    # longer writes state_lq directly).
                    size=lslot.mem_size,  # N2: ADR 0024 D6
                    is_signed=lslot.is_signed,
                    is_lr=lslot.is_lr,  # N2: ADR 0024 D6
                    is_data_prefetch=lslot.is_data_prefetch,  # GAP-R3-2
                    dest_phys_reg=lslot.dest_phys_reg,  # Bug 5
                    dest_valid=lslot.dest_valid,  # ACT4 x0-poison fix
                    predicted_producer_sq_idx=producer_sq_idx,  # ADR 0024 D5
                    predicted_producer_seq=producer_seqnum,  # ADR 0024 D5
                    force_virt=lslot.force_virt,  # Hypervisor
                    sq_snap=lslot.sq_snap,  # Design B
                )
                # C3: Buffer dependents setup for Cycle N+1 (two-phase
                # pattern — see the pending_dependents_setups queue note).
                if producer_sq_idx != 0 and producer_alive:
                    s.pending_dependents_setups.append(
                        (lslot.lq_idx, producer_sq_idx)
                    )
                lslot.processed = True

            # ADR 0024 Decision 1: Process insert_store — forward to SQStoreCL.insert
            # (dispatch-time allocation).  sq_idx was computed combinationally
            # in the CalleeIfcCL method.
            # LSQ refactor (batch 3): multi-slot store forwarding — forward
            # each buffered store slot to SQStoreCL.insert + fire
            # populate_lfst (ADR 0024 D5 REVERSAL Part 2).  Barrier
            # PLACEHOLDERS (is_fence_store) never populate LFST — they never
            # translate, so a dependent tagged with the placeholder's sq_idx
            # would dangle forever.
            for _si in range(s.cfg_store_insert_ports):
                sslot = s.pending_insert_store_slots[_si]
                if sslot is None or sslot.processed:
                    continue
                tid = sslot.tid
                # Batch3-fix: sq_head == this store's own sq_idx (the
                # single-slot era guaranteed the identity because both
                # were tid*per+state_sq_alloc[tid]; keep it multi-slot).
                sq_head = sslot.sq_idx
                s.parent_sq_insert(
                    sslot.sq_idx,
                    sslot.seqnum,
                    rob_idx=sslot.rob_idx,  # P1
                    alloc_no=sslot.alloc_no,  # P7
                    tid=tid,
                    pc=sslot.pc,
                    is_atomic=sslot.is_atomic,
                    sq_head=sq_head,
                    non_spec=sslot.non_spec,  # C4 / D2
                    ssid=sslot.ssid,  # ADR 0024 D5 (N1)
                    size=sslot.mem_size,  # N2: ADR 0024 D6
                    is_sc=sslot.is_sc,  # N2: ADR 0024 D6
                    is_release=sslot.is_release,  # rv64ua
                    amo_op=sslot.amo_op,  # rv64ua
                    dest_phys_reg=sslot.dest_phys_reg,  # rv64ua SC
                    dest_valid=sslot.dest_valid,  # ACT4 x0-poison fix
                    cache_maintenance=sslot.cache_maintenance,  # ADR 0018
                    cbo_type=sslot.cbo_type,  # ADR 0018
                    # P1 class E: decode fields passed through the insert ifc
                    # (the child's insert handler sets them — the parent no
                    # longer writes state_sq directly).
                    is_fence_store=sslot.is_fence_store,  # ADR 0029
                    barrier=sslot.is_barrier,  # ADR 0041
                    predicted_producer_seq=sslot.producer_seq,  # C2 / D5
                    predicted_producer_sq_idx=(
                        sslot.producer_sq_idx  # ADR 0024 D5
                    ),
                    force_virt=sslot.force_virt,  # Hypervisor
                )
                if sslot.ssid != 0 and not sslot.is_fence_store:
                    s.parent_ss_populate_lfst(
                        sslot.ssid,
                        sslot.sq_idx,
                    )
                sslot.processed = True

            # Process execute_load: fill execute-time fields + DTLB translation
            # ADR 0024 D1: execute_load takes the dispatch-allocated lq_idx
            # (from insert_load).  NO allocation — just writes vaddr/size/is_lr
            # to the pre-allocated LQ entry and triggers DTLB.  The entry was
            # already populated with dispatch fields (valid, seqnum, pc, tid,
            # strictly_ordered, sq_head) by insert_load → LQCoreCL.insert.
            # Split/unaligned per ADR 0005.
            # ADR 0041: the C4 is_load_barred execute-skip is DELETED —
            # younger loads now proceed at execute (they occupy LSQ slots and
            # wait via the Revision-6b youngest-older-store hold on the
            # active placeholder; released at its disable event).
            # H2 (Spec §1.2): iterate all per-port load slots.  Each non-None,
            # non-processed slot is processed independently — up to LoadPorts
            # loads may be issued per cycle.  Processed slots are cleared by
            # up_clear.
            for p in range(s.cfg_load_ports):
                slot = s.pending_exec_load_slots[p]
                if slot is None or slot.processed:
                    continue
                lq_idx = slot.lq_idx
                load_seqnum = s.lq_core.state_lq[lq_idx].seqnum
                # C6: Squashed-bypass path (Spec §3.11) — skip ALL memory
                # access (DTLB, CAM, D-Cache, AMO RMW, LR/SC), short-circuit
                # to execute_resp.  The entry may already be invalidated by
                # the squash walk (up_clear @update_ff runs before up_process
                # @update_once), but seqnum remains readable.
                # ADR 0028: fu_or_lsq_done_idx removed (IQ entry freed at issue).
                # ADR 0025: ro_inst_executed removed (completion arrival IS executed).
                if slot.squashed:
                    # Bug 5: fire LSQExecuteRespBundle with squashed=True.
                    # dest_phys_reg still needed so WriteBack can wake dependents.
                    # is_async=False: no D-Cache access (squash short-circuit).
                    # ACT4 x0-poison fix: stamp the entry's dest_valid so a
                    # dest-less squashed load converts with dest_count=0.
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_load(
                            load_seqnum,
                            slot.tid,
                            0,
                            s.lq_core.state_lq[lq_idx].dest_phys_reg,
                            squashed=True,
                            is_async=False,
                            rob_idx=s.lq_core.state_lq[lq_idx].rob_idx,
                            dest_valid=s.lq_core.state_lq[lq_idx].dest_valid,
                        )
                    )
                    # ADR 0033 §9 Q13: squashed LDA fast path — fire
                    # fu_real_complete IMMEDIATELY at execute_load cycle
                    # (same cycle as squashed-bypass lsq_execute_resp), NOT
                    # at op_lat or D-Cache response.  The IQ entry must be
                    # deallocated + dependents woken in this cycle so the
                    # squashed load does not occupy IQ capacity.  LSQ owns
                    # this fire (FUPool skips LDA in its Q12 fast path).
                    s.fu_real_complete(slot.cluster_id, slot.iq_local_id)
                    # A1+B1 fix: use force_complete via the CallerIfcCL port
                    # instead of direct state write. parent.up_process runs
                    # BEFORE lq.up_process (M(insert) < U(up_process)), so a
                    # direct write to state_lq[idx]["completed"]=True would be
                    # overwritten by insert's completed=False reset.
                    s.parent_lq_force_complete(lq_idx)
                    # Pair-atomicity of AMOs (2026-11-08, lrsc-deadlock fix;
                    # spec note in LQCoreCL_SubBlock_Spec.md §3.12): an AMO is
                    # ONE instruction with an LQ half and an SQ half sharing
                    # one ROB entry — a squashed AMO is all-or-nothing.  This
                    # bypass skips the AMO RMW (set_amo_data will never fire),
                    # so the paired SQ half must resolve the same way: no
                    # memory effect, no writeback, entry released, storesToWB
                    # credited back (SQStoreCL.pair_kill).  Identity = the
                    # paired SQ slot (LQ entry sq_idx, set at dispatch; the
                    # live-entry seqnum match is the recycle guard).
                    _pair_lq_e = s.lq_core.state_lq[lq_idx]
                    if _pair_lq_e.is_atomic:
                        _psq_idx = _pair_lq_e.sq_idx
                        if 0 <= _psq_idx < s.sq_store.cfg_sq_size:
                            _psq_e = s.sq_store.state_sq[_psq_idx]
                            if (
                                _psq_e.valid
                                and _psq_e.seqnum == load_seqnum
                            ):
                                s.parent_sq_pair_kill(_psq_idx)
                    slot.processed = True
                elif slot.predicated:  # GAP-R3-1: predicated-false fast path
                    # Skip DTLB/CAM/D-Cache; same short-circuit as squashed-bypass.
                    # Result=0 per spec §3.3 "execute_resp with zero result".
                    # Bug 5: fire LSQExecuteRespBundle (not 3 positional args).
                    # squashed=False: predicated-false still writes 0 to dest reg.
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_load(
                            load_seqnum,
                            slot.tid,
                            0,
                            s.lq_core.state_lq[lq_idx].dest_phys_reg,
                            is_async=False,
                            rob_idx=s.lq_core.state_lq[lq_idx].rob_idx,
                            dest_valid=s.lq_core.state_lq[lq_idx].dest_valid,
                        )
                    )
                    # A1+B1 fix: use force_complete (same reason as squashed path)
                    s.parent_lq_force_complete(lq_idx)
                    slot.processed = True
                else:
                    tid = slot.tid
                    vaddr = slot.vaddr
                    tag = lq_idx  # DTLB tag = LQ index (is_sq=0, is_frag1=0)

                    # Write execute-time fields directly to the pre-allocated entry
                    # (insert_load already set dispatch fields via LQCoreCL.insert)
                    # N2 (ADR 0024 D6): size and is_lr are set at insert time -
                    # NOT here.  Only vaddr remains execute-time.
                    # ADR 0028: inst_list_idx removed (fu_or_lsq_done_idx eliminated).
                    # ADR 0033 §10: cluster_id/iq_local_id carried from
                    # execute_load (forwarded by FUPool's fu_complete_lsq_load
                    # call).  Persisted here so LQCoreCL completion sites can
                    # fire fu_real_complete(cluster_id, iq_local_id) for LDA.
                    entry = s.lq_core.state_lq[lq_idx]
                    # Fix 3 (rv64ua lrsc): the squash walk runs before execute
                    # processing writes cluster_id on the LQ entry (same-cycle
                    # squash) — its walk-time fire is impossible. Complement: if
                    # the target LQ entry is already invalid (squashed) when
                    # execute processing arrives, fire fu_real_complete from the
                    # slot identity and skip the DTLB request.
                    # P3 H3 guard (plan-set 2026-09-05 round 4): fire ONLY if
                    # the entry's seqnum equals the seqnum carried in the
                    # execute slot (captured at execute_load call time). A
                    # recycled entry carries a different seqnum — its slot
                    # identity is not ours, so firing would deallocate an
                    # unrelated live IQ entry.
                    if not entry.valid:
                        if entry.seqnum == slot.seqnum:
                            s.fu_real_complete(
                                slot.cluster_id, slot.iq_local_id
                            )
                        slot.processed = True
                        continue  # skip DTLB translate_req for the squashed load
                    # ADR 0041: aq-load EXECUTE disable event.  A plain
                    # acquire load's LQ entry carries its SQ barrier
                    # placeholder's sq_idx (the AMO-pair handle; dispatch
                    # allocates the placeholder before the load).  At the aq
                    # load's execute the placeholder is DISABLED: the child
                    # clears its barrier bit, which makes it TRANSPARENT to the
                    # SQ's derived sq_oldest_unscanned and thereby releases
                    # younger loads held on it (Design B; was
                    # clear_youngest_pointer).  AMOs share the handle shape
                    # (sq_idx = their own store-half anchor) and disable at
                    # their load-leg execute too; plain loads carry sq_idx=-1
                    # and never fire.  Idempotent on re-execution.
                    _aq_sq_idx = entry.sq_idx
                    if entry.is_acquire and _aq_sq_idx >= 0:
                        s.parent_sq_disable_barrier(_aq_sq_idx)
                    size = entry.size  # N2: read insert-time value for split detection
                    # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag from
                    # the LQ entry — the TB two-stage walker keys on it.
                    force_virt = entry.force_virt

                    # ADR 0005: split detection.  M3 (2026-11-01): the
                    # access splits at the first boundary it crosses.  4KB
                    # page boundaries are 64B-line boundaries, so splitting
                    # at the first crossed CACHE-LINE boundary yields the
                    # identical fragments for page-crossing accesses while
                    # also covering cross-line/misaligned shapes — every
                    # request reaching the D-Cache is then line-contained
                    # (its contract).  size <= 8 crosses at most one
                    # boundary, so 2 fragments always suffice.
                    line_offset = vaddr & (P.CacheBlkSize - 1)
                    is_split = (line_offset + size) > P.CacheBlkSize
                    split_dict = None
                    # Gap 2: ident = the requesting instruction's rob_idx
                    # (kwarg on translate_req — invisible to positional-
                    # capture block-test mocks).
                    _rid = entry.rob_idx
                    # C3 translate-typing (2026-11-20 cluster ruling; MMU
                    # §3.8 "the REQUESTER's own access type"; LQCoreCL §3.12
                    # pair-atomicity): an AMO is ONE instruction presented as
                    # STORE/AMO at translation — its LQ half must NOT ask for
                    # a LOAD-typed translation (the load-type ask raises
                    # 13/5 and wins the pair's shared fault slot, while
                    # Spike's mmu_t::amo is a single store_slow_path
                    # translation → 15/7 with W enforced, closing the
                    # read-only-page partial-load hole).  LR stays load-typed
                    # (13/5); SC is store-typed on the SQ path.  On the v1
                    # wire the store/AMO access class is is_load=False.
                    _xlate_is_load = not (
                        entry.is_atomic
                        and not entry.is_lr
                    )
                    # Gap 1: per-tag issue-era record (request-generation
                    # tie for the stale-epoch discard).
                    s.trans_req_era[tag] = s.state_trans_epoch[tid]
                    s.trans_req_era_present[tag] = True
                    if is_split:
                        frag0_size = P.CacheBlkSize - line_offset
                        frag1_size = size - frag0_size
                        frag1_vaddr = vaddr + frag0_size
                        split_dict = SplitRecord(
                            frag0_valid=False,
                            frag1_valid=False,
                            frag0_fault=_make_fault_info(),
                            frag1_fault=_make_fault_info(),
                            frag0_paddr=0,
                            frag1_paddr=0,
                            frag0_size=frag0_size,
                            frag1_size=frag1_size,
                            frag0_vaddr=vaddr,
                            frag1_vaddr=frag1_vaddr,
                        )
                        # Issue two DTLB translate_reqs (ADR 0005, ADR 0022):
                        # frag0 uses tag=lq_idx (is_sq=0, is_frag1=0);
                        # frag1 uses tag=(1<<N)|lq_idx (is_sq=0, is_frag1=1).
                        # FORCE_VIRT (5th arg) is passed only for hlv/hsv so
                        # the block-test mocks (4-arg capture) keep working.
                        # Gap 1 single-generation record: era= carries the
                        # creation-time record value written just above.
                        if force_virt:
                            s.parent_translate_req(
                                tag,
                                vaddr,
                                tid,
                                _xlate_is_load,
                                True,
                                ident=_rid,
                                era=s.trans_req_era[tag],
                            )
                            frag1_tag = (1 << s.cfg_tag_n) | tag
                            s.trans_req_era[frag1_tag] = s.state_trans_epoch[tid]
                            s.trans_req_era_present[frag1_tag] = True
                            s.parent_translate_req(
                                frag1_tag,
                                frag1_vaddr,
                                tid,
                                _xlate_is_load,
                                True,
                                ident=_rid,
                                era=s.trans_req_era[frag1_tag],
                            )
                        else:
                            s.parent_translate_req(
                                tag,
                                vaddr,
                                tid,
                                _xlate_is_load,
                                ident=_rid,
                                era=s.trans_req_era[tag],
                            )
                            frag1_tag = (1 << s.cfg_tag_n) | tag
                            s.trans_req_era[frag1_tag] = s.state_trans_epoch[tid]
                            s.trans_req_era_present[frag1_tag] = True
                            s.parent_translate_req(
                                frag1_tag,
                                frag1_vaddr,
                                tid,
                                _xlate_is_load,
                                ident=_rid,
                                era=s.trans_req_era[frag1_tag],
                            )
                    else:
                        # Single DTLB translate_req (split field cleared via
                        # set_execute_fields split=None).
                        if force_virt:
                            s.parent_translate_req(
                                tag,
                                vaddr,
                                tid,
                                _xlate_is_load,
                                True,
                                ident=_rid,
                                era=s.trans_req_era[tag],
                            )
                        else:
                            s.parent_translate_req(
                                tag,
                                vaddr,
                                tid,
                                _xlate_is_load,
                                ident=_rid,
                                era=s.trans_req_era[tag],
                            )
                    # P1 class F/G: vaddr + mem-IQ identity + split routed
                    # through the child's set_execute_fields (buffered,
                    # applied in the child's up_process to next_lq_A).
                    s.parent_lq_set_execute_fields(
                        lq_idx,
                        vaddr,
                        slot.cluster_id,
                        slot.iq_local_id,
                        split_dict,
                    )
                    # ADR 0024 D1: NO alloc increment — insert_load already did it
                    slot.processed = True
                    # ADR 0033 §12 Q15: push (cluster_id, iq_local_id) to L1
                    # speculation shift register at T_issue. The shift
                    # register fires fu_early_complete at
                    # T_issue + L1_HIT_LAT - ISS_LAT (speculative, before
                    # L1 hit/miss known). Fire-and-release: slot releases
                    # on pop; LQ entry lifecycle is owned by LQ state.
                    # Depth=0 (default ISS_LAT=1, L1_HIT_LAT=1) is the
                    # degenerate case — push is a no-op (early-ack would
                    # fire same cycle, handled outside shift register).
                    # P1 class L: push routed through the child's push_l1_spec
                    # (buffered, applied in the child's up_clear @update_ff)
                    # — ACCEPT +1 cycle (grill decision 2026-08-11).
                    if s.lq_core.cfg_l1_shift_depth > 0:
                        s.parent_lq_push_l1_spec(
                            slot.cluster_id,
                            slot.iq_local_id,
                            load_seqnum,
                        )

            # Process execute_store: fill execute-time fields + DTLB translation
            # ADR 0024 D1: execute_store takes the dispatch-allocated sq_idx
            # (from insert_store).  NO allocation — just writes vaddr/size/data
            # to the pre-allocated SQ entry and triggers DTLB.  The entry was
            # already populated with dispatch fields by insert_store → SQStoreCL.insert.
            # Split/unaligned per ADR 0005.
            # ADR 0041: the C4 is_store_barred execute-skip is DELETED —
            # younger stores proceed at execute; their memory writes are
            # already serialized behind the placeholder's commit by SQ
            # program order + the commit boundary (canWB set by
            # commit_stores), so no extra gating is needed.
            # H2 (Spec §1.2): iterate the STA + STD slot pools — same loop
            # pattern as execute_load above.  Up to storeAddrPorts STA and
            # storeDataPorts STD micro-ops may be issued per cycle (batch 4:
            # independent pools; STA drained before STD).
            for slot in (
                s.pending_exec_store_addr + s.pending_exec_store_data
            ):
                if slot is None or slot.processed:
                    continue
                sq_idx = slot.sq_idx
                store_seqnum = s.sq_store.state_sq[sq_idx].seqnum
                # C6: Squashed-bypass path (Spec §3.11) — skip ALL memory
                # access, short-circuit to execute_resp.
                # ADR 0028: fu_or_lsq_done_idx removed (IQ entry freed at issue).
                # ADR 0025: ro_inst_executed removed (completion arrival IS executed).
                if slot.squashed:
                    # Bug 5: fire LSQExecuteRespBundle (not 3 positional args).
                    # Stores have dest_count=0 (no PhysRegFile write).
                    # create_store_bypass sets squashed=True, dest_count=0.
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_store_bypass(
                            store_seqnum,
                            slot.tid,
                            squashed=True,
                            rob_idx=s.sq_store.state_sq[sq_idx].rob_idx,
                        )
                    )
                    # P1 class H: completed=True routed through the child's
                    # force_complete (buffered, applied in the child's
                    # up_process_insert).
                    s.parent_sq_force_complete(sq_idx)
                    # Fix 1 (rv64ua lrsc): a squashed SC's LDA-lifecycle mem-IQ entry is
                    # freed only by fu_real_complete (ADR 0033 §9), which normally fires at
                    # SC writeback — never reached for a squashed SC (the bypass skips the
                    # D-Cache store). Fire it here so the mem-IQ slot does not leak. The
                    # discriminator is sq_entry.is_sc (insert-time, survives the bypass;
                    # the bypass skips the ADDR processing that would write the SQ entry's
                    # cluster_id/iq_local_id, which stay 0) AND store_uop=="ADDR" (the SC's
                    # paired STD slot has no cluster/iq identity and already deallocated at
                    # issue). Slot values are the identity source.
                    if (
                        s.sq_store.state_sq[sq_idx].is_sc
                        and slot.store_uop == "ADDR"
                    ):
                        s.fu_real_complete(
                            slot.cluster_id, slot.iq_local_id
                        )
                    slot.processed = True
                else:
                    tid = slot.tid
                    vaddr = slot.vaddr
                    tag = sq_idx  # for SQ DTLB tag computation
                    store_uop = slot.store_uop  # ADR 0027: "ADDR" or "DATA"

                    sq_entry = s.sq_store.state_sq[sq_idx]
                    # Fix 3 (rv64ua lrsc): store-side complement of the LQ leg — an
                    # SC/AMO squashed between issue and STA processing has cl=0 at
                    # walk time, so its LDA-lifecycle mem-IQ slot is live and leaks
                    # unless freed here. If the target SQ entry is already invalid
                    # (squashed) at STA processing time, fire fu_real_complete from
                    # the slot identity and skip the DTLB request. The fire is gated
                    # on is_sc + store_uop=="ADDR" (the SC identity is
                    # carried on the slot; a plain STA was deallocated at issue and
                    # must never fire into a possibly re-occupied slot) plus a
                    # cluster_id != 0 sanity guard on the slot identity.
                    # Crash-2 single-owner rule (plan-set 2026-09-07,
                    # Problem A): a paired AMO fires BOTH legs (fu_pool
                    # fu_complete_lsq_load + fu_complete_lsq_store, same
                    # cluster_id/iq_local_id), so this site and the LQ
                    # complement above would each free the shared slot in one
                    # tick ([MEMIQ_SINGLEFIRE]). The LQ (LDA-lifecycle) half
                    # owns an AMO's shared slot at invalidate time; `is_atomic`
                    # is gated OUT here. SC is store-only (no LQ execute leg),
                    # so the SQ side owns SC's slot.
                    if not sq_entry.valid:
                        if (
                            sq_entry.is_sc
                            and slot.store_uop == "ADDR"
                            and slot.cluster_id != 0
                        ):
                            s.fu_real_complete(
                                slot.cluster_id, slot.iq_local_id
                            )
                        slot.processed = True
                        continue  # skip DTLB for the squashed store
                    # ADR 0028: inst_list_idx removed (fu_or_lsq_done_idx eliminated).
                    # ADR 0027: STA sets vaddr + triggers DTLB; STD sets data.
                    # The legacy None (unified) branch is REMOVED.
                    # P1 class I: the ADDR/DATA execute-time fields are routed
                    # through the child's set_execute_fields / set_store_data
                    # (buffered, applied in the child's up_process_insert).
                    if store_uop == "ADDR":
                        size = sq_entry.size
                        # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag
                        # from the SQ entry — the TB two-stage walker keys on
                        # it for hsv.
                        force_virt = sq_entry.force_virt
                        # ADR 0027: DTLB only for STA (store_uop == "ADDR")
                        # ADR 0005 split detection, M3 (2026-11-01): split at
                        # the first crossed CACHE-LINE boundary (4KB page
                        # boundaries are line boundaries — identical fragments
                        # for page-crossing accesses; every D-Cache request is
                        # then line-contained).  cbo ops (cache_maintenance)
                        # are line/block ops — never fragment (cbo.zero's
                        # block semantics, M4).
                        line_offset = vaddr & (P.CacheBlkSize - 1)
                        is_split = (
                            not sq_entry.cache_maintenance
                            and (line_offset + size) > P.CacheBlkSize
                        )
                        split_dict = None
                        # Gap 2: ident = the requesting instruction's rob_idx
                        # (kwarg on translate_req — invisible to positional-
                        # capture block-test mocks).
                        _sq_rid = sq_entry.rob_idx
                        # Gap 1: per-tag issue-era record.
                        s.trans_req_era[
                            (1 << (s.cfg_tag_n + 1)) | tag
                        ] = s.state_trans_epoch[tid]
                        s.trans_req_era_present[
                            (1 << (s.cfg_tag_n + 1)) | tag
                        ] = True
                        if is_split:
                            frag0_size = P.CacheBlkSize - line_offset
                            frag1_size = size - frag0_size
                            frag1_vaddr = vaddr + frag0_size
                            split_dict = SplitRecord(
                                frag0_valid=False,
                                frag1_valid=False,
                                frag0_fault=_make_fault_info(),
                                frag1_fault=_make_fault_info(),
                                frag0_paddr=0,
                                frag1_paddr=0,
                                frag0_size=frag0_size,
                                frag1_size=frag1_size,
                                frag0_vaddr=vaddr,
                                frag1_vaddr=frag1_vaddr,
                                frag0_done=False,
                                frag1_done=False,
                            )
                            sq_tag = (1 << (s.cfg_tag_n + 1)) | tag
                            # Gap 1 single-generation record: era= carries
                            # the creation-time record value written above.
                            if force_virt:
                                s.parent_translate_req(
                                    sq_tag,
                                    vaddr,
                                    tid,
                                    False,
                                    True,
                                    ident=_sq_rid,
                                    era=s.trans_req_era[sq_tag],
                                )
                            else:
                                s.parent_translate_req(
                                    sq_tag,
                                    vaddr,
                                    tid,
                                    False,
                                    ident=_sq_rid,
                                    era=s.trans_req_era[sq_tag],
                                )
                            frag1_tag = sq_tag | (1 << s.cfg_tag_n)
                            s.trans_req_era[frag1_tag] = s.state_trans_epoch[tid]
                            s.trans_req_era_present[frag1_tag] = True
                            if force_virt:
                                s.parent_translate_req(
                                    frag1_tag,
                                    frag1_vaddr,
                                    tid,
                                    False,
                                    True,
                                    ident=_sq_rid,
                                    era=s.trans_req_era[frag1_tag],
                                )
                            else:
                                s.parent_translate_req(
                                    frag1_tag,
                                    frag1_vaddr,
                                    tid,
                                    False,
                                    ident=_sq_rid,
                                    era=s.trans_req_era[frag1_tag],
                                )
                        else:
                            sq_tag = (1 << (s.cfg_tag_n + 1)) | tag
                            if force_virt:
                                s.parent_translate_req(
                                    sq_tag,
                                    vaddr,
                                    tid,
                                    False,
                                    True,
                                    ident=_sq_rid,
                                    era=s.trans_req_era[sq_tag],
                                )
                            else:
                                s.parent_translate_req(
                                    sq_tag,
                                    vaddr,
                                    tid,
                                    False,
                                    ident=_sq_rid,
                                    era=s.trans_req_era[sq_tag],
                                )
                        s.parent_sq_set_execute_fields(
                            sq_idx,
                            vaddr,
                            slot.cluster_id,
                            slot.iq_local_id,
                            split_dict,
                        )
                    if store_uop == "DATA":
                        s.parent_sq_set_store_data(sq_idx, slot.data)
                    slot.processed = True

            # ADR 0021 C6: store commit is handled by the commit_stores
            # CalleeIfcCL (direct-forward to sq_store.commit_stores) — no
            # pending state, no up_process handling needed.  The two-stage
            # pipeline (canWB → up_once_writeback_stores) runs autonomously
            # in SQStoreCL.

            # Process translate_result: set phys_addr on LQ and/or SQ entry
            # ADR 0005: handle split fragment translations separately.
            # ADR 0022: bit-field tag decode [is_sq:1][is_frag1:1][idx:N].
            # Batch 5: drain the whole queue — up to cfg_DTLBPorts results
            # arrive per cycle from the multi-port DTLBProbe result FIFO.
            for _res in s.pending_translate_results:
                tag = _res.tag
                paddr = _res.paddr
                fault = _res.fault
                # ADR 0033 §12 Q15: L1 hit/miss from DTLBProbeCL's VA probe.
                l1_hit = _res.l1_hit
                N = s.cfg_tag_n
                idx_mask = (1 << N) - 1
                actual_idx = tag & idx_mask
                is_frag1 = (tag >> N) & 1
                is_sq = (tag >> (N + 1)) & 1

                # ---- Gap 1/Gap 2 consumer gates (plan-set 2026-11-11
                # revision round 2; translation-response discipline) ----
                # (1) Identity tie (Gap 2 #1): a stamped response must
                # belong to the entry's CURRENT occupant (the request
                # carries the requesting instruction's rob_idx — the
                # no-seqnum identity — echoed unchanged through the MMU's
                # tlb_hint).  Mismatch = dead incarnation (recycled entry):
                # discard silently — the occupant's own request is in
                # flight or already answered, so no re-issue.
                _hint = _res.hint
                if _hint != 0:
                    _ident_echo = (_hint & 0xFFF) - 1
                    _page_echo = (_hint >> 12) & 0xFFFFFFFF
                    # BT4 (companion to T3-beta): the peeked entry is
                    # read field-wise per queue. LQEntry and SQEntry
                    # are different records carrying the same four
                    # fields this gate reads (valid / rob_idx /
                    # vaddr / split, the split an Optional[
                    # SplitRecord] on both), so the reads are stated
                    # as scalars per branch rather than through one
                    # local holding either record.
                    if is_sq:
                        _ep_valid = s.sq_store.state_sq[actual_idx].valid
                        _ep_rob_idx = (
                            s.sq_store.state_sq[actual_idx].rob_idx
                        )
                        _ep_vaddr = s.sq_store.state_sq[actual_idx].vaddr
                        _sp = s.sq_store.state_sq[actual_idx].split
                    else:
                        _ep_valid = s.lq_core.state_lq[actual_idx].valid
                        _ep_rob_idx = (
                            s.lq_core.state_lq[actual_idx].rob_idx
                        )
                        _ep_vaddr = s.lq_core.state_lq[actual_idx].vaddr
                        _sp = s.lq_core.state_lq[actual_idx].split
                    # Expected fragment vaddr for the page-fold tie (rob_idx
                    # alone recycles over a long run; the page fold closes
                    # the temporal alias).
                    if is_frag1:
                        _exp_va = (
                            _sp.frag1_vaddr
                            if _sp is not None
                            else 0
                        )
                    else:
                        _exp_va = _ep_vaddr
                    if (
                        not _ep_valid
                        or _ep_rob_idx != _ident_echo
                        or ((_exp_va >> 12) & 0xFFFFFFFF) != _page_echo
                    ):
                        continue
                # (2) Epoch discipline (Gap 1, MMU_Block_Spec §3.9 step 5):
                # a response carrying a stale epoch (issued before the last
                # squash / serialize-after fence) is DISCARDED and the
                # access re-translates with fresh state.
                # (2b) Request-generation tie (plan-set 2026-11-14:
                # narrowed to STRICTLY-OLDER generations only): a response
                # whose echoed epoch is strictly older than the era the
                # entry's CURRENT request was created under answers a PRIOR
                # incarnation's request (rob_idx aliases across a squash;
                # the era does not).  Drop it — the occupant's own request
                # is in flight or already answered.  Equal/newer echoes are
                # NEVER dropped here (the pre-fix != comparison silently
                # dropped the request's own response when an ic_squash bump
                # landed between creation and issue — split-frag LQ wedge);
                # the stale_epoch gate below keeps its discard+re-translate
                # pairing for bumped generations.
                _res_epoch = _res.epoch
                if (
                    _res_epoch != 0
                    and s.trans_req_era_present[tag]
                    and _res_epoch < s.trans_req_era[tag]
                ):
                    continue
                # (3) Stale-capture fault gate (Gap 2 #2): a fault raised
                # from a capture that predates a retired translation-CSR
                # write must NOT be architected — discard + re-translate
                # with fresh CSR state.
                # (3b) Fault re-validation (Gap 2 #2, the ruling's
                # "discard it and re-issue/re-translate with fresh CSR
                # state"): a STAMPED translation fault is re-translated
                # until its capture identity+gen is stable across two
                # attempts.  The first delivery is always discarded — the
                # capture may predate a translation-affecting CSR write
                # that has not yet retired/architected at delivery time
                # (the write lands between the response and the trap), and
                # the re-translation re-captures fresh CSR state.  A fault
                # that persists with an UNCHANGED capture stamp is
                # architected.  Unstamped (legacy block-test) faults keep
                # the old one-shot behavior.
                _retrans = bool(_res.stale_epoch)
                if (
                    not _retrans
                    and _res.capture_stale
                    and fault.fault_code != 0
                ):
                    _retrans = True
                if not _retrans and fault.fault_code != 0 and _hint != 0:
                    # The raw hint uniquely identifies the capture
                    # incarnation (cgen/page/ident composite).
                    if (
                        not s.pending_fault_retry_present[tag]
                        or s.pending_fault_retry[tag] != _hint
                    ):
                        s.pending_fault_retry[tag] = _hint
                        s.pending_fault_retry_present[tag] = True
                        _retrans = True
                if _retrans:
                    _retranslate_stale(tag, actual_idx, is_frag1, is_sq)
                    continue
                # ---- end Gap 1/Gap 2 consumer gates -------------------

                # V-3b: a vec-owned LQ entry's element
                # translation - record it on the walker and
                # skip every scalar side effect (no
                # set_phys_addr, so the entry never becomes
                # eff_addr_valid and LQCore never auto-issues
                # it; no L2 speculation push; no R2 recheck -
                # the walker owns the entry until it
                # completes the instruction through the resp
                # currency).
                if (
                    not is_sq
                    and not is_frag1
                    and s.vec_lq_owner[actual_idx] >= 0
                ):
                    _walker = s.vec_walkers[
                        s.vec_lq_owner[actual_idx]
                    ]
                    if _walker is not None:
                        if fault.fault_code != 0:
                            _vec_load_complete(_walker, fault)
                        else:
                            _walker.paddr = paddr
                            _walker.phase = "dcache"
                            _walker.xlate_inflight = False
                    continue

                if is_sq:
                    # SQ entry (is_sq=1).  P1 class J: the split-frag / fault /
                    # fsm / eff_addr_valid state writes moved into
                    # sq_store.set_phys_addr (extended; the child's
                    # up_process_insert applies them).  The SQ fault path has
                    # no parent-side effects; the child fires clear_lfst on
                    # the idle→translated transition.
                    s.parent_sq_set_phys_addr(
                        actual_idx, paddr, fault, is_frag1
                    )
                else:
                    # LQ entry (is_sq=0).  P1 class K: the state writes moved
                    # into lq_core.set_phys_addr (extended); the method
                    # returns the translation outcome computed from committed
                    # state, and the parent fires the side effects (fault
                    # bundles, fu_real_complete, sb_setReg, fu_nack, L2 push).
                    outcome, fault_val = s.parent_lq_set_phys_addr(
                        actual_idx, paddr, fault, is_frag1, l1_hit
                    )
                    entry = s.lq_core.state_lq[actual_idx]
                    if outcome == "fault_complete":
                        # C5: Translation fault — complete the load with the
                        # fault, skip D-Cache access.
                        # Bug 5: fire LSQExecuteRespBundle (not 3 positional args).
                        # is_async=False: translation fault is combinational.
                        # DECISION 1 F3: fault_val is a FaultInfo descriptor —
                        # carry it so mtval = faulting VA reaches the trap.
                        # DECISION 1: the producer (LQCore
                        # _set_phys_addr) always returns a FaultInfo
                        # -- its single return carries FaultInfo() or
                        # a constructed descriptor in every arm, and
                        # producers send FaultInfo only (ADR 0025 /
                        # DECISION 1 producer normalization, 2026-12-03).
                        # No consumer-side coercion remains.
                        _fi = fault_val
                        s.lsq_execute_resp(
                            LSQExecuteRespBundle.create_load(
                                entry.seqnum,
                                entry.tid,
                                0,
                                entry.dest_phys_reg,
                                is_async=False,
                                fault_info=_fi,
                                rob_idx=entry.rob_idx,
                                dest_valid=entry.dest_valid,
                            )
                        )
                        # ADR 0033 §9: Translation fault LDA completion — fire
                        # fu_real_complete.
                        s.fu_real_complete(
                            entry.cluster_id, entry.iq_local_id
                        )
                        # ADR 0033 §10 Primary path: fire sb_setReg at N (same
                        # cycle as fu_real_complete).  A fault completion is
                        # non-squashed — the dest gets the fault result for
                        # dependent wakeup (WriteBack routes fault to ROB).
                        # ACT4 x0-poison fix: suppressed for a dest-less
                        # load — there is no dest to mark ready.
                        if entry.dest_valid:
                            s.sb_setReg(entry.dest_phys_reg)
                    elif outcome == "ok":
                        # ADR 0033 §12 Q15/Q2: L2 speculation push + fu_nack
                        # fire ONLY on the non-split success path (the split
                        # completion path never speculates L2).  L1 hit cancels
                        # L2 speculation; L1 miss fires fu_nack to undo the
                        # speculative L1 fu_early_complete.
                        if (
                            entry.split is None
                            and entry.valid
                            and not l1_hit
                        ):
                            if s.lq_core.cfg_l2_shift_depth > 0:
                                # P1 class L: L2 push routed through the
                                # child's push_l2_spec (buffered, applied in
                                # the child's up_clear @update_ff) — ACCEPT
                                # +1 cycle (grill decision 2026-08-11).
                                s.parent_lq_push_l2_spec(
                                    entry.cluster_id,
                                    entry.iq_local_id,
                                    entry.seqnum,
                                )
                            s.fu_nack(
                                entry.cluster_id, entry.iq_local_id
                            )

                    # R2 (2026-11-01, deferred violation repair): when this
                    # load's own translation completes, RE-CHECK it against
                    # OLDER stores whose translate-time scan it outlived (the
                    # scan skips loads with eff_addr_valid=0 and never
                    # re-checks them — SQStoreCL_SubBlock_Spec §5's recorded
                    # hole), using the SAME window law the scan uses — age
                    # (store.sq_alloc < load.sq_snap, ADR 0042 keys) and the
                    # LSQDepCheckShift range overlap (GAP-R3-6); the scan's
                    # strictly_ordered exclusion is applied here too.
                    # Stores still un-translated are NOT re-checked here: their
                    # own translate-time scan will see this (now translated)
                    # load.  Fire scope (C10 reliance chain): only pairs the
                    # SQ forward CAM cannot serve — a split load skips the CAM
                    # entirely and a split store is non-forwardable (ADR 0021
                    # C10) — can commit stale data; those are repaired via
                    # violation_signal/replay (LQCoreCL, sticky+ack) at every
                    # translation completion until the store is visible
                    # (completed), so a replay that again outruns the store's
                    # writeback is repaired again.
                    if (
                        outcome == "ok"
                        and entry.valid
                        and not entry.strictly_ordered
                    ):
                        if entry.split is None:
                            d_lo = paddr
                        else:
                            d_lo = paddr
                            if entry.split.frag0_valid:
                                d_lo = entry.split.frag0_paddr
                            for _p in s.lq_core.pending_set_phys_addrs:  # cl_check: allow=R23  (bounded per-tick call queue, ≤ DTLBPorts entries)
                                if (
                                    _p.idx == actual_idx
                                    and not _p.is_frag1
                                ):
                                    d_lo = _p.paddr
                        d_hi = d_lo + entry.size - 1
                        _shift = cfg.LSQDepCheckShift
                        ls = d_lo >> _shift
                        le2 = d_hi >> _shift
                        _found = None
                        _sbase = entry.tid * s.cfg_sq_per_thread
                        for _sl in range(s.cfg_sq_per_thread):
                            st = s.sq_store.state_sq[_sbase + _sl]
                            if not st.valid or not st.eff_addr_valid:
                                continue
                            # Visible / never-written stores cannot make the
                            # load stale.  Visibility is the writeback ISSUE
                            # (issued=True, both fragments for a split store):
                            # the write is on the cache's accept queue ahead
                            # of any later load read (FIFO delivery, stores
                            # first), and every accepted merge — including a
                            # pending PL2 merge — wins over fill data at
                            # response time (R3).  A squashed or failed-SC
                            # store never writes at all — excluded so the
                            # repair terminates on it.
                            if (
                                st.issued
                                or st.sc_failed
                                or st.is_squashed
                            ):
                                continue
                            # Window law: the store must be OLDER than the
                            # load (d_sq = sq_snap - sq_alloc >= 1).
                            if st.sq_alloc >= entry.sq_snap:
                                continue
                            # Data stores only (R3b: ZERO carries data).
                            if st.cache_maintenance and (
                                st.cbo_type != CboType.ZERO.value
                            ):
                                continue
                            # C10 reliance chain: pairs the forward CAM
                            # serves never commit stale data (forward hit /
                            # partial-stall / waiting_data).
                            if (
                                entry.split is None
                                and st.split is None
                            ):
                                continue
                            if (
                                st.cbo_type == CboType.ZERO.value
                                and st.size == P.CacheBlkSize
                            ):
                                _wins = [
                                    (
                                        st.phys_addr
                                        & ~(P.CacheBlkSize - 1),
                                        P.CacheBlkSize,
                                    )
                                ]
                            elif st.split is not None:
                                _wins = [
                                    (
                                        st.split.frag0_paddr,
                                        st.split.frag0_size,
                                    ),
                                    (
                                        st.split.frag1_paddr,
                                        st.split.frag1_size,
                                    ),
                                ]
                            else:
                                _wins = [(st.phys_addr, st.size)]
                            for (_ws, _wz) in _wins:  # cl_check: allow=R23  (bounded ≤ 2-entry window list per store)
                                ss = _ws >> _shift
                                se2 = (_ws + _wz - 1) >> _shift
                                if ls <= se2 and ss <= le2:
                                    _found = st
                                    break
                            if _found is not None:
                                break
                        if _found is not None:
                            s.parent_lq_deferred_violation(
                                actual_idx,
                                _found.seqnum,
                                _found.pc,
                            )
            # Batch 5: the queue is cleared HERE (consumer side), not in
            # up_clear -- @update_ff runs before @update_once in a tick,
            # so an up_clear-side clear would drop results appended
            # since the previous tick.
            s.pending_translate_results = []

            # V-3b: vec channel - claim walkers for pending
            # execute_vec_load slots, route execute_vec_store
            # payloads onto SQ entries, and step the walkers.
            # Deliberately a sequential walker (pricing SS3.3):
            # one element at a time per walker - DTLB translate,
            # then a DCache access on the existing ports -
            # in element order.
            for p in range(s.cfg_load_ports):
                slot = s.pending_exec_vec_load_slots[p]
                if slot is None or slot.processed:
                    continue
                lq_idx = slot.lq_idx
                entry = s.lq_core.state_lq[lq_idx]
                if slot.squashed:
                    # Mirror the scalar squashed LDA bypass
                    # (Spec SS3.11): resp + fu_real_complete +
                    # force_complete, no memory access.
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_load(
                            entry.seqnum,
                            slot.tid,
                            0,
                            entry.dest_phys_reg,
                            squashed=True,
                            is_async=False,
                            rob_idx=entry.rob_idx,
                            dest_valid=entry.dest_valid,
                        )
                    )
                    s.fu_real_complete(
                        slot.cluster_id, slot.iq_local_id
                    )
                    s.parent_lq_force_complete(lq_idx)
                    slot.processed = True
                    continue
                if not entry.valid:
                    # Squashed between insert and execute
                    # (the scalar path's H3 complement): fire
                    # from the slot identity only on a seqnum
                    # match; a recycled entry is not ours.
                    if entry.seqnum == slot.seqnum:
                        s.fu_real_complete(
                            slot.cluster_id, slot.iq_local_id
                        )
                    slot.processed = True
                    continue
                _wi = None
                for _cand in range(len(s.vec_walkers)):
                    if s.vec_walkers[_cand] is None:
                        _wi = _cand
                        break
                if _wi is None:
                    continue  # no free walker: retry next cycle
                _walker = VecWalker(
                    lq_idx=lq_idx,
                    tid=slot.tid,
                    eff_addrs=slot.eff_addrs,
                    elem_size=slot.elem_size,
                    cursor=0,
                    assembled=slot.old_vd,
                    cluster_id=slot.cluster_id,
                    iq_local_id=slot.iq_local_id,
                    seqnum=slot.seqnum,
                    phase="xlate",
                    xlate_inflight=False,
                    paddr=0,
                    dc_data=0,
                    dc_fault=0,
                )
                s.vec_walkers[_wi] = _walker
                s.vec_lq_owner[lq_idx] = _wi
                slot.processed = True
                if not slot.eff_addrs:
                    # vl=0 (or a vl-independent empty list):
                    # no elements to walk - complete now with
                    # the assembled value still at its seed
                    # (the old vd, V-5b: a vl=0 load leaves
                    # vd undisturbed).
                    _vec_load_complete(_walker, None)
            for p in range(s.cfg_store_addr_ports):
                slot = s.pending_exec_vec_store_slots[p]
                if slot is None or slot.processed:
                    continue
                sq_idx = slot.sq_idx
                if slot.squashed:
                    # Mirror the scalar squashed STA bypass.
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_store_bypass(
                            s.sq_store.state_sq[sq_idx].seqnum,
                            slot.tid,
                            squashed=True,
                            rob_idx=s.sq_store.state_sq[sq_idx].rob_idx,
                        )
                    )
                    s.parent_sq_force_complete(sq_idx)
                    slot.processed = True
                    continue
                s.parent_sq_set_execute_fields(
                    sq_idx,
                    slot.eff_addrs[0] if slot.eff_addrs else 0,
                    0,
                    0,
                    None,
                )
                s.parent_sq_set_vec_payload(
                    sq_idx,
                    VecLsuPayload(
                        eff_addrs=slot.eff_addrs,
                        elem_size=slot.elem_size,
                        store_data=slot.vec_store_data,
                    ),
                )
                slot.processed = True
            for wi in range(len(s.vec_walkers)):
                walker = s.vec_walkers[wi]
                if walker is None:
                    continue
                entry = s.lq_core.state_lq[walker.lq_idx]
                if (
                    not entry.valid
                    or entry.seqnum != walker.seqnum
                ):
                    # Squashed (or recycled) mid-walk: abandon
                    # silently - the squash machinery owns the
                    # entry's completion accounting, as for an
                    # in-flight scalar load.
                    s.vec_walkers[wi] = None
                    s.vec_lq_owner[walker.lq_idx] = -1
                    continue
                if walker.phase == "xlate":
                    if walker.xlate_inflight:
                        continue
                    _va = walker.eff_addrs[walker.cursor]
                    # The entry's vaddr tracks the element
                    # (the DTLB identity tie's page fold keys
                    # on it), exactly as the scalar path sets
                    # it before its translate_req.
                    s.parent_lq_set_execute_fields(
                        walker.lq_idx,
                        _va,
                        walker.cluster_id,
                        walker.iq_local_id,
                        None,
                    )
                    _tag = walker.lq_idx
                    s.trans_req_era[_tag] = s.state_trans_epoch[
                        walker.tid
                    ]
                    s.trans_req_era_present[_tag] = True
                    s.parent_translate_req(
                        _tag,
                        _va,
                        walker.tid,
                        True,
                        ident=entry.rob_idx,
                        era=s.trans_req_era[_tag],
                    )
                    walker.xlate_inflight = True
                elif walker.phase == "dcache":
                    s.dcache_load_pa_req(
                        LoadToDCacheReq(
                            paddr=walker.paddr,
                            size=walker.elem_size,
                            idx=walker.lq_idx,
                            is_frag1=False,
                            cflow_hint=_VEC_WALKER_HINT_BASE + wi,
                        )
                    )
                    walker.phase = "dcache_wait"
                elif walker.phase == "dcache_done":
                    if walker.dc_fault != 0:
                        _vec_load_complete(
                            walker,
                            FaultInfo(
                                fault_valid=True,
                                fault_code=walker.dc_fault,
                                fault_addr=walker.eff_addrs[
                                    walker.cursor
                                ],
                            ),
                        )
                    else:
                        _sz = walker.elem_size
                        # Cast-led wide assembly: the mask is
                        # built on a VecValue (in int64,
                        # (1 << (_sz * 8)) - 1 collapses to 0
                        # at _sz == 8 and a _shift >= 64
                        # aliases onto a low field), and
                        # dc_data is widened BEFORE masking
                        # (masking in int64 first would zero
                        # every EEW=64 element).
                        _wmask = (VecValue(1) << (_sz * 8)) - 1
                        _val = VecValue(walker.dc_data) & _wmask
                        # Masked placement, not an OR: the
                        # assembly is seeded with the old vd
                        # (V-5b), so the element's field is
                        # cleared before the loaded value lands.
                        _shift = walker.cursor * _sz * 8
                        _emask = _wmask << _shift
                        walker.assembled = (
                            walker.assembled & ~_emask
                        ) | (_val << _shift)
                        walker.cursor += 1
                        if walker.cursor >= len(
                            walker.eff_addrs
                        ):
                            _vec_load_complete(walker, None)
                        else:
                            walker.phase = "xlate"
                            walker.xlate_inflight = False


            # ADR 0017 + ADR 0024 D2: Direct LSQ→StoreSet training path.
            # When LQCoreCL detects a violation, forward (store_pc, load_pc)
            # directly to StoreSetCL — bypasses IEW Control/IQ routing latency.
            # C8: violation_signal is now owned by LQCoreCL (aliased to parent);
            # LQCoreCL fires it directly.  C2: mdu_violation port is kept as
            # unused for backward compat (was the old MemDepUnit path); the
            # real training now goes to s.ss_violation().
            if s.lq_core.pending_violation_detected:
                store_pc = s.lq_core.pending_violation_commit_store_pc
                load_pc = s.lq_core.pending_violation_commit_load_pc
                s.ss_violation(store_pc, load_pc)

            # C2: Forward squash to StoreSetCL (Spec §3.4, ADR 0024 D2).
            # P5 (plan-set 2026-09-05): MOVED to up_squash_walk — the
            # positional bounds (the walk's youngest→oldest descent offsets
            # over the squashed SQ run) only exist after the walk's SQ
            # partition scan, which runs after this block.  The walk
            # consumes pending_store_set_squash and calls s.ss_squash().

            # C3: Forward TLBI invalidation to both sub-blocks (Spec §1.9,
            # §1.10, ADR 0021 C3).  Each sub-block owns its stale flag and
            # scan logic.  Full flush only (addr ignored).
            # G7: Now that SQStoreCL C3 is implemented, forward to both.
            # Timing fix: track the tid just forwarded so the has_stale
            # sync check below skips it THIS cycle.  Sub-block stale_mark
            # (@update_once) runs AFTER this up_process, so has_stale would
            # return False prematurely for the just-forwarded tid.  The
            # sync check will pick it up next cycle when stale entries
            # are actually marked.
            just_forwarded_tid = -1
            if s.pending_tlbi_inv:
                tlbi_tid = s.pending_tlbi_inv_tid
                s.lq_tlbi_inv(tid=tlbi_tid)
                s.sq_tlbi_inv(tid=tlbi_tid)
                s.pending_tlbi_inv = False
                # G7: Track per-tid sync state for tlbi_sync_comp
                s.pending_tlbi_sync[tlbi_tid] = True
                just_forwarded_tid = tlbi_tid

            # G7: Assert tlbi_sync_comp(tid) when both sub-blocks report
            # has_stale(tid)==False (Spec §1.9, ADR 0021 C3).
            # Skip the tid just forwarded this cycle — its stale entries
            # haven't been marked yet (stale_mark runs after this block).
            # R26: Calls go through CallerIfcCL ports (s.lq_has_stale /
            # s.sq_has_stale) wired via //= to sub-block CalleeIfcCL ports.
            for sync_tid in range(s.cfg_max_threads):
                if sync_tid == just_forwarded_tid:
                    continue
                if s.pending_tlbi_sync[sync_tid]:
                    lq_stale = s.lq_has_stale(sync_tid)
                    sq_stale = s.sq_has_stale(sync_tid)
                    if not lq_stale and not sq_stale:
                        s.tlbi_sync_comp(sync_tid)
                        s.pending_tlbi_sync[sync_tid] = False

        s.up_process = up_process

        # -------------------------------------------------------------------
        # P3 round-5 (G1a): Squash walk as its own @update_once block.
        # Constrained to run AFTER lq_core.up_process so a same-tick D-Cache
        # completion's completed=True write (to the live next_lq_A buffer,
        # shallow-aliased with state_lq) is visible to the walk's gate. The
        # real completion owns the release; the synthetic walk backs off,
        # eliminating the H2 walk-vs-completion double fu_real_complete.
        # Squashed entries become "holes" (valid=False); alloc/tail pointers
        # are NOT rolled back (holes strategy); count decremented in the
        # sub-block @update_ff.
        # -------------------------------------------------------------------
        @update_once
        def up_squash_walk():
            if s.pending_squash:
                squashed_num = s.pending_squash_num
                squash_pos = s.pending_squash_pos
                # P7: the seqnum fallback was REMOVED by directive — a
                # squash walk without its boundary position is a hard error.
                if squash_pos is None:
                    raise RuntimeError(
                        "P7: LSQ squash walk without a boundary position "
                        "(pending_squash_pos is None) — the seqnum "
                        "fallback was removed by directive"
                    )
                stid = s.pending_squash_tid
                # LQ partition walk
                lq_base = stid * s.cfg_lq_per_thread
                for offset in range(s.cfg_lq_size // s.cfg_max_threads):
                    local_idx = (
                        s.lq_core.state_lq_tail[stid] - 1 - offset
                    ) % s.cfg_lq_per_thread
                    idx = lq_base + local_idx
                    lq_entry = s.lq_core.state_lq[idx]
                    if lq_entry.valid and (
                        lq_entry.alloc_no > squash_pos
                    ):
                        # Q13 narrowed (round 4): fire only for IN-FLIGHT
                        # loads (lda_issued) that have NOT completed.
                        # G1a: read `completed` from the LIVE buffer
                        # (next_lq_A) — after lq_core.up_process this
                        # reflects a same-tick D-Cache completion, so the
                        # walk yields to the real completion (single fire).
                        _live_completed = s.lq_core.next_lq_A[idx].completed
                        if (
                            lq_entry.lda_issued
                            and not _live_completed
                        ):
                            s.fu_real_complete(
                                lq_entry.cluster_id, lq_entry.iq_local_id
                            )
                        s.lq_squash_entry(idx)
                    if local_idx == s.lq_core.state_lq_head[stid]:
                        break
                # SQ partition walk
                sq_base = stid * s.cfg_sq_per_thread
                sq_tail_local = s.sq_store.state_store_tail[stid]
                # P5: capture the squashed run's ring-descent offsets
                # (youngest first hit, oldest last hit) for the store_set
                # squash forwarding below.
                ss_first_off = None
                ss_last_off = None
                for offset in range(s.cfg_sq_size // s.cfg_max_threads):
                    local_idx = (sq_tail_local - 1 - offset) % s.cfg_sq_per_thread
                    idx = sq_base + local_idx
                    sq_entry = s.sq_store.state_sq[idx]
                    if (
                        sq_entry.valid
                        and sq_entry.alloc_no > squash_pos
                        and not sq_entry.canWB
                    ):
                        # Refined Fix 2 (rv64ua lrsc): a squashed SC/AMO's
                        # LDA-lifecycle mem-IQ entry is freed only by
                        # fu_real_complete (ADR 0033 §9), normally fired at
                        # SC result writeback / AMO completion — never reached
                        # here. G2a: gate on the explicit `wb_done` release
                        # flag (set at SC-fail / SC-ack / AMO LQ-completion)
                        # instead of the unreliable `!completed` proxy — an
                        # AMO's mem-IQ slot is freed at LQ-completion but its
                        # SQ `completed` is set later at store-ack, so
                        # `!completed` mis-fires the walk on a recycled slot
                        # (Flavor B). `cluster_id != 0` kept as identity
                        # sanity (un-executed entries have no valid target).
                        # Crash-1 single-owner rule (plan-set 2026-09-07,
                        # Problem A): a paired AMO shares ONE mem-IQ LDA slot
                        # with its LQ twin, and the LQ (LDA-lifecycle) half
                        # owns that slot's release at walk time — the
                        # LQ-partition loop above releases it. Firing here too
                        # for `is_atomic` double-freed the same slot in one tick
                        # ([MEMIQ_SINGLEFIRE]). SC is store-only (no LQ execute
                        # leg), so the SQ side keeps the fire for `is_sc` only.
                        # `sq_squash_entry` still runs for every entry — only
                        # the fu_real_complete broadcast is gated.
                        if (
                            sq_entry.is_sc
                            and sq_entry.cluster_id != 0
                            and not sq_entry.wb_done
                        ):
                            s.fu_real_complete(
                                sq_entry.cluster_id, sq_entry.iq_local_id
                            )
                        s.sq_squash_entry(idx)
                        if ss_first_off is None:
                            ss_first_off = offset
                        ss_last_off = offset
                    # IALIAS (plan-set 2026-08-13): NO break-on-head — iterate
                    # the FULL per-thread partition so wrapped-region survivors
                    # are squashed. canWB guard STAYS (committed survive).
                # P5 (plan-set 2026-09-05): forward the squash to StoreSetCL
                # with the squashed run's POSITIONAL bounds — this walk's
                # youngest→oldest descent offsets over the thread's SQ
                # partition — instead of the boundary seqnum.  The SQ is
                # program-ordered, so the offset run [first_off..last_off]
                # is exactly the set of squashed slots; StoreSetCL's LFST
                # recompute is positional (no seqnum anywhere).  An empty
                # run (both None) is a store_set-side no-op, matching the
                # old seqnum test finding nothing.
                if s.pending_store_set_squash:
                    s.ss_squash(
                        sq_base,
                        sq_tail_local,
                        ss_first_off,
                        ss_last_off,
                        stid,
                    )
                    s.pending_store_set_squash = False
                s.pending_squash = False

        s.up_squash_walk = up_squash_walk

        # -------------------------------------------------------------------
        # P5 trap-carrier LSQ release (option A, 2026-11-19 grill ruling).
        # Constrained AFTER lq_core.up_process (same H2 single-fire rule as
        # up_squash_walk): a same-tick D-Cache completion's completed=True
        # write to the live next_lq_A buffer is visible, so the release's
        # fu_real_complete yields to the real completion.  The parent
        # CAM-searches both partitions for the live carrier entry and
        # releases it through the squash-kill path extended to the boundary
        # carrier (the trap squash excludes it — it retires).
        # -------------------------------------------------------------------
        @update_once
        def up_trap_release():
            if not s.pending_trap_release:
                return
            t_tid = s.pending_trap_release_tid
            t_rob = s.pending_trap_release_rob_idx
            s.pending_trap_release = False
            s.pending_trap_release_tid = 0
            s.pending_trap_release_rob_idx = 0
            if not (0 <= t_tid < s.cfg_max_threads):
                return
            # LQ partition CAM (the carrier's load half / AMO LQ half).
            lq_base = t_tid * s.cfg_lq_per_thread
            for offset in range(s.cfg_lq_size // s.cfg_max_threads):
                local_idx = (
                    s.lq_core.state_lq_tail[t_tid] - 1 - offset
                ) % s.cfg_lq_per_thread
                idx = lq_base + local_idx
                lq_entry = s.lq_core.state_lq[idx]
                if (
                    lq_entry.valid
                    and lq_entry.rob_idx == t_rob
                ):
                    # mem-IQ slot release mirrors up_squash_walk (G1a: read
                    # completed from the LIVE buffer — yield to a same-tick
                    # real completion, single fire).
                    _live_completed = s.lq_core.next_lq_A[idx].completed
                    if (
                        lq_entry.lda_issued
                        and not _live_completed
                    ):
                        s.fu_real_complete(
                            lq_entry.cluster_id, lq_entry.iq_local_id
                        )
                    s.lq_squash_entry(idx)
                    break
            # SQ partition CAM (the carrier's store half / SC / AMO SQ half;
            # for an AMO this IS the pair partner of the LQ half above).
            sq_base = t_tid * s.cfg_sq_per_thread
            for offset in range(s.cfg_sq_size // s.cfg_max_threads):
                local_idx = (
                    s.sq_store.state_store_tail[t_tid] - 1 - offset
                ) % s.cfg_sq_per_thread
                idx = sq_base + local_idx
                sq_entry = s.sq_store.state_sq[idx]
                if (
                    sq_entry.valid
                    and sq_entry.rob_idx == t_rob
                ):
                    # Crash-1 single-owner rule (mirrors up_squash_walk): a
                    # paired AMO's mem-IQ slot is owned by its LQ half
                    # (released above); SC is store-only (no LQ execute leg)
                    # and keeps the SQ-side fire.
                    if (
                        sq_entry.is_sc
                        and sq_entry.cluster_id != 0
                        and not sq_entry.wb_done
                    ):
                        s.fu_real_complete(
                            sq_entry.cluster_id, sq_entry.iq_local_id
                        )
                    # Full-credit kill + §3.12 pair-kill rides the child's
                    # squash-kill machinery (pending_squash_entries).
                    s.parent_sq_trap_release(idx)
                    break

        s.up_trap_release = up_trap_release

        # P1 class M: Store execution completion notification (Spec §3.4,
        # §3.5) MOVED into SQStoreCL.up_once_waiting_data_to_executed — the
        # child owns the lsq_execute_resp output and the scan over its own
        # state (execute_resp_notified is now a child-owned field write).

        # --- Constraints: CalleeIfcCL methods run before @update_once ---
        # Note: commit_stores is direct-forward (no pending state, no
        # interaction with up_process) — no constraint needed, matching
        # the commit_loads pattern.
        s.add_constraints(
            M(s.execute_load) < U(up_process),
            M(s.execute_store_addr) < U(up_process),  # ADR 0027 STA
            M(s.execute_store_data) < U(up_process),  # ADR 0027 STD
            M(s.insert_load) < U(up_process),  # ADR 0024 D1
            M(s.insert_store) < U(up_process),  # ADR 0024 D1
            M(s.translate_result) < U(up_process),
            M(s.ic_squash) < U(up_process),
            M(s.tlbi_inv) < U(up_process),
            # PendingVarCheckPass: missing constraint
            # CalleeIfcCL .rdy lambdas read the same pending_* state that
            # up_process writes, so they must run before up_process.
            M(s.execute_load.rdy) < U(up_process),
            M(s.execute_store_addr.rdy) < U(up_process),  # ADR 0027 STA
            M(s.execute_store_data.rdy) < U(up_process),  # ADR 0027 STD
            M(s.insert_load.rdy) < U(up_process),  # ADR 0024 D1
            M(s.insert_store.rdy) < U(up_process),  # ADR 0024 D1
            # NOTE: M(s.translate_result.rdy) < U(up_process) is intentionally
            # omitted. translate_result is called by DTLBProbe.up_process, so
            # M<U propagates to U(DTLBProbe.up_process) < U(LSQParentCL.up_process).
            # This cycles with U(LSQParentCL) < U(LQCoreCL.tlbi_stale_scan)
            # (via M(tlbi_inv) < U(LQCoreCL.tlbi_stale_mark) < U(tlbi_stale_scan))
            # and U(LQCoreCL.tlbi_stale_scan) < U(DTLBProbe.up_process) (if
            # M(translate_req) < U(DTLBProbe.up_process) were added).
            # Registered semantics: 1-cycle latency is intentional.
            M(s.nonSpecInstReady.rdy) < U(up_process),
            # ADR 0033 §12 Q15: LSQParent's up_process pushes to L1 shift
            # register BEFORE LQCoreCL's up_once_l1_shift runs in the same
            # cycle. This way push+shift happen in one tick: at T_issue the
            # entry is pushed to slot[-1], then shifted to slot[0] (depth=2).
            # At T_issue + 1 the shift register pops slot[0] and fires
            # fu_early_complete. Total latency = L1_HIT_LAT - ISS_LAT.
            U(up_process) < U(s.lq_core.up_once_l1_shift),
            # ADR 0033 §12 Q15: same for L2 — up_process pushes to L2 shift
            # register (in translate_result branch) before L2 shift+pop runs.
            U(up_process) < U(s.lq_core.up_once_l2_shift),
            # C4: nonSpecInstReady buffers before up_process consumes it
            # (CAM search + clear non_spec).
            M(s.nonSpecInstReady) < U(up_process),
            # ADR 0041: the M(s.fence_complete) < U(up_process) constraint is
            # removed with the fence_complete CalleeIfcCL.
            # A1+B1 (Cycle A/B fix): Replaced parent-child ordering with
            # data-flow-accurate constraints. The old
            # U(s.lq_core.up_process) < U(up_process) is DROPPED.
            #
            # New data-flow constraint: LQCoreCL.up_once_violation_process
            # writes pending_violation_detected, which parent.up_process
            # reads. So this block must run BEFORE the parent.
            U(s.lq_core.up_once_violation_process) < U(up_process),
            # P3 round-5 (G1a): the squash walk runs AFTER lq_core.up_process
            # so a same-tick D-Cache completion's completed=True write (to the
            # live next_lq_A buffer) is visible to the walk's gate — the walk
            # backs off and the real completion is the single owner. No cycle:
            # up_squash_walk is a distinct block from up_process (which calls
            # lq_core.insert and must precede lq_core.up_process).
            U(s.lq_core.up_process) < U(up_squash_walk),
            # P5 trap-carrier release: buffered trap_release is consumed by
            # up_trap_release; the release's fu_real_complete must see a
            # same-tick D-Cache completion (H2 single-fire), so it runs after
            # lq_core.up_process like up_squash_walk.
            M(s.trap_release) < U(up_trap_release),
            M(s.trap_release.rdy) < U(up_trap_release),
            U(s.lq_core.up_process) < U(up_trap_release),
            # G1a (2026-09-07, plan-set block-test-fixes): the walk must be
            # ordered after EVERY same-tick LDA completion writer — up_process
            # AND up_once_load_translated (forward-hit LDA completion at
            # lq_core_cl.py:2568 writes completed=True to the shallow-aliased
            # entry then fires fu_real_complete) — so a same-tick completion
            # wins and the walk backs off (single fire). Same-cycle U<U
            # write-before-read on the shared `completed` field, no cycle (the
            # walk's lq_squash_entry is a pending-buffer append consumed by
            # up_clear @update_ff).
            U(s.lq_core.up_once_load_translated) < U(up_squash_walk),
            # The reverse direction (parent writes pending_insert* /
            # pending_set_phys_addrs* → LQCoreCL.up_process reads them) is
            # enforced by M(lq_core.insert/.set_phys_addr)
            # < U(lq_core.up_process) in lq_core_cl.py, which propagates to
            # U(parent.up_process) < U(lq_core.up_process). No cycle because
            # up_once_violation_process and up_process are different blocks.
            #
            # B3 fix (Trap #17 Pattern 1): The misused cross-cycle U<U constraint
            #   U(s.sq_store.up_process) < U(up_process)
            # is DELETED. It was forcing cross-cycle child-before-parent ordering
            # via constraints — cross-cycle handoff is @update_ff's job, NOT
            # constraints. This caused the pending_insert_processed overwrite race
            # (see plan-set doc 2026-08-06).
            #
            # The SQ path now mirrors the already-validated LQ path:
            #   - sq_store.up_process is split into up_process_insert +
            #     up_process_forward (see sq_store_cl.py).
            #   - M(sq_store.insert) < U(sq_store.up_process_insert) and
            #     M(sq_store.set_phys_addr) < U(sq_store.up_process_insert)
            #     are added in sq_store_cl.py (same-cycle M<U, legitimate).
            #   - These propagate to U(parent.up_process) <
            #     U(sq_store.up_process_insert), which does NOT cycle because
            #     this misused U<U is deleted.
            # P1 class M: the store execute_resp scan moved into
            # SQStoreCL.up_once_waiting_data_to_executed (child-owned); the
            # ordering U(up_once_store_translated) <
            # U(up_once_waiting_data_to_executed) is enforced by the child's
            # own chain constraint (up_process_insert → store_translated →
            # waiting_data_to_executed).
            # ADR 0028: C5 fu_or_lsq_done scan removed (IQ entry freed at issue).
            # Batch 4: the legacy M(STA)<M(STD) ordering constraints are
            # DELETED — STA and STD now write INDEPENDENT slot pools
            # (pending_exec_store_addr / pending_exec_store_data), so the
            # same-slot collision they guarded against cannot occur.
        )

        # --- Layer 5: @update_ff ---
        # R32/R_FV08: construct-local fresh-object FaultInfo factory — the
        # fault descriptor is stored by reference downstream (LQ/SQ entry
        # "fault" fields, execute-resp bundles), so a shared pre-allocated
        # struct would alias across cycles; fresh per call (same idiom as
        # read_operand_base_cl._make_direct_fault_info).
        def _make_fault_info():
            return FaultInfo()

        @update_ff
        def up_clear():
            if s.reset:
                # H2 (Spec §1.2): reset per-port execute pending slot
                # arrays (load / STA / STD pools).
                s.pending_exec_load_slots = [None] * s.cfg_load_ports
                s.pending_exec_store_addr = [None] * s.cfg_store_addr_ports
                s.pending_exec_store_data = [None] * s.cfg_store_data_ports
                # V-3b: reset the vec channel state.
                s.pending_exec_vec_load_slots = [
                    None
                ] * s.cfg_load_ports
                s.pending_exec_vec_store_slots = [
                    None
                ] * s.cfg_store_addr_ports
                s.vec_walkers = [None] * s.cfg_load_ports
                s.vec_lq_owner = [-1] * s.cfg_lq_size
                # C3: reset TLBI pending state
                s.pending_tlbi_inv = False
                s.pending_tlbi_inv_tid = 0
                s.pending_tlbi_sync = [False] * s.cfg_max_threads  # G7
                # ADR 0024 D1 + LSQ refactor (batch 3): reset the multi-slot
                # insert buffers + dependents setup queue.
                s.pending_insert_load_slots = _make_insert_load_slots()
                s.pending_insert_store_slots = _make_insert_store_slots()
                s.pending_dependents_setups = []
                s.state_lq_alloc = [0] * s.cfg_max_threads
                s.state_sq_alloc = [0] * s.cfg_max_threads
                s.pending_lq_alloc_next = 0
                s.pending_sq_alloc_next = 0
                s.pending_translate_results = []
                s.pending_fault_retry = _make_tag_int_map()
                s.pending_fault_retry_present = _make_tag_present_map()
                s.state_trans_epoch = [1] * s.cfg_max_threads
                s.trans_req_era = _make_tag_int_map()
                s.trans_req_era_present = _make_tag_present_map()
                s.pending_squash = False
                s.pending_squash_num = 0
                s.pending_squash_tid = 0
                # C2: reset StoreSet squash pending state
                s.pending_store_set_squash = False
                # #122 rev 2: the derived status registers are DELETED.
                # `_pending_has_wb` is a Layer-1 level refreshed every cycle
                # by the child's publish; reset it to the empty-queue value
                # only so R17 has an explicit initial state.
                s._pending_has_wb = False
                # M2 (Spec §1.4): reset update_next_cycle pulse + head snapshot
                s.pending_update_next_cycle = False
                s.state_sq_head_last = [0] * s.cfg_max_threads
                s.pending_next_sq_head_last = [None] * s.cfg_max_threads
                # ADR 0029: reset non-spec pending flags.  ADR 0041: the
                # fence_complete pending flags are removed (CAM chain deleted;
                # the barrier placeholders are reset by the sub-blocks' own
                # reset paths).
                s.pending_non_spec_ready = False
                s.pending_non_spec_ready_rob_idx = 0
                # P5 trap-carrier LSQ release: reset the buffered
                # trap_release (R17).
                s.pending_trap_release = False
                s.pending_trap_release_tid = 0
                s.pending_trap_release_rob_idx = 0
                # LSQ refactor (batch 3): per-slot insert state — the
                # separate non_spec/barrier pending scalars are gone.
            else:
                # H2 (Spec §1.2): clear processed per-port execute slots so
                # they are free for the next call.  ADR 0024 D1: execute_load/
                # execute_store no longer allocate (insert_load/insert_store
                # handle allocation) — only slot cleanup is needed here.
                # Barred (non-processed) slots are left untouched so the load
                # retries on the next cycle's up_process.
                for p in range(s.cfg_load_ports):
                    slot = s.pending_exec_load_slots[p]
                    if slot is not None and slot.processed:
                        s.pending_exec_load_slots[p] = None
                for _arr in (
                    s.pending_exec_store_addr,
                    s.pending_exec_store_data,
                ):
                    for p in range(len(_arr)):
                        if _arr[p] is not None and _arr[p].processed:
                            _arr[p] = None
                # V-3b: free processed vec pending slots.
                for _arr in (
                    s.pending_exec_vec_load_slots,
                    s.pending_exec_vec_store_slots,
                ):
                    for p in range(len(_arr)):
                        if _arr[p] is not None and _arr[p].processed:
                            _arr[p] = None
                # ADR 0024 D1 + LSQ refactor (batch 3): commit insert_load/
                # insert_store alloc increments per processed slot, then free
                # the slot.
                for _p in range(s.cfg_load_insert_ports):
                    _sl = s.pending_insert_load_slots[_p]
                    if _sl is not None and _sl.processed:
                        _tid = _sl.tid
                        s.state_lq_alloc[_tid] = (
                            s.state_lq_alloc[_tid] + 1
                        ) % s.cfg_lq_per_thread
                        s.pending_insert_load_slots[_p] = None
                for _p in range(s.cfg_store_insert_ports):
                    _sl = s.pending_insert_store_slots[_p]
                    if _sl is not None and _sl.processed:
                        _tid = _sl.tid
                        s.state_sq_alloc[_tid] = (
                            s.state_sq_alloc[_tid] + 1
                        ) % s.cfg_sq_per_thread
                        s.pending_insert_store_slots[_p] = None
                # Batch 5: the queue is NOT cleared here -- up_clear
                # (@update_ff) runs BEFORE up_process (@update_once) in a
                # tick; the consumer clears it right after its drain loop.
                # ADR 0041: the fence_complete comment block is removed with
                # the fence_complete chain.
                # LSQP-2: Squash walk moved to up_process (@update_once)
                # because CalleeIfcCL calls are not allowed in @update_ff.
                # up_clear just clears the one-cycle pulse.
                # Clear one-cycle pulses (set by @update_once in the
                # previous cycle).  @update_once runs after @update_ff, so
                # setting pending_* directly in @update_once and clearing it
                # here in the next cycle produces a clean 1-cycle pulse.
                # R_VAR pending-clear exception applies.
                s.pending_update_next_cycle = False
                # R15: commit pending_next_sq_head_last → state_sq_head_last
                for tid_idx in range(s.cfg_max_threads):
                    if s.pending_next_sq_head_last[tid_idx] is not None:
                        s.state_sq_head_last[tid_idx] = (
                            s.pending_next_sq_head_last[tid_idx]
                        )
                        s.pending_next_sq_head_last[tid_idx] = None
                # #122 rev 2: NO status commit here.  The free counts are
                # exact committed-state reads at each use
                # (free_lq_entries / free_sq_entries) and has_stores_to_wb()
                # reads the child's same-cycle published level — a register
                # sample of either would lag one edge (the rev-1 defect).
                # up_clear therefore reads no child-owned state at all.

        s.up_clear = up_clear

        # M2 (Spec §1.4): update_next_cycle pulse — True on the cycle the SQ
        # head is popped.  Computed in an @update_once block (NOT @update_ff)
        # because PyMTL3 does not reliably order @update_ff blocks across
        # components via U < U constraints (verified empirically: up_clear ran
        # before sq_store.up_ff_store_complete despite the constraint, seeing
        # a stale head).  @update_once runs AFTER ALL @update_ff blocks by the
        # CL scheduling rule, so sq_store.state_store_head is guaranteed fresh
        # (committed by up_ff_store_complete in the @update_ff phase).  Compare
        # to the last-cycle snapshot (state_sq_head_last, reset by up_clear on
        # s.reset) to detect the advance, then update the snapshot.
        @update_once
        def up_once_update_next_cycle():
            any_popped = False
            for tid_idx in range(s.cfg_max_threads):
                if (
                    s.sq_store.state_store_head[tid_idx]
                    != s.state_sq_head_last[tid_idx]
                ):
                    any_popped = True
                    s.pending_next_sq_head_last[tid_idx] = (
                        s.sq_store.state_store_head[tid_idx]
                    )  # R15
            if any_popped:
                s.pending_update_next_cycle = True  # 1-cycle pulse: set in @update_once, cleared in @update_ff next cycle

        s.up_once_update_next_cycle = up_once_update_next_cycle

        # -------------------------------------------------------------------
        # Phase 3 (W4): Backward bus contribution.
        # Fires every cycle with LSQ's contribution to the backward bus:
        #   bc_free_lq_entries[tid]       - free_lq_entries(tid), EXACT
        #   bc_free_sq_entries[tid]       - free_sq_entries(tid), EXACT
        #   bc_iew_has_stores_to_wb[tid]  - has_stores_to_wb(), same-cycle
        # #122 rev 2: the free counts are computed here from the children's
        # COMMITTED counts (state_lq_count / state_store_count), whose
        # @update_ff already ran at this cycle's edge — exact, no register
        # sample, no lag.  The has-stores level arrives through sq_status_in
        # (see the M(sq_status_in) < U(up_bc_contribute) constraint below).
        # -------------------------------------------------------------------
        s.bc_contribution = CallerIfcCL(Type=BackwardCtrlBus)

        # ADR 0045 (PSQ §3.5 amendment): the L1D-sourced fence-gate term.
        # L1D §1.17 `sbuf_empty` reaches the aggregation here on
        # stores_pending_ext (tie-off 0 = nothing buffered, so harnesses
        # without a real L1D are unchanged): has_stores_to_wb = (SQ not
        # empty) OR (Sbuffer not empty) — without it a fence could retire
        # over absorbed-but-undrained buffered writes.  Consumed by
        # up_bc_contribute below (Commit §1.7 usage unchanged).
        s.stores_pending_ext = InPort(Bits1)

        # R32: local helper wrapping external @dataclass constructor.
        # cl_check: const_func
        def _make_backward_bus():
            return BackwardCtrlBus()

        @update_once
        def up_bc_contribute():
            bus = _make_backward_bus()
            # Build lists of cfg_max_threads size (BackwardCtrlBus defaults
            # to P.MaxThreads which may be smaller than cfg_max_threads).
            bus.bc_free_lq_entries = [0] * s.cfg_max_threads
            bus.bc_free_sq_entries = [0] * s.cfg_max_threads
            for _t in range(s.cfg_max_threads):
                bus.bc_free_lq_entries[_t] = s.free_lq_entries(_t)
                bus.bc_free_sq_entries[_t] = s.free_sq_entries(_t)
            # PSQ §3.5 ADR-0045 amendment: (SQ not empty) OR (Sbuffer not
            # empty) — the sbuf term rides stores_pending_ext (L1D §1.17).
            sbuf_busy = int(s.stores_pending_ext) != 0
            bus.bc_iew_has_stores_to_wb = [
                s.has_stores_to_wb() or sbuf_busy
            ] * s.cfg_max_threads
            s.bc_contribution(bus)

        s.up_bc_contribute = up_bc_contribute

        # Fence.i fix: ensure pending_commit_stores and pending_store_complete
        # are visible to up_bc_contribute (which computes iew_has_stores).
        # Without these, iew_has_stores can be False in the same cycle stores
        # are committed, releasing fence.i before D-Cache writeback completes.
        s.add_constraints(
            M(s.sq_store.commit_stores) < U(up_bc_contribute),
            M(s.sq_store.store_complete) < U(up_bc_contribute),
            # #122 rev 2: the setter stores sq_store's published has-stores
            # level before up_bc_contribute reads it (same-cycle M<U).  The
            # setter is invoked from the child's publish block, so GenDAGPass
            # propagates this to U(child publish) < U(up_bc_contribute): the
            # contribution must not run before the publish that feeds it.
            M(s.sq_status_in) < U(up_bc_contribute),
        )

    # -------------------------------------------------------------------
    # #122 rev 2 (Spec §1.4): exact status queries — plain Python methods,
    # no interface.  These replace the deleted state_free_lq_entries /
    # state_free_sq_entries / state_has_stores_to_wb registers.
    #
    # Reading a child's COMMITTED `state_*` in a callee method / @update_once
    # is legal: the 5-layer rule forbids uncommitted cross-component reads
    # (a peer's @update_ff write staged for this edge), not committed ones.
    # `state_lq_count` / `state_store_count` are committed by the children's
    # own @update_ff at this cycle's edge, so the values below are stable for
    # the whole cycle and already include every allocation/deallocation
    # applied at that edge — exactly what the canonical children-first edge
    # read produced, with no one-cycle sample lag.
    # -------------------------------------------------------------------

    def free_lq_entries(s, tid):
        """Exact allocatable LQ entries for thread `tid` (Spec §1.4).

        ACT4 Zicclsm LQ-twin fix (2026-12-19): the allocatable count
        is the cyclic distance from the allocation pointer to the
        first still-valid entry -- NOT per_thread - state_lq_count.
        Squash decrements the live count but does NOT roll the
        allocation pointer back (squashed entries become holes), so
        under squash / SRE re-dispatch churn the count can report
        room while the pointer has already lapped a live entry;
        allocating there would overwrite the live entry in place and
        orphan its ROB entry (the load-side twin of the SQ deadlock
        fixed in free_sq_entries below: a live load parked on a
        translation / D-Cache wait, overwritten by a re-dispatched
        younger load).  Allocation is strictly in pointer order --
        insert_load claims state_lq_alloc[tid] + outstanding -- so
        the binding constraint is the run of invalid slots starting
        at the pointer.  Every allocation path (initial dispatch and
        SRE re-dispatch alike) flows through the insert_load gate
        that reads this value, so a valid entry at the pointer
        position stalls allocation instead of being overwritten.

        Pointer choice (the LQ asymmetry): insert_load CLAIMS from
        the parent's state_lq_alloc, but that pointer is committed by
        the parent's up_clear at the forward edge -- one edge BEFORE
        the child's entry commits -- so during the forward window it
        leads the committed entries by the in-flight inserts, and a
        scan based on it would under-read by exactly those inserts
        (the ones the callers separately net out via _outstanding;
        the #122 guard pin reads that window).  The scan therefore
        bases on the child's mirror tail, lq_core.state_lq_tail,
        which lq_core's up_clear advances in the SAME @update_ff
        that commits state_lq and state_lq_count -- both terms of
        the expression commit atomically at one edge, exactly as in
        the SQ form (sq_store.state_store_tail + state_sq).  The two
        pointers agree at every settled point (both advance once per
        insert); they differ only inside the forward window, by the
        in-flight count.  Both terms are committed-state reads,
        preserving the #122 rev-2 exactness property; same-cycle
        pending inserts are still netted out by the existing
        _outstanding term in _insert_load / _lq_insert_room.  The
        distance never exceeds per_thread - state_lq_count and
        equals it on any ring without squash holes, so correct
        consumers are bit-identical.
        """
        base = tid * s.cfg_lq_per_thread
        tail = s.lq_core.state_lq_tail[tid]
        free = 0
        for off in range(s.cfg_lq_per_thread):
            if s.lq_core.state_lq[
                base + (tail + off) % s.cfg_lq_per_thread
            ].valid:
                break
            free += 1
        return free

    def free_sq_entries(s, tid):
        """Exact allocatable SQ entries for thread `tid` (Spec §1.4).

        ACT4 Zicclsm fix (2026-12-19): the allocatable count is the
        cyclic distance from the allocation tail to the first
        still-valid entry -- NOT per_thread - state_store_count.
        Squash decrements the live count but does NOT roll the tail
        back (squashed entries become holes), so under squash / SRE
        re-dispatch churn the count can report room while the tail has
        already lapped a live entry; allocating there overwrote the
        live entry in place and orphaned its ROB entry (the
        ZicclsmD-fld / ZicclsmF-flw deadlock: a waiting_data head store
        overwritten by a re-dispatched younger store).  Allocation is
        strictly in tail order, so the binding constraint is the run of
        invalid slots starting at the tail.  Every allocation path
        (initial dispatch and SRE re-dispatch alike) flows through the
        insert_store gate that reads this value, so a valid entry at
        the tail position stalls allocation instead of being
        overwritten.
        """
        base = tid * s.cfg_sq_per_thread
        tail = s.sq_store.state_store_tail[tid]
        free = 0
        for off in range(s.cfg_sq_per_thread):
            if s.sq_store.state_sq[
                base + (tail + off) % s.cfg_sq_per_thread
            ].valid:
                break
            free += 1
        return free

    def has_stores_to_wb(s):
        """Aggregate: any thread has committed stores pending D-Cache WB.

        Reads sq_store's same-cycle publish (own committed state + own
        pendings).  `_pending_has_wb` is a LEVEL refreshed every cycle by
        the child, never cleared by this reader, so no edge block needs to
        clear or reset it.
        """
        return s._pending_has_wb

    def line_trace(s):
        return "LSQParentCL"
