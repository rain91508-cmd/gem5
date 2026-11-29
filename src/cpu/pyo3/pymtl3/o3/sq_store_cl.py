"""SQStoreCL — Store Queue + forwarding CAM + store buffer sub-block.

Spec reference: LSQ_Block_Spec.md §2.2 (SQ entries), §2.4 (forwarding CAM),
§3.4 (store execute + violation), §3.5 (store commit-writeback)

Owns: SQ entry array, forwarding CAM (forward_query CalleeIfcCL called by LQ),
store buffer, commit-writeback, violation trigger (violation_check CallerIfcCL
calls LQ).

Physical addresses only for forwarding CAM (CONTEXT.md mandate).
"""

import os

# Batch 10 (spec SQStoreCL §3.6/§3.11, 2026-09-30): env-gated SQ
# invariant checks. Default OFF. PYO3_LSQ_SQCHK=1 enables:
#   (1) commit_stores walk NEVER sees an SC entry (canWB sole-setter
#       invariant — SC eligibility comes from sc_released, §1.13);
#   (2) post-squash-walk: squash ∩ (canWB ∪ sc_released) = ∅
#       (squash clears both write-engine eligibility bits).
_LSQ_SQ_CHK = bool(os.environ.get("PYO3_LSQ_SQCHK"))
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .interfaces.fu_complete_ifc import (
    LSQExecuteRespBundle,  # rv64ua SC result
)
from .interfaces.lsq_dcache_ifc import CboType, StoreToDCacheReq
from .interfaces.types import (
    FaultInfo,
    as_fault_info,
    fault_code_of,
)
from .params import O3Params as P


def _amo_compute_new(old, rs2, op, size):
    """Compute the AMO RMW new value — MUST match pyisa runtime.atomic_rmw:
    sign-extend W/D operands for signed ops, mask the result to size before the
    memory write.  minu/maxu compare the UNSIGNED (masked) values."""
    if size == 4:
        old_s = old & 0xFFFFFFFF
        if old_s & 0x80000000:
            old_s |= ~0xFFFFFFFF
        rs2_s = rs2 & 0xFFFFFFFF
        if rs2_s & 0x80000000:
            rs2_s |= ~0xFFFFFFFF
    else:
        # Sign-extend 64-bit operands so Python's arbitrary-precision
        # comparison treats bit-63-set values as negative (two's complement).
        old_s = old & 0xFFFFFFFFFFFFFFFF
        if old_s & 0x8000000000000000:
            old_s |= ~0xFFFFFFFFFFFFFFFF
        rs2_s = rs2 & 0xFFFFFFFFFFFFFFFF
        if rs2_s & 0x8000000000000000:
            rs2_s |= ~0xFFFFFFFFFFFFFFFF
    mask = (1 << (size * 8)) - 1
    if op == "add":
        new = old_s + rs2_s
    elif op == "swap":
        new = rs2
    elif op == "xor":
        new = old ^ rs2
    elif op == "or":
        new = old | rs2
    elif op == "and":
        new = old & rs2
    elif op == "min":
        new = old_s if old_s < rs2_s else rs2_s
    elif op == "max":
        new = old_s if old_s > rs2_s else rs2_s
    elif op == "minu":
        _old_u = old & mask
        _rs2_u = rs2 & mask
        new = _old_u if _old_u < _rs2_u else _rs2_u
    elif op == "maxu":
        _old_u = old & mask
        _rs2_u = rs2 & mask
        new = _old_u if _old_u > _rs2_u else _rs2_u
    else:
        raise ValueError(f"Unknown AMO operation: {op}")
    return new & mask


class SQStoreCL(Component):
    """SQ Store sub-block: SQ entries + forwarding CAM + store buffer."""

    def construct(
        s,
        cfg_sq_size=P.SQSize,
        cfg_max_threads=P.MaxThreads,
        cfg_sq_complete_pop_width=P.SQCompletePopWidth,
        cfg_lq_size=P.LQSize,
        # Batch 8 (spec §1.12/L257, L1212): broadcast throttle is an
        # INDEPENDENT parameter, deliberately DECOUPLED from LoadPorts.
        cfg_DependentBroadcastWidth=4,
        cfg_DcacheWritePorts=1,  # Batch 7: TSO W-wide issue cap (spec §3.5)
        # LR/SC reservation-set granularity exponent (ruling
        # 2026-11-28): granule = aligned 2^exp bytes, exp <= 6 (<= 64B).
        cfg_lrsc_reservation_set_size_exp=P.LRSCReservationSetSizeExp,
    ):  # GAP-R3-7
        # ADR 0028: cfg_done_notify_gate removed (C5 fu_or_lsq_done scan eliminated;
        # SQ pop no longer needs to defer for done_notified).
        s.cfg_sq_size = cfg_sq_size
        s.cfg_max_threads = cfg_max_threads
        s.cfg_DcacheWritePorts = cfg_DcacheWritePorts  # Batch 7
        s.cfg_lq_size = cfg_lq_size
        # Batch 8 (spec §1.12/L257, L1212): bound the broadcasts issued per
        # cycle in up_once_dependents_broadcast to the INDEPENDENT
        # DependentBroadcastWidth (= 4) — deliberately DECOUPLED from
        # LoadPorts. Scanning the whole queue is acceptable, but broadcasts
        # per cycle are throttled; a round-robin cursor persisted in
        # @update_ff drains a large batch of executed entries over multiple
        # cycles (hardware-realistic — matches CAM port count).
        s.cfg_DependentBroadcastWidth = cfg_DependentBroadcastWidth
        # Per-thread partition size (Spec §2.1 — per-thread circular SRAM buffer)
        # R_FV02: single top-level assignment (ternary) so cl_checker registers
        # s.cfg_sq_per_thread as a cfg_ var — an if/else keeps it out of the
        # checker's cfg_names and range(s.cfg_sq_per_thread) is then flagged.
        s.cfg_sq_per_thread = (
            cfg_sq_size // cfg_max_threads
            if cfg_max_threads > 0
            else cfg_sq_size
        )
        # SQCompletePopWidth (ADR-0057 rename; formerly the borrowed
        # WritebackWidth) — max SQ head entries batch-popped per cycle by
        # up_ff_store_complete (Spec §3.11, ADR 0021 C7).  The value is
        # SQStore's own, no longer the deleted global writeback cap's.
        s.cfg_sq_complete_pop_width = cfg_sq_complete_pop_width
        # Reservation-set granule (ruling 2026-11-28): both reservation
        # match sites (the SC success predicate and the address-aware
        # clear) compare addresses masked to this aligned 2^exp range,
        # so the set has ONE definition.  The helper enforces exp <= 6.
        s.cfg_lrsc_reservation_set_size_exp = (
            cfg_lrsc_reservation_set_size_exp
        )
        s.cfg_lrsc_reservation_mask = ~(
            P.lrsc_reservation_granule(cfg_lrsc_reservation_set_size_exp)
            - 1
        )
        # ADR 0022 (G5): bit-field tag encoding [is_sq:1][is_frag1:1][idx:N].
        # N = ceil(log2(cfg_sq_size)).  For non-split stores, the tag is
        # (1 << (N+1)) | idx (is_sq=1, is_frag1=0).  Decoded by the parent's
        # dcache_resp handler to route D-Cache acknowledgments back to SQ.
        s.cfg_tag_n = max(1, (cfg_sq_size - 1).bit_length())

        # cl_check: const_func
        def _make_sq_entries():
            result = [None] * s.cfg_sq_size
            for i in range(s.cfg_sq_size):
                result[i] = {
                    "valid": False,
                    "seqnum": 0,
                    # P1 (plan-set 2026-09-05): ROB slot index (identity key).
                    "rob_idx": 0,
                    "alloc_no": 0,
                    # Design B (2026-09-26): this store's own MONOTONE SQ
                    # allocation index (set at insert from
                    # state_sq_alloc_count).  The functional age key operand
                    # of the store->load violation scan; -1 = never inserted.
                    "sq_alloc": -1,
                    "phys_addr": 0,
                    "size": 0,
                    "store_data": 0,
                    "eff_addr_valid": False,
                    "issued": False,
                    "is_atomic": False,
                    "dest_phys_reg": 0,  # rv64ua: SC result dest (0/1)
                    # ACT4 x0-poison fix (ruled (a)): SC result
                    # dest-existence bit next to dest_phys_reg.  False =
                    # no result dest (plain store, or an SC whose dest
                    # was discarded at Decode); dest_phys_reg is then
                    # don't-care and the SC completion sites suppress
                    # their register side effects.
                    "dest_valid": False,
                    "amo_data_ready": False,  # rv64ua: AMO RMW data written to SQ
                    "amo_op": "",  # rv64ua: AMO op (add/swap/... from mnemonic)
                    "cluster_id": 0,  # rv64ua: SC result fu_real_complete routing
                    "iq_local_id": 0,  # rv64ua: SC result fu_real_complete routing
                    "sc_failed": False,  # rv64ua: SC failure (no memory write)
                    "canWB": False,
                    "sc_released": False,
                    # IALIAS (plan-set 2026-08-13): sticky "squashed" marker.
                    # Set by up_clear's squash processing; checked by
                    # up_once_writeback_stores so a store that was squashed can
                    # never fire to memory (defense-in-depth behind the
                    # valid=False invalidation). Reset on fresh insert
                    # (entry-reuse safety).
                    "is_squashed": False,
                    "pc": 0,
                    "is_sc": False,
                    "is_release": False,
                    "cache_maintenance": False,
                    "cbo_type": 0,
                    # ADR 0027: data_valid flag — True when STD delivers store
                    # data. Checking store_data != 0 is wrong (0 is valid data).
                    # Set True by parent.up_process when execute_store_data
                    # (STD) arrives. Gates up_once_waiting_data_to_executed.
                    "data_valid": False,
                    # M4 (ADR 0024, Spec §3.5, §3.10): Data-prefetch store
                    # flag.  In up_once_writeback_stores: skip D-Cache send,
                    # just advance storeWBIt + dec storesToWB.
                    "is_data_prefetch": False,
                    # ADR 0029: FENCE store-barrier entry. Set by parent
                    # insert_store(is_fence_store=True).  commit_stores sets
                    # canWB=True (as no-op), but up_once_writeback_stores SKIPS
                    # fence entries (no D-Cache writeback — no data/PA).
                    # ADR 0041: is_fence_store entries are SQ barrier
                    # PLACEHOLDERS (FENCE anchors + plain-aq-load anchors).
                    # The is_store_barred scan and fence_complete CAM are
                    # deleted; the placeholder disables (barrier=False) at its
                    # trigger's completion event — FENCE: the skip-writeback
                    # commit path; aq load: parent execute → disable_barrier.
                    # Design B §14: barrier=False is the whole release — the
                    # derived sq_oldest_unscanned skips disabled placeholders.
                    "is_fence_store": False,
                    # ADR 0041: barrier bit. True while the placeholder is
                    # ACTIVE (bars younger loads: it is un-scanned, so it
                    # becomes sq_oldest_unscanned and holds them at the LQ
                    # pop gate). Cleared at the placeholder's disable event
                    # (FENCE commit / aq execute); a disabled placeholder is
                    # transparent to the un-scanned scan (guard:
                    # is_fence_store && !barrier → skip).
                    "barrier": False,
                    # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag for
                    # hlv/hsv — set at insert; carried to the DTLB request so
                    # the TB two-stage walker translates this access.
                    "force_virt": False,
                    "completed": False,
                    # P3 round-5 (G2a): explicit "mem-IQ slot released" flag
                    # for SC/AMO (LDA-lifecycle) entries. Set True at every
                    # SC/AMO fu_real_complete release site (SC-fail, SC-ack,
                    # AMO LQ-completion) in the same tick the release fires.
                    # The SQ squash walk gates on `not wb_done` instead of the
                    # unreliable `cluster_id != 0 && !completed` proxy — an
                    # AMO's mem-IQ slot is freed at LQ-completion but its SQ
                    # `completed` is set later at store-ack, so `!completed`
                    # mis-fires the walk on a recycled slot (Flavor B).
                    "wb_done": False,
                    "split": None,
                    "fsm": "idle",
                    "tid": 0,
                    # C3: TLBI stale re-translation (Spec §1.10-§1.12, ADR 0021 C3)
                    "has_stale_translation": False,
                    "vaddr": 0,
                    "stale_retranslate_in_flight": False,
                    # ADR 0024 Decision 2 (C2): StoreSet predicted producer
                    # seqnum for THIS store (the producer that this store
                    # depends on, predicted by check_inst at dispatch).
                    # Set by parent.insert_store via s.store_set.check_inst(pc)
                    # at dispatch time. Used as the recycle-guard tag in
                    # set_dependent (ADR 0024 D5 REVERSAL: was the CAM key for
                    # set_dependent_by_seq; now a tag — set_dependent direct-
                    # indexes by predicted_producer_sq_idx and tags with seqnum).
                    "predicted_producer_seq": 0,
                    # ADR 0024 D5 REVERSAL: StoreSet predicted producer SQ entry
                    # index for THIS store (the producer this store depends on).
                    # Set by parent.insert_store from check_inst's 3rd return
                    # (now sq_idx, was seqnum).  Used by set_dependent to direct-
                    # index the producer SQ entry (no CAM scan).  0 means no
                    # prediction (set_dependent skipped).
                    "predicted_producer_sq_idx": 0,
                    # ADR 0024 D5 REVERSAL (2026-08-05): StoreSet ID (SSID)
                    # for THIS store.  Set by parent.insert_store from the
                    # second return value of check_inst(pc).  Used by
                    # clear_lfst at fsm='translated' (fired by SQStoreCL via
                    # the clear_lfst CallerIfcCL wired to StoreSetCL).  The
                    # LFST is now populated at dispatch (parent's up_process
                    # fires populate_lfst), NOT at fsm='executed'.  0 means
                    # no StoreSet prediction for this store's PC (populate/
                    # clear skipped).  Note: this is SEPARATE from
                    # predicted_producer_seq (which holds the producer's
                    # seqnum, NOT the SSID).
                    "ssid": 0,
                    # One-shot gate for lsq_execute_resp (normal store
                    # completion).  Set True when the parent fires
                    # lsq_execute_resp for this store (fsm='executed').
                    # Reset to False on insert.  Prevents WriteBack from
                    # receiving duplicate store completion notifications.
                    "execute_resp_notified": False,
                    # DECISION 1 F2 (2026-08-13): translation fault descriptor.
                    # Set by up_process_insert when set_phys_addr reports a
                    # fault.  The faulted store is marked completed/issued
                    # (writeback skipped) AND fires a fault-carrying
                    # lsq_execute_resp so the ROB traps — store page faults
                    # were previously SILENTLY DROPPED (no bundle -> no trap).
                    "fault_info": None,
                    # ADR 0024 D3 (C3): dependents bit vector (width LQSize).
                    # Bit i is set when LQ entry i is predicted dependent on
                    # this store (by parent.insert_load via StoreSet). When
                    # this store reaches fsm='executed', up_once_dependents_broadcast
                    # fires (sq_idx, dependents) to LQCoreCL so dependent loads
                    # decrement pending_producers and un-stall.
                    "dependents": [False] * s.cfg_lq_size,
                    # One-shot gate: prevents re-broadcasting on subsequent cycles.
                    # Set when the broadcast fires (has bits) OR after a 2-cycle
                    # grace window with no bits (executed_seen_2 path in up_clear).
                    "dependents_broadcast": False,
                    # 2-cycle shift register: executed_seen_1 = fsm was 'executed'
                    # at start of last cycle; executed_seen_2 = the cycle before.
                    # Gives the parent a 2-cycle window after set_phys_addr to set
                    # dependents bits before SQ gives up (sets dependents_broadcast
                    # without firing). Updated in up_clear @update_ff.
                    "executed_seen_1": False,
                    "executed_seen_2": False,
                    # C4: non_spec flag (Spec §1.13, §2.2). Set at insert_store
                    # for atomics/load-acquire/store-release. Gates
                    # up_once_store_translated: the LSQ does NOT execute the
                    # store until Commit sends nonSpecInstReady(seqnum), which
                    # clears this flag.
                    "non_spec": False,
                    # ADR 0028: inst_list_idx removed (fu_or_lsq_done_idx eliminated;
                    # IQ entry freed at issue time, no instList release needed).
                }
            return result

        # R_FV08/R32 (fv-strict, checker advice "use builtins or pure helpers
        # defined in construct()"): pure const factory for the pending
        # set_phys_addr fault descriptor.  The reset must produce a FRESH
        # FaultInfo (the descriptor is stored by reference into the SQ
        # entry), so this is a factory rather than a pre-allocated struct.
        # cl_check: const_func
        def _make_fault_info():
            return FaultInfo()

        # R32 (fv-strict, checker advice "Use local helper functions defined
        # in construct()"): construct-local wrappers for the module-level
        # fault helpers.  Undecorated helpers in construct() are not
        # themselves R32-checked (merged project idiom —
        # write_back_cl, csr_file_cl._build_vm_context,
        # dtlb_probe_cl._extract_translate_fields).
        def _fault_code(f):
            return fault_code_of(f)

        def _as_fault_info(f):
            return as_fault_info(f)

        def _violation_push_cost(entry, is_frag1, fault):
            # CL-4 rework (2026-11-29): exact mirror of the staging
            # conditions in up_process_insert's set_phys_addr drain --
            # how many violation pushes applying this translation result
            # would stage (0, 1, or 2).  Used ONLY by the staging-full
            # backstop; must agree with the drain's branch conditions.
            if entry["split"] is not None:
                sp = entry["split"]
                if is_frag1:
                    if not sp.get("frag0_valid", False):
                        return 0
                    other_fault = sp.get("frag0_fault", 0)
                else:
                    if not sp.get("frag1_valid", False):
                        return 0
                    other_fault = sp.get("frag1_fault", 0)
                if _fault_code(other_fault) != 0 or _fault_code(fault) != 0:
                    return 0
                if entry["cache_maintenance"]:
                    return 0
                return 2
            if is_frag1:
                return 0
            if fault.fault_code != 0:
                return 0
            if (
                entry["cache_maintenance"]
                and entry["cbo_type"] != CboType.ZERO.value
            ):
                return 0
            return 1

        # R_FV04: diag scratch for the LRSC_BCAST dump.  A per-cycle local
        # would be a dynamic allocation; a fixed construct-local buffer is
        # re-entered from scratch every call (count-based).
        _DIAG_BCAST_BITS = [0] * s.cfg_lq_size
        _DIAG_DUMP_PARTS = [""] * s.cfg_sq_size
        _DIAG_DUMP_BITS = [0] * s.cfg_lq_size

        s.state_sq = _make_sq_entries()
        # Staged per-writer buffer chain (ADR: R14b single-writer next).
        # Each entry-writer @update_once owns exactly ONE next_sq_* buffer and
        # seeds it from the previous writer's buffer via a shallow list alias
        # (list(prev)), so every next_sq_*[i] is the SAME dict object as
        # state_sq[i].  This preserves external between-tick pokes to
        # state_sq[i][field] (sub-block tests): the @update_ff commit rebinds
        # state_sq to the previous tail, but it points back to the identical
        # dict objects that were poked, and the seeder (next_sq_B = state_sq)
        # carries them forward.  "split" is read-only within the chain, so
        # sharing dict objects across writers is safe.  Chain order:
        #   B(copy) -> A(process) -> T(translated) -> W(waiting) -> dep
        #   -> E(executed) -> WB(writeback) -> tlbi(mark) -> G(scan) -> commit
        s.next_sq_B = _make_sq_entries()
        s.next_sq_A = _make_sq_entries()
        s.next_sq_T = _make_sq_entries()
        s.next_sq_W = _make_sq_entries()
        s.next_sq_dep = _make_sq_entries()
        s.next_sq_WB = _make_sq_entries()
        s.next_sq_tlbi = _make_sq_entries()
        s.next_sq_G = _make_sq_entries()
        # Per-thread head/tail/count (Spec §2.1)
        s.state_store_head = [0] * s.cfg_max_threads  # local head index
        s.state_store_tail = [0] * s.cfg_max_threads  # local tail index
        s.state_store_count = [0] * s.cfg_max_threads
        # Design B (2026-09-26, plan-set seqnum-age-key-removal §13.1/§14):
        # per-thread MONOTONE SQ allocation counter.  Incremented on EVERY SQ
        # insert (in up_clear, next to state_store_tail) and NEVER reset or
        # recycled by squash.  This is the KEY SOURCE for the two keys of
        # Design B:
        #   * each SQ entry stores its own allocation index `sq_alloc`
        #     (written at insert, carried in the violation_check payload);
        #   * each LQ entry stores `sq_snap` = this counter's value at the
        #     load's dispatch point (taken in LSQParentCL.up_process from
        #     this register — the same value the SQ would assign to the next
        #     store allocated after that point).
        # HW contract (documented, model keeps a plain int — exactly how P7
        # modelled the ROB position, ADR 0010): the counter's low 6 bits ARE
        # the packed key {generation (1 bit), SQ index (5 bits)} with modulus
        # 2*SQSize = 64 for SQSize=32; ordering uses the wrap-aware
        # half-range rule 0 < ((a - b) mod 2*SQSize) < SQSize.  The rule is
        # exact because the true distance between a load's dispatch point and
        # any still-live older store is <= SQSize: every store allocated in
        # between is younger than that store, and a store cannot commit (hence
        # cannot be freed) while an older store is still un-translated, so
        # fewer than SQSize live stores can intervene.  See the assert in
        # LQCoreCL.up_once_violation_process for the bound.
        s.state_sq_alloc_count = [0] * s.cfg_max_threads

        # C1 (Cycle C fix): round-robin cursor for up_once_dependents_broadcast.
        # Limits per-cycle broadcast scans to cfg_DependentBroadcastWidth
        # entries (Batch 8: decoupled from LoadPorts). Persisted in @update_ff
        # (next_dependents_scan_cursor → state_dependents_scan_cursor) so
        # progress carries across cycles when more than
        # cfg_DependentBroadcastWidth entries need broadcasts in the same tick.
        s.state_dependents_scan_cursor = 0
        s.next_dependents_scan_cursor = 0

        # SC/LR reservation registers (Spec §3.9) — per-thread
        s.state_reservation_valid = [False] * s.cfg_max_threads
        s.state_reservation_addr = [0] * s.cfg_max_threads
        s.state_reservation_pc = [0] * s.cfg_max_threads  # rv64ua: LR's PC

        # Two-stage store commit-writeback (Spec §3.5) — per-thread
        # Batch 7 (Spec §3.5, L376): per-thread in-flight store counter
        # (renamed from the legacy single-bit storesInFlight). Gates the
        # write engine: issue while storesInFlight[tid] < DcacheWritePorts.
        # At W=1 this degenerates to the legacy single-store-in-flight bit.
        s.state_storesInFlight = [0] * s.cfg_max_threads
        s.state_storesToWB = [0] * s.cfg_max_threads
        s.state_storeWBIt = [0] * s.cfg_max_threads
        # M5 (ADR 0024 Decision 4): per-thread blocked-store status register.
        # Set True when dcache_store_pa_req.rdy()==False (D-Cache backpressure).
        # The retry trigger is the rdy() guard, not a NACK response.  This
        # register is for status reporting and retry-loop tracking only — it
        # does NOT gate the writeback engine (the rdy() check is the gate).
        s.state_isStoreBlocked = [False] * s.cfg_max_threads
        # R15: pending buffer for @update_once → @update_ff commit
        s.pending_isStoreBlocked = [None] * s.cfg_max_threads

        # next_* staging for writeback_stores (committed in @update_ff next cycle).
        # At each @update_ff, next_* is reset to state_*; writeback_stores
        # @update_once modifies next_* only when it fires or advances WBIt.
        s.next_storesInFlight = [0] * s.cfg_max_threads
        s.next_storeWBIt = [0] * s.cfg_max_threads
        s.next_storesToWB = [0] * s.cfg_max_threads

        # store_complete (Spec §3.5) — D-Cache signals store completion,
        # clearing storesInFlight to allow the next store to fire.
        # Two separate pending flags avoid ordering dependency between
        # up_clear (clears storesInFlight) and up_ff_store_complete (batch-pop),
        # since @update_ff block ordering within a component is undefined.
        s.pending_store_complete = False  # consumed by up_ff_store_complete
        s.pending_store_complete_tid = 0
        # Batch 7: queue (not single-slot) — with W>1 two stores may
        # complete in the same cycle; each queued tid decrements once.
        s.pending_store_inflight_clear_queue = []  # consumed by up_clear
        # C1: store_complete_notify pending — consumed by
        # up_once_store_complete_notify (Layer 4).  Captures the SQ head's
        # seqnum BEFORE batch-pop advances the head, so LQCoreCL can un-stall
        # loads waiting on that store (Spec §3.6).
        s.pending_store_complete_notify = False
        s.pending_store_complete_notify_seqnum = 0
        # Revision 6 (2026-08-29, rv64ua lrsc): SC write-ack completion.
        # store_complete (Layer 1) buffers the acked SC's sq_idx;
        # up_once_store_complete_notify fires the SC's dest-writing
        # execute_resp (TRUE success value into rd) + ROB completed/can_commit
        # + fu_real_complete from it — the SC's ROB completion is its SQ
        # writeback ack. Single slot: TSO allows at most one store_complete
        # per cycle to reach completed_now.
        s.pending_sc_ack_sq_idx = -1
        # R_VAR/R15 (fv-strict): the SC-ack "wb_done" release mark is
        # buffered by up_once_store_complete_notify (Layer 4) and applied to
        # the committed SQ entry in up_clear (@update_ff), so persistent
        # state_sq is written only from @update_ff.  Single slot: TSO allows
        # at most one store_complete to reach completed_now per cycle.
        # Cleared to -1 by @update_ff (matches this construct init).
        s.pending_sc_ack_wb_done_idx = -1

        # C3: TLBI stale re-translation pending (Spec §1.10, ADR 0021 C3)
        # pending_tlbi_inv[tid] is set by tlbi_inv CalleeIfcCL (Layer 1),
        # consumed by up_once_tlbi_stale_mark (Layer 2).
        s.pending_tlbi_inv = [False] * s.cfg_max_threads
        # R24/R23: pre-allocated fixed-size array + count replaces dynamic list.
        # Bound is cfg_sq_size (at most one entry per SQ slot per TLBI flush).
        s.pending_stale_mark_indices = [0] * s.cfg_sq_size
        s.pending_stale_mark_count = 0  # number of valid entries
        # C3: 2-stage shift register to delay scan enable by 2 ticks.
        # The mark (@update_once) sets pending_stale_scan, @update_ff shifts
        # it through stale_scan_stage1 → stale_scan_enable.  The scan
        # (@update_once) only fires when stale_scan_enable[tid] is True,
        # ensuring the mark's has_stale_translation write is visible for a
        # full tick before the scan reads it.
        s.pending_stale_scan = [False] * s.cfg_max_threads
        s.state_stale_scan_stage1 = [False] * s.cfg_max_threads
        s.state_stale_scan_enable = [False] * s.cfg_max_threads

        # G4: clear_reservation pending (Spec §3.7, ADR 0021 C4)
        s.pending_clear_reservation = False
        s.pending_clear_reservation_tid = 0
        s.pending_clear_reservation_addr = 0  # rv64ua: address-aware clear
        # LSQP-2: squash entry operations — parent buffers squash indices,
        # @update_ff applies them (instead of parent directly mutating state).
        s.pending_squash_entries = []  # list of SQ indices to invalidate

        # Pending requests (Layer 1)
        # Batch3-fix: multi-slot insert queue + per-tid tail/count delta
        # (the single-slot pending_insert_* scalars let same-cycle call
        # N+1 overwrite call N; superseded — scalar removal in batch 11).
        s.pending_insert_queue = []
        s.pending_insert_delta = {}
        s.pending_insert = False
        s.pending_insert_sq_idx = (
            0  # ADR 0024 D1: passed in from parent (dispatch-time alloc)
        )
        s.pending_insert_seqnum = 0
        s.pending_insert_rob_idx = 0  # P1
        s.pending_insert_alloc_no = 0  # P7
        s.pending_insert_size = 0
        s.pending_insert_data = 0
        s.pending_insert_sq_head = 0
        s.pending_insert_is_atomic = False
        s.pending_insert_is_sc = False
        s.pending_insert_is_release = False
        s.pending_insert_cache_maintenance = False
        s.pending_insert_cbo_type = 0
        s.pending_insert_tid = 0
        s.pending_insert_vaddr = (
            0  # C3: original vaddr for TLBI re-translation
        )
        s.pending_insert_pc = 0  # ADR 0024 D1: dispatch-time field
        # C4: non_spec flag buffered at insert (Spec §1.13, §2.2).
        s.pending_insert_non_spec = False
        # M4 (ADR 0024, Spec §3.5, §3.10): data-prefetch flag buffered at
        # insert.  Default False; the parent may set it via insert_store.
        s.pending_insert_is_data_prefetch = False
        # ADR 0024 Decision 5 (N1 fix, 2026-07-08): SSID for THIS store,
        # captured from check_inst(pc) at parent.insert_store time.  Forwarded
        # to the SQ entry at insert; used by store_executed CallerIfcCL to
        # fire issue_store(seqnum, ssid) when fsm transitions to 'executed'.
        # 0 means no StoreSet prediction (issue_store not fired).
        s.pending_insert_ssid = 0

        s.pending_insert_dest_phys_reg = 0  # rv64ua SC
        # cl_check: allow=R33  user-DECLINED Enum conversion (2026-08-11
        # plan-set 2026-08-11-plan-set-fv-strict-clean.md): amo_op stays a
        # plain mnemonic string, matching decode_cl.mnemonic_to_amo_op /
        # dispatch_cl._mnemonic_to_amo_op.  Do NOT convert to an Enum.
        s.pending_insert_amo_op = ""  # rv64ua  # cl_check: allow=R33

        # rv64ua (L1 fix): set_amo_data pending buffer - per-SQ-entry array.
        # Multiple AMOs can complete in the same cycle (one via D-Cache resp,
        # one via forward-hit), so a single-entry buffer would lose one.
        # Per-entry array allows concurrent set_amo_data calls to different
        # sq_idx values without conflict. @update_ff scans and applies.
        s.pending_amo_data_ready = [False] * s.cfg_sq_size
        s.pending_amo_data_new_val = [0] * s.cfg_sq_size

        # Batch 5: dict queue replaces the single-slot scalars — up to
        # cfg_DTLBPorts translate results may arrive per cycle.  P1
        # (lsq-parent-r15) semantics unchanged (split-frag / fault / fsm /
        # eff_addr_valid applied by up_process_insert).
        s.pending_set_phys_addrs = []
        # P1 class E: insert-store decode fields now buffered by the child.
        s.pending_insert_is_fence_store = False  # ADR 0029
        # ADR 0041: barrier bit buffered at insert (FENCE/aq placeholders and
        # rl stores set it via the parent's insert_store(barrier=True)).
        s.pending_insert_is_barrier = False
        s.pending_insert_predicted_producer_seq = 0  # ADR 0024 D5 REVERSAL
        s.pending_insert_predicted_producer_sq_idx = 0
        # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag for hlv/hsv.
        s.pending_insert_force_virt = False
        # P1 class B: nonSpecInstReady — CAM search + non_spec clear + SC
        # canWB, applied in up_process_insert (before up_once_store_translated).
        # The state_storesToWB increment is buffered per-tid and applied in
        # up_clear (@update_ff) — the writeback engine reads committed state.
        s.pending_non_spec_release = False
        # P2: rob_idx-carrying release target (was seqnum).
        s.pending_non_spec_release_rob_idx = 0
        s.pending_non_spec_release_wb_tid = [False] * s.cfg_max_threads
        # ADR 0041: disable_barrier(sq_idx) — the aq load's execute event.
        # Clears the placeholder's barrier bit, which makes it TRANSPARENT to
        # the derived sq_oldest_unscanned (Design B §14 release) so younger
        # held loads unblock.  Applied in up_process_insert (same cycle,
        # single-slot buffer).
        s.pending_disable_barrier = False
        s.pending_disable_barrier_idx = 0
        # ADR 0041: fence-pop request — the FENCE placeholder commits via the
        # skip-writeback path (no D-Cache ack), so the store-complete
        # batch-pop never fires for it. The skip path buffers a per-tid pop
        # request; up_clear pops the committed head placeholder (mirrors the
        # batch-pop head advance).
        s.pending_fence_pop_tid = [False] * s.cfg_max_threads
        # P1 class H: force_complete for the squashed-store bypass path
        # (mirrors lq_core.force_complete). Applied in up_process_insert.
        s.pending_force_complete = False
        s.pending_force_complete_idx = 0
        s.pending_force_complete_processed = False
        # Pair-atomicity of AMOs (2026-11-08, lrsc-deadlock fix; spec note in
        # SQStoreCL_SubBlock_Spec.md §3.12): pair_kill pending buffer — the
        # paired SQ half's resolution when the AMO's LQ half takes the C6
        # squashed-bypass (a squashed AMO is all-or-nothing).  Multi-slot (up
        # to cfg_sq_size) so concurrent kills don't collide.  Applied in
        # up_process_insert.
        s.pending_pair_kill_count = 0
        s.pending_pair_kill_idx = [0] * s.cfg_sq_size
        # P5 trap-carrier release: per-entry credit/kind marker for kills
        # arriving via trap_release (rides pending_squash_entries).
        s.pending_trap_credit_flag = [False] * s.cfg_sq_size
        # P1 class I: execute-store ADDR/DATA fields.  Multi-slot (up to
        # cfg_store_ports stores issue per cycle) so concurrent slots don't
        # collide.  Applied in up_process_insert.
        s.pending_execute_fields_count = 0
        s.pending_execute_fields_idx = [0] * s.cfg_sq_size
        s.pending_execute_fields_vaddr = [0] * s.cfg_sq_size
        s.pending_execute_fields_cluster_id = [0] * s.cfg_sq_size
        s.pending_execute_fields_iq_local_id = [0] * s.cfg_sq_size
        s.pending_execute_fields_split = [None] * s.cfg_sq_size
        s.pending_store_data_count = 0
        s.pending_store_data_idx = [0] * s.cfg_sq_size
        s.pending_store_data_data = [0] * s.cfg_sq_size

        # ANALYZER-DIAG (env-gated, LRSC_DEBUG): cycle counter, incremented
        # in up_clear (@update_ff) and reset there — P6/R_VAR: the prefix
        # reflects the real write context (state_).
        s._state_diag_cycle = 0
        # ANALYZER-DIAG (env-gated): WB-hold throttle state.  These two cells
        # have no writer anywhere in the model (dead scaffolding kept for
        # symmetry with the wb_wait pair below), so P6 cannot pick a prefix.
        # cl_check: allow=R_VAR,R14 diag-only cells, LRSC_DEBUG-gated, never written
        s._diag_wb_hold_seq = None  # cl_check: allow=R_VAR,R14
        s._diag_wb_hold_n = 0  # cl_check: allow=R_VAR,R14
        # ANALYZER-DIAG (env-gated): WB-wait throttle state, written only by
        # up_once_writeback_stores (@update_once) — P6/R_VAR: next_ prefix.
        s._next_diag_wb_wait_seq = None
        s._next_diag_wb_wait_n = 0
        s.pending_forward = False
        s.pending_forward_tag = 0
        s.pending_forward_phys_addr = 0
        s.pending_forward_size = 0
        s.pending_forward_sq_snap = 0
        s.pending_forward_tid = 0

        s.pending_set_reservation = False
        s.pending_set_reservation_addr = 0
        s.pending_set_reservation_tid = 0
        s.pending_set_reservation_pc = (
            0  # rv64ua: LR's PC (program-order check)
        )
        s.pending_commit_stores = False
        s.pending_commit_stores_youngest = 0
        # P7: the retiring head's alloc position (-1 = seqnum path)
        s.pending_commit_stores_pos = -1
        s.pending_commit_stores_tid = 0

        # Processed flags
        s.pending_insert_processed = False
        s.pending_forward_processed = False

        # Pending commit values (for @update_ff)
        s.pending_insert_tail = 0
        s.pending_insert_count = 0

        # Forwarding result (for LQ to read)
        s.pending_forward_result_valid = False
        s.pending_forward_result_hit = False
        s.pending_forward_result_data = 0
        s.pending_forward_result_partial = False
        s.pending_forward_result_stalling_seq = 0  # C1: stalling store seqnum
        # ADR 0027: waiting_data dynamic dependency result fields
        s.pending_forward_result_waiting_data = False
        s.pending_forward_result_waiting_sq_idx = 0

        # B3 fix Step 5 (Trap #17 Pattern 1, round 2) + Revision 7: Buffer for
        # violation_check calls, populated by up_process_insert at the
        # TLB-response application (eff_addr_valid set); up_once_violation_push
        # reads it and calls violation_check. This breaks the constraint cycle:
        #   up_process_insert
        #   → violation_check → lq.up_once_violation_process
        #   → parent.up_process → insert → up_process_insert
        # By moving violation_check to up_once_violation_push (which is NOT in the
        # up_process_insert chain), the cycle is cut.
        # Mirrors LQ's up_once_violation_process extraction (lq_core_cl.py:1347-1484).
        s.pending_violation_push_count = 0
        s.pending_violation_push_paddrs = [0] * (
            s.cfg_sq_size * 2
        )  # max 2 per entry (split)
        s.pending_violation_push_sizes = [0] * (s.cfg_sq_size * 2)
        s.pending_violation_push_idxs = [0] * (s.cfg_sq_size * 2)
        s.pending_violation_push_seqnums = [0] * (s.cfg_sq_size * 2)
        s.pending_violation_push_pcs = [0] * (s.cfg_sq_size * 2)
        s.pending_violation_push_tids = [0] * (s.cfg_sq_size * 2)
        # Design B (2026-09-26): the store's own monotone SQ allocation index
        # (the FUNCTIONAL age key — the LQ test is `load.sq_snap > store_alloc`)
        # plus the store's canWB flag (ASSERT-ONLY input: the distance-bound
        # assert is valid only while the store is unissued, §13.1).
        s.pending_violation_push_sq_allocs = [0] * (s.cfg_sq_size * 2)
        s.pending_violation_push_canwbs = [False] * (s.cfg_sq_size * 2)

        # CL-4 fix (2026-11-29): producer-side FIFO serializing the
        # violation scans.  Previously every staged payload was fired in
        # the translation-landing cycle, and LQCoreCL's single pending
        # slot silently dropped all but the last -- a split store's frag0
        # scan was lost.
        #
        # REWORK (2026-11-29, user ruling): the FIFO is BOUNDED at 2
        # entries.  up_once_violation_push transfers staged payloads
        # into it only while it has room and issues exactly ONE
        # violation_check per cycle from its head; payloads that do not
        # fit stay in the staging buffer above, which now persists
        # across cycles (see up_once_violation_push).  Nothing is ever
        # dropped: the drain is unconditional (one issue per cycle
        # whenever the FIFO is non-empty), so a full FIFO only delays
        # transfers, and the staging buffer -- sized cfg_sq_size * 2,
        # a full SQ's worth of scans -- absorbs the backlog.  Entries
        # are (paddr, size, idx, seqnum, pc, tid, sq_alloc, canwb)
        # tuples in staging order.  A store whose scan is still staged
        # or queued counts as UN-SCANNED for the sq_oldest_unscanned
        # watermark (see up_once_oldest_unscanned_push) until its scan
        # issues, so the added delay can only over-hold younger loads,
        # never release one before its scan ran.
        s.violation_push_fifo = []

        # CallerIfcCL outputs
        # ADR 0022 (G5): dcache_store_pa_req now carries a 5th `tag` arg
        # encoding the SQ entry index for D-Cache response routing.
        s.dcache_store_pa_req = (
            CallerIfcCL()
        )  # @export  StoreToDCacheReq(phys_addr, size, data, cbo_type, idx, is_frag1)
        s.violation_check = (
            CallerIfcCL()
        )  # @export  (store_phys_addr, store_size, store_lq_head)
        # C1: store_complete_notify CallerIfcCL — fires (seqnum,) to LQCoreCL
        # when a store's D-Cache writeback is ack'd, so LQCoreCL can un-stall
        # loads waiting on that store (partial-forwarding stall wakeup,
        # Spec §3.6).  The seqnum is captured from the SQ head BEFORE the
        # batch-pop advances the head.
        s.store_complete_notify = CallerIfcCL()  # @export  (seqnum,)

        # C3: translate_req CallerIfcCL — eager re-translation of stale SQ entries
        # after TLBI invalidation (Spec §1.11, ADR 0021 C3).
        # Called as (tag, vaddr, tid) by up_once_tlbi_stale_scan.
        s.translate_req = CallerIfcCL()  # @export  (tag, vaddr, tid)

        # ADR 0024 D3 (C3): dependents_broadcast CallerIfcCL — fires
        # (sq_idx, dependents_bitvector) to LQCoreCL when an SQ entry reaches
        # fsm='executed' with at least one dependent bit set, so LQCoreCL can
        # decrement pending_producers on dependent loads and un-stall them.
        # One-shot per entry (gated by dependents_broadcast flag).
        s.dependents_broadcast = CallerIfcCL()  # @export  (sq_idx, dependents)

        # ADR 0024 D5 REVERSAL (2026-08-05): clear_lfst CallerIfcCL — fires
        # (ssid, sq_idx) to StoreSetCL.clear_lfst when an SQ entry transitions
        # to fsm='translated' (PA known).  This invalidates LFST[ssid] (guard:
        # LFST[ssid] == sq_idx) and removes the storeList[sq_idx] entry, so
        # future check_inst calls no longer steer loads at a store whose PA is
        # already known (forward_query + waiting_sq_idx own post-translation
        # RAW).  Replaces the removed store_executed → issue_store wiring
        # (populate now happens at dispatch, not at fsm='executed').
        # Wired by parent: s.sq_store.clear_lfst //= s.store_set.clear_lfst
        s.clear_lfst = CallerIfcCL()  # @export  (ssid, sq_idx)

        # Design B (2026-09-26, plan-set §14): oldest_unscanned_update
        # CallerIfcCL — fires (tid, alloc_idx) to LQCoreCL when the OLDEST
        # un-scanned live store's allocation index CHANGES (including to the
        # -1 "no un-scanned store" sentinel).  Replaces the retired
        # clear_youngest_pointer push: the LQ pop gate no longer caches a
        # per-entry hold pointer; it derives the hold from this one per-thread
        # value.  "Un-scanned" = the SQ entry's eff_addr_valid is False, with
        # the ADR 0041 rule that an ACTIVE barrier placeholder counts as
        # un-scanned (it never translates) and a DISABLED one is transparent
        # (skipped) — the identical rule the retired dispatch-time hold walk
        # used in LSQParentCL.  Wired by parent:
        # s.sq_store.oldest_unscanned_update //= s.lq_core.oldest_unscanned_update
        s.oldest_unscanned_update = CallerIfcCL()  # @export  (tid, alloc_idx)
        # Last value pushed (change detection).  Committed in up_clear.
        # `pending_*` uses None as the "no new value staged" sentinel because
        # -1 is itself a legal value ("no un-scanned store").
        s.state_sq_oldest_unscanned_sent = [-1] * s.cfg_max_threads
        s.pending_sq_oldest_unscanned_sent = [None] * s.cfg_max_threads

        # rv64ua: SC/AMO completion outputs — mirror the LQCore pattern so the
        # SQStore can write the SC result (0/1) to WriteBack and fire the IQ
        # dealloc + scoreboard wakeup for the SC's dest (SC write dependency).
        s.lsq_execute_resp = CallerIfcCL(
            Type=object
        )  # @export LSQExecuteRespBundle
        s.fu_real_complete = CallerIfcCL()  # @export (cluster_id, iq_local_id)
        s.sb_setReg = CallerIfcCL()  # @export (dest_phys_reg)
        # #122 rev 2: CallerIfcCL -> LSQParentCL.sq_status_in.
        # up_once_publish_status below sends the bool `any_stores_to_wb`
        # computed from this child's OWN committed state + OWN pendings; the
        # parent consumes it same-cycle (no register).
        s.status_to_parent = CallerIfcCL()  # @export  (bool)

        # Layer 1: insert CalleeIfcCL — dispatch insert (no phys_addr)
        # ADR 0024 D1: sq_idx is passed in from the parent (dispatch-time
        # allocation with combinational return).  size/vaddr are EXECUTE-time
        # fields owned by execute_store; they default to None so the insert
        # handler skips setting them (parent's insert_store doesn't pass them).
        # Sub-block tests that pass them directly get the legacy populate
        # behavior for backward compatibility.
        def _insert_method():
            def method(
                sq_idx,
                seqnum,
                size=None,
                sq_head=0,
                is_atomic=False,
                is_sc=False,
                is_release=False,
                cache_maintenance=False,
                cbo_type=0,
                tid=0,
                vaddr=None,
                pc=0,
                non_spec=False,
                is_data_prefetch=False,
                ssid=0,
                dest_phys_reg=0,  # rv64ua: SC result dest (0/1) writeback
                # ACT4 x0-poison fix: SC dest-existence bit.  Default
                # None = caller did not speak the new interface: derive
                # the bit from the legacy encoding (dest_phys_reg==0 was
                # this block's dest-less marker — the old SC-failure
                # guard tested exactly that).  The parent always
                # forwards Dispatch's explicit stamp, so the derivation
                # never engages in the integrated model.
                dest_valid=None,
                amo_op="",  # rv64ua: AMO op string (from mnemonic at dispatch)
                is_fence_store=False,  # P1 class E: ADR 0029
                barrier=False,  # ADR 0041: SQ barrier placeholder bit
                predicted_producer_seq=0,  # P1 class E: ADR 0024 D5 REVERSAL
                predicted_producer_sq_idx=0,  # P1 class E: ADR 0024 D5 REVERSAL
                force_virt=False,  # Hypervisor: hlv/hsv two-stage walk
                # P1 (plan-set 2026-09-05): ROB slot index (identity key).
                rob_idx=0,
                alloc_no=0,
            ):
                # Batch3-fix: buffer to a multi-slot queue (one entry per
                # same-cycle insert call; the drain loop in
                # up_process_insert consumes them all).
                s.pending_insert_queue.append(
                    {
                        "sq_idx": sq_idx,  # ADR 0024 D1
                        "seqnum": seqnum,
                        "rob_idx": rob_idx,  # P1
                        "alloc_no": alloc_no,  # P7
                        "size": size,
                        "data": 0,
                        "sq_head": sq_head,
                        "is_atomic": is_atomic,
                        "is_sc": is_sc,
                        "is_release": is_release,
                        "cache_maintenance": cache_maintenance,
                        "cbo_type": cbo_type,
                        "tid": tid,
                        "vaddr": vaddr,
                        "pc": pc,  # ADR 0024 D1
                        "non_spec": non_spec,  # C4
                        "is_data_prefetch": is_data_prefetch,  # M4
                        "ssid": ssid,  # ADR 0024 D5 (N1)
                        "dest_phys_reg": dest_phys_reg,  # rv64ua SC
                        # ACT4 x0-poison fix: explicit stamp wins; None
                        # (legacy caller) derives from dest_phys_reg.
                        "dest_valid": (
                            dest_valid
                            if dest_valid is not None
                            else bool(dest_phys_reg)
                        ),
                        "amo_op": amo_op,  # rv64ua
                        "is_fence_store": is_fence_store,  # P1 E
                        "is_barrier": barrier,  # ADR 0041
                        "predicted_producer_seq": (  # P1 E
                            predicted_producer_seq
                        ),
                        "predicted_producer_sq_idx": (  # P1 E
                            predicted_producer_sq_idx
                        ),
                        "force_virt": force_virt,  # Hypervisor
                    }
                )

            return method

        s.insert = CalleeIfcCL(method=_insert_method(), rdy=lambda: True)

        # Layer 1: set_phys_addr CalleeIfcCL — called when DTLB translation
        # completes.  P1 class J: extended to cover the split-frag / fault /
        # fsm / eff_addr_valid paths that the parent used to write directly to
        # state_sq in its translate_result processing.  The child's
        # up_process_insert applies the full translation outcome to next_sq_A.
        def _set_phys_addr_method():
            # DECISION 1: fault is a FaultInfo descriptor (legacy ints from
            # block tests normalized via as_fault_info).  Batch 5: append to
            # the dict queue — multiple results may arrive per cycle.
            def method(idx, phys_addr, fault=0, is_frag1=False):
                s.pending_set_phys_addrs.append(
                    {
                        "idx": idx,
                        "paddr": phys_addr,
                        "fault": _as_fault_info(fault),
                        "is_frag1": is_frag1,
                    }
                )

            return method

        s.set_phys_addr = CalleeIfcCL(
            method=_set_phys_addr_method(), rdy=lambda: True
        )

        # P1 class B: non_spec_release CalleeIfcCL (Spec §1.3, §1.13).
        # Commit signals an atomic/acquire/release is ready; the child
        # CAM-searches its SQ for the matching entry (P2: keyed on rob_idx,
        # the P1 identity key — equality on a live entry is recycle-safe),
        # clears non_spec, and (for SC) sets canWB=True + buffers the
        # storesToWB increment.  The non_spec clear is applied in
        # up_process_insert (BEFORE up_once_store_translated) so a
        # same-cycle translated transition sees the cleared flag; the
        # storesToWB increment is applied in up_clear.
        def _non_spec_release_method():
            def method(rob_idx):
                s.pending_non_spec_release = True
                s.pending_non_spec_release_rob_idx = rob_idx

            return method

        s.non_spec_release = CalleeIfcCL(
            method=_non_spec_release_method(), rdy=lambda: True
        )

        # ADR 0041: disable_barrier CalleeIfcCL — the aq load's EXECUTE event.
        # Clears the placeholder's barrier bit; the placeholder then becomes
        # TRANSPARENT to sq_oldest_unscanned (Design B §14), releasing younger
        # loads held on it.  Applied in up_process_insert (same cycle).
        # The seqnum-CAM fence_complete (ADR 0029) is deleted — the disable is
        # identified by sq_idx (the aq load's LQ entry carries its placeholder's
        # sq_idx, per the AMO-pair analogy).
        def _disable_barrier_method():
            def method(sq_idx):
                s.pending_disable_barrier = True
                s.pending_disable_barrier_idx = sq_idx

            return method

        s.disable_barrier = CalleeIfcCL(
            method=_disable_barrier_method(), rdy=lambda: True
        )

        # P1 class H: force_complete CalleeIfcCL — marks the SQ entry
        # completed=True on the squashed-store bypass path (Spec §3.11).
        # Mirrors lq_core.force_complete.  Applied in up_process_insert.
        def _force_complete_method():
            def method(idx):
                s.pending_force_complete = True
                s.pending_force_complete_idx = idx
                s.pending_force_complete_processed = False

            return method

        s.force_complete = CalleeIfcCL(
            method=_force_complete_method(), rdy=lambda: True
        )

        # P1 class I: set_execute_fields CalleeIfcCL — execute-store ADDR
        # fields (vaddr + mem-IQ identity + split).  Multi-slot buffer (up to
        # cfg_store_ports stores issue per cycle).  Applied in up_process_insert.
        def _set_execute_fields_method():
            def method(idx, vaddr, cluster_id=0, iq_local_id=0, split=None):
                if s.pending_execute_fields_count < s.cfg_sq_size:
                    c = s.pending_execute_fields_count
                    s.pending_execute_fields_idx[c] = idx
                    s.pending_execute_fields_vaddr[c] = vaddr
                    s.pending_execute_fields_cluster_id[c] = cluster_id
                    s.pending_execute_fields_iq_local_id[c] = iq_local_id
                    s.pending_execute_fields_split[c] = split
                    s.pending_execute_fields_count = c + 1

            return method

        s.set_execute_fields = CalleeIfcCL(
            method=_set_execute_fields_method(),
            rdy=lambda: s.pending_execute_fields_count < s.cfg_sq_size,
        )

        # P1 class I: set_store_data CalleeIfcCL — execute-store DATA field
        # (store_data + data_valid).  Multi-slot buffer.  Applied in
        # up_process_insert.
        def _set_store_data_method():
            def method(idx, data):
                if s.pending_store_data_count < s.cfg_sq_size:
                    c = s.pending_store_data_count
                    s.pending_store_data_idx[c] = idx
                    s.pending_store_data_data[c] = data
                    s.pending_store_data_count = c + 1

            return method

        s.set_store_data = CalleeIfcCL(
            method=_set_store_data_method(),
            rdy=lambda: s.pending_store_data_count < s.cfg_sq_size,
        )

        # Layer 1: forward_query CalleeIfcCL (called by LQ)
        # Performs synchronous CAM scan and returns a 6-tuple:
        #   (hit, partial, data, stalling_seq, found_waiting_data, waiting_sq_idx)
        # C1: stalling_seq is the seqnum of the youngest partial-overlapping
        # store (0 if no partial). LQCoreCL uses this to match against
        # store_complete_notify events for un-stall (Spec §3.6).
        # ADR 0027: found_waiting_data=True when a match is found on an entry
        # with fsm=='waiting_data' (PA valid, data NOT valid). The SQ registers
        # a dynamic dependency by setting dependents[lq_idx]=True (lq_idx is
        # the `tag` arg — the LQ's own index). LQCoreCL increments
        # pending_producers and stalls until dependents_broadcast fires.
        # Scans within the load's thread partition only (Spec §2.1, §2.4)
        def _forward_method():
            def method(
                tag,
                phys_addr,
                size,
                load_sq_snap,
                tid=0,
                load_is_atomic=False,
                load_sq_idx=-1,
            ):
                # Synchronous CAM scan (Spec §2.4 — combinational read of state_sq)
                req_s = phys_addr
                req_e = phys_addr + size
                found_hit = False
                found_partial = False
                found_data = 0
                found_stalling_seq = 0
                # ADR 0027: dynamic dependency on waiting_data store
                found_waiting_data = False
                waiting_sq_idx = 0
                lq_idx = tag  # tag is the caller's LQ index (passed as idx)

                # Per-thread partition scan (Spec §2.1, §3.3 amended).
                # M5: select OLDER stores by the MONOTONE ALLOC KEY — the age
                # law the violation CAM already uses (ADR 0042 seqnum-age
                # keys): a store is older than the load iff
                # entry["sq_alloc"] < load_sq_snap (the load's SQ allocation
                # snapshot at dispatch) — NOT by ring positions.  The old
                # ring window [store_head, sq_head) aliases at the full ring
                # (head == tail reads as an empty window) and silently drops
                # older stores.  Stores inserted AFTER the load was dispatched
                # (sq_alloc >= load_sq_snap) are NOT scanned here —
                # violation_check handles them when their PA becomes known.
                # The walk is youngest-first (descending key) so "youngest
                # match wins" is preserved.
                base = tid * s.cfg_sq_per_thread
                older = []
                for local_idx in range(s.cfg_sq_per_thread):
                    e = s.state_sq[base + local_idx]
                    if e["valid"] and e["sq_alloc"] < load_sq_snap:
                        older.append((e["sq_alloc"], base + local_idx))
                older.sort(reverse=True)
                for _age_key, idx in older:
                    entry = s.state_sq[idx]
                    if not entry["eff_addr_valid"]:
                        continue
                    # rv64ua: a FAILED SC (reservation lost) never wrote to
                    # memory — its SQ entry must NOT forward its (never-written)
                    # data to younger loads (lrsc test_3).
                    if os.environ.get("LRSC_DEBUG") and entry.get("is_sc"):
                        print(
                            f"[LRSC_FWD] cyc={s._state_diag_cycle} lq_tag={tag} load_pa=0x{phys_addr:x} "
                            f"size={size} sq_idx={idx} seq={entry['seqnum']} "
                            f"pc=0x{entry['pc']:x} sc_failed={entry.get('sc_failed')} "
                            f"fsm={entry['fsm']} valid={entry['valid']} "
                            f"eff={entry['eff_addr_valid']} data=0x{entry.get('store_data'):x}",
                            flush=True,
                        )
                    if entry.get("sc_failed"):
                        continue
                    # H4 (ADR 0024 D3) + P2 (plan-set 2026-09-05): AMO LQ
                    # skips its OWN SQ entry — the AMO needs the OLD value
                    # from D-Cache, not the new value from its paired SQ.
                    # Identity = the paired SQ slot index (the LQ entry's
                    # sq_idx field, set at dispatch; equality on the live
                    # paired entry is recycle-safe per the P1 argument).
                    if load_is_atomic and idx == load_sq_idx:
                        continue
                    # Skip cache_maintenance stores (Spec §3.3 decision matrix).
                    # R3 (2026-11-01): ZERO carries data — it participates as
                    # an ordinary data store (its data is the zeroed block);
                    # INVAL/CLEAN/FLUSH have no data and stay excluded.
                    if entry["cache_maintenance"] and (
                        entry["cbo_type"] != CboType.ZERO.value
                    ):
                        continue
                    # G2: split stores are non-forwardable (ADR 0021 C10)
                    if entry["split"] is not None:
                        continue
                    st_s = entry["phys_addr"]
                    st_e = entry["phys_addr"] + entry["size"]
                    st_data = entry["store_data"]
                    if entry["cache_maintenance"]:
                        # ZERO block form: zeroes the block CONTAINING
                        # phys_addr — normalize the covered range and the
                        # forwarded payload (zeros).
                        st_s = entry["phys_addr"] & ~(P.CacheBlkSize - 1)
                        st_e = st_s + P.CacheBlkSize
                        st_data = 0
                    if req_s < st_e and req_e > st_s:
                        # ADR 0027: waiting_data store (PA valid, data NOT
                        # valid) — register dynamic dependency instead of
                        # forwarding.  Do NOT set found_hit (no data yet);
                        # break (youngest match wins).
                        # C10: The in-place mutation of state_sq[idx].dependents
                        # has been REMOVED. Dynamic dependency tracking now
                        # lives on the LQ entry (waiting_sq_idx field, set
                        # by LQCoreCL.up_once_load_translated based on the
                        # return value). This breaks Cycle C: forward_query
                        # no longer writes to state_sq, so no M(forward_query)
                        # < U(up_process) constraint is needed.
                        if entry["fsm"] == "waiting_data":
                            found_waiting_data = True
                            waiting_sq_idx = idx
                            break
                        # VALIDATION-FIX (fp-ldst): a COMPLETED normal store
                        # (D-Cache writeback ack'd, data in D-Cache) must NOT
                        # re-stall a PARTIAL-overlapping load. The one-shot
                        # store_complete_notify un-stall re-runs the load's
                        # Stage B in the same cycle the store completes, but
                        # the SQ entry is not popped until @update_ff — without
                        # this, forward_query returns partial again, the load
                        # re-stalls on the same seqnum, and no second notify
                        # ever fires (livelock).  Break the scan so the load
                        # proceeds to Stage C (D-Cache holds the store's data).
                        if entry["completed"] and not (
                            req_s >= st_s and req_e <= st_e
                        ):
                            break
                        # Atomic stores: no forward, stall + replay (Spec §3.3)
                        if entry["is_atomic"]:
                            # rv64ua: a COMPLETED atomic store (writeback ack'd,
                            # data now in D-Cache) must NOT re-stall the load —
                            # the un-stall (store_complete_notify) re-runs the
                            # load's Stage B in the same cycle the store
                            # completes, but the entry is not popped until
                            # @update_ff.  Break the scan: the load goes to
                            # D-Cache, which now holds the atomic store's value.
                            if entry["completed"]:
                                break
                            # C1: capture youngest partial stalling seqnum
                            if not found_partial:
                                found_stalling_seq = entry["seqnum"]
                            found_partial = True
                            continue
                        # SC stores: no forward, stall + replay (Spec §3.3
                        # matrix extended to SC — vv-lrsc plan-set 2026-08-27).
                        # An SC's memory write is CONDITIONAL (reservation check
                        # happens at writeback); `sc_failed` is only set at
                        # writeback time in up_once_writeback_stores, so a
                        # younger overlapping load must never forward the SC's
                        # (not-yet-known-issued) store_data — it could be a
                        # phantom value if the SC fails.  Mirror the is_atomic
                        # branch: in-flight SC → stall + replay (un-stalled via
                        # store_complete_notify when the SC resolves);
                        # completed SC → break so the load falls through to
                        # D-Cache (which holds the SC's issued value, or the
                        # old value on failure).
                        if entry["is_sc"]:
                            # rv64ua: a COMPLETED SC store (writeback ack'd,
                            # value now in D-Cache) must NOT re-stall the load —
                            # same pattern as the atomic branch above.
                            if entry["completed"]:
                                break
                            # C1: capture youngest partial stalling seqnum
                            if not found_partial:
                                found_stalling_seq = entry["seqnum"]
                            found_partial = True
                            continue
                        # Normal store: full coverage -> forward
                        if req_s >= st_s and req_e <= st_e:
                            found_hit = True
                            # P6 (byte-select, Spec §3.3 line 528):
                            # store_data is right-aligned to the STORE's
                            # phys_addr. A load fully contained in the store
                            # but starting at a non-zero byte offset must
                            # receive the byte(s) at ITS start address:
                            # fwd_data = byte_select(store_data,
                            #                       req_s - st_s, size).
                            # Without this, the LQ extracts the store's low
                            # bytes (e.g. sh 0x9b9a @ data+1 then lb @
                            # data+2 returned 0x9a instead of 0x9b).
                            _fwd_offset = req_s - st_s
                            found_data = (
                                st_data >> (_fwd_offset * 8)
                            ) & ((1 << (size * 8)) - 1)
                            break
                        else:
                            # C1: capture youngest partial stalling seqnum
                            if not found_partial:
                                found_stalling_seq = entry["seqnum"]
                            found_partial = True

                # Keep pending for backward compat
                s.pending_forward = True
                s.pending_forward_tag = tag
                s.pending_forward_phys_addr = phys_addr
                s.pending_forward_size = size
                s.pending_forward_sq_snap = load_sq_snap
                s.pending_forward_tid = tid
                s.pending_forward_processed = False

                # C1 / rv64ua fix: a younger partial-overlapping store (an
                # un-completed ATOMIC store, or a size-based partial) BLOCKS
                # forwarding from older stores — the load must stall and wait
                # for the partial store's writeback (store_complete_notify →
                # un-stall → re-run).  Without this, a load whose range also
                # overlaps an older full-coverage store would (incorrectly)
                # forward that older store's data past the younger atomic
                # store, reading a stale value (amomin/amomax test_5 failure).
                if found_partial:
                    found_hit = False
                    found_data = 0

                if os.environ.get("LRSC_DEBUG") and phys_addr == 0x80002008:
                    # Show the SQ entries scanned (state snapshot) for this LR query.
                    _snap = []
                    for _k_dbg, _i_dbg in older:
                        _e = s.state_sq[_i_dbg]
                        _snap.append(
                            f"sq{_i_dbg}:seq{_e['seqnum']}sc={_e['is_sc']}"
                            f"at={_e['is_atomic']}eff={_e['eff_addr_valid']}"
                            f"cmp={_e['completed']}fsm={_e['fsm']}"
                            f"fail={_e.get('sc_failed')}"
                        )
                    print(
                        f"[LRSC_FWDRES] cyc={s._state_diag_cycle} "
                        f"tag={tag} lr_pc_query hit={found_hit} part={found_partial} "
                        f"stall_seq={found_stalling_seq} data=0x{found_data:x} "
                        f"| {' '.join(_snap)}",
                        flush=True,
                    )

                return (
                    found_hit,
                    found_partial,
                    found_data,
                    found_stalling_seq,
                    found_waiting_data,
                    waiting_sq_idx,
                )

            return method

        s.forward_query = CalleeIfcCL(
            method=_forward_method(), rdy=lambda: True
        )

        # GAP-4D: store_writeback/commit removed — superseded by two-stage
        # commit_stores → canWB → up_once_writeback_stores pipeline (ADR 0021 C6).

        # Layer 1: set_reservation CalleeIfcCL — LR sets reservation (Spec §3.9)
        def _set_reservation_method():
            def method(addr, tid=0, pc=0):
                s.pending_set_reservation = True
                s.pending_set_reservation_addr = addr
                s.pending_set_reservation_tid = tid
                # rv64ua: the setting LR's PC — the SC's success check requires
                # the LR to be program-order-OLDER than the SC (a younger
                # speculatively-executed LR must not grant the reservation to an
                # older re-executed SC — WAR hazard, lrsc test_2).
                s.pending_set_reservation_pc = pc

            return method

        s.set_reservation = CalleeIfcCL(
            method=_set_reservation_method(), rdy=lambda: True
        )

        # Layer 1: commit_stores CalleeIfcCL — sets canWB (Spec §3.5)
        def _commit_stores_method():
            # P1 R30: parameter order is (tid, youngest_seqnum) to match the
            # parent's CallerIfcCL //= pass-through and the Commit block's
            # positional call s.commit_stores(selected_tid, seqnum).  All
            # direct callers use keyword args, so the reorder is safe.
            def method(tid=0, youngest_seqnum=0, retire_pos=-1):
                s.pending_commit_stores = True
                s.pending_commit_stores_youngest = youngest_seqnum
                # P7: retiring head's alloc position (pos path)
                s.pending_commit_stores_pos = retire_pos
                s.pending_commit_stores_tid = tid

            return method

        s.commit_stores = CalleeIfcCL(
            method=_commit_stores_method(), rdy=lambda: True
        )

        # Layer 1: store_complete CalleeIfcCL — D-Cache signals store completion
        # (Spec §3.5, ADR 0023).  Sets THREE pending flags: one for up_clear to
        # clear storesInFlight (TSO), one for up_ff_store_complete to batch-pop,
        # and one for up_once_store_complete_notify to fire store_complete_notify
        # to LQCoreCL (C1: partial-forwarding stall wakeup, Spec §3.6).
        # Three flags avoid ordering dependency between the consumers.
        # C1: captures the SQ head's seqnum BEFORE batch-pop advances the head.
        #
        # ADR 0023 (G6): signature is now (tid, sq_idx, is_frag1).  The
        # `completed` flag is set HERE (D-Cache ack time), not at send time.
        # For non-split stores, completed=True is set immediately.  For split
        # stores, frag0_done/frag1_done are tracked and completed=True is set
        # only when BOTH fragment acks have arrived.  The pending flags are
        # set only when completed transitions to True (store fully complete).
        def _store_complete_method():
            def method(tid, sq_idx, is_frag1):
                if sq_idx >= s.cfg_sq_size:
                    return
                entry = s.state_sq[sq_idx]
                if not entry["valid"]:
                    return
                completed_now = False
                if entry["split"] is not None:
                    # Split store: track per-fragment completion (ADR 0023).
                    sp = entry["split"]
                    if is_frag1:
                        sp["frag1_done"] = True
                    else:
                        sp["frag0_done"] = True
                    # completed=True only when BOTH fragments acked
                    if sp["frag0_done"] and sp["frag1_done"]:
                        entry["completed"] = True
                        # C3: clear stale flag on D-Cache response
                        entry["has_stale_translation"] = False
                        completed_now = True
                else:
                    # Non-split store: completed immediately on single ack
                    entry["completed"] = True
                    # C3: clear stale flag on D-Cache response
                    entry["has_stale_translation"] = False
                    completed_now = True
                # Only set pending flags when the store is fully complete
                if completed_now:
                    s.pending_store_complete = True
                    s.pending_store_complete_tid = tid
                    s.pending_store_inflight_clear_queue.append(tid)
                    # Revision 6 (2026-08-29, rv64ua lrsc): an acked SC
                    # completes HERE — buffer its sq_idx so
                    # up_once_store_complete_notify fires the SC's
                    # dest-writing execute_resp (TRUE success value into rd)
                    # + ROB completed/can_commit + fu_real_complete (the
                    # load-completion template). The entry is still valid
                    # when the notify block reads it (batch-pop is @update_ff,
                    # next cycle).
                    if entry["is_sc"]:
                        s.pending_sc_ack_sq_idx = sq_idx
                    # C1: capture SQ head's seqnum for store_complete_notify.
                    # Layer 1 may read state_* (combinational read of committed
                    # state).  Under TSO, the completing store is at the SQ
                    # head (single store in flight).  up_ff_store_complete will
                    # pop it next cycle; up_once_store_complete_notify fires
                    # the notify THIS cycle (before the pop).
                    if s.state_store_count[tid] > 0:
                        # BUGFIX: state_store_head[tid] is a LOCAL index
                        # (range 0..cfg_sq_per_thread-1).  state_sq is GLOBAL,
                        # so we must add the per-thread base offset to access
                        # the correct partition.  Without this, for tid>0 the
                        # read fetches seqnum from tid=0's partition, causing
                        # wrong store_complete_notify events to LQ.  Mirrors
                        # the writeback engine's pattern: idx = base + local.
                        head_local = s.state_store_head[tid]
                        base = tid * s.cfg_sq_per_thread
                        s.pending_store_complete_notify_seqnum = s.state_sq[
                            base + head_local
                        ]["seqnum"]
                        s.pending_store_complete_notify = True

            return method

        s.store_complete = CalleeIfcCL(
            method=_store_complete_method(), rdy=lambda: True
        )

        # Layer 1: set_dependent CalleeIfcCL — StoreSet predicted producer
        # dependents bit setup (Spec §1.13, ADR 0024 D3/C3 + D5 REVERSAL).
        # Called by the parent's up_process (Cycle N+1 of the two-phase
        # dependents setup) to mark LQ entry lq_idx as dependent on the SQ
        # entry at producer_sq_idx, tagged by that sq_idx (recycle-guard).
        #
        # ADR 0024 D5 REVERSAL: replaces set_dependent_by_seq (CAM scan by
        # seqnum) with a direct-index by producer_sq_idx + in-flight check.
        # Sets dependents[lq_idx]=True and returns True ONLY if the producer
        # is still in-flight (entry.valid at producer_sq_idx AND NOT
        # entry.eff_addr_valid — i.e. dispatched but not yet translated).
        # Otherwise returns False (does nothing) — the parent skips
        # set_pending_producers, and the load proceeds via forward_query
        # + waiting_sq_idx (ADR 0027) for post-translation RAW.
        # P2 (plan-set 2026-09-05): the recycle-guard tag is the producer's
        # sq_idx itself (was the producer seqnum) — equality on a live entry
        # is recycle-safe by the same argument as P1 (the slot cannot be
        # recycled while the producer is in flight and the one-cycle setup
        # message is pending), plus the existing valid-bit checks.
        #
        # Replaces the parent's direct write to s.sq_store.state_sq[sq_idx]
        # ["dependents"][lq_idx] = True (R15/R26 violation — parent writing
        # child state).  Now the child writes its own state via this method,
        # following the same direct-state-write pattern as store_complete.
        def _set_dependent_method():
            def method(producer_sq_idx, lq_idx):
                should_set = False
                if 0 <= producer_sq_idx < s.cfg_sq_size:
                    entry = s.state_sq[producer_sq_idx]
                    if entry["valid"] and not entry["eff_addr_valid"]:
                        # Producer still in-flight (dispatched, not yet
                        # translated): set the dependents bit so the one-shot
                        # dependents_broadcast at fsm='executed' will un-stall
                        # this load.
                        entry["dependents"][lq_idx] = True
                        should_set = True
                if os.environ.get("LRSC_DEBUG"):
                    print(
                        f"[LRSC_SETDEP] cyc={s._state_diag_cycle} "
                        f"prod_sq={producer_sq_idx} "
                        f"lq={lq_idx} set={should_set}",
                        flush=True,
                    )
                return should_set

            return method

        s.set_dependent = CalleeIfcCL(
            method=_set_dependent_method(), rdy=lambda: True
        )

        # P1 R30: sq_store.has_stores_to_wb (the port) was DELETED (grill
        # decision 2026-08-11).  #122 rev 2: the aggregate is computed in
        # up_once_publish_status (@update_once, own state + own pendings) and
        # sent through status_to_parent -> the parent's sq_status_in setter.

        # C3: tlbi_inv CalleeIfcCL — TLB invalidation notification (Spec §1.10,
        # ADR 0021 C3).  Sets pending_tlbi_inv[tid] for up_once_tlbi_stale_mark
        # to consume.
        def _tlbi_inv_method():
            def method(tid=0):
                s.pending_tlbi_inv[tid] = True

            return method

        s.tlbi_inv = CalleeIfcCL(method=_tlbi_inv_method(), rdy=lambda: True)

        # C3: has_stale(tid) — combinational read (Spec §1.12, ADR 0021 C3).
        # Returns True if any SQ entry for the given tid has
        # has_stale_translation=True.  Read-only — no pending buffer needed.
        # Exposed as CalleeIfcCL (R26) — parent wires via //= and calls
        # through a CallerIfcCL port.
        def _has_stale(tid=0):
            for idx in range(s.cfg_sq_size):
                entry = s.state_sq[idx]
                if entry["valid"] and entry["tid"] == tid:
                    if entry["has_stale_translation"]:
                        return True
            return False

        s.has_stale = CalleeIfcCL(method=_has_stale, rdy=lambda: True)

        # G4: clear_reservation CalleeIfcCL (Spec §3.7, ADR 0021 C4).
        # Clears state_reservation_valid[tid] via pending buffer processed
        # in up_clear (@update_ff).  rv64ua: address-aware — a store/AMO only
        # clears the reservation when its reservation granule matches the
        # reserved granule (runtime.atomic_rmw lr_reservation comparison).
        # R26: internal callers (up_once_writeback_stores SC-fail/AMO/SC-ok
        # paths) use the shared _clear_reservation helper DIRECTLY instead of
        # calling s.clear_reservation — calling the component's own
        # CalleeIfcCL port internally would bypass the interface.  The port
        # method (external path: LQCoreCL ll_sc_clear_reservation //=) and
        # internal callers buffer through the SAME pending flags.
        def _clear_reservation(addr, tid=0):
            s.pending_clear_reservation = True
            s.pending_clear_reservation_tid = tid
            s.pending_clear_reservation_addr = addr

        def _clear_reservation_method():
            def method(addr, tid=0):
                _clear_reservation(addr, tid)

            return method

        s.clear_reservation = CalleeIfcCL(
            method=_clear_reservation_method(),
            rdy=lambda: True,
        )

        # rv64ua: set_amo_data CalleeIfcCL — AMO RMW write-data update (D4).
        # LQCore fires (sq_idx, old_val) at AMO LQ completion (dcache old value
        # arrived). This computes new = f(old, rs2, amo_op, size) from the SQ
        # entry's OWN store_data (= rs2, delivered via STD) + amo_op + size,
        # writes store_data SYNCHRONOUSLY, and marks amo_data_ready. The
        # synchronous write makes the RMW data visible at the LQ completion
        # cycle — well before the AMO can commit (its dest writeback is
        # required first) — so the writeback engine (gated on canWB=commit)
        # always sees amo_data_ready. Direct state_sq write follows the
        # store_complete / set_dependent pattern.
        def _set_amo_data_method():
            def method(sq_idx, old_val):
                if 0 <= sq_idx < s.cfg_sq_size:
                    entry = s.state_sq[sq_idx]
                    if entry["valid"]:
                        # CL 5-layer (L1 fix): buffer to per-entry pending
                        # array; @update_ff (up_clear) applies store_data +
                        # amo_data_ready. Per-entry (not single-slot) so
                        # multiple AMOs completing same cycle don't collide.
                        s.pending_amo_data_ready[sq_idx] = True
                        s.pending_amo_data_new_val[sq_idx] = _amo_compute_new(
                            old_val,
                            entry["store_data"],
                            entry["amo_op"],
                            entry["size"],
                        )

            return method

        s.set_amo_data = CalleeIfcCL(
            method=_set_amo_data_method(), rdy=lambda: True
        )

        # LSQP-2: squash_entry CalleeIfcCL — parent queues squash indices.
        # @update_ff processes them (sets valid=False) instead of parent
        # directly mutating state_sq[idx]["valid"].
        def _squash_entry_method():
            def method(idx):
                s.pending_squash_entries.append(idx)

            return method

        s.squash_entry = CalleeIfcCL(
            method=_squash_entry_method(),
            rdy=lambda: True,
        )

        # Pair-atomicity of AMOs (2026-11-08, lrsc-deadlock fix; spec note in
        # SQStoreCL_SubBlock_Spec.md §3.12): pair_kill CalleeIfcCL — the LQ
        # half's C6 squashed-bypass resolves its paired SQ half the same way
        # (no memory effect, no writeback, entry released, storesToWB
        # credited back).  The kill counts as the RMW handshake resolution
        # (set_amo_data is never coming once the AMO RMW was skipped), so
        # every is_atomic entry reaches amo_data_ready exactly once —
        # handshake or pair-kill — and the writeback engine's
        # `is_atomic and not amo_data_ready` gate can never wait forever.
        def _pair_kill_method():
            def method(idx):
                if (
                    0 <= idx < s.cfg_sq_size
                    and s.pending_pair_kill_count < s.cfg_sq_size
                ):
                    s.pending_pair_kill_idx[s.pending_pair_kill_count] = idx
                    s.pending_pair_kill_count += 1

            return method

        s.pair_kill = CalleeIfcCL(
            method=_pair_kill_method(),
            rdy=lambda: True,
        )

        # P5 trap-carrier LSQ release (2026-11-19 grill ruling, option A;
        # plan-set 2026-11-18 P5): trap_release CalleeIfcCL — the
        # fault-retire arm's boundary carrier (whose entry the trap squash
        # deliberately excludes: the boundary is head-1 and the carrier
        # RETIRES) is released through the squash-kill machinery extended to
        # the carrier: the kill rides the existing pending_squash_entries
        # path with FULL storesToWB credit and the §3.12 pair-kill
        # resolution, regardless of canWB/sc_released/is_squashed.  No
        # memory effect (the kill's sticky is_squashed + invalidation
        # guarantee it).  Without this a store-class trap carrier (e.g. the
        # C-9 misaligned SC) orphans its SQ entry, wedges the writeback
        # engine and latches iew_has_stores forever (P5 deadlock).
        def _trap_release_method():
            def method(idx):
                if 0 <= idx < s.cfg_sq_size:
                    s.pending_trap_credit_flag[idx] = True
                    s.pending_squash_entries.append(idx)

            return method

        s.trap_release = CalleeIfcCL(
            method=_trap_release_method(),
            rdy=lambda: True,
        )

        # Note: retire_store CalleeIfcCL was ELIMINATED by ADR 0021 C7.
        # state_store_head is now advanced by up_ff_store_complete batch-pop
        # (Spec §3.11) when consecutive completed=1 entries are at the SQ head.

        # Layer 2-4: @update_once
        # cl_check: allow=R15  Same-tick state_sq visibility required for
        # combined-call pattern (insert+execute_store same cycle) and fsm
        # state transitions read by subsequent @update_once blocks.
        # 5-layer: mirror state into next_ so update_once writes land in next_
        @update_once
        def up_copy_sq_state_to_next():
            # FIRST writer in the staged chain: alias state_sq (shallow — each
            # next_sq_B[i] IS the same dict object as state_sq[i]).  We must NOT
            # deepcopy / reconstruct here: sub-block tests poke state_sq[i][field]
            # directly BETWEEN ticks, and the @update_ff commit (up_clear) runs
            # BEFORE this block, rebinding state_sq to the previous tick's chain
            # tail.  A shallow alias preserves those pokes: the committed list
            # points back to the very same dict objects that were poked, so the
            # chain carries them forward intact.  This mirrors the original
            # up_copy semantics (next_sq = list(state_sq)).  "split" is read-only
            # / whole-replaced within the chain (never mutated in place), so
            # sharing dict objects across writers is safe.
            # R14b: this is the ONLY @update_once that assigns next_sq_B; every
            # sibling stepper owns its own next_sq_* buffer, so the multi-writer
            # waiver is no longer needed.
            s.next_sq_B = s.state_sq

        # B3 fix (Trap #17 Pattern 1): Split up_process into up_process_insert
        # and up_process_forward to break the constraint cycle.
        #   up_process_insert — processes pending_insert and
        #   pending_set_phys_addrs (same-cycle M<U with parent's CalleeIfcCL
        #   calls). Seeds next_sq_A.
        #   up_process_forward — processes pending_forward (no same-cycle
        #   M<U dependency on insert/set_phys_addr). Reads next_sq_A.
        @update_once
        def up_process_insert():
            # Seed A from B (shallow alias: same dict objects, preserving pokes).
            s.next_sq_A = list(s.next_sq_B)
            # Revision 7 (2026-08-31, plan-set vv-lrsc): the store-on-load
            # violation scan is buffered here (at the TLB-response application,
            # eff_addr_valid set) instead of in up_once_store_translated (which
            # requires fsm=='translated').
            # CL-4 rework (2026-11-29): the count is NO LONGER cleared here.
            # With the bounded (2-entry) violation_push_fifo, payloads the
            # FIFO could not accept last cycle are retained at the head of
            # the staging arrays (up_once_violation_push compacts them down
            # on transfer), and this cycle's landings append after them --
            # staging order is global FIFO order.  The count therefore
            # enters this block as the retained count; only the reset
            # branch of up_clear zeroes it.
            # Process insert — dispatch insert (phys_addr set later by set_phys_addr)
            # ADR 0024 D1: sq_idx is passed in from the parent (dispatch-time
            # allocation).  state_store_tail is kept as a mirror (advanced in
            # up_clear) for forward_query / writeback partition walks.
            # Batch3-fix: drain the whole multi-slot insert queue
            # (same-cycle order = queue order = parent call order).
            # _ins_alloc_off: per-tid offset so each same-cycle store
            # gets its own monotone sq_alloc (state_sq_alloc_count
            # commits in @update_ff — same rationale as the parent's
            # idx shift).
            _ins_alloc_off = {}
            for _ins in s.pending_insert_queue:
                tid = _ins["tid"]
                idx = _ins["sq_idx"]  # ADR 0024 D1: use passed-in idx
                entry = s.next_sq_A[idx]
                entry["valid"] = True
                entry["seqnum"] = _ins["seqnum"]
                entry["rob_idx"] = _ins["rob_idx"]  # P1
                entry["alloc_no"] = _ins["alloc_no"]  # P7
                # Design B (2026-09-26): this store's OWN monotone SQ
                # allocation index — the pre-increment value of the committed
                # counter (up_clear increments it after this insert commits).
                # This is the `store_alloc` operand of the LQ violation-scan
                # age key (`load.sq_snap > store_alloc`).
                entry["sq_alloc"] = (
                    s.state_sq_alloc_count[tid]
                    + _ins_alloc_off.get(tid, 0)
                )
                _ins_alloc_off[tid] = _ins_alloc_off.get(tid, 0) + 1
                entry["phys_addr"] = 0
                # ADR 0024 D1: size/vaddr are EXECUTE-time fields owned by
                # execute_store (written directly to the entry by parent's
                # up_process).  Insert sets them ONLY when explicitly passed
                # (not None) — sub-block tests pass them directly for backward
                # compatibility; parent's insert_store omits them so
                # execute_store owns them (prevents tick-N+1 overwrite in
                # combined-call pattern).
                if _ins["size"] is not None:
                    entry["size"] = _ins["size"]
                if _ins["vaddr"] is not None:
                    entry["vaddr"] = _ins["vaddr"]
                entry["eff_addr_valid"] = False
                entry["issued"] = False
                entry["is_atomic"] = _ins["is_atomic"]
                entry["is_sc"] = _ins["is_sc"]
                entry["is_release"] = _ins["is_release"]
                entry["cache_maintenance"] = _ins["cache_maintenance"]
                entry["cbo_type"] = _ins["cbo_type"]
                entry["canWB"] = False
                entry["sc_released"] = False
                entry["is_squashed"] = (
                    False  # IALIAS: clear sticky squash marker on reuse
                )
                entry["completed"] = False
                # P3 round-5 (G2a): reset wb_done on insert (reuse safety).
                entry["wb_done"] = False
                entry["fsm"] = "idle"
                # Revision 6i (USER-AUTHORIZED FINAL): reset sc_failed on insert
                # (entry reuse safety — a recycled SQ slot must not inherit the
                # previous SC's failure marker; a stale sc_failed=True would
                # suppress the new SC's write even on a valid reservation).
                entry["sc_failed"] = False
                # Fix 4 (rv64ua lrsc): reset the execute-time mem-IQ identity on
                # insert (entry reuse safety). cluster_id/iq_local_id are written
                # ONLY by the STA processing path (lsq_parent_cl.py ~1793); a
                # re-allocated entry otherwise carries the PREVIOUS occupant's
                # identity and the squash-walk fu_real_complete fire (Fix 2, SQ
                # leg) could target a ghost identity.
                entry["cluster_id"] = 0
                entry["iq_local_id"] = 0
                # ADR 0027: data_valid is NOT reset here — it is an execute-time
                # field owned by the STD handler (parent.up_process), same as
                # store_data/vaddr.  Resetting it here would overwrite the STD
                # handler's True when both run in the same cycle (combined-call
                # pattern).  Instead, data_valid is reset when the entry is
                # freed (pop/squash) in up_clear.
                entry["tid"] = tid
                entry["pc"] = _ins["pc"]  # ADR 0024 D1
                # C3: reset stale-translation flags.  vaddr is an execute-time
                # field (set by execute_store) and persisted for TLBI
                # re-translation — NOT set here.
                entry["has_stale_translation"] = False
                entry["stale_retranslate_in_flight"] = False
                # ADR 0024 D3 (C3): clear dependents bit vector and one-shot
                # gate on insert (entry reuse safety).
                entry["dependents"] = [False] * s.cfg_lq_size
                entry["dependents_broadcast"] = False
                entry["executed_seen_1"] = False
                entry["executed_seen_2"] = False
                # C4: set non_spec flag from insert arg (Spec §1.13, §2.2).
                entry["non_spec"] = _ins["non_spec"]
                # M4: set is_data_prefetch flag from insert arg (Spec §3.5, §3.10).
                entry["is_data_prefetch"] = _ins["is_data_prefetch"]
                # ADR 0028: done_notified removed (C5 fu_or_lsq_done scan eliminated).
                # ADR 0024 D5 REVERSAL: set ssid from check_inst (passed by parent
                # at insert_store).  ssid is used by clear_lfst at translation
                # (fsm='translated'); no issue_store_called gate needed anymore
                # (populate_lfst fires at dispatch from the parent, not at
                # fsm='executed' from SQStoreCL).
                entry["ssid"] = _ins["ssid"]
                entry["dest_phys_reg"] = (
                    _ins["dest_phys_reg"]
                )  # rv64ua SC
                entry["dest_valid"] = _ins["dest_valid"]  # ACT4 fix
                entry["amo_op"] = _ins["amo_op"]  # rv64ua
                entry["execute_resp_notified"] = False  # reset on reuse
                entry["fault_info"] = None  # DECISION 1 F2: reset on reuse
                # P1 class E: decode fields now set by the child's insert
                # handler (parent no longer writes them directly).
                entry["is_fence_store"] = _ins["is_fence_store"]
                # ADR 0041: barrier bit from insert arg (FENCE/aq placeholder
                # or rl store anchor).
                entry["barrier"] = _ins["is_barrier"]
                entry["force_virt"] = _ins["force_virt"]  # Hypervisor
                entry["predicted_producer_seq"] = (
                    _ins["predicted_producer_seq"]
                )
                entry["predicted_producer_sq_idx"] = (
                    _ins["predicted_producer_sq_idx"]
                )
                s.pending_insert_delta[tid] = (
                    s.pending_insert_delta.get(tid, 0) + 1
                )
            s.pending_insert_queue = []

            # Process set_phys_addr — DTLB translation completed.  P1 class J:
            # extended to cover the split-frag / fault / fsm / eff_addr_valid
            # paths the parent used to write directly to state_sq.
            # Batch 5: drain the whole queue — up to cfg_DTLBPorts results
            # arrive per cycle from the multi-port DTLBProbe result FIFO.
            _spa_deferred_from = -1
            for _spa_pos in range(len(s.pending_set_phys_addrs)):
                _spa = s.pending_set_phys_addrs[_spa_pos]
                idx = _spa["idx"]
                if idx < s.cfg_sq_size and s.next_sq_A[idx]["valid"]:
                    entry = s.next_sq_A[idx]
                    # CL-4 rework backstop (2026-11-29): a request deferred
                    # by an earlier staging-full stall carries a seqnum
                    # snapshot of its entry; if the entry has since been
                    # recycled by a different store, the request belongs
                    # to a dead incarnation -- consume it silently (its
                    # store needs no translation) rather than applying a
                    # stale PA to the new entry.
                    if (
                        "seqnum_guard" in _spa
                        and entry["seqnum"] != _spa["seqnum_guard"]
                    ):
                        continue
                    # Staging-full backstop: the ONLY case where a landing
                    # is deferred.  Fires only when the retained + staged
                    # payloads already fill the whole staging buffer
                    # (cfg_sq_size * 2 -- a full SQ's worth of un-issued
                    # scans); the request and everything behind it (queue
                    # order is staging order) wait for a later cycle.  The
                    # scan drain retires >= 1 payload per cycle whenever
                    # the buffer is non-empty, so the wait is bounded and
                    # self-clearing.  A deferred store still has
                    # eff_addr_valid == 0, so the watermark entry scan
                    # counts it un-scanned -- no fold-in needed for it.
                    _vp_cost = _violation_push_cost(
                        entry, _spa["is_frag1"], _spa["fault"]
                    )
                    if (
                        _vp_cost > 0
                        and s.pending_violation_push_count + _vp_cost
                        > s.cfg_sq_size * 2
                    ):
                        if "seqnum_guard" not in _spa:
                            _spa["seqnum_guard"] = entry["seqnum"]
                        _spa_deferred_from = _spa_pos
                        break
                    paddr = _spa["paddr"]
                    fault = _spa["fault"]
                    is_frag1 = _spa["is_frag1"]
                    if entry["split"] is not None:
                        # Split store translation (ADR 0005).  Both fragments
                        # translated → check fault, else eff_addr_valid + PA.
                        # Reads use .get() so minimal test split dicts (which
                        # omit the valid/fault keys) don't KeyError.
                        # DECISION 1 F2: on fault, record the fault descriptor
                        # so up_once_waiting_data_to_executed can fire the
                        # fault-carrying lsq_execute_resp (store page faults
                        # were silently dropped before this fix).
                        if is_frag1:
                            entry["split"]["frag1_valid"] = True
                            entry["split"]["frag1_paddr"] = paddr
                            entry["split"]["frag1_fault"] = fault
                            if entry["split"].get("frag0_valid", False):
                                f0 = entry["split"].get("frag0_fault", 0)
                                f1 = entry["split"]["frag1_fault"]
                                if (
                                    _fault_code(f0) != 0
                                    or _fault_code(f1) != 0
                                ):
                                    entry["completed"] = True
                                    entry["issued"] = True
                                    entry["fsm"] = "complete"
                                    entry["fault_info"] = (
                                        fault
                                        if _fault_code(fault) != 0
                                        else _as_fault_info(f0)
                                    )
                                else:
                                    entry["eff_addr_valid"] = True
                                    entry["phys_addr"] = entry["split"][
                                        "frag0_paddr"
                                    ]
                                    # Revision 7: violation scan fires at the TLB
                                    # response (covers the ADR 0030 direct-EA SC).
                                    # CBO stores skip the scan (ADR 0018).
                                    if not entry["cache_maintenance"]:
                                        _c = s.pending_violation_push_count
                                        s.pending_violation_push_paddrs[_c] = (
                                            entry["split"]["frag0_paddr"]
                                        )
                                        s.pending_violation_push_sizes[_c] = (
                                            entry["split"]["frag0_size"]
                                        )
                                        s.pending_violation_push_idxs[_c] = idx
                                        s.pending_violation_push_seqnums[
                                            _c
                                        ] = entry["seqnum"]
                                        s.pending_violation_push_pcs[_c] = (
                                            entry["pc"]
                                        )
                                        s.pending_violation_push_tids[_c] = (
                                            entry["tid"]
                                        )
                                        # Design B: functional age key + the
                                        # assert-only canWB qualifier.
                                        s.pending_violation_push_sq_allocs[
                                            _c
                                        ] = entry["sq_alloc"]
                                        s.pending_violation_push_canwbs[
                                            _c
                                        ] = entry["canWB"]
                                        s.pending_violation_push_count = _c + 1
                                        _c = s.pending_violation_push_count
                                        s.pending_violation_push_paddrs[_c] = (
                                            entry["split"]["frag1_paddr"]
                                        )
                                        s.pending_violation_push_sizes[_c] = (
                                            entry["split"]["frag1_size"]
                                        )
                                        s.pending_violation_push_idxs[_c] = idx
                                        s.pending_violation_push_seqnums[
                                            _c
                                        ] = entry["seqnum"]
                                        s.pending_violation_push_pcs[_c] = (
                                            entry["pc"]
                                        )
                                        s.pending_violation_push_tids[_c] = (
                                            entry["tid"]
                                        )
                                        # Design B: functional age key + the
                                        # assert-only canWB qualifier.
                                        s.pending_violation_push_sq_allocs[
                                            _c
                                        ] = entry["sq_alloc"]
                                        s.pending_violation_push_canwbs[
                                            _c
                                        ] = entry["canWB"]
                                        s.pending_violation_push_count = _c + 1
                                    # Design B (§14): no clear to fire — the
                                    # LQ hold is now DERIVED from the SQ's
                                    # per-thread sq_oldest_unscanned, which
                                    # up_once_oldest_unscanned_push updates
                                    # once this eff_addr_valid commits.
                                    if entry["fsm"] == "idle":
                                        entry["fsm"] = "translated"
                                        if entry["ssid"] != 0:
                                            s.clear_lfst(entry["ssid"], idx)
                        else:
                            entry["split"]["frag0_valid"] = True
                            entry["split"]["frag0_paddr"] = paddr
                            entry["split"]["frag0_fault"] = fault
                            if entry["split"].get("frag1_valid", False):
                                f0 = entry["split"]["frag0_fault"]
                                f1 = entry["split"].get("frag1_fault", 0)
                                if (
                                    _fault_code(f0) != 0
                                    or _fault_code(f1) != 0
                                ):
                                    entry["completed"] = True
                                    entry["issued"] = True
                                    entry["fsm"] = "complete"
                                    entry["fault_info"] = (
                                        fault
                                        if _fault_code(fault) != 0
                                        else _as_fault_info(f1)
                                    )
                                else:
                                    entry["eff_addr_valid"] = True
                                    entry["phys_addr"] = paddr
                                    # Revision 7: violation scan fires at the TLB
                                    # response (covers the ADR 0030 direct-EA SC).
                                    # CBO stores skip the scan (ADR 0018).
                                    if not entry["cache_maintenance"]:
                                        _c = s.pending_violation_push_count
                                        s.pending_violation_push_paddrs[_c] = (
                                            entry["split"]["frag0_paddr"]
                                        )
                                        s.pending_violation_push_sizes[_c] = (
                                            entry["split"]["frag0_size"]
                                        )
                                        s.pending_violation_push_idxs[_c] = idx
                                        s.pending_violation_push_seqnums[
                                            _c
                                        ] = entry["seqnum"]
                                        s.pending_violation_push_pcs[_c] = (
                                            entry["pc"]
                                        )
                                        s.pending_violation_push_tids[_c] = (
                                            entry["tid"]
                                        )
                                        # Design B: functional age key + the
                                        # assert-only canWB qualifier.
                                        s.pending_violation_push_sq_allocs[
                                            _c
                                        ] = entry["sq_alloc"]
                                        s.pending_violation_push_canwbs[
                                            _c
                                        ] = entry["canWB"]
                                        s.pending_violation_push_count = _c + 1
                                        _c = s.pending_violation_push_count
                                        s.pending_violation_push_paddrs[_c] = (
                                            entry["split"]["frag1_paddr"]
                                        )
                                        s.pending_violation_push_sizes[_c] = (
                                            entry["split"]["frag1_size"]
                                        )
                                        s.pending_violation_push_idxs[_c] = idx
                                        s.pending_violation_push_seqnums[
                                            _c
                                        ] = entry["seqnum"]
                                        s.pending_violation_push_pcs[_c] = (
                                            entry["pc"]
                                        )
                                        s.pending_violation_push_tids[_c] = (
                                            entry["tid"]
                                        )
                                        # Design B: functional age key + the
                                        # assert-only canWB qualifier.
                                        s.pending_violation_push_sq_allocs[
                                            _c
                                        ] = entry["sq_alloc"]
                                        s.pending_violation_push_canwbs[
                                            _c
                                        ] = entry["canWB"]
                                        s.pending_violation_push_count = _c + 1
                                    # Design B (§14): no clear to fire — the
                                    # LQ hold is now DERIVED from the SQ's
                                    # per-thread sq_oldest_unscanned, which
                                    # up_once_oldest_unscanned_push updates
                                    # once this eff_addr_valid commits.
                                    if entry["fsm"] == "idle":
                                        entry["fsm"] = "translated"
                                        if entry["ssid"] != 0:
                                            s.clear_lfst(entry["ssid"], idx)
                    else:
                        # Non-split store translation.
                        if is_frag1:
                            # A frag1 result on a non-split entry is a no-op
                            # (only split entries issue frag1 tags).
                            pass
                        elif fault.fault_code != 0:
                            # C5: Translation fault — complete the store, skip
                            # D-Cache writeback.  Set issued so the writeback
                            # engine skips this entry.  DECISION 1 F2: record
                            # the descriptor so the fault-carrying
                            # lsq_execute_resp fires (ROB trap).
                            entry["completed"] = True
                            entry["issued"] = True
                            entry["fsm"] = "complete"
                            entry["fault_info"] = fault
                        else:
                            entry["phys_addr"] = paddr
                            entry["eff_addr_valid"] = True
                            # Revision 7: violation scan fires at the TLB
                            # response (covers the ADR 0030 direct-EA SC, whose
                            # fsm goes idle→executed without 'translated').
                            # CBO stores skip the scan (ADR 0018) — except
                            # ZERO, which carries data (R3, 2026-11-01) and
                            # scans as an ordinary data store over the block
                            # it zeroes.
                            if not entry["cache_maintenance"] or (
                                entry["cbo_type"] == CboType.ZERO.value
                            ):
                                _c = s.pending_violation_push_count
                                if entry["cbo_type"] == CboType.ZERO.value:
                                    _zs = entry["phys_addr"] & ~(
                                        P.CacheBlkSize - 1
                                    )
                                    s.pending_violation_push_paddrs[_c] = _zs
                                    s.pending_violation_push_sizes[_c] = (
                                        P.CacheBlkSize
                                    )
                                else:
                                    s.pending_violation_push_paddrs[_c] = (
                                        entry["phys_addr"]
                                    )
                                    s.pending_violation_push_sizes[_c] = entry[
                                        "size"
                                    ]
                                s.pending_violation_push_idxs[_c] = idx
                                s.pending_violation_push_seqnums[_c] = entry[
                                    "seqnum"
                                ]
                                s.pending_violation_push_pcs[_c] = entry["pc"]
                                s.pending_violation_push_tids[_c] = entry[
                                    "tid"
                                ]
                                # Design B: functional age key + the
                                # assert-only canWB qualifier.
                                s.pending_violation_push_sq_allocs[_c] = entry[
                                    "sq_alloc"
                                ]
                                s.pending_violation_push_canwbs[_c] = entry[
                                    "canWB"
                                ]
                                s.pending_violation_push_count = _c + 1
                            # Design B (§14): no clear to fire — the LQ hold
                            # is derived from sq_oldest_unscanned, which
                            # up_once_oldest_unscanned_push updates once this
                            # eff_addr_valid commits.
                            if entry["fsm"] == "idle":
                                entry["fsm"] = "translated"
                                # ADR 0024 D5 REVERSAL: fire clear_lfst on the
                                # idle→translated transition (first translation
                                # only; re-translation keeps fsm='translated').
                                if entry["ssid"] != 0:
                                    s.clear_lfst(entry["ssid"], idx)
                        # C3: clear re-translation in-flight when DTLB completes
                        if entry["has_stale_translation"]:
                            entry["stale_retranslate_in_flight"] = False
            # Batch 5: the queue is cleared HERE (consumer side), not in
            # up_clear -- @update_ff runs before @update_once in a tick,
            # so an up_clear-side clear would drop requests appended
            # since the previous tick.  CL-4 rework: when the staging-full
            # backstop deferred a request, it and everything behind it
            # stay queued for the next cycle instead of being cleared.
            if _spa_deferred_from >= 0:
                s.pending_set_phys_addrs = s.pending_set_phys_addrs[
                    _spa_deferred_from:
                ]
            else:
                s.pending_set_phys_addrs = []

            # P1 class B: Process non_spec_release — CAM-search next_sq_A for
            # the matching entry and clear non_spec (SC: also
            # sc_released=True — sole setter, spec §1.13).
            # P2 (plan-set 2026-09-05): the match is keyed on the entry's
            # rob_idx (P1 identity key) instead of seqnum — equality on a
            # live entry is recycle-safe by the same argument as P1, plus
            # the valid-bit check. Runs BEFORE up_once_store_translated
            # (chain order) so the translated transition in the same cycle
            # sees the cleared flag.
            if s.pending_non_spec_release:
                target_rob_idx = s.pending_non_spec_release_rob_idx
                for sq_idx in range(s.cfg_sq_size):
                    sq_entry = s.next_sq_A[sq_idx]
                    if (
                        sq_entry["valid"]
                        and sq_entry["rob_idx"] == target_rob_idx
                    ):
                        sq_entry["non_spec"] = False
                        # rv64ua (D2/D5): SC eligibility bit sc_released=1 at the
                        # ROB-head release (spec §1.13 four-stage
                        # handshake; canWB is never set for an SC).
                        # The storesToWB increment is buffered per-tid and
                        # applied in up_clear (@update_ff).
                        if sq_entry["is_sc"]:
                            sq_entry["sc_released"] = True
                            s.pending_non_spec_release_wb_tid[
                                sq_entry["tid"]
                            ] = True
                            # Revision 6a-1 (2026-08-29, rv64ua lrsc): the
                            # release performs the SQ FSM transition for the
                            # SC so the EXISTING one-shot
                            # up_once_dependents_broadcast (fires only at
                            # fsm=='executed') fires for it. SCs on the ADR
                            # 0030 direct effective-address path never enter
                            # the translate FSM chain (they sit at
                            # fsm='idle'/'translated'), so without this the
                            # broadcast NEVER fires for an SC and younger
                            # StoreSet-dependent LRs dangle on a popped
                            # producer. Setting 'executed' directly (not the
                            # data_valid split) is safe: the SC's D-Cache
                            # write is gated by the walk's eff/data gate
                            # (Fix B), NOT by fsm; the W block fires the
                            # (can_commit-suppressed) bypass resp for it
                            # one-shot. Ordering: release (head) →
                            # transition+broadcast → canWB → write → ack
                            # (value + can_commit) → pop — bits are always
                            # consumed before the producer pops.
                            sq_entry["fsm"] = "executed"
                        break
                s.pending_non_spec_release = False
                s.pending_non_spec_release_rob_idx = 0

            # P1 class H: Process force_complete — set completed=True on the
            # squashed-store bypass path (Spec §3.11).
            if (
                s.pending_force_complete
                and not s.pending_force_complete_processed
            ):
                idx = s.pending_force_complete_idx
                if idx < s.cfg_sq_size and s.next_sq_A[idx]["valid"]:
                    s.next_sq_A[idx]["completed"] = True
                s.pending_force_complete_processed = True

            # Pair-atomicity of AMOs (2026-11-08, lrsc-deadlock fix; spec note
            # in SQStoreCL_SubBlock_Spec.md §3.12): apply pair_kill — a
            # squashed AMO is all-or-nothing.  amo_data_ready: the pair-kill
            # IS the RMW handshake resolution (set_amo_data will never fire
            # once the AMO RMW was skipped) — exactly-once with the
            # handshake, so the is_atomic writeback gate can never wait
            # forever.  execute_resp_notified: the store-executed
            # self-notification must never fire for a killed pair half (and
            # the one-shot flag closes the same-tick race with
            # up_once_waiting_data_to_executed's amo_data_ready gate).
            # is_squashed: the sticky no-memory-effect marker (never write
            # memory even if a stale path resurrects canWB).  completed:
            # released like the squashed-store bypass (P1 class H); the
            # authoritative storesToWB recompute in up_clear credits back
            # the count.
            for _pk in range(s.cfg_sq_size):
                if _pk >= s.pending_pair_kill_count:
                    break
                _pk_idx = s.pending_pair_kill_idx[_pk]
                if _pk_idx < s.cfg_sq_size:
                    _pk_e = s.next_sq_A[_pk_idx]
                    if _pk_e["valid"] and _pk_e["is_atomic"]:
                        _pk_e["amo_data_ready"] = True
                        _pk_e["execute_resp_notified"] = True
                        _pk_e["is_squashed"] = True
                        _pk_e["completed"] = True
            s.pending_pair_kill_count = 0

            # ADR 0041: Process disable_barrier — the aq load's EXECUTE event.
            # Clear the placeholder's barrier bit; that single bit flip both
            # un-bars FUTURE loads (the un-scanned scan skips a disabled
            # placeholder) and releases ALREADY-held younger loads (the same
            # scan stops reporting it, so sq_oldest_unscanned advances and the
            # next oldest_unscanned_update push releases them).  Design B §14:
            # there is NO clear broadcast left to fire — the hold is derived.
            # Entry-idempotent: a re-executed aq load re-fires harmlessly.
            # Note this releases only PLACEHOLDERS (is_fence_store entries):
            # an aq-AMO anchors on its REAL store half, whose hold is released
            # by the normal translate-time scan (eff_addr_valid), never here.
            # The FENCE placeholder's disable fires in the skip-writeback
            # path (its own commit event).
            if s.pending_disable_barrier:
                _db_idx = s.pending_disable_barrier_idx
                if _db_idx < s.cfg_sq_size and s.next_sq_A[_db_idx]["valid"]:
                    s.next_sq_A[_db_idx]["barrier"] = False
                s.pending_disable_barrier = False
                s.pending_disable_barrier_idx = 0

            # P1 class I: Process set_execute_fields — write ADDR execute-time
            # fields (vaddr + mem-IQ identity + split) on the SQ entry.
            for _c in range(s.cfg_sq_size):
                if _c >= s.pending_execute_fields_count:
                    break
                idx = s.pending_execute_fields_idx[_c]
                if idx < s.cfg_sq_size and s.next_sq_A[idx]["valid"]:
                    entry = s.next_sq_A[idx]
                    entry["vaddr"] = s.pending_execute_fields_vaddr[_c]
                    entry["cluster_id"] = s.pending_execute_fields_cluster_id[
                        _c
                    ]
                    entry["iq_local_id"] = (
                        s.pending_execute_fields_iq_local_id[_c]
                    )
                    if s.pending_execute_fields_split[_c] is not None:
                        entry["split"] = s.pending_execute_fields_split[_c]
                    else:
                        entry["split"] = None
            s.pending_execute_fields_count = 0

            # P1 class I: Process set_store_data — write DATA execute-time
            # fields (store_data + data_valid) on the SQ entry.
            for _c in range(s.cfg_sq_size):
                if _c >= s.pending_store_data_count:
                    break
                idx = s.pending_store_data_idx[_c]
                if idx < s.cfg_sq_size and s.next_sq_A[idx]["valid"]:
                    entry = s.next_sq_A[idx]
                    entry["store_data"] = s.pending_store_data_data[_c]
                    entry["data_valid"] = True
            s.pending_store_data_count = 0

        s.up_process_insert = up_process_insert

        @update_once
        def up_process_forward():
            # up_process_insert already seeded next_sq_A from next_sq_B;
            # forward reads next_sq_A but does NOT modify entry fields.
            # Process forward_query — scan SQ for matching store (PA-based)
            # Per-thread partition scan (Spec §2.1, §2.4)
            # ADR 0027: also handles waiting_data dynamic dependency registration.
            if s.pending_forward and not s.pending_forward_processed:
                tid = s.pending_forward_tid
                req_s = s.pending_forward_phys_addr
                req_e = s.pending_forward_phys_addr + s.pending_forward_size
                found_hit = False
                found_partial = False
                found_data = 0
                found_stalling_seq = 0  # C1: stalling store seqnum
                found_waiting_data = False  # ADR 0027
                waiting_sq_idx = 0
                lq_idx = s.pending_forward_tag  # caller's LQ index

                base = tid * s.cfg_sq_per_thread
                # M5 (mirrors _forward_method): OLDER stores are selected by
                # the MONOTONE ALLOC KEY (entry["sq_alloc"] < the load's
                # dispatch key, ADR 0042 age law), NOT by ring positions —
                # the ring window aliases at the full ring.  Youngest-first,
                # via a bounded rank selection (no dynamic allocation): rank
                # r picks the r-th largest sq_alloc below the snapshot.
                _prev_key = s.pending_forward_sq_snap
                for _rank in range(s.cfg_sq_per_thread):
                    _sel = -1
                    _sel_key = -1
                    for _si in range(s.cfg_sq_per_thread):
                        _c = s.next_sq_A[base + _si]
                        if (
                            _c["valid"]
                            and _prev_key > _c["sq_alloc"]
                            and _c["sq_alloc"] > _sel_key
                        ):
                            _sel_key = _c["sq_alloc"]
                            _sel = _si
                    if _sel < 0:
                        break
                    _prev_key = _sel_key
                    idx = base + _sel
                    entry = s.next_sq_A[idx]
                    if not entry["eff_addr_valid"]:
                        continue
                    # rv64ua: a FAILED SC (reservation lost) never wrote to
                    # memory — its SQ entry must NOT forward its (never-written)
                    # data to younger loads (lrsc test_3).  Mirrors
                    # _forward_method.
                    if entry.get("sc_failed"):
                        continue
                    # G2: split stores are non-forwardable (ADR 0021 C10)
                    if entry["split"] is not None:
                        continue
                    st_s = entry["phys_addr"]
                    st_e = entry["phys_addr"] + entry["size"]
                    # Check overlap
                    if req_s < st_e and req_e > st_s:
                        # ADR 0027: waiting_data store — register dependency
                        # C10: in-place mutation removed; LQ tracks via
                        # waiting_sq_idx (see forward_query comment above).
                        if entry["fsm"] == "waiting_data":
                            found_waiting_data = True
                            waiting_sq_idx = idx
                            break
                        # SC stores: no forward, stall + replay (vv-lrsc
                        # plan-set 2026-08-27).  Mirrors _forward_method —
                        # completed SC → break (fall through to D-Cache);
                        # in-flight SC → partial + stalling_seq (stall/replay).
                        if entry["is_sc"]:
                            if entry["completed"]:
                                break
                            if not found_partial:
                                found_stalling_seq = entry["seqnum"]
                            found_partial = True
                            continue
                        # Full coverage?
                        if req_s >= st_s and req_e <= st_e:
                            found_hit = True
                            # P6 (byte-select): same invariant as
                            # _forward_method — forward data right-aligned to
                            # the load's start address (Spec §3.3 line 622).
                            _fwd_offset = req_s - st_s
                            found_data = (
                                entry["store_data"] >> (_fwd_offset * 8)
                            ) & ((1 << (s.pending_forward_size * 8)) - 1)
                            break
                        else:
                            # C1: capture youngest partial stalling seqnum
                            if not found_partial:
                                found_stalling_seq = entry["seqnum"]
                            found_partial = True

                s.pending_forward_result_valid = True
                s.pending_forward_result_hit = found_hit
                s.pending_forward_result_data = found_data
                s.pending_forward_result_partial = found_partial
                s.pending_forward_result_stalling_seq = found_stalling_seq
                s.pending_forward_result_waiting_data = found_waiting_data
                s.pending_forward_result_waiting_sq_idx = waiting_sq_idx
                s.pending_forward_processed = True

        s.up_process_forward = up_process_forward

        # Layer 2-4: @update_once — store translated continuation (Spec §6.2, §3.4)
        # When fsm=='translated', resume Stage B (EA + canWB) / Stage C (violation scan)
        # CBOs are excluded from violation scan (ADR 0018).
        # C4: non_spec=True gates execution — do NOT transition fsm to 'executed'
        # until Commit sends nonSpecInstReady(seqnum) to clear the flag.
        # ADR 0027: violation scan runs at PA-available (translated), but the
        # FSM now transitions to 'waiting_data' (data NOT yet present) instead
        # of directly to 'executed'. If data is already valid (STD-before-STA),
        # transition directly to 'executed' in the same pass.
        # cl_check: allow=R15  Same-tick state_sq fsm visibility required so
        # up_once_dependents_broadcast/store_executed observe fsm='executed'.
        @update_once
        def up_once_store_translated():
            # Seed T from A (shallow alias).
            s.next_sq_T = list(s.next_sq_A)
            for idx in range(s.cfg_sq_size):
                if s.next_sq_T[idx]["fsm"] != "translated":
                    continue
                if not s.next_sq_T[idx]["valid"]:
                    continue
                entry = s.next_sq_T[idx]
                # Revision 7 (2026-08-31, plan-set vv-lrsc): the store-on-load
                # violation scan no longer runs here (the pending_violation_push_*
                # buffer is populated by up_process_insert at the TLB response —
                # eff_addr_valid set).  This block ONLY performs the fsm transitions
                # (translated → executed/waiting_data).  SCs on the ADR 0030
                # direct-EA path (idle→executed, never 'translated') are still
                # covered because their scan fires in up_process_insert.
                # C4 (lrsc FINAL mechanism): non_spec parks the store at
                # fsm='translated' until Commit's nonSpecInstReady clears the
                # flag — the fsm transition (ADR 0027 data_valid gate) is the
                # execution gate, NOT the violation scan (which now fires at the
                # TLB response in up_process_insert).
                if entry["non_spec"]:
                    continue
                # ADR 0027: data_valid gates the executed transition.
                # If STD already delivered data (STD-before-STA), go directly
                # to 'executed'; otherwise park in 'waiting_data' until STD.
                if os.environ.get("LRSC_DEBUG") and entry["is_sc"]:
                    print(
                        f"[LRSC_TTRANS] cyc={s._state_diag_cycle} "
                        f"sq_idx={idx} seq={entry['seqnum']} "
                        f"data_valid={entry['data_valid']} "
                        f"-> {'executed' if entry['data_valid'] else 'waiting_data'}",
                        flush=True,
                    )
                if entry["data_valid"]:
                    entry["fsm"] = "executed"
                else:
                    entry["fsm"] = "waiting_data"

        s.up_once_store_translated = up_once_store_translated

        # B3 fix Step 5 (Trap #17 Pattern 1, round 2): up_once_violation_push —
        # extracted from up_once_store_translated. Reads the pending_violation_push_*
        # buffer (populated by up_once_store_translated) and fires violation_check
        # CallerIfcCL calls to LQCoreCL. Mirrors LQ's up_once_violation_process
        # extraction (lq_core_cl.py:1347-1484).
        #
        # The cycle is cut because up_once_store_translated no longer directly
        # calls violation_check; the M<U on violation_check now propagates only
        # to up_once_violation_push, which is not in the
        # up_process_insert → up_once_store_translated chain.
        @update_once
        def up_once_violation_push():
            # CL-4 fix (2026-11-29): serialize the scans through
            # violation_push_fifo, issuing exactly ONE violation_check
            # per cycle from the FIFO head -- the rate LQCoreCL's single
            # pending slot can consume.  A payload staged this cycle with
            # an empty FIFO still issues this cycle, so the common
            # single-push path gains no latency.
            #
            # REWORK (2026-11-29, user ruling): the FIFO holds at most 2
            # payloads.  Transfer staged payloads only while the FIFO
            # has room; the rest STAY STAGED (the transfer stalls --
            # nothing is dropped) and are compacted to the head of the
            # staging arrays for later cycles.  Occupancy invariant:
            # the FIFO starts a cycle with at most 1 entry (transfer
            # caps it at 2 and the unconditional issue below removes 1
            # whenever it is non-empty), so at least one staged payload
            # transfers every cycle and the backlog drains at 1/cycle.
            # R_FV02/R23: loop bounds are compile-time constants (the
            # full fixed buffer size, cfg_sq_size * 2).
            _vp_staged = s.pending_violation_push_count
            _vp_moved = 0
            for i in range(s.cfg_sq_size * 2):
                if i >= _vp_staged or len(s.violation_push_fifo) >= 2:
                    break
                s.violation_push_fifo.append(
                    (
                        s.pending_violation_push_paddrs[i],
                        s.pending_violation_push_sizes[i],
                        s.pending_violation_push_idxs[i],
                        s.pending_violation_push_seqnums[i],
                        s.pending_violation_push_pcs[i],
                        s.pending_violation_push_tids[i],
                        # Design B (2026-09-26): the store's own monotone SQ
                        # allocation index (FUNCTIONAL age key) + its canWB
                        # flag (assert-only qualifier for the distance bound).
                        s.pending_violation_push_sq_allocs[i],
                        s.pending_violation_push_canwbs[i],
                    )
                )
                _vp_moved += 1
            if _vp_moved:
                # Compact the staging arrays: untransferred payloads
                # shift to the head, staging order preserved.
                _vp_arrays = (
                    s.pending_violation_push_paddrs,
                    s.pending_violation_push_sizes,
                    s.pending_violation_push_idxs,
                    s.pending_violation_push_seqnums,
                    s.pending_violation_push_pcs,
                    s.pending_violation_push_tids,
                    s.pending_violation_push_sq_allocs,
                    s.pending_violation_push_canwbs,
                )
                for i in range(s.cfg_sq_size * 2):
                    if i + _vp_moved >= _vp_staged:
                        break
                    for _arr in _vp_arrays:
                        _arr[i] = _arr[i + _vp_moved]
                s.pending_violation_push_count = _vp_staged - _vp_moved
            if s.violation_push_fifo:
                (
                    _vp_paddr,
                    _vp_size,
                    _vp_idx,
                    _vp_seqnum,
                    _vp_pc,
                    _vp_tid,
                    _vp_sq_alloc,
                    _vp_canwb,
                ) = s.violation_push_fifo.pop(0)
                s.violation_check(
                    _vp_paddr,
                    _vp_size,
                    _vp_idx,
                    _vp_seqnum,
                    _vp_pc,
                    _vp_tid,
                    store_sq_alloc=_vp_sq_alloc,
                    store_canwb=_vp_canwb,
                )

        s.up_once_violation_push = up_once_violation_push

        # Design B (2026-09-26, plan-set §14): up_once_oldest_unscanned_push —
        # derive the LQ's commit hold from ONE per-thread SQ-side value.
        #
        # sq_oldest_unscanned[tid] = the allocation index of the OLDEST live
        # store of `tid` that is still UN-SCANNED, or -1 when none is.  A
        # store is "scanned" once its translate-time violation scan has run —
        # the existing SQ entry state `eff_addr_valid`.  ADR 0041 barrier
        # placeholders: one that is still ACTIVE (barrier=True) never
        # translates, so it counts as un-scanned (its unconditional ld->ld
        # edge holds younger loads); a DISABLED one (barrier=False, awaiting
        # its pop) is TRANSPARENT and is skipped — exactly the rule the
        # retired dispatch-time hold walk applied in LSQParentCL.
        #
        # HW shape: a small priority-encoder-like min-selection over the live
        # SQ window (implemented here as a scan, as agreed for the model) plus
        # a 6-bit change-detect register.  It is pushed to LQCoreCL only when
        # the value changes, mirroring the retired clear_youngest_pointer
        # broadcast (chosen over a CalleeIfcCL query: the LQ pop gate then
        # needs no new combinational cross-block path, and a registered
        # 6-bit replica per thread is cheaper than a combinational priority
        # encoder fanned out to the LQ's commit logic).
        #
        # Reads COMMITTED state_sq on purpose: the LQ's copy can then never be
        # fresher than the scan state it describes, so a load is never
        # released before its scanning store's scan ran (at worst it is held
        # one cycle longer).
        @update_once
        def up_once_oldest_unscanned_push():
            for tid in range(s.cfg_max_threads):
                oldest = -1
                base = tid * s.cfg_sq_per_thread
                for local in range(s.cfg_sq_per_thread):
                    entry = s.state_sq[base + local]
                    if not entry["valid"] or entry["tid"] != tid:
                        continue
                    if entry["eff_addr_valid"]:
                        continue
                    if entry["is_fence_store"] and not entry["barrier"]:
                        # ADR 0041: disabled placeholder is transparent.
                        continue
                    alloc = entry.get("sq_alloc", -1)
                    if alloc < 0:
                        continue
                    if oldest < 0 or alloc < oldest:
                        oldest = alloc
                # CL-4 fix (2026-11-29): a store whose violation scan
                # has not issued yet is UN-SCANNED even though its
                # eff_addr_valid has already committed -- with serialized
                # pushes the scan no longer issues in the
                # translation-landing cycle, and this watermark is what
                # holds younger loads (and keeps them scan candidates)
                # until it does.  Fold the oldest un-issued allocation
                # for this thread into the watermark, from BOTH places a
                # payload can wait: the violation_push_fifo and the
                # retained staging buffer.  A staged payload's store HAS
                # eff_addr_valid set (its landing applied on time; only
                # the FIFO transfer stalled), so the entry scan above
                # skips it and this fold-in is load-bearing.  (The one
                # case NOT covered here -- a landing deferred by the
                # staging-full backstop -- needs no fold-in: that store
                # still has eff_addr_valid == 0 and is counted by the
                # entry scan.)  Sound under either block order: every
                # un-issued payload sits in exactly one of the two
                # structures at any block boundary, and a payload staged
                # this very cycle is also counted by the entry scan
                # (its eff_addr_valid commits at end of cycle), so the
                # fold-in can only over-hold, never release early.
                for _q in s.violation_push_fifo:
                    if _q[5] != tid:
                        continue
                    if oldest < 0 or _q[6] < oldest:
                        oldest = _q[6]
                for _i in range(s.cfg_sq_size * 2):
                    if _i >= s.pending_violation_push_count:
                        break
                    if s.pending_violation_push_tids[_i] != tid:
                        continue
                    _a = s.pending_violation_push_sq_allocs[_i]
                    if oldest < 0 or _a < oldest:
                        oldest = _a
                if oldest != s.state_sq_oldest_unscanned_sent[tid]:
                    # Stage the new change-detect value (committed in
                    # up_clear) and tell the LQ.  The LQ applies it one cycle
                    # later; a stale value can only over-hold, never
                    # under-hold.
                    s.pending_sq_oldest_unscanned_sent[tid] = oldest
                    s.oldest_unscanned_update(tid, oldest)

        s.up_once_oldest_unscanned_push = up_once_oldest_unscanned_push

        # ADR 0027: up_once_waiting_data_to_executed — transitions SQ entries
        # from fsm='waiting_data' to fsm='executed' when STD data has arrived
        # (data_valid=True). This handles the normal case where STD arrives
        # after STA (DTLB). Must run BEFORE up_once_dependents_broadcast and
        # up_once_store_executed (which check fsm=='executed') so the
        # broadcast/firing happens in the SAME cycle the data arrives.
        # cl_check: allow=R15  Same-tick state_sq fsm visibility required
        # so broadcast/store_executed blocks observe fsm='executed'.
        @update_once
        def up_once_waiting_data_to_executed():
            # Seed W from T (shallow alias).
            s.next_sq_W = list(s.next_sq_T)
            for idx in range(s.cfg_sq_size):
                entry = s.next_sq_W[idx]
                # Valid guard: squash sets valid=False but does NOT reset fsm.
                # If data_valid is later set to True by the parent's STD path
                # (line ~1199 in lsq_parent_cl.py) on an already-squashed entry,
                # without this guard the fsm would transition to 'executed' on
                # a dead entry, causing downstream side effects
                # (store_executed, dependents_broadcast) on a squashed store.
                if (
                    entry["valid"]
                    and entry["fsm"] == "waiting_data"
                    and entry["data_valid"]
                ):
                    entry["fsm"] = "executed"

            # P1 class M: Store execution completion notification (Spec §3.4,
            # §3.5) — moved here from lsq_parent_cl.up_once_store_execute_resp.
            # When a normal (non-squashed) store reaches fsm='executed' (STA +
            # STD + DTLB all complete), fire lsq_execute_resp to WriteBack so
            # the ROB marks the store completed + can_commit.  The one-shot
            # execute_resp_notified gate prevents duplicate notifications.
            # Runs AFTER up_once_store_translated (chain T → W), so it sees
            # both the translated→executed and waiting_data→executed
            # transitions from this same cycle.
            for idx in range(s.cfg_sq_size):
                entry = s.next_sq_W[idx]
                if (
                    entry["valid"]
                    and entry["fsm"] == "executed"
                    # The bypass's own precondition (comment above): "STA +
                    # STD + DTLB all complete".  The SC's ROB-head
                    # non_spec_release (Rev 6a-1) forces fsm='executed' while
                    # its translation may still be in flight (or already
                    # faulted) — without this gate the bypass consumes the
                    # execute_resp one-shot BEFORE the translation fault
                    # arrives and the DECISION 1 F2 fault path below is
                    # starved ("the store page fault was SILENTLY DROPPED"),
                    # wedging the faulted SC at the ROB head (C3 targeted
                    # case (c): SC on an unmapped page must trap 15).
                    and entry["eff_addr_valid"]
                    and not entry["execute_resp_notified"]
                    # Pair-atomicity of AMOs (2026-11-08, lrsc-deadlock fix;
                    # spec note in SQStoreCL_SubBlock_Spec.md §3.12): an
                    # is_atomic SQ half MUST NOT self-report "store executed"
                    # before the RMW handshake (set_amo_data -> amo_data_ready)
                    # has landed — an AMO never self-reports executed
                    # prematurely, and its shared ROB entry must not retire on
                    # such a notification (the early retire commit-pops the
                    # still-in-flight LQ half and strands the writeback engine
                    # on the is_atomic amo_data_ready gate).
                    and (not entry["is_atomic"] or entry["amo_data_ready"])
                    # DECISION 1 F2 (store translation-fault surfacing): a
                    # FAULTED store never self-reports "executed" — the fault
                    # must ride the create_store_fault path below (which is
                    # one-shot on execute_resp_notified).  The SC's ROB-head
                    # non_spec_release (Rev 6a-1) forces fsm='executed' even
                    # for a faulted entry, which would otherwise consume the
                    # one-shot here and SILENTLY DROP the store page fault
                    # (C3 targeted case (c): SC on an unmapped page must trap
                    # 15 — Spike's check_load_reservation translates STORE
                    # before the reservation test).
                    and not (
                        entry.get("fault_info") is not None
                        and entry["fault_info"].fault_code != 0
                    )
                ):
                    if os.environ.get("LRSC_DEBUG") and entry["is_sc"]:
                        print(
                            f"[LRSC_WRESP] cyc={s._state_diag_cycle} "
                            f"sq_idx={idx} seq={entry['seqnum']} "
                            f"fsm={entry['fsm']}",
                            flush=True,
                        )
                    # Revision 6a-2 (2026-08-29, rv64ua lrsc): stamp is_sc on
                    # the bypass bundle so WriteBack can key its can_commit
                    # skip on it — this executed-time store bypass IS an SC's
                    # FU-result path (dest_count=0) and must set NO
                    # can_commit. The SC's ROB completion comes from its SQ
                    # writeback ack (the dest-writing load vehicle).
                    _byp = LSQExecuteRespBundle.create_store_bypass(
                        entry["seqnum"],
                        entry["tid"],
                        squashed=False,
                        rob_idx=entry["rob_idx"],
                        alloc_no=entry.get("alloc_no", 0),
                    )
                    _byp.is_sc = entry["is_sc"]
                    s.lsq_execute_resp(_byp)
                    entry["execute_resp_notified"] = True

            # DECISION 1 F2 (2026-08-13): fire a fault-carrying
            # lsq_execute_resp for a store with a translation fault.  The
            # faulted store is marked issued (fsm='complete') so the
            # normal executed path above never fires; without this the store
            # page fault was SILENTLY DROPPED and the ROB never trapped.
            # Mirrors the LQ fault_complete path (is_async=False).
            for idx in range(s.cfg_sq_size):
                entry = s.next_sq_W[idx]
                fi = entry.get("fault_info")
                if (
                    entry["valid"]
                    and fi is not None
                    and fi.fault_code != 0
                    and not entry["execute_resp_notified"]
                ):
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_store_fault(
                            entry["seqnum"],
                            entry["tid"],
                            fi,
                            rob_idx=entry["rob_idx"],
                            alloc_no=entry.get("alloc_no", 0),
                        )
                    )
                    entry["execute_resp_notified"] = True

        s.up_once_waiting_data_to_executed = up_once_waiting_data_to_executed

        # ADR 0024 D3 (C3) + C10 + C1 (Cycle C fix): up_once_dependents_broadcast
        # — broadcast the SQ entry's dependents bit vector to LQCoreCL when the
        # store reaches fsm='executed' (data + PA valid). One-shot per entry
        # (gated by dependents_broadcast flag).
        #
        # C10 fix: Removed the `any(entry["dependents"])` guard. Dynamic
        # dependencies discovered by forward_query at execute time are tracked
        # on the LQ entry (waiting_sq_idx), NOT in the SQ dependents bitvector
        # (which is only populated by StoreSet prediction at dispatch). Without
        # this fix, dynamically-discovered dependencies would never be
        # un-stalled because the broadcast never fires for entries with empty
        # bitvectors. LQCoreCL.up_once_dependents_unstall matches on
        # waiting_sq_idx == sq_idx for dynamic dependencies.
        #
        # C1 fix (user-guided, bounded scan): The full SQ is scanned each cycle,
        # but the number of broadcasts issued per cycle is limited to
        # cfg_DependentBroadcastWidth (independent parameter — DECOUPLED
        # from LoadPorts, Batch 8). A round-robin cursor
        # (state_dependents_scan_cursor) tracks the start position; after
        # issuing cfg_DependentBroadcastWidth broadcasts, the scan stops and
        # the cursor advances. This matches hardware CAM port count: a real SQ
        # cannot broadcast to all entries simultaneously. The cursor persists
        # across cycles so a large batch of executed entries drains over
        # multiple ticks.
        #
        # The 2-cycle grace window (executed_seen_2 in up_clear) gives the
        # parent time to set dependents bits after set_phys_addr before SQ
        # gives up and sets the flag without firing (no spurious wakeups).
        # Must run AFTER up_once_store_translated (which sets fsm='executed').
        # cl_check: allow=R15  Same-tick state_sq visibility (dependents_broadcast
        # one-shot flag) required to prevent duplicate broadcasts.
        @update_once
        def up_once_dependents_broadcast():
            # Seed dep from W (shallow alias).
            s.next_sq_dep = list(s.next_sq_W)
            # Refresh cursor from committed state (advanced in @update_ff
            # last cycle). next_* is the working copy this block advances.
            s.next_dependents_scan_cursor = s.state_dependents_scan_cursor
            broadcasts_this_cycle = 0
            start = s.state_dependents_scan_cursor
            for offset in range(s.cfg_sq_size):
                idx = (start + offset) % s.cfg_sq_size
                if broadcasts_this_cycle >= s.cfg_DependentBroadcastWidth:
                    # Hit the per-cycle broadcast limit — save cursor so
                    # next cycle resumes from where we stopped.
                    s.next_dependents_scan_cursor = idx
                    break
                entry = s.next_sq_dep[idx]
                # Valid guard: defense-in-depth against squashed entries
                # that may have fsm='executed' from a pre-squash transition.
                # C10: no `any(entry["dependents"])` check — broadcast fires
                # for all executed entries so dynamic dependencies (tracked
                # on LQ via waiting_sq_idx) get un-stalled.
                # M1 (2026-08-31 plan-set storeset-squash-reduction): release
                # dependents only when the producer store has BOTH a valid PA
                # (eff_addr_valid) AND data (data_valid).  The old gate fired at
                # fsm='executed' alone, which for SC/AMO is set by
                # non_spec_release at the ROB head BEFORE the PA is valid
                # (STD-before-STA); a released load's forward_query rescan then
                # SKIPS the PA-less producer (line ~810) and reads a stale value
                # from D-Cache (memory-ordering violation).  This restores
                # SQStoreCL spec §3.8's broadcast condition for ALL stores.
                # The scan-limit/cursor (cfg_DependentBroadcastWidth per
                # cycle, round-robin)
                # still guarantees every entry is eventually visited while it
                # remains eligible; a store leaving 'executed' in the same cycle
                # it becomes eligible is covered because this block runs BEFORE
                # up_once_writeback_stores (constraint below).
                if (
                    entry["valid"]
                    and entry["fsm"] == "executed"
                    and not entry["dependents_broadcast"]
                    and entry["eff_addr_valid"]
                    and entry["data_valid"]
                ):
                    if os.environ.get("LRSC_DEBUG"):
                        # R_FV04 (fv-strict): indexed loop + count replaces the
                        # ListComp.  Bound is the fixed dependents width
                        # (cfg_lq_size), ascending bit index — same order the
                        # comprehension produced.
                        _bit_buf = _DIAG_BCAST_BITS
                        _bit_n = 0
                        for _b in range(s.cfg_lq_size):
                            if entry["dependents"][_b]:
                                _bit_buf[_bit_n] = _b
                                _bit_n += 1
                        _bits_str = ""
                        for _b in range(s.cfg_lq_size):
                            if _b >= _bit_n:
                                break
                            if _bits_str:
                                _bits_str += ","
                            _bits_str += str(_bit_buf[_b])
                        print(
                            f"[LRSC_BCAST] cyc={s._state_diag_cycle} "
                            f"sq_idx={idx} seq={entry['seqnum']} "
                            f"bits={_bits_str or 'NONE'}",
                            flush=True,
                        )
                    s.dependents_broadcast(idx, entry["dependents"])
                    entry["dependents_broadcast"] = True
                    broadcasts_this_cycle += 1
            else:
                # Full scan completed (no early break) — reset cursor to 0
                # so next cycle starts from the beginning.
                s.next_dependents_scan_cursor = 0

        s.up_once_dependents_broadcast = up_once_dependents_broadcast

        # ADR 0024 D5 REVERSAL (2026-08-05): up_once_store_executed REMOVED.
        # LFST is now populated at dispatch (parent fires populate_lfst) and
        # cleared at translation (SQStoreCL fires clear_lfst at fsm='translated'
        # in up_process).  The store_executed → issue_store firing at
        # fsm='executed' is gone.  up_once_writeback_stores now seeds directly
        # from next_sq_dep (the dependents_broadcast writer's tail).

        # Layer 4: @update_once — autonomous writeback engine (Spec §3.5)
        # Scans per-thread SQ in program order starting at storeWBIt; when an
        # entry with eligibility (canWB or sc_released) and !issued is found
        # storesInFlight counter is below DcacheWritePorts, issues
        # dcache_store_pa_req and stages next_storesInFlight[tid] += 1.
        # TSO serialization (Batch 7, G10-3 revision): per-thread counter ≤
        # DcacheWritePorts AND ≤ DcacheWritePorts packets issued globally
        # per cycle (W-wide cap).  With W>1 the engine issues up to W
        # packets per cycle: after an issue it retries the SAME thread in
        # program order, so one thread alone can occupy all W ports, and
        # several threads share the W ports within the cycle.  Bypasses
        # (fence/prefetch/zero-size/SC-fail) issue no packet and occupy
        # no counter slot.
        # cl_check: allow=R15  Same-tick state_sq visibility (canWB/completed)
        # required for writeback pipeline progression within the same cycle.
        @update_once
        def up_once_writeback_stores():
            # Seed WB from dep (shallow alias).  ADR 0024 D5 REVERSAL: was
            # list(s.next_sq_E); up_once_store_executed (which seeded E) is
            # removed, so WB now seeds directly from the dependents_broadcast
            # writer's tail (next_sq_dep).
            s.next_sq_WB = list(s.next_sq_dep)
            # Refresh next_* from state_* (state_* was committed in @update_ff
            # this cycle).  writeback_stores modifies next_* only when it
            # fires or advances WBIt; @update_ff commits next_* next cycle.
            for tid in range(s.cfg_max_threads):
                s.next_storesInFlight[tid] = s.state_storesInFlight[tid]
                s.next_storeWBIt[tid] = s.state_storeWBIt[tid]
                s.next_storesToWB[tid] = s.state_storesToWB[tid]
            # Batch 7 (Spec §3.5): TSO global per-cycle issue cap — at most
            # DcacheWritePorts store packets issued across ALL threads.
            # G10-3 (2026-09-30): W>1 no longer serializes to ONE packet
            # per cycle.  After an ISSUE the engine retries the SAME
            # thread (program order via the advancing storeWBIt) until
            # the W-wide cap, the per-thread in-flight cap, or a
            # non-issuable head stops it -- a single thread can occupy
            # ALL write ports (architect verdict G10-3).  Skip/retry
            # paths still advance to the NEXT thread (one skip-step per
            # thread per cycle, semantics unchanged).  All running
            # counters chain from next_* (seeded from state_* above) so
            # same-cycle multi-issue accounts correctly.
            _global_issued = 0
            tid = 0
            while tid < s.cfg_max_threads:
                if _global_issued >= s.cfg_DcacheWritePorts:
                    break  # W-wide issue cap reached this cycle
                if s.next_storesToWB[tid] == 0:
                    tid += 1
                    continue
                if s.next_storesInFlight[tid] >= s.cfg_DcacheWritePorts:
                    # Per-thread in-flight counter full (TSO): this thread
                    # waits for an ack; OTHER threads may still issue.
                    tid += 1
                    continue
                base = tid * s.cfg_sq_per_thread
                local_wb_it = s.next_storeWBIt[tid]
                local_tail = s.state_store_tail[tid]
                # BUGFIX (ring-wrap): when head == tail and count > 0 (ring
                # wrapped), the entry at WBIt (= tail = head) IS valid. Only
                # skip if the ring is truly empty (count == 0).
                if local_wb_it == local_tail and s.state_store_count[tid] == 0:
                    tid += 1
                    continue  # no entries to write back
                idx = base + local_wb_it
                entry = s.next_sq_WB[idx]
                # Skip invalid or already-issued entries (e.g., issued
                # via direct store_writeback path).  Advance WBIt without
                # firing a D-Cache write.  Only decrement storesToWB if the
                # entry had canWB=True (otherwise storesToWB was never
                # incremented for this entry — e.g., a squashed entry that
                # was invalidated before commit_stores ran).
                # IALIAS (plan-set 2026-08-13): also skip any entry marked
                # squashed — a store may write memory only if its ROB entry
                # committed AND was not squashed (defense-in-depth behind the
                # valid=False invalidation; the sticky marker survives even if
                # a stale path re-raises canWB on a reused slot).
                if (
                    not entry["valid"]
                    or entry["issued"]
                    or entry.get("is_squashed")
                ):
                    s.next_storeWBIt[tid] = (
                        local_wb_it + 1
                    ) % s.cfg_sq_per_thread
                    if entry["canWB"]:
                        s.next_storesToWB[tid] = max(
                            0, s.next_storesToWB[tid] - 1
                        )
                    else:
                        # Entry was invalidated (squash or batch-pop) without
                        # canWB.  Decrement storesToWB anyway because the entry
                        # is no longer waiting for writeback.  This prevents
                        # stale storesToWB counts that deadlock the pipeline
                        # (iew_has_stores stuck True -> fence.i blocked).
                        # G10-3: chained from next_ (running value) so a
                        # same-cycle earlier issue's decrement survives.
                        s.next_storesToWB[tid] = max(
                            0, s.next_storesToWB[tid] - 1
                        )
                    tid += 1
                    continue
                if not (entry["canWB"] or entry["sc_released"]):
                    # No write-engine eligibility at WBIt: advance past it so it doesn't
                    # block writeback of other issued stores.  This can happen
                    # after a SquashAfterPending: old issued stores are popped,
                    # new not-yet-issued stores are inserted at the same indices, and
                    # WBIt lands on a new store with canWB=False.  Without this
                    # skip, the engine deadlocks: no eligibility -> can't process ->
                    # storesToWB stays >0 -> iew_has_stores -> fence.i blocked.
                    s.next_storeWBIt[tid] = (
                        local_wb_it + 1
                    ) % s.cfg_sq_per_thread
                    tid += 1
                    continue  # skip, don't decrement storesToWB
                # ADR 0029: FENCE store entries skip D-Cache writeback (no
                # data/PA).  Advance WBIt + dec storesToWB without firing a
                # D-Cache write.  No storesInFlight (no D-Cache access to wait).
                # ADR 0041: this is the PLACEHOLDER's commit event (FENCE
                # anchors; canWB was set by commit_stores at the fence's ROB
                # commit).  The disable fires HERE — clear the barrier bit,
                # which makes the placeholder TRANSPARENT to the SQ's derived
                # sq_oldest_unscanned and thereby releases younger loads held
                # on it (Design B §14; the Revision-6b clear_youngest_pointer
                # channel is retired).  The entry never sees a D-Cache ack, so
                # the store-complete batch-pop would never fire — buffer a
                # per-tid fence-pop request for up_clear to free the slot
                # (commit "like any SQ entry").  The fence.i / iew_has_stores
                # / storesToWB accounting above is preserved unchanged.
                if entry["is_fence_store"]:
                    entry["issued"] = True
                    entry["completed"] = True
                    entry["fsm"] = "issued"
                    if entry.get("barrier", False):
                        entry["barrier"] = False
                    s.pending_fence_pop_tid[tid] = True
                    s.next_storeWBIt[tid] = (
                        local_wb_it + 1
                    ) % s.cfg_sq_per_thread
                    s.next_storesToWB[tid] = s.next_storesToWB[tid] - 1
                    tid += 1
                    continue  # no storesInFlight — keep scanning threads
                # rv64ua (D4/D5): AMO SQ writeback waits for the RMW new value
                # (set by set_amo_data at the paired LQ completion). Defensive —
                # canWB(commit) already guarantees LQ completion, but gate
                # explicitly so a schedule reordering can never write rs2.
                if entry["is_atomic"] and not entry["amo_data_ready"]:
                    tid += 1
                    continue  # retry next cycle
                # Fix B (rv64ua lrsc): gate the SC reservation check on execution.
                # sc_released is set at non-spec release (lsq_parent_cl.py:1172) BEFORE the
                # SC's STA/DTLB/set_phys_addr complete; checking with phys_addr=0
                # spuriously FAILs the cache-line match. Mirror the AMO amo_data_ready
                # gate above: wait until EA+PA (eff_addr_valid) and store data (data_valid)
                # are ready, then re-check next cycle.
                if entry["is_sc"] and not (
                    entry["eff_addr_valid"] and entry["data_valid"]
                ):
                    # ANALYZER-DIAG (env-gated): SC at WB head waiting for
                    # EA/data after release — throttled print.
                    if os.environ.get("LRSC_DEBUG"):
                        _hseq2 = entry["seqnum"]
                        if s._next_diag_wb_wait_seq != _hseq2:
                            s._next_diag_wb_wait_seq = _hseq2
                            s._next_diag_wb_wait_n = 0
                        else:
                            s._next_diag_wb_wait_n = (
                                s._next_diag_wb_wait_n + 1
                            )
                        if s._next_diag_wb_wait_n % 500 == 0:
                            print(
                                f"[LRSC_WBWAIT] cyc={s._state_diag_cycle} "
                                f"sq_idx={idx} seq={_hseq2} pc=0x{entry['pc']:x} "
                                f"wb_it={local_wb_it} wait_n={s._next_diag_wb_wait_n} "
                                f"eff={entry['eff_addr_valid']} "
                                f"data_valid={entry['data_valid']} "
                                f"fsm={entry['fsm']} canWB={entry['canWB']}",
                                flush=True,
                            )
                    tid += 1
                    continue  # do not advance WBIt — retry next cycle
                # SC reservation check (Spec §3.9) — per-thread.
                # rv64ua: the reservation only counts if (1) valid, (2) its
                # reservation granule matches the SC's address, and (3) set by an LR that
                # is program-order-OLDER than the SC (state_reservation_pc < SC
                # pc).  A younger speculatively-executed LR (e.g. a later loop
                # iteration) must NOT grant the reservation to an older
                # re-executed SC (WAR hazard — lrsc test_2).
                if os.environ.get("LRSC_DEBUG"):
                    print(
                        f"[LRSC_SC] cyc={s._state_diag_cycle} "
                        f"sq_idx={idx} seq={entry['seqnum']} pc=0x{entry['pc']:x} "
                        f"is_sc={entry['is_sc']} eff_valid={entry['eff_addr_valid']} "
                        f"data_valid={entry['data_valid']} phys=0x{entry['phys_addr']:x} "
                        f"rsv_valid={s.state_reservation_valid[tid]} "
                        f"rsv_addr=0x{s.state_reservation_addr[tid]:x} "
                        f"rsv_pc=0x{s.state_reservation_pc[tid]:x} "
                        f"store_head=0x{s.state_store_head[tid]:x} wb_it=0x{local_wb_it:x} "
                        f"sc_failed={entry.get('sc_failed')} completed={entry.get('completed')} "
                        f"store_data=0x{entry.get('store_data'):x}",
                        flush=True,
                    )
                if entry["is_sc"] and not (
                    s.state_reservation_valid[tid]
                    and (
                        s.state_reservation_addr[tid]
                        & s.cfg_lrsc_reservation_mask
                        == entry["phys_addr"] & s.cfg_lrsc_reservation_mask
                    )
                    and s.state_reservation_pc[tid] < entry["pc"]
                ):
                    # SC failure: fast-complete, no D-Cache write
                    # rv64ua: write result 1 to dest + wake IQ + scoreboard.
                    # sc_failed marks the entry so younger loads never forward
                    # its (never-written) data. Clear the reservation ONLY if it
                    # belongs to an OLDER LR — a younger LR's reservation (the
                    # pc check above failed) must survive (WAR hazard: the loop
                    # LR's reservation would otherwise be wiped by an older SC).
                    entry["sc_failed"] = True
                    if (
                        s.state_reservation_valid[tid]
                        and s.state_reservation_pc[tid] < entry["pc"]
                    ):
                        _clear_reservation(entry["phys_addr"], tid)
                    # SC failure: fast-complete, no D-Cache write
                    # rv64ua: write result 1 to dest + wake IQ + scoreboard
                    # (SC write dependency — the dest 0/1 completes here).
                    # CL-3 fix (2026-11-28): the resp + fu_real_complete
                    # fire regardless of dest_valid. This resp is the
                    # failed SC's ROB-completion carrier, and a failed SC
                    # issues no store, so no other vehicle ever marks its
                    # ROB entry executed — the ACT4 x0-poison gate that
                    # fired this resp only for a dest-ful SC wedged a
                    # dest-less failed SC's ROB entry at the head
                    # forever. The x0-poison rule itself is preserved by
                    # the resp: it carries dest_valid, WriteBack derives
                    # dest_count=0 from dest_valid=False (no rf_write to
                    # the don't-care phys field), and sb_setReg stays
                    # gated on a real dest below.
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_load(
                            entry["seqnum"],
                            tid,
                            1,
                            entry["dest_phys_reg"],
                            is_sc=True,
                            rob_idx=entry["rob_idx"],
                            alloc_no=entry.get("alloc_no", 0),
                            dest_valid=entry["dest_valid"],
                        )
                    )
                    s.fu_real_complete(
                        entry["cluster_id"], entry["iq_local_id"]
                    )
                    if entry["dest_valid"]:
                        s.sb_setReg(entry["dest_phys_reg"])
                    entry["completed"] = True
                    # P3 round-5 (G2a): SC-fail releases the mem-IQ slot —
                    # mark wb_done so the SQ squash walk skips this entry.
                    entry["wb_done"] = True
                    entry["issued"] = True
                    entry["fsm"] = "issued"
                    # Fix A (rv64ua lrsc): a FAILed SC issues no D-Cache store, so
                    # store_complete never fires and the SQ head would wedge. Trigger the
                    # existing store-complete batch-pop (up_clear) so the completed FAILed
                    # SC is retired exactly like a popped entry. Do NOT clear
                    # storesInFlight (no store was issued) — that is a separate pending flag
                    # not set here.
                    # vv-lrsc (plan-set 2026-08-27): fire store_complete_notify for the
                    # FAILed SC's seqnum so a load stalled on stalling_store_seq == this
                    # SC's seqnum (the forwarding CAM now stalls on in-flight is_sc
                    # entries — SC CAM exclusion) is un-stalled via
                    # up_once_store_complete_notify and re-queries — now skipping the
                    # sc_failed/popped entry (defense-in-depth) and reading D-Cache
                    # (which holds the old value on SC failure).  This is a DELIBERATE
                    # change to the Fix A wakeup contract (plan-set grill approved):
                    # store_complete_notify now fires on SC failure too, not only on
                    # D-Cache store-complete acks.
                    s.pending_store_complete = True
                    s.pending_store_complete_tid = tid
                    s.pending_store_complete_notify = True
                    s.pending_store_complete_notify_seqnum = entry["seqnum"]
                    s.next_storeWBIt[tid] = (
                        local_wb_it + 1
                    ) % s.cfg_sq_per_thread
                    s.next_storesToWB[tid] = s.next_storesToWB[tid] - 1
                    tid += 1
                    continue  # no storesInFlight — keep scanning threads
                # Release/SC SQ-head ordering (Spec §1.4, §3.5) — must be at
                # SQ head before firing.  state_store_head is advanced by
                # retire_store (Commit).  Normal stores bypass this check.
                if (
                    entry["is_sc"] or entry["is_release"]
                ) and local_wb_it != s.state_store_head[tid]:
                    tid += 1
                    continue  # release/SC must wait until at SQ head
                # M4 (ADR 0024, Spec §3.5, §3.10): Data-prefetch store — skip
                # D-Cache send, just advance storeWBIt + dec storesToWB.  The
                # store is a prefetch hint, not a real write.  No storesInFlight
                # is set (no D-Cache access to wait for).  Uses `continue` to
                # keep scanning other threads (does not consume TSO slot).
                if entry["is_data_prefetch"]:
                    entry["issued"] = True
                    entry["fsm"] = "issued"
                    s.next_storeWBIt[tid] = (
                        local_wb_it + 1
                    ) % s.cfg_sq_per_thread
                    s.next_storesToWB[tid] = s.next_storesToWB[tid] - 1
                    tid += 1
                    continue  # no storesInFlight — keep scanning threads
                # M4 (Spec §3.5): Zero-size store — complete immediately, no
                # D-Cache send (no bytes to write).  Sets completed=True so
                # up_ff_store_complete can batch-pop it (no D-Cache ack is
                # coming).  No storesInFlight (no D-Cache access to wait for).
                if entry["size"] == 0:
                    entry["issued"] = True
                    entry["completed"] = True
                    entry["fsm"] = "issued"
                    s.next_storeWBIt[tid] = (
                        local_wb_it + 1
                    ) % s.cfg_sq_per_thread
                    s.next_storesToWB[tid] = s.next_storesToWB[tid] - 1
                    tid += 1
                    continue  # no storesInFlight — keep scanning threads
                # G8 (ADR 0023): Split-store writeback — issue TWO
                # dcache_store_pa_req calls (one per fragment) with the
                # bit-field fragment tags (ADR 0022).  Both fragments fire
                # in the same cycle as a single logical store (TSO).
                # frag0_tag = (1<<(N+1))|idx          (is_sq=1, is_frag1=0)
                # frag1_tag = frag0_tag | (1<<N)      (is_sq=1, is_frag1=1)
                # completed=True is deferred to store_complete (ADR 0023):
                # the handler tracks frag0_done/frag1_done and sets
                # completed=True only when BOTH acks arrive.
                if entry["split"] is not None:
                    sp = entry["split"]
                    s.dcache_store_pa_req(  # cl_check: allow=R32  StoreToDCacheReq is an external @dataclass msg constructor (Spec §1.5)
                        StoreToDCacheReq(
                            phys_addr=sp["frag0_paddr"],
                            size=sp["frag0_size"],
                            data=entry["store_data"],
                            cbo_type=entry["cbo_type"],
                            idx=idx,
                            is_frag1=False,
                        )
                    )
                    s.dcache_store_pa_req(  # cl_check: allow=R32  StoreToDCacheReq is an external @dataclass msg constructor (Spec §1.5)
                        StoreToDCacheReq(
                            phys_addr=sp["frag1_paddr"],
                            size=sp["frag1_size"],
                            # M3 (2026-11-01): store_data is right-aligned to
                            # the store's start address (P6 byte-select
                            # convention), so frag1's payload is the HIGH
                            # frag0_size bytes — shift them down to the
                            # right-aligned frag1 position (mirrors the load
                            # splice f0 | f1 << f0_size*8).
                            data=entry["store_data"] >> (sp["frag0_size"] * 8),
                            cbo_type=entry["cbo_type"],
                            idx=idx,
                            is_frag1=True,
                        )
                    )
                    entry["issued"] = True
                    entry["fsm"] = "issued"
                    # ONE counter slot for the logical store (both fragments)
                    s.next_storesInFlight[tid] = (
                        s.next_storesInFlight[tid] + 1
                    )
                    s.next_storeWBIt[tid] = (
                        local_wb_it + 1
                    ) % s.cfg_sq_per_thread
                    s.next_storesToWB[tid] = s.next_storesToWB[tid] - 1
                    _global_issued += 1  # Batch 7: TSO global cap accounting
                    # G10-3: stay on this thread -- the advanced
                    # storeWBIt offers the next younger store to the
                    # remaining ports (program order preserved; caps
                    # re-checked at loop top).
                    continue
                # M5 (ADR 0024 Decision 4): rdy() backpressure check.
                # If D-Cache not ready, set state_isStoreBlocked[tid]=True
                # and retry next cycle (don't advance WBIt).
                # CBOs write to D-Cache with cbo_type (ADR 0018).
                if not s.dcache_store_pa_req.rdy():
                    s.pending_isStoreBlocked[tid] = (
                        True  # R15: buffer via pending
                    )
                    break  # retry next cycle, don't advance WBIt
                s.pending_isStoreBlocked[tid] = (
                    False  # R15: buffer via pending
                )
                cbo_type_val = entry["cbo_type"]
                pa_val = entry["phys_addr"]
                sz_val = entry["size"]
                sd_val = entry["store_data"]
                if os.environ.get("LRSC_DEBUG") and entry.get("is_sc"):
                    print(
                        f"[LRSC_SC_WRITE] cyc={s._state_diag_cycle} "
                        f"sq_idx={idx} seq={entry['seqnum']} pc=0x{entry['pc']:x} "
                        f"pa=0x{pa_val:x} data=0x{sd_val:x}",
                        flush=True,
                    )
                s.dcache_store_pa_req(  # cl_check: allow=R32  StoreToDCacheReq is an external @dataclass msg constructor (Spec §1.5)
                    StoreToDCacheReq(
                        phys_addr=pa_val,
                        size=sz_val,
                        data=sd_val,
                        cbo_type=cbo_type_val,
                        idx=idx,
                        is_frag1=False,
                    )
                )
                # rv64ua: an AMO's ISSUED writeback clears the LR
                # reservation (granule match, like runtime.atomic_rmw).
                # This fires ONLY for issued AMOs (canWB gated) — a
                # SPECULATIVE AMO re-execution (squashed before commit)
                # must not clear a younger LR's reservation (lrsc loop).
                if entry["is_atomic"]:
                    _clear_reservation(pa_val, tid)
                # rv64ua: SC SUCCESS — reservation was valid at the check
                # above; the write is issued. Clear the reservation (Spike:
                # SC ALWAYS yields).
                # Revision 6 (2026-08-29, rv64ua lrsc): the SC's
                # dest-writing execute_resp (TRUE success value 0 into rd,
                # load vehicle) + ROB completed/can_commit + fu_real_complete
                # moved to the D-Cache WRITE ACK (store_complete →
                # up_once_store_complete_notify) — the SC's ROB completion
                # is its SQ writeback ack, not the FU result and not the
                # write issue. Reservation clearing stays here (the write
                # resolves the reservation).
                if entry["is_sc"]:
                    _clear_reservation(entry["phys_addr"], tid)
                entry["issued"] = True
                # ADR 0023 (G6): completed is now set by the
                # store_complete handler (D-Cache ack time), not here
                # at send time.
                entry["fsm"] = "issued"
                s.next_storesInFlight[tid] = (
                    s.next_storesInFlight[tid] + 1
                )
                s.next_storeWBIt[tid] = (local_wb_it + 1) % s.cfg_sq_per_thread
                s.next_storesToWB[tid] = s.next_storesToWB[tid] - 1
                _global_issued += 1  # Batch 7: TSO global cap accounting
                # G10-3: stay on this thread -- the advanced storeWBIt
                # offers the next younger store to the remaining ports
                # (program order preserved; caps re-checked at loop top).
                continue

        s.up_once_writeback_stores = up_once_writeback_stores

        # Layer 4: @update_once — fire store_complete_notify to LQCoreCL (C1)
        # When store_complete(tid) is called by D-Cache, the Layer 1 method
        # captures the SQ head's seqnum into pending_store_complete_notify_*.
        # This @update_once block fires store_complete_notify(seqnum) to
        # LQCoreCL, so LQCoreCL can un-stall loads waiting on that store
        # (partial-forwarding stall wakeup, Spec §3.6).
        # Must run AFTER store_complete (Layer 1) sets the pending flag.
        # The seqnum is captured BEFORE up_ff_store_complete batch-pops the
        # head (up_ff_store_complete runs next cycle; this block runs THIS
        # cycle in the @update_once phase).
        @update_once
        def up_once_store_complete_notify():
            if s.pending_store_complete_notify:
                s.store_complete_notify(s.pending_store_complete_notify_seqnum)
                s.pending_store_complete_notify = False
                s.pending_store_complete_notify_seqnum = 0
            # Revision 6 (2026-08-29, rv64ua lrsc): the acked SC's ROB
            # completion. The store_complete Layer 1 method buffered the
            # acked SC's sq_idx; the entry is still valid here (batch-pop is
            # @update_ff, next cycle). Fire the load-completion template —
            # the TRUE success value (0) into rd via the load vehicle +
            # ROB completed/can_commit (one bundle) + fu_real_complete
            # (existing Fix-1 wiring) + sb_setReg — exactly the SC-failure
            # branch's pattern with result=0.
            if s.pending_sc_ack_sq_idx >= 0:
                _sc_idx = s.pending_sc_ack_sq_idx
                _sc_entry = s.state_sq[_sc_idx]
                if _sc_entry["valid"] and _sc_entry["is_sc"]:
                    if os.environ.get("LRSC_DEBUG"):
                        print(
                            f"[LRSC_SC_ACK] cyc={s._state_diag_cycle} "
                            f"sq_idx={_sc_idx} seq={_sc_entry['seqnum']} "
                            f"pc=0x{_sc_entry['pc']:x} "
                            f"dest={_sc_entry['dest_phys_reg']}",
                            flush=True,
                        )
                    # ACT4 x0-poison fix: the resp still fires (it is
                    # the ROB-completion carrier) but carries the entry's
                    # dest_valid — a dest-less SC converts with
                    # dest_count=0 at WriteBack — and sb_setReg is
                    # suppressed (no dest to mark ready).
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_load(
                            _sc_entry["seqnum"],
                            _sc_entry["tid"],
                            0,
                            _sc_entry["dest_phys_reg"],
                            is_sc=True,
                            rob_idx=_sc_entry["rob_idx"],
                            dest_valid=_sc_entry["dest_valid"],
                        )
                    )
                    s.fu_real_complete(
                        _sc_entry["cluster_id"], _sc_entry["iq_local_id"]
                    )
                    if _sc_entry["dest_valid"]:
                        s.sb_setReg(_sc_entry["dest_phys_reg"])
                    # P3 round-5 (G2a): SC-ack releases the mem-IQ slot.
                    # R_VAR/R15 (fv-strict): buffer the sq_idx here; up_clear
                    # (@update_ff) applies the wb_done mark to state_sq, so
                    # persistent state has a single writer context.
                    s.pending_sc_ack_wb_done_idx = _sc_idx
                s.pending_sc_ack_sq_idx = -1

        s.up_once_store_complete_notify = up_once_store_complete_notify

        # C3: up_once_tlbi_stale_mark — consume pending_tlbi_inv[tid] and mark
        # in-flight SQ entries (eff_addr_valid && !completed) as stale
        # (Spec §1.10, ADR 0021 C3).  Sets has_stale_translation=True and
        # clears eff_addr_valid + completed so the forwarding CAM won't use
        # the stale PA.
        @update_once
        def up_once_tlbi_stale_mark():
            # Seed tlbi from WB (shallow alias).
            s.next_sq_tlbi = list(s.next_sq_WB)
            for tid in range(s.cfg_max_threads):
                if s.pending_tlbi_inv[tid]:
                    for idx in range(s.cfg_sq_size):
                        entry = s.next_sq_tlbi[idx]
                        if (
                            entry["valid"]
                            and entry["tid"] == tid
                            and entry["eff_addr_valid"]
                            and not entry["completed"]
                        ):
                            # Collect index; @update_ff applies the stale marking.
                            # R24: pre-allocated array + count replaces .append().
                            s.pending_stale_mark_indices[
                                s.pending_stale_mark_count
                            ] = idx
                            s.pending_stale_mark_count += 1
                    s.pending_tlbi_inv[tid] = False
                    # Trigger scan enable through 2-stage shift register
                    s.pending_stale_scan[tid] = True

        s.up_once_tlbi_stale_mark = up_once_tlbi_stale_mark

        # C3: up_once_tlbi_stale_scan — eager re-translation (Spec §1.11,
        # ADR 0021 C3).  Scans SQ for entries with has_stale_translation=True
        # and stale_retranslate_in_flight=False, issues translate_req and
        # sets stale_retranslate_in_flight=True to prevent duplicate requests.
        # cl_check: allow=R15  Same-tick state_sq visibility required:
        # stale_retranslate_in_flight must be visible to prevent duplicate
        # translate_req re-issue in the same cycle.
        @update_once
        def up_once_tlbi_stale_scan():
            # Seed G (tail) from tlbi (shallow alias).
            s.next_sq_G = list(s.next_sq_tlbi)
            for idx in range(s.cfg_sq_size):
                entry = s.next_sq_G[idx]
                if (
                    entry["valid"]
                    and entry["has_stale_translation"]
                    and not entry["stale_retranslate_in_flight"]
                    and s.state_stale_scan_enable[entry["tid"]]
                ):
                    if entry.get("force_virt", False):
                        s.translate_req(
                            idx,
                            entry["vaddr"],
                            entry["tid"],
                            False,
                            True,
                            ident=entry.get("rob_idx", 0),
                        )
                    else:
                        s.translate_req(
                            idx,
                            entry["vaddr"],
                            entry["tid"],
                            False,
                            ident=entry.get("rob_idx", 0),
                        )
                    entry["stale_retranslate_in_flight"] = True

        s.up_once_tlbi_stale_scan = up_once_tlbi_stale_scan

        # ANALYZER-DIAG (env-gated, LRSC_DEBUG): throttled SQ dump.  MOVED
        # out of up_clear (@update_ff) to a legal @update_once context —
        # @update_ff must be side-effect-free (R_FV08/R24/R32), and a print
        # in the transition function is not translatable.  @update_ff runs
        # before @update_once in the CL schedule, so this block observes the
        # same freshly committed state_sq / _state_diag_cycle the old code
        # printed, and the emitted text is byte-identical.
        @update_once
        def up_once_diag_sq_dump():
            if os.environ.get("LRSC_DEBUG"):
                if (s._state_diag_cycle % 500) == 0:
                    _dump_parts = _DIAG_DUMP_PARTS
                    _dump_n = 0
                    for _i in range(s.cfg_sq_size):
                        _e = s.state_sq[_i]
                        if _e["valid"]:
                            _nb = sum(
                                1 for _b in _e["dependents"] if _b
                            )
                            _dump_parts[_dump_n] = (
                                f"i{_i}:s{_e['seqnum']}:{_e['fsm']}"
                                f"{'E' if _e['eff_addr_valid'] else 'e'}"
                                f"{'D' if _e['data_valid'] else 'd'}"
                                f"{'W' if _e['canWB'] else 'w'}"
                                f"{'N' if _e['non_spec'] else ''}"
                                f"{'B' if _e['dependents_broadcast'] else ''}"
                                f"bv{_nb}"
                                f"{'C' if _e['completed'] else ''}"
                            )
                            _dump_n += 1
                    # Original emitted _parts[:12] (first 12 valid entries).
                    _dump_lim = _dump_n if _dump_n < 12 else 12
                    print(
                        f"[SQ_DUMP] cyc={s._state_diag_cycle} "
                        f"wb_it={s.state_storeWBIt[0]} "
                        f"sh={s.state_store_head[0]} "
                        f"stail={s.state_store_tail[0]} "
                        f"toWB={s.state_storesToWB[0]} "
                        f"inF={s.state_storesInFlight[0]} "
                        f"{' '.join(_dump_parts[:_dump_lim])}",
                        flush=True,
                    )

        s.up_once_diag_sq_dump = up_once_diag_sq_dump

        # -------------------------------------------------------------------
        # #122 rev 2 (Layer 4): publish this child's has-stores-to-writeback
        # level to the parent.  The parent cannot compute it: it ORs this
        # child's OWN pendings (pending_commit_stores / pending_store_complete)
        # which no peer may read at the clock edge.  The free SQ count is NOT
        # published — the parent computes it from this child's committed
        # state_store_count (a legal committed-state read).
        #
        # `any_stores_to_wb` reproduces the former parent expression verbatim
        # (LSQ_Block_Spec §1.4; per-thread OR across all threads).
        #
        # Ordering: M(commit_stores) / M(store_complete) < U(this) cover the
        # two Layer-1 writers of the pendings.  There is deliberately NO
        # U(up_once_writeback_stores) < U(this) edge: it would close a cycle
        # (publish -> parent sq_status_in -> up_bc_contribute -> IEW backward
        # bus -> lsq up_process -> sq_store's staged writer chain ->
        # up_once_writeback_stores).  It is not needed: the SC-failure path's
        # pending_store_complete is redundant with this child's own committed
        # state in the cycle it fires — the matching storesToWB decrement is
        # staged into next_storesToWB and only commits at the NEXT edge, so
        # state_storesToWB[tid] still counts that entry in this cycle.  After
        # that edge the pending is cleared by up_clear's batch-pop exactly as
        # the former parent edge read would have found it.
        # The publish-before-consumer order is declared by the PARENT
        # (M(s.sq_status_in) < U(up_bc_contribute)); GenDAGPass propagates it
        # to U(this block) < U(parent's up_bc_contribute) because this block
        # is the method's caller.  No M(status_to_parent) < U(this)
        # self-constraint is added — it would suppress that propagation.
        # -------------------------------------------------------------------
        @update_once
        def up_once_publish_status():
            # A standalone block test may instantiate SQStoreCL without wiring
            # status_to_parent (the same convention every optional
            # CallerIfcCL in this model follows); then the publish is inert.
            if (
                s.status_to_parent.rdy.method is not None
                and s.status_to_parent.rdy()
            ):
                any_stores = False
                for tid_idx in range(s.cfg_max_threads):
                    if (
                        s.state_storesToWB[tid_idx] > 0
                        or s.state_storesInFlight[tid_idx]
                        or (
                            s.pending_store_complete
                            and s.pending_store_complete_tid == tid_idx
                        )
                        or (
                            s.pending_commit_stores
                            and s.pending_commit_stores_tid == tid_idx
                        )
                    ):
                        any_stores = True
                        break
                s.status_to_parent(any_stores)

        s.up_once_publish_status = up_once_publish_status

        s.add_constraints(
            # ---- Staged per-writer buffer chain (R14b single-writer next) ----
            # Each entry-writer @update_once owns exactly ONE next_sq_* buffer and
            # seeds it from the previous writer's buffer (shallow list alias), so
            # interface calls inlined in a writer read that writer's own in-progress
            # edits.  Chain order (also satisfies all legacy < orderings below):
            #   B(copy) -> A(process) -> T(translated) -> W(waiting)
            #   -> dep(broadcast) -> WB(writeback)
            #   -> tlbi(mark) -> G(scan) -> commit(next_sq_G)
            # ADR 0024 D5 REVERSAL: up_once_store_executed (and next_sq_E) removed;
            # WB now seeds directly from dep.
            # B3 fix: up_process split into up_process_insert + up_process_forward.
            #   up_process_insert — processes insert/set_phys_addr (same-cycle
            #   M<U with parent's CalleeIfcCL calls). Seeds next_sq_A.
            #   up_process_forward — processes forward_query (reads next_sq_A
            #   but does NOT modify entry fields — only writes
            #   pending_forward_result_*). Independent of the main chain.
            # up_once_store_translated chains from up_process_insert (NOT
            # up_process_forward) because store_translated reads entry fields
            # (fsm, eff_addr_valid) written by insert/set_phys_addr, not by
            # forward.
            # B3 fix Step 5 (round 2): violation_check call extracted from
            # up_once_store_translated into up_once_violation_push. The cycle
            #   up_process_insert < up_once_store_translated
            #   → violation_check → lq.up_once_violation_process
            #   → parent.up_process → insert → up_process_insert
            # is cut because up_once_store_translated no longer calls
            # violation_check directly. The M<U on violation_check propagates
            # only to up_once_violation_push, which is NOT in the
            # up_process_insert → up_once_store_translated chain.
            U(up_copy_sq_state_to_next) < U(up_process_insert),
            U(up_process_insert) < U(up_once_store_translated),
            U(up_once_store_translated) < U(up_once_waiting_data_to_executed),
            U(up_once_waiting_data_to_executed)
            < U(up_once_dependents_broadcast),
            U(up_once_dependents_broadcast) < U(up_once_writeback_stores),
            U(up_once_writeback_stores) < U(up_once_tlbi_stale_mark),
            U(up_once_tlbi_stale_mark) < U(up_once_tlbi_stale_scan),
            # B3 fix Step 5 + Revision 7: up_once_violation_push runs AFTER
            # up_process_insert (which buffers violation info into
            # pending_violation_push_* at the TLB-response application). Mirrors
            # LQ's U(up_once_violation_process) < U(up_process) ordering — the
            # push block reads the buffer populated by up_process_insert. (The
            # old store_translated < violation_push edge is gone; the buffering
            # moved out of up_once_store_translated.)
            U(up_process_insert) < U(up_once_violation_push),
            # CL-4 fix (2026-11-29): NO explicit edge from
            # up_once_violation_push to up_once_oldest_unscanned_push,
            # deliberately.  The watermark block folds the scan FIFO into
            # its result (a store with a queued scan counts as un-scanned),
            # and that stays sound under either relative order: if the
            # watermark block runs first in a cycle it sees the FIFO one
            # transfer staler, which can only over-hold younger loads by a
            # cycle, never release one before its scan ran.  An explicit
            # edge is also not schedulable: it closes an update_once cycle
            # in the standalone SQStore elaboration.
            # --- Legacy data-dependency orderings (subsumed by the chain) ---
            # ADR 0024 D3 (C3): store_translated sets fsm='executed' before
            # dependents_broadcast checks it.
            # ADR 0024 D5 REVERSAL: up_once_store_executed removed (LFST now
            # populated at dispatch + cleared at translation, not at execute).
            # ADR 0027: waiting_data_to_executed sets fsm='executed' before
            # dependents_broadcast checks it (same cycle the STD data arrives
            # via parent.up_process).
            # vv-lrsc (plan-set 2026-08-27): the SC-FAILURE branch in
            # up_once_writeback_stores sets pending_store_complete_notify; the
            # notify block must run AFTER writeback sets it (same-cycle
            # data dependency).  Without this constraint the schedule is
            # non-deterministic: if notify runs before writeback it consumes a
            # stale flag / fires a cycle late, breaking the SC-fail un-stall.
            U(up_once_writeback_stores) < U(up_once_store_complete_notify),
            M(s.store_complete) < U(up_once_store_complete_notify),
            # #122 rev 2: the publish block reads the two pendings that the
            # Layer-1 methods set this cycle, so it runs after both writers.
            # NO U(up_once_writeback_stores) < U(up_once_publish_status): see
            # the block comment above — it would close a cycle, and the
            # SC-failure pending is redundant with the child's own committed
            # storesToWB in the cycle it fires.
            M(s.commit_stores) < U(up_once_publish_status),
            M(s.store_complete) < U(up_once_publish_status),
            # C3: tlbi_inv stores before stale_mark reads
            M(s.tlbi_inv) < U(up_once_tlbi_stale_mark),
            M(s.tlbi_inv.rdy) < U(up_once_tlbi_stale_mark),
            # PendingVarCheckPass: rdy variant for the existing M<U above.
            M(s.store_complete.rdy) < U(up_once_store_complete_notify),
            # B3 fix (Trap #17 Pattern 1): Same-cycle M<U constraints for
            # insert/set_phys_addr → up_process_insert. Mirrors the LQ path
            # (lq_core_cl.py lines ~2046-2049). The misused cross-cycle U<U
            # U(s.sq_store.up_process) < U(parent.up_process) in lsq_parent_cl.py
            # is DELETED — it was forcing cross-cycle ordering via constraints
            # (that's @update_ff's job). With the split, M(insert) propagates
            # to U(parent.up_process) < U(up_process_insert), which does NOT
            # cycle because the misused U<U is gone and up_process_forward is
            # not constrained against parent.up_process.
            M(s.insert) < U(up_process_insert),
            M(s.set_phys_addr) < U(up_process_insert),
            M(s.insert.rdy) < U(up_process_insert),
            M(s.set_phys_addr.rdy) < U(up_process_insert),
            # P1 classes B/H/I: the new child-owned pending handlers run in
            # up_process_insert (same-cycle M<U), so the parent's up_process
            # calls are ordered before the child's application.
            M(s.non_spec_release) < U(up_process_insert),
            M(s.non_spec_release.rdy) < U(up_process_insert),
            # ADR 0041: disable_barrier (aq execute) applied in
            # up_process_insert — same-cycle M<U like non_spec_release.
            M(s.disable_barrier) < U(up_process_insert),
            M(s.disable_barrier.rdy) < U(up_process_insert),
            M(s.force_complete) < U(up_process_insert),
            M(s.force_complete.rdy) < U(up_process_insert),
            # Pair-atomicity of AMOs (2026-11-08): pair_kill buffered by the
            # parent's up_process must land in up_process_insert before the
            # same-tick chain consumers (W-block notification scan).
            M(s.pair_kill) < U(up_process_insert),
            M(s.pair_kill.rdy) < U(up_process_insert),
            M(s.set_execute_fields) < U(up_process_insert),
            M(s.set_execute_fields.rdy) < U(up_process_insert),
            M(s.set_store_data) < U(up_process_insert),
            M(s.set_store_data.rdy) < U(up_process_insert),
            # up_process_forward reads next_sq_A (entry fields written by
            # up_process_insert via insert/set_phys_addr). Must run AFTER
            # up_process_insert so it sees the same-cycle edits. But NOT
            # chained before up_once_store_translated (see comment above).
            U(up_process_insert) < U(up_process_forward),
            # forward_query writes pending_forward_* (Layer 1, lines 587-594);
            # up_process_forward reads them (lines 980-994). Same-cycle data
            # dependency requires M<U. No cycle: up_process_forward is a pure
            # sink (only edge is U(up_process_insert) < U(up_process_forward);
            # it writes only pending_forward_result_* consumed by up_clear
            # @update_ff next-cycle; no CallerIfcCL back to LQ). The caller of
            # forward_query is LQCoreCL.up_once_load_translated
            # (lq_core_cl.py:1749); the M<U propagates to
            #   U(lq.up_once_load_translated) < U(sq.up_process_forward),
            # which is safe because no path back exists.
            M(s.forward_query) < U(up_process_forward),
            M(s.forward_query.rdy) < U(up_process_forward),
            # B3 fix Step 5: M(violation_check) < U(up_once_violation_push).
            # violation_check is a CallerIfcCL on LQCoreCL that writes
            # pending_violation* (read by lq.up_once_violation_process).
            # The M<U propagates to
            #   U(up_once_violation_push) < U(lq.up_once_violation_process)
            # which is data-flow-correct (SQ pushes violation, LQ processes it).
            # This does NOT cycle because up_once_violation_push is NOT in the
            # up_process_insert → up_once_store_translated chain.
            # Mirrors LQ's M(violation_check) < U(up_once_violation_process)
            # (lq_core_cl.py:2061-2062).
            M(s.violation_check) < U(up_once_violation_push),
            M(s.violation_check.rdy) < U(up_once_violation_push),
        )

        # Layer 5: @update_ff
        @update_ff
        def up_clear():
            if s.reset:
                s.state_sq = _make_sq_entries()
                # R17: reset the staged per-writer chain buffers to the empty
                # entry shape.  On a non-reset tick these are immediately
                # reseeded by the shallow alias (next_sq_B = state_sq), so this
                # has no behavioral effect — it only satisfies the R17 reset
                # requirement for every declared next_sq_* variable.
                s.next_sq_B = _make_sq_entries()
                s.next_sq_A = _make_sq_entries()
                s.next_sq_T = _make_sq_entries()
                s.next_sq_W = _make_sq_entries()
                s.next_sq_dep = _make_sq_entries()
                s.next_sq_WB = _make_sq_entries()
                s.next_sq_tlbi = _make_sq_entries()
                s.next_sq_G = _make_sq_entries()
                s.state_store_head = [0] * s.cfg_max_threads
                s.state_store_tail = [0] * s.cfg_max_threads
                s.state_store_count = [0] * s.cfg_max_threads
                # Design B: reset the monotone SQ allocation counter + the
                # sq_oldest_unscanned change-detect registers.
                s.state_sq_alloc_count = [0] * s.cfg_max_threads
                s.state_sq_oldest_unscanned_sent = [-1] * s.cfg_max_threads
                s.pending_sq_oldest_unscanned_sent = [
                    None
                ] * s.cfg_max_threads
                s.pending_insert_queue = []
                s.pending_insert_delta = {}
                s.pending_insert = False
                s.pending_insert_sq_idx = 0  # ADR 0024 D1
                s.pending_insert_seqnum = 0
                s.pending_insert_size = 0
                s.pending_insert_data = 0
                s.pending_insert_sq_head = 0
                s.pending_insert_is_atomic = False
                s.pending_insert_tid = 0
                s.pending_insert_rob_idx = 0  # P1
                s.pending_insert_alloc_no = 0  # P7
                s.pending_set_phys_addrs = []
                s.pending_forward = False
                s.pending_forward_tag = 0
                s.pending_forward_phys_addr = 0
                s.pending_forward_size = 0
                s.pending_forward_sq_snap = 0
                s.pending_forward_tid = 0
                s.pending_set_reservation = False
                s.pending_set_reservation_addr = 0
                s.pending_set_reservation_tid = 0
                s.pending_set_reservation_pc = 0  # rv64ua
                s.pending_commit_stores = False
                s.pending_commit_stores_youngest = 0
                s.pending_commit_stores_pos = -1
                s.pending_commit_stores_tid = 0
                s.pending_insert_is_sc = False
                s.pending_insert_is_release = False
                s.pending_insert_cache_maintenance = False
                s.pending_insert_cbo_type = 0
                s.state_reservation_valid = [False] * s.cfg_max_threads
                s.state_reservation_addr = [0] * s.cfg_max_threads
                s.state_reservation_pc = [0] * s.cfg_max_threads  # rv64ua
                s.state_storesInFlight = [0] * s.cfg_max_threads
                s.state_storesToWB = [0] * s.cfg_max_threads
                s.state_storeWBIt = [0] * s.cfg_max_threads
                # M5 (ADR 0024 Decision 4): reset blocked-store status
                s.state_isStoreBlocked = [False] * s.cfg_max_threads
                s.pending_isStoreBlocked = [None] * s.cfg_max_threads  # R15
                s.next_storesInFlight = [0] * s.cfg_max_threads
                s.next_storeWBIt = [0] * s.cfg_max_threads
                s.next_storesToWB = [0] * s.cfg_max_threads
                s.pending_store_complete = False
                s.pending_store_complete_tid = 0
                s.pending_store_inflight_clear_queue = []
                # C1: reset store_complete_notify pending state
                s.pending_store_complete_notify = False
                s.pending_store_complete_notify_seqnum = 0
                # Revision 6: reset SC write-ack pending slot.
                s.pending_sc_ack_sq_idx = -1
                s.pending_sc_ack_wb_done_idx = -1
                # ANALYZER-DIAG (env-gated) state slots.
                s._state_diag_cycle = 0
                s._next_diag_wb_wait_seq = None
                s._next_diag_wb_wait_n = 0
                # C3: reset TLBI stale re-translation pending state
                s.pending_tlbi_inv = [False] * s.cfg_max_threads
                s.pending_stale_scan = [False] * s.cfg_max_threads
                s.state_stale_scan_stage1 = [False] * s.cfg_max_threads
                s.state_stale_scan_enable = [False] * s.cfg_max_threads
                # G4: reset clear_reservation pending state
                s.pending_clear_reservation = False
                s.pending_clear_reservation_tid = 0
                s.pending_clear_reservation_addr = 0  # rv64ua
                # C3: reset insert vaddr
                s.pending_insert_vaddr = 0
                s.pending_insert_pc = 0  # ADR 0024 D1
                # C4: reset non_spec pending flag
                s.pending_insert_non_spec = False
                # M4: reset is_data_prefetch pending flag
                s.pending_insert_is_data_prefetch = False
                # ADR 0024 D5 (N1): reset ssid pending flag
                s.pending_insert_ssid = 0
                s.pending_insert_dest_phys_reg = 0  # rv64ua SC
                s.pending_insert_amo_op = ""  # rv64ua  # cl_check: allow=R33
                # P1 class E: reset the new insert decode fields.
                s.pending_insert_is_fence_store = False  # ADR 0029
                s.pending_insert_predicted_producer_seq = 0
                s.pending_insert_predicted_producer_sq_idx = 0
                s.pending_insert_force_virt = False  # Hypervisor
                # P1 class B: reset non_spec_release pending state.
                s.pending_non_spec_release = False
                s.pending_non_spec_release_rob_idx = 0
                s.pending_non_spec_release_wb_tid = [False] * s.cfg_max_threads
                # P1 class C: reset fence_complete pending state.
                # ADR 0041: the fence_complete seqnum CAM is DELETED; the
                # ADR 0041 pending buffers reset instead.
                s.pending_insert_is_barrier = False
                s.pending_disable_barrier = False
                s.pending_disable_barrier_idx = 0
                s.pending_fence_pop_tid = [False] * s.cfg_max_threads
                # Pair-atomicity of AMOs (2026-11-08): reset pair_kill buffer.
                s.pending_pair_kill_count = 0
                s.pending_pair_kill_idx = [0] * s.cfg_sq_size
                # P5: reset trap-release credit marker array (R17).
                s.pending_trap_credit_flag = [False] * s.cfg_sq_size
                # P1 class H: reset force_complete pending state.
                s.pending_force_complete = False
                s.pending_force_complete_idx = 0
                s.pending_force_complete_processed = False
                # P1 class I: reset execute-field / store-data buffers.
                s.pending_execute_fields_count = 0
                s.pending_execute_fields_idx = [0] * s.cfg_sq_size
                s.pending_execute_fields_vaddr = [0] * s.cfg_sq_size
                s.pending_execute_fields_cluster_id = [0] * s.cfg_sq_size
                s.pending_execute_fields_iq_local_id = [0] * s.cfg_sq_size
                s.pending_execute_fields_split = [None] * s.cfg_sq_size
                s.pending_store_data_count = 0
                s.pending_store_data_idx = [0] * s.cfg_sq_size
                s.pending_store_data_data = [0] * s.cfg_sq_size
                s.pending_amo_data_ready = [
                    False
                ] * s.cfg_sq_size  # rv64ua (L1 fix)
                s.pending_amo_data_new_val = [0] * s.cfg_sq_size
                s.pending_insert_processed = False
                s.pending_forward_processed = False
                s.pending_insert_delta = {}
                s.pending_forward_result_valid = False
                s.pending_forward_result_hit = False
                s.pending_forward_result_data = 0
                s.pending_forward_result_partial = False
                s.pending_forward_result_stalling_seq = 0
                s.pending_forward_result_waiting_data = False  # ADR 0027
                s.pending_forward_result_waiting_sq_idx = 0
                s.pending_squash_entries = []  # R17: reset squash entries
                # R24: reset count (array contents are garbage, ignored via count)
                s.pending_stale_mark_count = 0
                s.pending_stale_mark_indices = [0] * s.cfg_sq_size
                # C1: reset dependents broadcast scan cursor
                s.state_dependents_scan_cursor = 0
                s.next_dependents_scan_cursor = 0
                # B3 fix Step 5 + Revision 7: reset violation push buffer.
                # Entries past the count are garbage and ignored; reset
                # zeroes the count (retained staged payloads are dropped
                # with the rest of the machine state) and restores the
                # pre-allocated zeroed arrays (R17: every pending_/state_/
                # next_ var must appear in a reset branch — same treatment
                # as pending_stale_mark_indices above).
                s.pending_violation_push_count = 0
                s.pending_violation_push_paddrs = [0] * (s.cfg_sq_size * 2)
                s.pending_violation_push_sizes = [0] * (s.cfg_sq_size * 2)
                s.pending_violation_push_idxs = [0] * (s.cfg_sq_size * 2)
                s.pending_violation_push_seqnums = [0] * (s.cfg_sq_size * 2)
                s.pending_violation_push_pcs = [0] * (s.cfg_sq_size * 2)
                s.pending_violation_push_tids = [0] * (s.cfg_sq_size * 2)
                # Design B: reset the two new parallel payload arrays.
                s.pending_violation_push_sq_allocs = [0] * (s.cfg_sq_size * 2)
                s.pending_violation_push_canwbs = [False] * (s.cfg_sq_size * 2)
                # CL-4 fix: reset the serialized-scan FIFO (R17).
                s.violation_push_fifo = []
            else:
                # ANALYZER-DIAG (env-gated): cycle counter for LRSC debug
                # traces.  Written here (the sole @update_ff) so the prefix
                # matches the write context (P6/R_VAR).
                if os.environ.get("LRSC_DEBUG"):
                    s._state_diag_cycle = s._state_diag_cycle + 1
                s.state_sq = s.next_sq_G  # commit chain tail -> state_
                # P3 round-5 (G2a): apply the SC-ack wb_done release mark
                # buffered by up_once_store_complete_notify.  Written AFTER
                # the state_sq rebind so it lands on the committed chain tail
                # (and on the dict object the parent's squash walk reads).
                if s.pending_sc_ack_wb_done_idx >= 0:
                    _sc_wb_idx = s.pending_sc_ack_wb_done_idx
                    if _sc_wb_idx < s.cfg_sq_size:
                        s.state_sq[_sc_wb_idx]["wb_done"] = True
                    s.pending_sc_ack_wb_done_idx = -1
                # C3: Apply stale markings collected by up_once_tlbi_stale_mark.
                # By committing here, scan reads committed state (no U(mark)<U(scan)).
                # R23: bounded for-loop over count, not 'for idx in list'.
                for _i in range(s.cfg_sq_size):
                    if _i >= s.pending_stale_mark_count:
                        break
                    idx = s.pending_stale_mark_indices[_i]
                    entry = s.state_sq[idx]
                    entry["has_stale_translation"] = True
                    entry["eff_addr_valid"] = False
                    entry["completed"] = False
                s.pending_stale_mark_count = 0
                # R15: commit pending_isStoreBlocked -> state
                for tid in range(s.cfg_max_threads):
                    if s.pending_isStoreBlocked[tid] is not None:
                        s.state_isStoreBlocked[tid] = s.pending_isStoreBlocked[
                            tid
                        ]
                        s.pending_isStoreBlocked[tid] = None
                # Step 1: Commit next_* from previous cycle's writeback_stores
                # (Spec §3.5 — next_* staging committed at clock edge).
                for tid in range(s.cfg_max_threads):
                    s.state_storesInFlight[tid] = s.next_storesInFlight[tid]
                    s.state_storeWBIt[tid] = s.next_storeWBIt[tid]
                    s.state_storesToWB[tid] = s.next_storesToWB[tid]
                # C3: shift scan-enable register (2-tick delay from mark to scan)
                for tid in range(s.cfg_max_threads):
                    s.state_stale_scan_enable[tid] = s.state_stale_scan_stage1[
                        tid
                    ]
                    s.state_stale_scan_stage1[tid] = s.pending_stale_scan[tid]
                    s.pending_stale_scan[tid] = False
                # ADR 0024 D3 (C3): shift executed_seen_1/2 register.
                # C10+C1: The 2-cycle grace window that previously set
                # dependents_broadcast=True (without firing) for entries
                # with no dependents bits has been REMOVED. With C10, the
                # broadcast fires for ALL executed entries (no `any()` check)
                # so dynamic dependencies (tracked on LQ via waiting_sq_idx)
                # get un-stalled. The grace window would prematurely mark
                # entries as broadcast=True when the bounded scan (C1) hasn't
                # reached them yet, leaving dynamic dependents stuck. The
                # shift register is kept for observability/debugging only.
                for idx in range(s.cfg_sq_size):
                    entry = s.state_sq[idx]
                    old_seen_1 = entry["executed_seen_1"]
                    new_seen_1 = entry["fsm"] == "executed"
                    entry["executed_seen_2"] = old_seen_1
                    entry["executed_seen_1"] = new_seen_1
                # C1: commit the round-robin cursor for
                # up_once_dependents_broadcast (bounded scan).
                s.state_dependents_scan_cursor = s.next_dependents_scan_cursor
                # Batch3-fix: multi-slot insert commit — apply the per-tid
                # tail/count/alloc deltas (one delta unit per accepted
                # insert; tail and the monotone counter advance in
                # lockstep).
                for _t, _d in s.pending_insert_delta.items():
                    s.state_store_tail[_t] = (
                        s.state_store_tail[_t] + _d
                    ) % s.cfg_sq_per_thread
                    s.state_store_count[_t] = s.state_store_count[_t] + _d
                    # Design B (2026-09-26): advance the MONOTONE per-thread
                    # SQ allocation counter — one increment per SQ insert,
                    # never reset/recycled by squash (only by full reset).
                    # Its low 6 bits are the HW {generation, index} key.
                    s.state_sq_alloc_count[_t] = (
                        s.state_sq_alloc_count[_t] + _d
                    )
                    # Cross-check (cheap model-side invariant): the monotone
                    # counter and the ring tail must advance in lockstep, so
                    # the counter's low bits ARE the ring index.
                    assert (
                        s.state_sq_alloc_count[_t] % s.cfg_sq_per_thread
                        == s.state_store_tail[_t]
                    ), (
                        "Design B: SQ alloc counter drifted from the ring "
                        f"tail (tid={_t} count={s.state_sq_alloc_count[_t]} "
                        f"tail={s.state_store_tail[_t]})"
                    )
                s.pending_insert_delta = {}
                # Design B: commit sq_oldest_unscanned change-detect values.
                for _tid in range(s.cfg_max_threads):
                    if s.pending_sq_oldest_unscanned_sent[_tid] is not None:
                        s.state_sq_oldest_unscanned_sent[_tid] = (
                            s.pending_sq_oldest_unscanned_sent[_tid]
                        )
                        s.pending_sq_oldest_unscanned_sent[_tid] = None
                # Batch 5: the set_phys_addr queue is NOT cleared here --
                # up_clear (@update_ff) runs BEFORE up_process_insert
                # (@update_once) in a tick; the consumer clears it right
                # after its drain loop.
                if s.pending_forward_processed:
                    s.pending_forward = False
                    s.pending_forward_processed = False
                    s.pending_forward_result_valid = False
                # Process set_reservation (Spec §3.9) — LR sets reservation per-thread
                if s.pending_set_reservation:
                    tid = s.pending_set_reservation_tid
                    s.state_reservation_valid[tid] = True
                    s.state_reservation_addr[tid] = (
                        s.pending_set_reservation_addr
                    )
                    s.state_reservation_pc[tid] = (
                        s.pending_set_reservation_pc  # rv64ua
                    )
                    s.pending_set_reservation = False
                # rv64ua (L1 fix): Process set_amo_data - scan per-entry
                # pending array and apply RMW new value + amo_data_ready.
                for _idx in range(s.cfg_sq_size):
                    if s.pending_amo_data_ready[_idx]:
                        entry = s.state_sq[_idx]
                        if entry["valid"]:
                            entry["store_data"] = s.pending_amo_data_new_val[
                                _idx
                            ]
                            entry["amo_data_ready"] = True
                            # P3 round-5 (G2a): set_amo_data is fired by LQCore
                            # at the AMO's LQ-completion — the same tick the
                            # AMO's mem-IQ slot is released via fu_real_complete.
                            # Mark wb_done so the SQ squash walk skips this
                            # entry even though its SQ `completed` is set later
                            # at store-ack (the Flavor B stale-identity window).
                            entry["wb_done"] = True
                        s.pending_amo_data_ready[_idx] = False
                # Process commit_stores (Spec §3.5) — set canWB for entries up
                # to the retiring head's allocation position (P7, ADR 0010;
                # pre-P7: seqnum <= youngest)
                # Per-thread partition walk (Spec §2.1)
                if s.pending_commit_stores:
                    tid = s.pending_commit_stores_tid
                    youngest = s.pending_commit_stores_youngest
                    _ret_pos = s.pending_commit_stores_pos
                    # P7: the seqnum fallback was REMOVED by directive — a
                    # canWB pass without the retiring position is a hard error.
                    if _ret_pos < 0:
                        raise RuntimeError(
                            "P7: commit_stores canWB pass without a retire "
                            f"position (pending_commit_stores_pos="
                            f"{_ret_pos}) — the seqnum fallback was removed "
                            "by directive"
                        )
                    base = tid * s.cfg_sq_per_thread
                    # BUGFIX (ring-wrap): guard on count > 0 and move
                    # break-on-tail to END of loop body. When head == tail
                    # and count > 0 (ring wrapped), a start-of-iteration
                    # check would break immediately, skipping all stores.
                    local_cmt_head = s.state_store_head[tid]
                    local_cmt_tail = s.state_store_tail[tid]
                    local_cmt_count = s.state_store_count[tid]
                    local_cmt_idx = local_cmt_head
                    if local_cmt_count > 0:
                        for offset in range(
                            s.cfg_sq_size // s.cfg_max_threads
                        ):
                            idx = base + local_cmt_idx
                            sq_entry = s.state_sq[idx]
                            # Revision 6 (2026-08-29, rv64ua lrsc): an SC's
                            # eligibility bit sc_released is RELEASE-ONLY (set by non_spec_release
                            # at the ROB head) — commit_stores must NOT set
                            # it, or the SC's D-Cache write could proceed
                            # before the canonical non-spec release (A)+(B).
                            if (
                                sq_entry["valid"]
                                and sq_entry.get("alloc_no", -1) <= _ret_pos
                                and not sq_entry["canWB"]
                            ):
                                # (chkassert 2026-09-30 REMOVED 2026-10-01,
                                # review M1: the original `assert not
                                # is_sc` overreached — the walk MAY meet a
                                # still-valid SC when commit precedes the
                                # ROB-head release (unit/E2E flows do
                                # exactly that). The block-level invariant
                                # is behavioral and enforced by the guard
                                # below: the walk NEVER grants an SC
                                # canWB; SC eligibility is sc_released
                                # only. SQStoreCL spec §1.6 revised to
                                # match.)
                                if not sq_entry["is_sc"]:
                                    sq_entry["canWB"] = True
                                    s.state_storesToWB[tid] += 1
                            local_cmt_idx = (
                                local_cmt_idx + 1
                            ) % s.cfg_sq_per_thread
                            if local_cmt_idx == local_cmt_tail:
                                break
                    s.pending_commit_stores = False
                # Process pending_store_inflight_clear — clear storesInFlight (TSO).
                # Uses a SEPARATE flag from pending_store_complete to avoid
                # ordering dependency with up_ff_store_complete (which consumes
                # pending_store_complete for batch-pop).  @update_ff block
                # ordering within a component is undefined, so each block must
                # have its own pending flag.
                # Batch 7: decrement the per-thread in-flight counter for
                # every queued ack (each ack = the thread's OLDEST in-flight
                # store — D-Cache completes a thread's stores in issue order,
                # spec §3.5 ack-ordering note). max(0,...) is defensive.
                for _clr_tid in s.pending_store_inflight_clear_queue:
                    s.state_storesInFlight[_clr_tid] = max(
                        0, s.state_storesInFlight[_clr_tid] - 1
                    )
                s.pending_store_inflight_clear_queue = []
                # LSQP-2: process squash entries — parent queues indices,
                # @update_ff invalidates + cleans up stale state.
                # R23/R_FV02: use range(cfg_sq_size) with break guard
                # BUGFIX: decrement state_store_count.  Without this,
                # free_sq_entries underflows (count stays high while entries
                # are invalid), blocking new store allocations and deadlocking
                # the pipeline.  Tail is NOT rolled back — squashed entries
                # become "holes" that are skipped by the alloc pointer.  This
                # wastes some SQ slots but avoids overwriting valid entries
                # that may exist between the squash point and the tail
                # (correct-path stores dispatched after the squash).
                n_squash = len(s.pending_squash_entries)
                squash_tid = None
                squash_count = 0
                for si in range(s.cfg_sq_size):
                    if si >= n_squash:
                        break
                    idx = s.pending_squash_entries[si]
                    _trap_cr = (
                        0 <= idx < s.cfg_sq_size
                        and s.pending_trap_credit_flag[idx]
                    )
                    if idx < s.cfg_sq_size and s.state_sq[idx]["valid"]:
                        e = s.state_sq[idx]
                        # Fix: decrement storesToWB for committed-but-unwritten
                        # stores that are being squashed.  Without this, the old
                        # storesToWB count persists after the entry is invalidated
                        # and a new store is inserted at the same index with
                        # canWB=False, creating a circular deadlock:
                        # storesToWB>0 -> iew_has_stores -> fence.i blocked ->
                        # can't commit new store -> canWB stays False.
                        # P5 trap-carrier release (option A, 2026-11-19):
                        # a trap-released carrier gets FULL storesToWB credit
                        # regardless of canWB/sc_released/is_squashed — its
                        # outstanding count (SC release / commit_stores) can
                        # never be credited by the writeback engine once the
                        # entry is gone, and leaving it latches
                        # iew_has_stores forever (P5 deadlock).  The credit
                        # applies iff the engine has not already processed the
                        # entry (¬issued ∧ ¬completed); clamped at 0.
                        if _trap_cr:
                            if not (
                                e.get("issued", False)
                                or e.get("completed", False)
                            ):
                                s.state_storesToWB[e["tid"]] = max(
                                    0, s.state_storesToWB[e["tid"]] - 1
                                )
                            # SQStoreCL §3.12 pair-kill for the carrier: the
                            # kill IS the RMW handshake resolution (the
                            # set_amo_data handshake is never coming), so
                            # every is_atomic entry reaches amo_data_ready
                            # exactly once — handshake OR pair-kill.
                            e["amo_data_ready"] = True
                            e["execute_resp_notified"] = True
                        elif e.get("canWB", False) and not e.get(
                            "completed", False
                        ):
                            s.state_storesToWB[e["tid"]] -= 1
                        e["valid"] = False
                        # IALIAS: sticky squash marker — a squashed store must
                        # never write memory even if a later path resurrects
                        # canWB.  Cleared only on fresh insert (entry reuse).
                        e["is_squashed"] = True
                        e["data_valid"] = False  # ADR 0027: reset on free
                        e["canWB"] = False
                        e["sc_released"] = False
                        e["issued"] = False
                        e["completed"] = False
                        e["dependents"] = [False] * s.cfg_lq_size
                        e["dependents_broadcast"] = False
                        squash_tid = e["tid"]
                        squash_count += 1
                if squash_count > 0 and squash_tid is not None:
                    s.state_store_count[squash_tid] -= squash_count
                if _LSQ_SQ_CHK:
                    for _si in range(n_squash):
                        _sqi = s.pending_squash_entries[_si]
                        if _sqi < s.cfg_sq_size:
                            _sqe = s.state_sq[_sqi]
                            assert not (
                                _sqe.get("canWB", False)
                                or _sqe.get("sc_released", False)
                            ), (
                                "squash ∩ write-engine eligibility != ∅ "
                                f"at SQ[{_sqi}] (canWB="
                                f"{_sqe.get('canWB')} "
                                f"sc_released="
                                f"{_sqe.get('sc_released')}) — spec "
                                "§3.11: squash clears both"
                            )
                # P5: clear the trap-release credit markers for the
                # processed indices (fresh markers come only from
                # trap_release; ordinary squash kills leave them False).
                for si in range(n_squash):
                    _sqi2 = s.pending_squash_entries[si]
                    if 0 <= _sqi2 < s.cfg_sq_size:
                        s.pending_trap_credit_flag[_sqi2] = False
                s.pending_squash_entries.clear()

                # G4: Process clear_reservation (Spec §3.7, ADR 0021 C4).
                # rv64ua: address-aware — only clear when the store's
                # reservation granule matches the reserved granule.
                if s.pending_clear_reservation:
                    clr_tid = s.pending_clear_reservation_tid
                    if s.state_reservation_valid[clr_tid]:
                        clr_granule = (
                            s.pending_clear_reservation_addr
                            & s.cfg_lrsc_reservation_mask
                        )
                        resv_granule = (
                            s.state_reservation_addr[clr_tid]
                            & s.cfg_lrsc_reservation_mask
                        )
                        if clr_granule == resv_granule:
                            s.state_reservation_valid[clr_tid] = False
                    s.pending_clear_reservation = False
                    s.pending_clear_reservation_tid = 0
                    s.pending_clear_reservation_addr = 0

                # ADR 0041: the fence_complete seqnum CAM (ADR 0029) is
                # DELETED — the placeholder is disabled by its trigger's
                # completion event (skip-writeback commit for FENCE;
                # disable_barrier for aq), not by CAM matching.

                # P1 class B: apply non_spec_release SC storesToWB increments
                # (buffered by up_process_insert; committed here so the
                # writeback engine sees the incremented counter).
                for wb_tid in range(s.cfg_max_threads):
                    if s.pending_non_spec_release_wb_tid[wb_tid]:
                        s.state_storesToWB[wb_tid] += 1
                        s.pending_non_spec_release_wb_tid[wb_tid] = False

                # LSQP-2 holes strategy: advance head past any holes (valid=False)
                # created by squash.  Holes are NOT counted (squash decremented
                # count), so just advance the head WITHOUT decrementing count.
                # This runs every cycle (independent of pending_store_complete)
                # to prevent holes from blocking the head indefinitely —
                # otherwise completed entries behind a hole can never be
                # batch-popped, deadlocking the SQ and stalling all stores.
                # Also advance storeWBIt in lockstep so the writeback engine
                # does not re-scan holes it already skipped.
                #
                # BUGFIX: state_store_head/tail/WBIt are LOCAL indices
                # (range 0..cfg_sq_per_thread-1).  state_sq is GLOBAL, so we
                # must add the per-thread base offset (= tid * cfg_sq_per_thread)
                # to access the correct partition.  Without this, for tid>0
                # the loop scans tid=0's partition and never finds the holes
                # in tid>0's partition — causing an infinite loop and block
                # test hang.  Mirrors the writeback engine pattern at line 924.
                for tid_h in range(s.cfg_max_threads):
                    base_h = tid_h * s.cfg_sq_per_thread
                    # R05/R21/R_FV01: bounded for-loop replaces while-loop.
                    # Bound is cfg_sq_size // cfg_max_threads (the partition
                    # size) — the head can advance at most partition-size
                    # times before the entire partition is scanned. Break
                    # exits when the head is valid or the partition is empty.
                    for _ in range(s.cfg_sq_size // s.cfg_max_threads):
                        if not (
                            s.state_store_count[tid_h] > 0
                            and not s.state_sq[
                                base_h + s.state_store_head[tid_h]
                            ]["valid"]
                        ):
                            break
                        head_idx_h = s.state_store_head[tid_h]
                        # Advance WBIt past the hole if it was pointing at it
                        if s.state_storeWBIt[tid_h] == head_idx_h:
                            s.state_storeWBIt[tid_h] = (
                                head_idx_h + 1
                            ) % s.cfg_sq_per_thread
                        s.state_store_head[tid_h] = (
                            head_idx_h + 1
                        ) % s.cfg_sq_per_thread
                    # If count reached 0 after skipping holes, reset WBIt to tail
                    if s.state_store_count[tid_h] == 0:
                        s.state_storeWBIt[tid_h] = s.state_store_tail[tid_h]

                # R14 merge: store-complete batch-pop (was up_ff_store_complete)
                if s.pending_store_complete:
                    tid = s.pending_store_complete_tid
                    base_pop = tid * s.cfg_sq_per_thread
                    popped = 0
                    for _ in range(s.cfg_sq_complete_pop_width):
                        if s.state_store_count[tid] == 0:
                            break
                        head_idx = s.state_store_head[tid]
                        head_entry = s.state_sq[base_pop + head_idx]
                        # LSQP-2 holes strategy: squash creates "holes" (valid=False)
                        # between head and tail.  Holes are NOT counted (squash
                        # decremented count), so skip them WITHOUT decrementing —
                        # just advance the head.  This prevents holes from
                        # blocking batch-pop of completed entries behind them.
                        if not head_entry["valid"]:
                            s.state_store_head[tid] = (
                                head_idx + 1
                            ) % s.cfg_sq_per_thread
                            continue
                        if not head_entry["completed"]:
                            break
                        # ADR 0028: done_notified gate removed (C5 fu_or_lsq_done scan eliminated).
                        # BUGFIX: state_sq access must use base_pop + head_idx
                        # (head_idx is LOCAL, state_sq is GLOBAL).  See note
                        # above on the hole-skipping loop.
                        s.state_sq[base_pop + head_idx]["valid"] = False
                        s.state_sq[base_pop + head_idx][
                            "data_valid"
                        ] = False  # ADR 0027: reset on free
                        s.state_sq[base_pop + head_idx]["completed"] = False
                        s.state_sq[base_pop + head_idx][
                            "has_stale_translation"
                        ] = False
                        s.state_sq[base_pop + head_idx][
                            "stale_retranslate_in_flight"
                        ] = False
                        s.state_store_head[tid] = (
                            head_idx + 1
                        ) % s.cfg_sq_per_thread
                        s.state_store_count[tid] -= 1
                        popped += 1
                        if s.state_store_count[tid] == 0:
                            s.state_storeWBIt[tid] = s.state_store_tail[tid]
                    if (
                        popped > 0
                        or s.state_store_count[tid] == 0
                        or not s.state_sq[base_pop + s.state_store_head[tid]][
                            "completed"
                        ]
                    ):
                        s.pending_store_complete = False

                # ADR 0041: fence-pop — free committed FENCE placeholders.
                # The skip-writeback path commits the placeholder without a
                # D-Cache ack (no storesInFlight), so pending_store_complete
                # never fires for it.  This per-tid pop (buffered by the skip
                # path) frees the head placeholder exactly like the batch-pop
                # frees an acked store: invalidate, advance head, decrement
                # count.  The placeholder is at the head when processed (TSO:
                # the writeback engine waits for older in-flight stores).
                for tid_f in range(s.cfg_max_threads):
                    if not s.pending_fence_pop_tid[tid_f]:
                        continue
                    base_f = tid_f * s.cfg_sq_per_thread
                    # R_FV02: bounded scan (partition size) — pop consecutive
                    # committed placeholders at the head (defensive: more than
                    # one cannot commit per cycle, but the loop is safe).
                    for _ in range(s.cfg_sq_size // s.cfg_max_threads):
                        if s.state_store_count[tid_f] == 0:
                            break
                        head_f = s.state_store_head[tid_f]
                        head_entry_f = s.state_sq[base_f + head_f]
                        if not (
                            head_entry_f["valid"]
                            and head_entry_f["completed"]
                            and head_entry_f["is_fence_store"]
                        ):
                            break
                        head_entry_f["valid"] = False
                        head_entry_f["completed"] = False
                        head_entry_f["issued"] = False
                        head_entry_f["barrier"] = False
                        s.state_store_head[tid_f] = (
                            head_f + 1
                        ) % s.cfg_sq_per_thread
                        s.state_store_count[tid_f] -= 1
                    if s.state_store_count[tid_f] == 0:
                        s.state_storeWBIt[tid_f] = s.state_store_tail[tid_f]
                    s.pending_fence_pop_tid[tid_f] = False

                # Recompute storesToWB from scratch: scan SQ for entries with
                # write-engine eligibility (canWB or sc_released, 2026-09-30
                # batch 10 — spec §3.10 walk predicate) and completed=False.
                # This is the authoritative count, fixing stale values from
                # entries that were squashed or popped before the writeback
                # engine could process them.
                for tid_r in range(s.cfg_max_threads):
                    base_r = tid_r * s.cfg_sq_per_thread
                    count_r = 0
                    for idx_r in range(s.cfg_sq_per_thread):
                        e = s.state_sq[base_r + idx_r]
                        if (
                            e["valid"]
                            and (
                                e.get("canWB", False)
                                or e.get("sc_released", False)
                            )
                            and not e.get("completed", False)
                        ):
                            count_r += 1
                    s.state_storesToWB[tid_r] = count_r

        s.up_clear = up_clear

        # R14 fix: up_ff_store_complete merged into up_clear's else branch.
        # Previously separate @update_ff blocks had undefined ordering;
        # single @update_ff guarantees sequential execution, eliminating the
        # need for decoupled pending flags.

    def line_trace(s):
        return "SQStoreCL"
