from dataclasses import (
    dataclass,
    field,
)
from typing import (
    List,
    Optional,
)

from .types import FaultInfo  # noqa: F401  (re-exported for SQEntry)


@dataclass
class SplitRecord:
    """BT2-2: the split (cross-page) access record, born in
    LSQParentCL (the load-side birth carries 10 fields, the
    store-side birth 12 - the union lives here, in the shared
    interfaces home, per the inst_dict conversion pricing).
    Carried on LQEntry.split / SQEntry.split."""

    frag0_valid: bool = False
    frag1_valid: bool = False
    frag0_fault: FaultInfo = field(default_factory=FaultInfo)
    frag1_fault: FaultInfo = field(default_factory=FaultInfo)
    frag0_paddr: int = 0
    frag1_paddr: int = 0
    frag0_size: int = 0
    frag1_size: int = 0
    frag0_vaddr: int = 0
    frag1_vaddr: int = 0
    # Store-side only (the second LSQParent birth): fragment
    # completion marks for the SQ split-merge path.
    frag0_done: bool = False
    frag1_done: bool = False


@dataclass
class LQEntry:
    """BT2-2: the LQ state entry (was the 44-key dict born in
    LQCoreCL._make_lq_entries; field names and birth values
    carry over verbatim)."""

    valid: bool = False
    seqnum: int = 0
    # P1 (plan-set 2026-09-05): ROB slot index (identity key).
    rob_idx: int = 0
    alloc_no: int = 0
    # SRE-cancel (B): the load's SRE id (from Dispatch, via the
    # insert ifc).  -1 = unknown sentinel.
    sre_id: int = -1
    phys_addr: int = 0
    size: int = 0
    is_signed: bool = False  # sign-extend load data (lb/lh/lw)
    eff_addr_valid: bool = False
    completed: bool = False
    # P3: LDA-issued flag - True once set_execute_fields applied.
    lda_issued: bool = False
    sq_head: int = 0
    data: int = 0
    pc: int = 0
    strictly_ordered: bool = False
    possible_load_violation: bool = False
    split: Optional[SplitRecord] = None
    fsm: str = "idle"
    tid: int = 0
    # Bug 5: dest_phys_reg for WriteBack (set at dispatch).
    dest_phys_reg: int = 0
    # ACT4 x0-poison fix: dest-existence bit next to
    # dest_phys_reg.  False = the load's dest was discarded at
    # Decode (e.g. `ld x0`).
    dest_valid: bool = False
    # ADR 0021 (C4): is_lr flag for LL/SC reservation clear.
    is_lr: bool = False
    # GAP-R3-2: data-prefetch load skips SQ forward CAM.
    is_data_prefetch: bool = False
    # Hypervisor: FORCE_VIRT flag for hlv/hsv.
    force_virt: bool = False
    # ADR 0024 D3 (H4): AMO LQ+SQ pair flag.
    is_atomic: bool = False
    is_acquire: bool = False  # rv64ua: aq acquire barrier
    sq_idx: int = -1  # rv64ua: paired AMO SQ entry
    # C1: partial-forwarding stall (Spec SS3.6).
    stalled: bool = False
    stalling_store_seq: int = 0
    # C10: SQ index of a waiting_data store.
    waiting_sq_idx: int = -1
    # Design B: SQ allocation snapshot at this load's dispatch.
    sq_snap: int = 0
    # Design B load-side selector (ADR 0042 correction).
    older_stores_scanned: bool = False
    # C3: TLBI stale re-translation mark.
    has_stale_translation: bool = False
    # C3 prerequisite: persist vaddr for re-translation.
    vaddr: int = 0
    # C10: split/unaligned fragment fields (Spec SS2, SS3.10).
    frag0_data: int = 0
    frag0_fault: FaultInfo = field(default_factory=FaultInfo)
    frag0_received: bool = False
    frag1_data: int = 0
    frag1_fault: FaultInfo = field(default_factory=FaultInfo)
    frag1_received: bool = False
    # ADR 0024 Decision 2 (C2): StoreSet predicted producer
    # seqnum.  0 means no prediction.
    predicted_producer_seq: int = 0
    # ADR 0024 D3 (C3): pending_producers counter.
    pending_producers: int = 0
    # ADR 0033 SS9 Q13 + SS10: set by parent.up_process when
    # execute_load is processed.
    cluster_id: int = 0
    iq_local_id: int = 0
    # Written at insert from the insert payload
    # (predicted_producer_sq_idx rides _ins); no LQ-side read
    # of the entry copy exists - the field keeps the write
    # faithful (conditionally-born key, default = the
    # payload's own default).
    predicted_producer_sq_idx: int = 0


@dataclass
class SQEntry:
    """BT2-2: the SQ state entry (was the 60-key dict born in
    SQStoreCL._make_sq_entries; field names and birth values
    carry over verbatim).  The dependents bit vector is sized
    by the queue's LQ capacity, so _make_sq_entries passes it
    explicitly at construction."""

    valid: bool = False
    seqnum: int = 0
    # P1 (plan-set 2026-09-05): ROB slot index (identity key).
    rob_idx: int = 0
    alloc_no: int = 0
    # Design B (2026-09-26): this store's own MONOTONE SQ
    # allocation index; -1 = never inserted.
    sq_alloc: int = -1
    phys_addr: int = 0
    size: int = 0
    store_data: int = 0
    eff_addr_valid: bool = False
    issued: bool = False
    is_atomic: bool = False
    dest_phys_reg: int = 0  # rv64ua: SC result dest (0/1)
    # ACT4 x0-poison fix: SC result dest-existence bit.
    dest_valid: bool = False
    amo_data_ready: bool = False  # rv64ua: AMO RMW data written
    amo_op: str = ""  # rv64ua: AMO op (add/swap/... mnemonic)
    cluster_id: int = 0  # rv64ua: SC fu_real_complete routing
    iq_local_id: int = 0  # rv64ua: SC fu_real_complete routing
    sc_failed: bool = False  # rv64ua: SC failure (no mem write)
    canWB: bool = False
    # V-3b: vec payload + walk state (None = scalar entry).
    vec_eff_addrs: Optional[List[int]] = None
    vec_elem_size: int = 0
    vec_store_data: Optional[List[int]] = None
    vec_cursor: int = 0
    vec_paddrs: Optional[List[int]] = None
    vec_xlate_inflight: bool = False
    vec_paddr: Optional[int] = None
    vec_fault: Optional[FaultInfo] = None
    vec_acked: int = 0
    vec_issued_upto: int = 0
    vec_phase: str = ""
    sc_released: bool = False
    # IALIAS: sticky "squashed" marker.
    is_squashed: bool = False
    pc: int = 0
    is_sc: bool = False
    is_release: bool = False
    cache_maintenance: bool = False
    cbo_type: int = 0
    # ADR 0027: data_valid flag - True when STD delivers data.
    data_valid: bool = False
    # M4 (ADR 0024): data-prefetch store flag.
    is_data_prefetch: bool = False
    # ADR 0029/0041: FENCE store-barrier placeholder flag.
    is_fence_store: bool = False
    # ADR 0041: barrier bit (placeholder ACTIVE while True).
    barrier: bool = False
    # Hypervisor: FORCE_VIRT flag for hlv/hsv.
    force_virt: bool = False
    completed: bool = False
    # P3 round-5 (G2a): "mem-IQ slot released" flag (SC/AMO).
    wb_done: bool = False
    split: Optional[SplitRecord] = None
    fsm: str = "idle"
    tid: int = 0
    # C3: TLBI stale re-translation (ADR 0021 C3).
    has_stale_translation: bool = False
    vaddr: int = 0
    stale_retranslate_in_flight: bool = False
    # ADR 0024 Decision 2 (C2): StoreSet predicted producer.
    predicted_producer_seq: int = 0
    # ADR 0024 D5 REVERSAL: predicted producer SQ entry index.
    predicted_producer_sq_idx: int = 0
    # ADR 0024 D5 REVERSAL: StoreSet ID (SSID) for this store.
    ssid: int = 0
    # One-shot gate for lsq_execute_resp.
    execute_resp_notified: bool = False
    # DECISION 1 F2: translation fault descriptor.
    fault_info: Optional[FaultInfo] = None
    # ADR 0024 D3 (C3): dependents bit vector (width LQSize),
    # sized at construction by _make_sq_entries.
    dependents: List[bool] = field(default_factory=list)
    # One-shot gate for the dependents broadcast.
    dependents_broadcast: bool = False
    # 2-cycle shift register for the broadcast grace window.
    executed_seen_1: bool = False
    executed_seen_2: bool = False
    # C4: non_spec flag (Spec SS1.13, SS2.2).
    non_spec: bool = False
