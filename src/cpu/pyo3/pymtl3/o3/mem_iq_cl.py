"""MemIQCL — Memory cluster IQ (ADR 0033 + ADR 0027/0028 STA/STD/LDA splitting).

Per-cluster IQ for memory ops. Tracks operand readiness via per-entry
consumer_mask (64-bit bit-vector) + pending_src_count (counter-based
wakeup). N×N age matrix selects oldest ready entry each cycle.

STA/STD/LDA splitting (kept from ADR 0027 — NOT legacy):
- Store instruction → creates STA + STD entries (2 entries, same seqnum)
  - STA/STD have NO phys-reg dest, bypass WriteBack (ADR 0030).
  - STA/STD deallocate at issue (first-issue) per ADR 0020 narrowed.
  - STA/STD have no consumers (consumer_mask stays 0).
- Load instruction → creates LDA entry (1 entry)
  - LDA has phys-reg dest, fires fu_real_complete via LSQ.
  - LDA marked issued=True at issue (NOT deallocated).
  - LDA deallocates at fu_real_complete (per ADR 0033 §9 Memory-Op Lifecycle).
- Other memory ops → 1 entry (uop_type=None), treated like LDA lifecycle.

ADR 0033 supersedes ADR 0028:
- dependGraph REMOVED → replaced by per-entry consumer_mask
- wb_wake_destreg REMOVED → replaced by fu_real_complete + wb_wakeup
- pending_wakeup_dests REMOVED → replaced by pending_wakeups + counter
- Eager squash invalidation REMOVED → replaced by issue-time detection (lazy)
- IQ entry lifecycle: "allocate at dispatch, deallocate at fu_real_complete"
  - EXCEPTION: STA/STD dealloc at issue (no phys-reg dest, no consumers)

5-Layer Design Pattern (mirrors IntIQCL):
  Layer 1: CalleeIfcCL methods → pending_*
  Layer 2-4: @update_once → select, issue, broadcast wakeup
  Layer 5: @update_ff → commit state_*, clear consumed slots
"""

import os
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

from .interfaces.dispatch_iq_ifc import IQDispatchReq
from .interfaces.iq_issue_ifc import (
    IQIssueReq,
    MemUopType,
)
from .params import O3Params as P


class MemIQCL(Component):
    """Memory cluster IQ with STA/STD/LDA decomposition (ADR 0027/0028/0033)."""

    def construct(
        s,
        cfg_iq_size=12,
        cfg_max_threads=P.MaxThreads,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_num_phys_regs=P.NumPhysIntRegs,  # Int for addr calc dest
        cfg_issue_width=1,
        cfg_cluster_base=24,  # ADR 0033 §1: Mem cluster global ID 24..35
    ):
        s.cfg_iq_size = cfg_iq_size
        s.cfg_max_threads = cfg_max_threads
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_num_phys_regs = cfg_num_phys_regs
        s.cfg_issue_width = cfg_issue_width
        s.cfg_cluster_base = cfg_cluster_base

        # -------------------------------------------------------------------
        # Persistent state (only @update_ff writes these).
        # R_FV12/R_FV04: const_func helpers for init (no comprehension).
        # -------------------------------------------------------------------
        def _make_entry():
            return {
                "valid": False,
                "inst": None,
                "tid": 0,
                "uop_type": None,  # 'STA', 'STD', 'LDA', or None
                "src_ready": [False] * s.cfg_max_src_regs,
                "all_srcs_ready": False,
                "is_non_spec": False,
                "seqnum": 0,
                "lq_idx": -1,
                "sq_idx": -1,
                # ADR 0033 fields (§3, §4, §9, §12)
                "consumer_mask": 0,  # 64-bit bit-vector
                "pending_src_count": 0,  # Counter: distinct producers
                "issued": False,  # True once issued to ReadOperand
                "acked_mask": 0,  # 64-bit: consumers already acked
                "last_ack_mask": 0,  # 64-bit: snapshot of most recent ack
                # STA/STD pairing (ADR 0020 narrowed + ADR 0033 §4 fix):
                # For STA entries, paired_idx = paired STD's local_idx.
                # For STD entries, paired_idx = paired STA's local_idx.
                # For other entries, paired_idx = -1.
                # Used to propagate increment_src_count, wb_wakeup, and
                # wb_nack from STA to its paired STD, since Dispatch only
                # registers STA as the consumer (iq_dispatch returns only
                # STA's local_idx for stores). Without this propagation,
                # STD's pending_src_count stays 0 and all_srcs_ready stays
                # False forever — store hangs (integration timeout).
                "paired_idx": -1,
                # Sticky per-entry squash flag (rv64ui-p-bge fix).
                # Set at INSERT time if seqnum > effective squash boundary,
                # OR at ic_squash time if existing entry has seqnum > boundary.
                # Once set, stays True until entry is deallocated (recycled).
                # This fixes the max_sn gap: late-arriving wrong-path entries
                # (from rename/decode, not in IQ at squash time) have seqnum
                # > max_sn and escape the dynamic boundary check. The per-entry
                # flag catches them at insert time. Recovery-path entries are
                # NOT marked because the boundary is cleared before they arrive
                # (wrong-path entries drain first).
                "squashed": False,
            }

        # cl_check: const_func
        def _make_state_entries():
            result = [None] * s.cfg_iq_size
            for i in range(s.cfg_iq_size):
                result[i] = _make_entry()
            return result

        # cl_check: const_func
        def _make_age_matrix():
            result = [None] * s.cfg_iq_size
            for i in range(s.cfg_iq_size):
                result[i] = [False] * s.cfg_iq_size
            return result

        s.state_entries = _make_state_entries()
        s.state_age_matrix = _make_age_matrix()
        s.state_squash_boundary = [0] * s.cfg_max_threads
        # Youngest seqnum in IQ at squash time. Entries with seqnum > boundary
        # AND seqnum <= squash_max_seqnum are pre-squash (should be drained as
        # NOPs). Entries with seqnum > squash_max_seqnum are post-squash (from
        # the redirect path, should NOT be squashed). Without this, the lazy
        # squash's static seqnum threshold incorrectly squashes new (post-squash)
        # entries because their seqnums are also > boundary (fetch's seqnum
        # counter is monotonic and not reset on squash).
        s.state_squash_max_seqnum = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Layer 1 pending: dispatch insert, squash delta
        # (set by CalleeIfcCL methods, consumed by @update_ff)
        #
        # pending_inserts: list of (primary_idx, secondary_idx_or_-1, req)
        #   - For stores: primary=STA idx, secondary=STD idx (2 slots)
        #   - For loads/other: primary=entry idx, secondary=-1 (1 slot)
        # -------------------------------------------------------------------
        s.pending_inserts = []
        s.pending_squash = [0] * s.cfg_max_threads
        s.pending_non_spec_release = 0
        # ADR 0033 §3: pending add_consumer ops (producer_local_idx, consumer_global_id)
        s.pending_add_consumers = []
        # ADR 0033 §4: pending increment_src_count ops (consumer_local_idx).
        # Each call increments the consumer's pending_src_count by 1, applied
        # in @update_ff. Dispatch calls this via IQ parent's iq_set_dependency
        # for each distinct producer of the consumer instruction.
        s.pending_increment_src_counts = []
        # ADR 0033 §9, §10: pending fu_real_complete ops (wakeup_mask, local_idx)
        s.pending_fu_real_completes = []
        # ADR 0033 §10: pending _wb_wakeup masks (broadcast from other clusters)
        s.pending_wakeups = []
        # ADR 0033 §12: pending fu_early_complete ops (wakeup_mask, local_idx)
        s.pending_fu_early_completes = []
        # ADR 0033 §12: pending fu_nack ops (nack_mask, local_idx)
        s.pending_fu_nacks = []
        # ADR 0033 §12: pending wb_nack masks (broadcast from other clusters)
        s.pending_nacks = []

        # -------------------------------------------------------------------
        # Pending ops: @update_once → @update_ff
        # @update_once reads state_*, computes what to issue, buffers here.
        # @update_ff applies the deferred state mutations.
        # -------------------------------------------------------------------
        # pending_issues: list of {"idx": int, "uop_type": str_or_None}
        #   uop_type stored so @update_ff section 1 can decide dealloc vs mark.
        s.pending_issues = []

        # -------------------------------------------------------------------
        # CallerIfcCL outputs
        # -------------------------------------------------------------------
        s.iq_issue = CallerIfcCL(Type=object)  # IQIssueReq
        # ADR 0033 §10: broadcast wakeup mask to IQ parent
        s.broadcast_wakeup = CallerIfcCL(Type=int)  # 64-bit wakeup mask
        # ADR 0033 §12: broadcast nack mask to IQ parent
        s.broadcast_nack = CallerIfcCL(Type=int)  # 64-bit nack mask

        # R32: Local helper wrapping external constructor.
        # cl_check: const_func
        def _make_iq_issue_req(
            inst, fu_idx, squashed, uop_type, lq_idx, sq_idx
        ):
            return IQIssueReq(
                inst=inst,
                fu_idx=fu_idx,
                squashed=squashed,
                uop_type=uop_type,
                lq_idx=lq_idx,
                sq_idx=sq_idx,
            )

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL (ADR 0033 §2 — batched)
        # Signature: iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]
        #
        # Combinational free-slot scan. For each req:
        #   - Store (is_store=True): needs 2 free slots (STA + STD)
        #     Returns the STA index (PRIMARY). STD index is internal.
        #   - Load/other: needs 1 free slot
        #     Returns the entry index.
        # No state mutation in method body — entries marked valid in @update_ff.
        # -------------------------------------------------------------------
        def _dispatch_method(reqs):
            indices = []
            for req in reqs:
                if req.is_store:
                    # Store: find 2 free slots for STA + STD
                    sta_idx = -1
                    std_idx = -1
                    for i in range(s.cfg_iq_size):
                        if s.state_entries[i]["valid"]:
                            continue
                        if i in indices:
                            continue
                        # Check not in pending_inserts (already allocated)
                        already_pending = False
                        for pidx, sidx, _preq in s.pending_inserts:
                            if pidx == i or sidx == i:
                                already_pending = True
                                break
                        if already_pending:
                            continue
                        if sta_idx < 0:
                            sta_idx = i
                            continue
                        if std_idx < 0:
                            std_idx = i
                            break
                    if sta_idx < 0 or std_idx < 0:
                        break  # not enough free slots for store
                    indices.append(sta_idx)
                    s.pending_inserts.append((sta_idx, std_idx, req))
                else:
                    # Load/other: find 1 free slot
                    found_idx = -1
                    for i in range(s.cfg_iq_size):
                        if s.state_entries[i]["valid"]:
                            continue
                        if i in indices:
                            continue
                        already_pending = False
                        for pidx, sidx, _preq in s.pending_inserts:
                            if pidx == i or sidx == i:
                                already_pending = True
                                break
                        if already_pending:
                            continue
                        found_idx = i
                        break
                    if found_idx < 0:
                        break  # no free slots
                    indices.append(found_idx)
                    s.pending_inserts.append((found_idx, -1, req))
            return indices

        def _dispatch_rdy():
            # Conservative: True iff at least 2 free slots (store needs 2).
            # Counts both valid entries AND pending_inserts (not yet committed).
            used = 0
            for i in range(s.cfg_iq_size):
                if s.state_entries[i]["valid"]:
                    used += 1
            # Each pending_insert takes 1 (load) or 2 (store) slots —
            # upper-bound by counting 2 per pending_insert (conservative).
            pending_slots = 0
            for pidx, sidx, _preq in s.pending_inserts:
                pending_slots += 1
                if sidx >= 0:
                    pending_slots += 1
            free = s.cfg_iq_size - used - pending_slots
            return free >= 2

        s.iq_dispatch = CalleeIfcCL(
            method=_dispatch_method,
            rdy=_dispatch_rdy,
        )

        # -------------------------------------------------------------------
        # Query: _free_count() -> int
        # Returns the number of free slots considering both committed
        # state_entries and pending_inserts (stores use 2 slots: STA+STD).
        # Used by Dispatch's per-cluster batch collection to avoid
        # over-commitment (see int_iq_cl.py for the full rationale).
        # -------------------------------------------------------------------
        def _free_count():
            used = 0
            for i in range(s.cfg_iq_size):
                if s.state_entries[i]["valid"]:
                    used += 1
            pending_slots = 0
            for pidx, sidx, _preq in s.pending_inserts:
                pending_slots += 1
                if sidx >= 0:
                    pending_slots += 1
            return s.cfg_iq_size - used - pending_slots

        s._free_count = _free_count

        # -------------------------------------------------------------------
        # Layer 1: add_consumer CalleeIfcCL (ADR 0033 §3)
        # Signature: add_consumer(producer_local_idx, consumer_global_id) -> None
        # Sets bit `consumer_global_id` in producer's consumer_mask.
        # Only meaningful for LDA entries (STA/STD have no consumers).
        # -------------------------------------------------------------------
        def _add_consumer_method(producer_local_idx, consumer_global_id):
            # ADR 0033 §3, §7: Don't check state_entries[idx]["valid"] here —
            # the producer entry might have been inserted via iq_dispatch in
            # the same cycle (same-dispatch-batch producer resolved via
            # intra_batch_shadow in Dispatch). The entry is still in
            # pending_inserts, not yet committed to state. The @update_ff
            # block applies inserts (section 1) BEFORE add_consumer (section
            # 3b), so the entry will be valid by the time the consumer bit
            # is set. The @update_ff block also re-checks validity defensively.
            if 0 <= producer_local_idx < s.cfg_iq_size:
                s.pending_add_consumers.append(
                    (producer_local_idx, consumer_global_id)
                )

        def _add_consumer_rdy():
            return True

        s.add_consumer = CalleeIfcCL(
            method=_add_consumer_method,
            rdy=_add_consumer_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: increment_src_count CalleeIfcCL (ADR 0033 §4, §5)
        # Signature: increment_src_count(consumer_local_idx: int) -> None
        # Increments the consumer's pending_src_count by 1, applied in
        # @update_ff. Called by IQ parent (which received iq_set_dependency
        # from Dispatch) for each distinct producer of the consumer.
        # Only meaningful for LDA entries (STA/STD have no consumers).
        # -------------------------------------------------------------------
        def _increment_src_count_method(consumer_local_idx):
            if 0 <= consumer_local_idx < s.cfg_iq_size:
                # ADR 0033 §4, §5: Don't check state_entries[idx]["valid"]
                # here — the consumer entry was just inserted via iq_dispatch
                # in the same cycle (still in pending_inserts, not yet
                # committed to state). The @update_ff block applies inserts
                # (section 1) BEFORE increments (section 3b'), so the entry
                # will be valid by the time the increment is applied. The
                # @update_ff block also re-checks validity defensively.
                s.pending_increment_src_counts.append(consumer_local_idx)

        def _increment_src_count_rdy():
            return True

        s.increment_src_count = CalleeIfcCL(
            method=_increment_src_count_method,
            rdy=_increment_src_count_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fu_real_complete CalleeIfcCL (ADR 0033 §9, §10)
        # Signature: fu_real_complete(producer_local_idx) -> None
        # Reads producer's consumer_mask & ~acked_mask combinationally,
        # captures the wakeup_mask, buffers (wakeup_mask, local_idx) for
        # @update_ff (dealloc LDA entry).
        # For STA/STD (already deallocated at issue), entry is invalid → no-op.
        #
        # ADR 0033 §10: Fire broadcast_wakeup IMMEDIATELY here. The previous
        # design buffered the mask in pending_fu_real_completes and fired
        # broadcast_wakeup from up_fu_complete (@update_once). However, the
        # M(s.fu_real_complete) < U(up_fu_complete) constraint is not respected
        # for cross-component method calls (FUPool's up_fire_completions calls
        # fu_real_complete), causing up_fu_complete to run BEFORE this method
        # appends to the list. Firing here ensures the wakeup propagates in
        # the same @update_once phase. Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        def _fu_real_complete_method(producer_local_idx):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry["valid"]:
                    wakeup_mask = entry["consumer_mask"] & ~entry["acked_mask"]
                    # Same-cycle add_consumer race fix (see int_iq_cl.py)
                    for aci in range(len(s.pending_add_consumers)):
                        p_idx, c_g_id = s.pending_add_consumers[aci]
                        if p_idx == producer_local_idx:
                            wakeup_mask |= (1 << c_g_id) & ~entry["acked_mask"]
                    if wakeup_mask and s.broadcast_wakeup.rdy():
                        s.broadcast_wakeup(wakeup_mask)
                    # Buffer (wakeup_mask, local_idx) for @update_ff section 3c
                    # to deallocate the LDA entry. Mask is redundant with the
                    # broadcast above but kept for the dealloc path.
                    s.pending_fu_real_completes.append(
                        (wakeup_mask, producer_local_idx)
                    )

        def _fu_real_complete_rdy():
            return True

        s.fu_real_complete = CalleeIfcCL(
            method=_fu_real_complete_method,
            rdy=_fu_real_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: wb_wakeup CalleeIfcCL (ADR 0033 §10)
        # Signature: wb_wakeup(wakeup_mask: int) -> None
        # Receives wakeup broadcast from IQ parent. Buffers mask for
        # @update_ff to decrement pending_src_count on matching entries.
        # -------------------------------------------------------------------
        def _wb_wakeup_method(wakeup_mask):
            s.pending_wakeups.append(wakeup_mask)

        def _wb_wakeup_rdy():
            return True

        s.wb_wakeup = CalleeIfcCL(
            method=_wb_wakeup_method,
            rdy=_wb_wakeup_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fu_early_complete CalleeIfcCL (ADR 0033 §12)
        # Signature: fu_early_complete(producer_local_idx) -> None
        # Reads producer's consumer_mask, captures wakeup_mask, buffers
        # (wakeup_mask, local_idx) for @update_ff (snapshot last_ack_mask +
        # set acked_mask).
        #
        # Fire broadcast_wakeup directly here (see _fu_real_complete_method
        # for explanation of why this is done here instead of in
        # up_fu_early_complete @update_once). Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        def _fu_early_complete_method(producer_local_idx):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry["valid"]:
                    wakeup_mask = entry["consumer_mask"]
                    # Same-cycle add_consumer race fix (see int_iq_cl.py)
                    for aci in range(len(s.pending_add_consumers)):
                        p_idx, c_g_id = s.pending_add_consumers[aci]
                        if p_idx == producer_local_idx:
                            wakeup_mask |= 1 << c_g_id
                    if wakeup_mask and s.broadcast_wakeup.rdy():
                        s.broadcast_wakeup(wakeup_mask)
                    s.pending_fu_early_completes.append(
                        (wakeup_mask, producer_local_idx)
                    )

        def _fu_early_complete_rdy():
            return True

        s.fu_early_complete = CalleeIfcCL(
            method=_fu_early_complete_method,
            rdy=_fu_early_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: fu_nack CalleeIfcCL (ADR 0033 §12)
        # Signature: fu_nack(producer_local_idx) -> None
        # Reads producer's last_ack_mask (snapshot from previous ack — NOT
        # current consumer_mask), captures nack_mask, buffers (nack_mask,
        # local_idx) for @update_ff (clear acked_mask).
        #
        # Fire broadcast_nack directly here (see _fu_real_complete_method
        # for explanation of why this is done here instead of in
        # up_fu_nack @update_once). Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        def _fu_nack_method(producer_local_idx):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry["valid"]:
                    nack_mask = entry["last_ack_mask"]
                    if nack_mask and s.broadcast_nack.rdy():
                        s.broadcast_nack(nack_mask)
                    s.pending_fu_nacks.append((nack_mask, producer_local_idx))

        def _fu_nack_rdy():
            return True

        s.fu_nack = CalleeIfcCL(
            method=_fu_nack_method,
            rdy=_fu_nack_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: wb_nack CalleeIfcCL (ADR 0033 §12)
        # Signature: wb_nack(nack_mask: int) -> None
        # Receives nack broadcast from IQ parent. Buffers mask for
        # @update_ff to increment pending_src_count on matching entries.
        # -------------------------------------------------------------------
        def _wb_nack_method(nack_mask):
            s.pending_nacks.append(nack_mask)

        def _wb_nack_rdy():
            return True

        s.wb_nack = CalleeIfcCL(
            method=_wb_nack_method,
            rdy=_wb_nack_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL
        # -------------------------------------------------------------------
        def _squash_method(seqnum, tid):
            s.pending_squash[tid] = seqnum

        def _squash_rdy():
            for tid in range(s.cfg_max_threads):
                if s.pending_squash[tid] > 0:
                    return False
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method,
            rdy=_squash_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: scheduleNonSpec CalleeIfcCL (Commit → IQ)
        # MemIQ: non-spec instructions don't route here; stub is a no-op.
        # -------------------------------------------------------------------
        def _non_spec_method(seqnum):
            pass

        def _non_spec_rdy():
            return True

        s.scheduleNonSpec = CalleeIfcCL(
            method=_non_spec_method,
            rdy=_non_spec_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 2-4: @update_once — select + issue (reads state_* only)
        #
        # ADR 0033 §9: Skip entries with issued=True (already issued, waiting
        # for fu_real_complete). Issued entries do NOT participate in age
        # ordering (don't block younger entries).
        # -------------------------------------------------------------------
        @update_once
        def up_process():
            # Squash + dependency-honoring drain: squashed entries (seqnum >
            # boundary) issue as NOPs but STILL honor source dependencies
            # (all_srcs_ready must be True). This reuses the existing
            # dependency wakeup logic — when a squashed producer completes
            # (as a NOP), it broadcasts its consumer_mask and wakes its
            # consumers normally. The dependency chain is acyclic (producers
            # have smaller seqnums), so every squashed entry eventually wakes
            # when its oldest non-squashed ancestor completes. This avoids
            # the need for a cross-IQ stale consumer_mask cleanup bus: by
            # the time a consumer drains and frees its slot, its producer
            # has already deallocated and cleared its own consumer_mask.
            #
            # BUGFIX (rv64ui-p-bge): Compute EFFECTIVE squash boundary
            # considering BOTH pending_squash (same-cycle, set by ic_squash)
            # AND state_squash_boundary (committed by @update_ff). Without
            # this, a 1-cycle race allows issuing squashed instructions.
            # See int_iq_cl.py for detailed comment.
            _eff_bnd = [0] * s.cfg_max_threads
            _eff_max_sn = [0] * s.cfg_max_threads
            for _tid in range(s.cfg_max_threads):
                if s.pending_squash[_tid] > 0:
                    _eff_bnd[_tid] = s.pending_squash[_tid]
                    _eff_max_sn[_tid] = 0x7FFFFFFF
                else:
                    _eff_bnd[_tid] = s.state_squash_boundary[_tid]
                    _eff_max_sn[_tid] = s.state_squash_max_seqnum[_tid]
            claimed = [False] * s.cfg_iq_size
            for _ in range(s.cfg_issue_width):
                best_idx = -1
                for i in range(s.cfg_iq_size):
                    if claimed[i]:
                        continue
                    entry = s.state_entries[i]
                    if not entry["valid"] or entry["issued"]:
                        continue
                    if entry["is_non_spec"]:
                        continue
                    # Honor source dependencies for ALL entries (including
                    # squashed). Squashed entries still wait for producers
                    # so that producers deallocate (clearing their
                    # consumer_mask) before the consumer's slot is recycled.
                    if not entry["all_srcs_ready"]:
                        continue
                    is_oldest = True
                    for j in range(s.cfg_iq_size):
                        if (
                            j != i
                            and s.state_entries[j]["valid"]
                            and not s.state_entries[j]["issued"]
                        ):
                            j_entry = s.state_entries[j]
                            # Age ordering uses readiness only — squashed
                            # entries participate only when ready (honoring
                            # dependencies, same as non-squashed).
                            j_eligible = j_entry["all_srcs_ready"]
                            if (
                                not claimed[j]
                                and j_eligible
                                and s.state_age_matrix[j][i]
                            ):
                                is_oldest = False
                                break
                    if is_oldest:
                        best_idx = i
                        break
                if best_idx < 0:
                    break
                if not s.iq_issue.rdy():
                    break
                claimed[best_idx] = True
                entry = s.state_entries[best_idx]
                # Squash check at issue time.
                # rv64ui-p-bge fix: check sticky per-entry "squashed" flag
                # FIRST (catches late-arriving wrong-path entries). Fall back
                # to dynamic boundary check for same-cycle ic_squash case
                # (entries not yet marked by @update_ff).
                tid = entry["tid"]
                squashed = entry.get("squashed", False)
                if not squashed and entry["inst"] and _eff_bnd[tid] > 0:
                    bnd = _eff_bnd[tid]
                    max_sn = _eff_max_sn[tid]
                    if bnd < entry["inst"].seqnum <= max_sn:
                        squashed = True
                # Map uop_type string to MemUopType enum
                uop_str = entry.get("uop_type")
                uop = MemUopType.NONE
                if uop_str == "STA":
                    uop = MemUopType.STA
                elif uop_str == "STD":
                    uop = MemUopType.STD
                elif uop_str == "LDA":
                    uop = MemUopType.LDA
                # Issue via CallerIfcCL (combinational — same cycle)
                s.iq_issue(
                    _make_iq_issue_req(
                        inst=entry["inst"],
                        fu_idx=0,
                        squashed=squashed,
                        uop_type=uop,
                        lq_idx=entry.get("lq_idx", -1),
                        sq_idx=entry.get("sq_idx", -1),
                    )
                )
                # Buffer issue op for @update_ff section 1.
                # STA/STD: dealloc-at-issue; LDA/other: mark issued=True.
                s.pending_issues += [
                    {
                        "idx": best_idx,
                        "uop_type": uop_str,
                    }
                ]

        s.up_process = up_process

        # -------------------------------------------------------------------
        # Layer 4: @update_once — (REMOVED) fire broadcast_wakeup for fu_real_completes
        #
        # ADR 0033 §10: The wakeup broadcast is now fired directly in
        # _fu_real_complete_method (Layer 1, called synchronously from
        # FUPool's up_fire_completions). The previous design buffered the
        # mask in pending_fu_real_completes and fired broadcast_wakeup
        # from this @update_once block. However, pymtl3's constraint
        # M(s.fu_real_complete) < U(up_fu_complete) was not respected for
        # cross-component method calls, causing up_fu_complete to run
        # BEFORE _fu_real_complete_method appended to the list. This left
        # pending_fu_real_completes always empty when up_fu_complete ran,
        # so broadcast_wakeup was never fired. The fix is to fire
        # broadcast_wakeup directly in _fu_real_complete_method, which is
        # guaranteed to run during FUPool's up_fire_completions (@update_once).
        #
        # This block is kept as a no-op to preserve the @update_once
        # registration (and the M<U constraint which is now vacuous).
        # The entry dealloc still happens in @update_ff section 3c.
        # Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        @update_once
        def up_fu_complete():
            pass

        s.up_fu_complete = up_fu_complete

        # -------------------------------------------------------------------
        # Layer 4: @update_once — (REMOVED) fire broadcast_wakeup for fu_early_completes
        #
        # ADR 0033 §12: The wakeup broadcast is now fired directly in
        # _fu_early_complete_method (see _fu_real_complete_method for
        # explanation). This block is kept as a no-op to preserve the
        # @update_once registration. The acked_mask/last_ack_mask mutations
        # are committed by @update_ff section 3e. Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        @update_once
        def up_fu_early_complete():
            pass

        s.up_fu_early_complete = up_fu_early_complete

        # -------------------------------------------------------------------
        # Layer 4: @update_once — (REMOVED) fire broadcast_nack for fu_nacks
        #
        # ADR 0033 §12: The nack broadcast is now fired directly in
        # _fu_nack_method (see _fu_real_complete_method for explanation).
        # This block is kept as a no-op to preserve the @update_once
        # registration. The acked_mask clear is committed by @update_ff 3f.
        # Mirrors int_iq_cl.py fix.
        # -------------------------------------------------------------------
        @update_once
        def up_fu_nack():
            pass

        s.up_fu_nack = up_fu_nack

        # -------------------------------------------------------------------
        # Layer 5: @update_ff — apply all deferred state mutations
        #
        # Order:
        #   1. STA/STD dealloc-at-issue; LDA mark issued=True
        #   2. (REMOVED) legacy dependGraph wakeup
        #   3. Apply dispatch inserts (STA/STD/LDA splitting, init ADR 0033 fields)
        #   3b. Apply add_consumer ops (set bits in consumer_mask — only LDA)
        #   3c. Apply fu_real_complete deallocs (deallocate LDA entries)
        #   3d. Apply wb_wakeup decrements (decrement pending_src_count)
        #   3e. Apply fu_early_complete (set acked_mask, snapshot last_ack_mask)
        #   3f. Apply fu_nack (clear acked_mask)
        #   3g. Apply wb_nack increments (increment pending_src_count)
        #   4. Non-spec release (stub — MemIQ non-spec don't route here)
        #   5. Set squash boundary ONLY (lazy squash — NO eager invalidation)
        #   6. Auto-clear boundary when IQ empty for tid
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                s.state_entries = _make_state_entries()
                s.state_age_matrix = _make_age_matrix()
                s.state_squash_boundary = [0] * s.cfg_max_threads
                s.state_squash_max_seqnum = [0] * s.cfg_max_threads
                s.pending_inserts = []
                s.pending_squash = [0] * s.cfg_max_threads
                s.pending_issues = []
                s.pending_non_spec_release = 0
                s.pending_add_consumers = []
                s.pending_increment_src_counts = []
                s.pending_fu_real_completes = []
                s.pending_wakeups = []
                s.pending_fu_early_completes = []
                s.pending_fu_nacks = []
                s.pending_nacks = []
            else:
                # --- 1. STA/STD dealloc-at-issue; LDA mark issued=True ---
                # ADR 0020 narrowed: STA/STD deallocate at first-issue (no
                # phys-reg dest, bypass WriteBack, no consumers — safe).
                # ADR 0033 §9: LDA entries mark issued=True (NOT deallocated).
                # The entry survives to retain consumer_mask for wakeup
                # broadcast at fu_real_complete time (fired by LSQ).
                for pi in range(s.cfg_iq_size):
                    if pi >= len(s.pending_issues):
                        break
                    issue_op = s.pending_issues[pi]
                    idx = issue_op["idx"]
                    uop_str = issue_op["uop_type"]
                    entry = s.state_entries[idx]
                    if uop_str == "STA" or uop_str == "STD":
                        # STA/STD: dealloc at issue
                        entry["valid"] = False
                        entry["inst"] = None
                        entry["uop_type"] = None
                        entry["issued"] = False
                        entry["consumer_mask"] = 0
                        entry["acked_mask"] = 0
                        entry["last_ack_mask"] = 0
                        # Clear age_matrix row and col
                        for j in range(s.cfg_iq_size):
                            s.state_age_matrix[idx][j] = False
                            s.state_age_matrix[j][idx] = False
                    else:
                        # LDA / other: mark issued=True (don't dealloc)
                        entry["issued"] = True
                s.pending_issues.clear()

                # --- 2. (REMOVED) Apply wakeups ---
                # ADR 0033 §15: Legacy dependGraph-based wakeup application
                # REMOVED. Wakeup is now counter-based via wb_wakeup
                # (section 3d below) + pending_src_count decrement.

                # --- 3. Apply dispatch inserts (STA/STD/LDA splitting) ---
                # pending_inserts: list of (primary_idx, secondary_idx, req)
                #   - Store: primary=STA idx, secondary=STD idx
                #   - Load/other: primary=entry idx, secondary=-1
                for _ins_idx in range(len(s.pending_inserts)):
                    primary_idx, secondary_idx, req = s.pending_inserts[
                        _ins_idx
                    ]
                    seqnum = req.inst.seqnum if req.inst else 0
                    tid = req.inst.tid if req.inst else 0
                    _sb = getattr(s, "_sb_ref", None)
                    nps = len(req.phys_src_reg) if req.phys_src_reg else 0

                    if req.is_store:
                        # Insert STA at primary_idx
                        _init_entry(
                            s, primary_idx, req, "STA", seqnum, tid, _sb, nps
                        )
                        # Update age matrix for STA (before STD is inserted,
                        # so STA becomes younger than existing entries only).
                        _update_age_matrix(s, primary_idx)
                        # Insert STD at secondary_idx
                        _init_entry(
                            s, secondary_idx, req, "STD", seqnum, tid, _sb, nps
                        )
                        # Update age matrix for STD (STA is already valid;
                        # STA marked older than STD — preserves store ordering).
                        _update_age_matrix(s, secondary_idx)
                        # Set STA/STD pairing so STA can propagate
                        # increment_src_count, wb_wakeup, and wb_nack to
                        # its paired STD (Dispatch only registers STA as the
                        # consumer; STD would otherwise never be woken up).
                        s.state_entries[primary_idx][
                            "paired_idx"
                        ] = secondary_idx
                        s.state_entries[secondary_idx][
                            "paired_idx"
                        ] = primary_idx
                    elif req.is_load:
                        # Insert LDA at primary_idx
                        _init_entry(
                            s, primary_idx, req, "LDA", seqnum, tid, _sb, nps
                        )
                        _update_age_matrix(s, primary_idx)
                    else:
                        # Other memory op (uop_type=None) — treat like LDA lifecycle
                        _init_entry(
                            s, primary_idx, req, None, seqnum, tid, _sb, nps
                        )
                        _update_age_matrix(s, primary_idx)
                s.pending_inserts.clear()

                # --- 3b. Apply add_consumer ops (ADR 0033 §3) ---
                # For each (producer_local_idx, consumer_global_id), set bit
                # consumer_global_id in the producer's consumer_mask.
                # Only meaningful for LDA entries (STA/STD have no consumers).
                for aci in range(len(s.pending_add_consumers)):
                    p_idx, c_g_id = s.pending_add_consumers[aci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry["valid"]:
                            entry["consumer_mask"] |= 1 << c_g_id
                s.pending_add_consumers.clear()

                # --- 3b'. Apply increment_src_count ops (ADR 0033 §4, §5) ---
                # For each consumer_local_idx, increment pending_src_count.
                # Dispatch calls increment_src_count once per distinct
                # producer of the consumer (after dedup). If count > 0,
                # clear all_srcs_ready (the entry is not yet eligible).
                #
                # STA/STD pairing fix: Dispatch only registers STA as the
                # consumer (iq_dispatch returns only STA's local_idx for
                # stores). When STA's count is incremented, also increment
                # the paired STD's count so STD can be woken up when the
                # producer completes. Without this, STD's pending_src_count
                # stays 0 and all_srcs_ready stays False forever.
                for ici in range(len(s.pending_increment_src_counts)):
                    c_idx = s.pending_increment_src_counts[ici]
                    if 0 <= c_idx < s.cfg_iq_size:
                        entry = s.state_entries[c_idx]
                        if entry["valid"]:
                            entry["pending_src_count"] += 1
                            if entry["pending_src_count"] > 0:
                                entry["all_srcs_ready"] = False
                            # STA→STD propagation: also increment paired STD
                            if entry["uop_type"] == "STA":
                                p_idx = entry["paired_idx"]
                                if 0 <= p_idx < s.cfg_iq_size:
                                    p_entry = s.state_entries[p_idx]
                                    if p_entry["valid"]:
                                        p_entry["pending_src_count"] += 1
                                        if p_entry["pending_src_count"] > 0:
                                            p_entry["all_srcs_ready"] = False
                s.pending_increment_src_counts.clear()

                # --- 3c. Apply fu_real_complete deallocs (ADR 0033 §9, §10) ---
                # Deallocate the producer's entry (LDA). The wakeup broadcast
                # is fired by up_fu_complete (@update_once) using the captured
                # mask. This block CLEARS pending_fu_real_completes after
                # deallocating (BUGFIX: was previously cleared in
                # up_fu_complete @update_once, but pymtl3 runs @update_once
                # BEFORE @update_ff, so section 3c never saw any entries).
                for fci in range(len(s.pending_fu_real_completes)):
                    _wakeup_mask, p_idx = s.pending_fu_real_completes[fci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry["valid"]:
                            entry["valid"] = False
                            entry["inst"] = None
                            entry["uop_type"] = None
                            entry["issued"] = False
                            entry["consumer_mask"] = 0
                            entry["acked_mask"] = 0
                            entry["last_ack_mask"] = 0
                            for j in range(s.cfg_iq_size):
                                s.state_age_matrix[p_idx][j] = False
                                s.state_age_matrix[j][p_idx] = False
                s.pending_fu_real_completes.clear()

                # --- 3d. Apply wb_wakeup decrements (ADR 0033 §4, §10) ---
                # For each pending wakeup_mask, iterate valid entries; if
                # entry's global ID bit is set in the mask, decrement
                # pending_src_count. If count reaches 0, set all_srcs_ready.
                #
                # STA/STD pairing fix: when STA's count is decremented, also
                # decrement the paired STD's count (mirrors section 3b').
                for wi in range(len(s.pending_wakeups)):
                    wakeup_mask = s.pending_wakeups[wi]
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if not entry["valid"]:
                            continue
                        my_global_id = s.cfg_cluster_base + i
                        if wakeup_mask & (1 << my_global_id):
                            if entry["pending_src_count"] > 0:
                                entry["pending_src_count"] -= 1
                                if entry["pending_src_count"] == 0:
                                    if not entry["issued"]:
                                        entry["all_srcs_ready"] = True
                            # STA→STD propagation: also decrement paired STD
                            if entry["uop_type"] == "STA":
                                p_idx = entry["paired_idx"]
                                if 0 <= p_idx < s.cfg_iq_size:
                                    p_entry = s.state_entries[p_idx]
                                    if (
                                        p_entry["valid"]
                                        and p_entry["pending_src_count"] > 0
                                    ):
                                        p_entry["pending_src_count"] -= 1
                                        if p_entry["pending_src_count"] == 0:
                                            if not p_entry["issued"]:
                                                p_entry["all_srcs_ready"] = (
                                                    True
                                                )
                s.pending_wakeups.clear()

                # --- 3e. Apply fu_early_complete (ADR 0033 §12) ---
                # For each (wakeup_mask, local_idx): snapshot last_ack_mask
                # = wakeup_mask and set acked_mask bits.
                # BUGFIX: Clear pending_fu_early_completes here (was
                # previously cleared in up_fu_early_complete @update_once).
                for eci in range(len(s.pending_fu_early_completes)):
                    wakeup_mask, p_idx = s.pending_fu_early_completes[eci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry["valid"]:
                            entry["last_ack_mask"] = wakeup_mask
                            entry["acked_mask"] |= wakeup_mask
                s.pending_fu_early_completes.clear()

                # --- 3f. Apply fu_nack (ADR 0033 §12) ---
                # For each (nack_mask, local_idx): clear acked_mask bits.
                # BUGFIX: Clear pending_fu_nacks here (was previously
                # cleared in up_fu_nack @update_once).
                for nci in range(len(s.pending_fu_nacks)):
                    _nack_mask, p_idx = s.pending_fu_nacks[nci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry["valid"]:
                            entry["acked_mask"] = 0
                s.pending_fu_nacks.clear()

                # --- 3g. Apply wb_nack increments (ADR 0033 §12) ---
                # For each pending nack_mask, iterate valid entries; if entry's
                # global ID bit is set in the mask, increment pending_src_count.
                #
                # STA/STD pairing fix: when STA's count is incremented, also
                # increment the paired STD's count (mirrors sections 3b'/3d).
                for ni in range(len(s.pending_nacks)):
                    nack_mask = s.pending_nacks[ni]
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if not entry["valid"]:
                            continue
                        my_global_id = s.cfg_cluster_base + i
                        if nack_mask & (1 << my_global_id):
                            entry["pending_src_count"] += 1
                            if entry["all_srcs_ready"] and not entry["issued"]:
                                entry["all_srcs_ready"] = False
                            # STA→STD propagation: also increment paired STD
                            if entry["uop_type"] == "STA":
                                p_idx = entry["paired_idx"]
                                if 0 <= p_idx < s.cfg_iq_size:
                                    p_entry = s.state_entries[p_idx]
                                    if p_entry["valid"]:
                                        p_entry["pending_src_count"] += 1
                                        if (
                                            p_entry["all_srcs_ready"]
                                            and not p_entry["issued"]
                                        ):
                                            p_entry["all_srcs_ready"] = False
                s.pending_nacks.clear()

                # --- 4. Non-spec release (stub — MemIQ non-spec don't route) ---
                if s.pending_non_spec_release > 0:
                    s.pending_non_spec_release = 0

                # --- 5. Apply squash: set boundary ONLY (ADR 0033 lazy squash) ---
                # ADR 0033 §15 + Dependencies: Eager invalidation is REMOVED.
                # Squashed entries stay in the IQ (valid=True) and issue as
                # NOPs with squashed=True at issue time. This is required for
                # §14 NACKed-entry-pinning: a squashed producer's consumer_mask
                # must be readable for wakeup broadcast when it eventually
                # issues and fires fu_real_complete.
                #
                # BUGFIX: Also snapshot the youngest seqnum currently in the IQ
                # (state_squash_max_seqnum). Post-squash entries (from the
                # redirect path) have seqnum > max_seqnum and must NOT be
                # squashed. Without this, the static seqnum threshold
                # (seqnum > boundary) incorrectly squashes new entries because
                # fetch's seqnum counter is monotonic and never resets.
                _squash_this_cycle = [False] * s.cfg_max_threads
                for tid in range(s.cfg_max_threads):
                    if s.pending_squash[tid] > 0:
                        s.state_squash_boundary[tid] = s.pending_squash[tid]
                        # Snapshot youngest seqnum of pre-squash entries
                        max_sn = 0
                        for i in range(s.cfg_iq_size):
                            e = s.state_entries[i]
                            if (
                                e["valid"]
                                and e["tid"] == tid
                                and e["seqnum"] > s.pending_squash[tid]
                                and e["seqnum"] > max_sn
                            ):
                                max_sn = e["seqnum"]
                        s.state_squash_max_seqnum[tid] = max_sn
                        # rv64ui-p-bge fix: Set sticky per-entry squashed flag
                        # for EXISTING entries at ic_squash time. Entries with
                        # seqnum > boundary are all pre-squash at ic_squash time
                        # (post-squash entries haven't been fetched/dispatched
                        # yet), so no max_sn upper bound is needed here.
                        #
                        # Without this, an older wrong-path entry that survives
                        # a boundary UPDATE (from a newer mispredict) escapes
                        # the dynamic boundary check at issue time. The dynamic
                        # check uses the CURRENT boundary, which may have been
                        # updated to a NEWER (larger) seqnum. Since the older
                        # wrong-path entry has seqnum < new_boundary, the check
                        # `boundary < seqnum` fails, and the entry issues with
                        # squashed=False — firing a stale mispredict that
                        # redirects fetch to a wrong path.
                        #
                        # The per-entry flag is sticky: once set, it persists
                        # until the entry is deallocated (recycled), surviving
                        # any number of boundary updates.
                        for i in range(s.cfg_iq_size):
                            e = s.state_entries[i]
                            if (
                                e["valid"]
                                and e["tid"] == tid
                                and e["seqnum"] > s.pending_squash[tid]
                            ):
                                e["squashed"] = True
                        s.pending_squash[tid] = 0
                        _squash_this_cycle[tid] = True

                # --- 6. Auto-clear squash boundary when all squashed entries drained ---
                # Squash fix: clear boundary when no PRE-SQUASH entries remain
                # (entries with boundary < seqnum <= squash_max_seqnum).
                # Post-squash entries (seqnum > squash_max_seqnum) do NOT count —
                # they're from the redirect path and should keep the boundary
                # from clearing until all pre-squash entries are drained.
                for tid in range(s.cfg_max_threads):
                    if (
                        s.state_squash_boundary[tid] > 0
                        and not _squash_this_cycle[tid]
                    ):
                        has_squashed = False
                        for i in range(s.cfg_iq_size):
                            entry_i = s.state_entries[i]
                            if (
                                entry_i["valid"]
                                and entry_i["tid"] == tid
                                and entry_i["seqnum"]
                                > s.state_squash_boundary[tid]
                                and entry_i["seqnum"]
                                <= s.state_squash_max_seqnum[tid]
                            ):
                                has_squashed = True
                                break
                        if not has_squashed:
                            s.state_squash_boundary[tid] = 0
                            s.state_squash_max_seqnum[tid] = 0

        s.up_commit = up_commit

        # -------------------------------------------------------------------
        # Constraints (Pitfall 1)
        # -------------------------------------------------------------------
        s.add_constraints(
            M(s.iq_dispatch) < U(up_process),
            M(s.iq_dispatch.rdy) < U(up_process),
            M(s.add_consumer) < U(up_process),
            M(s.add_consumer.rdy) < U(up_process),
            # fu_real_complete/fu_early_complete read pending_add_consumers
            # (written by add_consumer). M<M ensures add_consumer runs first.
            M(s.add_consumer) < M(s.fu_real_complete),
            M(s.add_consumer.rdy) < M(s.fu_real_complete),
            M(s.add_consumer) < M(s.fu_early_complete),
            M(s.add_consumer.rdy) < M(s.fu_early_complete),
            M(s.increment_src_count) < U(up_process),
            M(s.increment_src_count.rdy) < U(up_process),
            M(s.fu_real_complete) < U(up_fu_complete),
            M(s.fu_real_complete.rdy) < U(up_fu_complete),
            M(s.fu_early_complete) < U(up_fu_early_complete),
            M(s.fu_early_complete.rdy) < U(up_fu_early_complete),
            M(s.fu_nack) < U(up_fu_nack),
            M(s.fu_nack.rdy) < U(up_fu_nack),
            M(s.wb_wakeup) < U(up_process),
            M(s.wb_wakeup.rdy) < U(up_process),
            M(s.wb_nack) < U(up_process),
            M(s.wb_nack.rdy) < U(up_process),
            M(s.ic_squash) < U(up_process),
            M(s.ic_squash.rdy) < U(up_process),
            M(s.scheduleNonSpec) < U(up_process),
            M(s.scheduleNonSpec.rdy) < U(up_process),
        )


# =========================================================================
# Internal helpers — state mutators (called from @update_ff only)
# =========================================================================


def _init_entry(s, idx, req, uop_type, seqnum, tid, _sb, nps):
    """Initialize one IQ entry from dispatch request.

    Sets all fields including ADR 0033 fields (initialized to 0/False).
    Called ONLY from @update_ff section 3. Mutates state_*.
    """
    entry = s.state_entries[idx]
    entry["valid"] = True
    entry["inst"] = req.inst
    entry["tid"] = tid
    entry["uop_type"] = uop_type
    entry["seqnum"] = seqnum
    entry["lq_idx"] = req.lq_idx
    entry["sq_idx"] = req.sq_idx
    entry["is_non_spec"] = getattr(req, "is_non_speculative", False)
    # Initialize src_ready with scoreboard bypass check (lost-wakeup fix)
    for s_idx in range(s.cfg_max_src_regs):
        if s_idx >= req.num_src_regs:
            break
        src_ready = (
            bool(req.ready_src_idx[s_idx])
            if s_idx < len(req.ready_src_idx)
            else True
        )
        if not src_ready and _sb is not None:
            if s_idx < nps:
                flat = req.phys_src_reg[s_idx].flat_index
                if 0 <= flat < s.cfg_num_phys_regs:
                    sb_val = _sb.state_reg_scoreboard[flat]
                    if sb_val:
                        unset_pending = False
                        for pu in _sb.pending_unset:
                            if pu.valid and pu.phys_reg.flat_index == flat:
                                unset_pending = True
                                break
                        if not unset_pending:
                            src_ready = True
        entry["src_ready"][s_idx] = src_ready
    # Compute all_srcs_ready
    _all_ready = True
    for s_idx in range(s.cfg_max_src_regs):
        if s_idx >= req.num_src_regs:
            break
        if not entry["src_ready"][s_idx]:
            _all_ready = False
            break
    entry["all_srcs_ready"] = _all_ready if req.num_src_regs > 0 else True
    # ADR 0033 fields initialized at insert time (entry may have been recycled)
    entry["consumer_mask"] = 0
    entry["pending_src_count"] = 0  # set by Dispatch via add_consumer
    entry["issued"] = False
    entry["acked_mask"] = 0
    entry["last_ack_mask"] = 0
    # STA/STD pairing: reset; set by @update_ff section 3 after both
    # STA and STD are initialized for the same store req.
    entry["paired_idx"] = -1
    # rv64ui-p-bge fix: Set sticky per-entry squash flag at insert time.
    # Pre-squash entries (boundary < seqnum <= max_sn) that arrive at
    # the IQ AFTER the squash (from rename/decode, not in IQ at squash
    # time) escape the dynamic boundary check at issue time because
    # their seqnum > max_sn. The per-entry flag catches them here.
    #
    # IMPORTANT: Use max_sn upper bound for state_squash_boundary to
    # avoid marking RECOVERY-path entries as squashed. Recovery-path
    # entries (fetched after squash, from the redirect target) also
    # have seqnum > boundary, but they are NOT wrong-path — they must
    # execute. Without the max_sn bound, recovery-path entries arriving
    # while the boundary is still active (wrong-path entries haven't
    # drained yet) get incorrectly marked as squashed, causing a deadlock.
    #
    # For pending_squash (same-cycle as ic_squash): max_sn isn't computed
    # yet (computed in @update_ff), so use 0x7FFFFFFF. This is safe
    # because entries in pending_inserts at ic_squash time are pre-squash.
    _ins_sn = seqnum
    _ins_tid = tid
    _ins_sq = False
    if s.pending_squash[_ins_tid] > 0:
        if _ins_sn > s.pending_squash[_ins_tid]:
            _ins_sq = True
    elif s.state_squash_boundary[_ins_tid] > 0:
        _bnd = s.state_squash_boundary[_ins_tid]
        _max_sn = s.state_squash_max_seqnum[_ins_tid]
        if _bnd < _ins_sn <= _max_sn:
            _ins_sq = True
    entry["squashed"] = _ins_sq


def _update_age_matrix(s, idx):
    """Update age matrix: new entry at idx is youngest among valid entries.

    Called ONLY from @update_ff section 3 after entry is initialized.
    """
    for j in range(s.cfg_iq_size):
        if s.state_entries[j]["valid"] and j != idx:
            s.state_age_matrix[j][idx] = True
