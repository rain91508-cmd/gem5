"""IntIQCL — Integer cluster IQ (ADR 0033: Global IQ ID + consumer_mask).

Per-cluster IQ for integer ops. Tracks operand readiness via per-entry
consumer_mask (64-bit bit-vector) + pending_src_count (counter-based
wakeup). N×N age matrix selects oldest ready entry each cycle.
Combined IQ entry (= instList) — freed at fu_real_complete (ADR 0033 §9).

ADR 0033 supersedes ADR 0028:
- dependGraph REMOVED → replaced by per-entry consumer_mask
- wb_wake_destreg REMOVED → replaced by fu_real_complete + wb_wakeup
- Eager squash invalidation REMOVED → replaced by issue-time detection (lazy squash)
- IQ entry lifecycle: "allocate at dispatch, deallocate at fu_real_complete"

5-Layer Design Pattern:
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
from .interfaces.iq_issue_ifc import IQIssueReq
from .interfaces.types import PhysRegId
from .params import O3Params as P


class IntIQCL(Component):
    """Integer cluster Issue Queue (ADR 0028)."""

    def construct(
        s,
        cfg_iq_size=24,
        cfg_max_threads=P.MaxThreads,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_num_phys_regs=P.NumPhysIntRegs,
        cfg_issue_width=1,
        cfg_cluster_base=0,  # ADR 0033 §1: global ID = cluster_base + local_index
        cfg_serialize_branches=False,  # Branch IQ: serialize branch issue
    ):
        s.cfg_iq_size = cfg_iq_size
        s.cfg_max_threads = cfg_max_threads
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_num_phys_regs = cfg_num_phys_regs
        s.cfg_issue_width = cfg_issue_width
        s.cfg_cluster_base = cfg_cluster_base
        s.cfg_serialize_branches = cfg_serialize_branches

        # -------------------------------------------------------------------
        # Persistent state (INTIQ-1 fix: only @update_ff writes these).
        # R_FV12/R_FV04: const_func helpers for init (no comprehension).
        # -------------------------------------------------------------------
        def _make_entry():
            return {
                "valid": False,
                "inst": None,
                "tid": 0,
                "src_ready": [False] * s.cfg_max_src_regs,
                "all_srcs_ready": False,
                "is_non_spec": False,  # Non-speculative: wait for commit head
                "seqnum": 0,  # For scheduleNonSpec CAM lookup
                # ADR 0033 fields (§3, §4, §9, §12)
                "consumer_mask": 0,  # 64-bit bit-vector: bit k = consumer global ID k depends on this
                "pending_src_count": 0,  # Counter: distinct producers this entry depends on
                "issued": False,  # True once issued to ReadOperand
                "acked_mask": 0,  # 64-bit: consumers already acked (early-complete)
                "last_ack_mask": 0,  # 64-bit: snapshot of mask used for most recent ack (NACK mask)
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
        # -------------------------------------------------------------------
        s.pending_inserts = (
            []
        )  # list of (idx, IQDispatchReq) tuples (ADR 0033 batched)
        s.pending_squash = [0] * s.cfg_max_threads
        s.pending_non_spec_release = 0  # seqnum to unblock (from Commit)
        # ADR 0033 §3: pending add_consumer ops (producer_local_idx, consumer_global_id)
        s.pending_add_consumers = []
        # ADR 0033 §4: pending increment_src_count ops (consumer_local_idx).
        # Each call increments the consumer's pending_src_count by 1, applied
        # in @update_ff. Dispatch calls this via IQ parent's iq_set_dependency
        # for each distinct producer of the consumer instruction.
        s.pending_increment_src_counts = []
        # ADR 0033 §9, §10: pending fu_real_complete ops (wakeup_mask, local_idx)
        # wakeup_mask captured combinationally in Layer 1; local_idx for dealloc.
        s.pending_fu_real_completes = []
        # ADR 0033 §10: pending _wb_wakeup masks (broadcast from other clusters)
        s.pending_wakeups = []
        # ADR 0033 §12: pending fu_early_complete ops (wakeup_mask, local_idx)
        # wakeup_mask captured combinationally = consumer_mask at ack time.
        s.pending_fu_early_completes = []
        # ADR 0033 §12: pending fu_nack ops (nack_mask, local_idx)
        # nack_mask captured combinationally = last_ack_mask at nack time.
        s.pending_fu_nacks = []
        # ADR 0033 §12: pending wb_nack masks (broadcast from other clusters)
        s.pending_nacks = []

        # -------------------------------------------------------------------
        # Pending ops: @update_once → @update_ff
        # @update_once reads state_*, computes what to issue, buffers here.
        # @update_ff applies the deferred state mutations.
        # -------------------------------------------------------------------
        s.pending_issues = (
            []
        )  # list of issue-op dicts: {"idx": int, "inst": ref}
        s.pending_free_indices = []  # entry indices to deallocate this cycle

        # -------------------------------------------------------------------
        # CallerIfcCL outputs
        # -------------------------------------------------------------------
        s.iq_issue = CallerIfcCL(Type=object)  # IQIssueReq
        # ADR 0033 §10: broadcast wakeup mask to IQ parent (parent broadcasts to all 5 clusters)
        s.broadcast_wakeup = CallerIfcCL(Type=int)  # 64-bit wakeup mask
        # ADR 0033 §12: broadcast nack mask to IQ parent (parent broadcasts to all 5 clusters)
        s.broadcast_nack = CallerIfcCL(Type=int)  # 64-bit nack mask

        # R32: Local helper wrapping external constructor.
        # cl_check: const_func
        def _make_iq_issue_req(inst, fu_idx, squashed):
            return IQIssueReq(
                inst=inst,
                fu_idx=fu_idx,
                squashed=squashed,
            )

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL (ADR 0033 §2 — batched)
        # Signature: iq_dispatch(reqs: List[IQDispatchReq]) -> List[int]
        # Single call per cluster per cycle. Scans state_entries for free
        # slots combinationally, returns local indices. No state mutation
        # in method body — entries are marked valid in @update_ff.
        # -------------------------------------------------------------------

        def _dispatch_method(reqs):
            # Combinational free-slot scan (ADR 0033 §2).
            # Returns up to len(reqs) distinct local indices.
            # Buffers (idx, req) pairs in pending_inserts for @update_ff.
            indices = []
            for req in reqs:
                if len(indices) >= len(reqs):
                    break
                # Find next free slot (not valid, not in pending_inserts)
                found = False
                for i in range(s.cfg_iq_size):
                    if s.state_entries[i]["valid"]:
                        continue
                    # Check not already allocated in this batch
                    if i in indices:
                        continue
                    # Check not in pending_inserts (not yet committed)
                    already_pending = False
                    for pidx, preq in s.pending_inserts:
                        if pidx == i:
                            already_pending = True
                            break
                    if already_pending:
                        continue
                    indices.append(i)
                    s.pending_inserts.append((i, req))
                    found = True
                    break
                if not found:
                    break  # no more free slots
            return indices

        def _dispatch_rdy():
            # R20: rdy if at least 1 free slot (permissive — allows
            # partial fulfillment; Dispatch checks returned count).
            used = 0
            for i in range(s.cfg_iq_size):
                if s.state_entries[i]["valid"]:
                    used += 1
            free = s.cfg_iq_size - used - len(s.pending_inserts)
            return free > 0

        s.iq_dispatch = CalleeIfcCL(
            method=_dispatch_method,
            rdy=_dispatch_rdy,
        )

        # -------------------------------------------------------------------
        # Query: free_count() -> int
        # Returns the number of free slots considering both committed
        # state_entries and pending_inserts (not yet committed). Used by
        # Dispatch's per-cluster batch collection to avoid collecting more
        # instructions than the cluster can accept in one cycle (the
        # permissive _dispatch_rdy() only returns True/False, not the count,
        # so batch-level over-commitment was possible — dispatch-loss bug
        # variant where sn=N is popped from FIFO but iq_dispatch returns -1).
        # Each instruction takes exactly 1 slot in IntIQ/Float/Branch/Vector.
        # -------------------------------------------------------------------
        def _free_count():
            used = 0
            for i in range(s.cfg_iq_size):
                if s.state_entries[i]["valid"]:
                    used += 1
            return s.cfg_iq_size - used - len(s.pending_inserts)

        s._free_count = _free_count

        # -------------------------------------------------------------------
        # Layer 1: add_consumer CalleeIfcCL (ADR 0033 §3)
        # Signature: add_consumer(producer_local_idx: int, consumer_global_id: int) -> None
        # Sets bit `consumer_global_id` in the producer's consumer_mask.
        # Buffered through pending_add_consumers; applied in @update_ff.
        # Called by IQ parent (which received iq_set_dependency from Dispatch).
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
            # R20: permissive — always accept (bounded by dispatch_width × max_src_regs
            # per cycle per ADR 0033 §11 Open Question 3).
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
        # Signature: fu_real_complete(producer_local_idx: int) -> None
        # Reads producer's consumer_mask & ~acked_mask combinationally,
        # captures the wakeup_mask, buffers (wakeup_mask, local_idx) for
        # @update_once (broadcast) and @update_ff (dealloc).
        # Called by IQ parent (which received fu_real_complete(cluster_id, iq_local_id)
        # from FU/LSQ and routed to this producing cluster).
        # -------------------------------------------------------------------
        def _fu_real_complete_method(producer_local_idx):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry["valid"]:
                    # Capture wakeup mask combinationally (ADR 0033 §10)
                    wakeup_mask = entry["consumer_mask"] & ~entry["acked_mask"]
                    # Also include same-cycle add_consumer calls that target
                    # this producer but haven't been committed to state yet.
                    # Race condition: dispatch calls iq_set_dependency
                    # (-> add_consumer -> pending_add_consumers) in the same
                    # @update_once cycle that FUPool calls fu_real_complete.
                    # Without this scan, the wakeup_mask misses the new
                    # consumer's bit, causing its pending_src_count to stay
                    # at 1 forever (deadlock). The consumer's
                    # pending_src_count is incremented in the next @update_ff
                    # (section 3b'), so the wakeup (section 3d) must include
                    # the new bit to decrement it.
                    for aci in range(len(s.pending_add_consumers)):
                        p_idx, c_g_id = s.pending_add_consumers[aci]
                        if p_idx == producer_local_idx:
                            wakeup_mask |= (1 << c_g_id) & ~entry["acked_mask"]
                    if wakeup_mask and s.broadcast_wakeup.rdy():
                        s.broadcast_wakeup(wakeup_mask)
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
        # Receives wakeup broadcast from IQ parent (which received
        # broadcast_wakeup from producing cluster). Buffers mask for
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
        # Signature: fu_early_complete(producer_local_idx: int) -> None
        # Reads producer's consumer_mask combinationally, captures the
        # wakeup_mask, buffers (wakeup_mask, local_idx) for @update_once
        # (broadcast decrement) and @update_ff (snapshot last_ack_mask +
        # set acked_mask).
        # Called by IQ parent for speculative wakeup (loads issue before
        # their data is confirmed).
        # -------------------------------------------------------------------
        def _fu_early_complete_method(producer_local_idx):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry["valid"]:
                    # Capture ack mask = current consumer_mask (ADR 0033 §12)
                    wakeup_mask = entry["consumer_mask"]
                    # Same-cycle add_consumer race fix (see fu_real_complete)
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
        # Signature: fu_nack(producer_local_idx: int) -> None
        # Reads producer's last_ack_mask combinationally (snapshot from
        # previous fu_early_complete — NOT current consumer_mask), captures
        # the nack_mask, buffers (nack_mask, local_idx) for @update_once
        # (broadcast increment) and @update_ff (clear acked_mask).
        # Called by IQ parent for speculative wakeup undo (e.g. load miss).
        # -------------------------------------------------------------------
        def _fu_nack_method(producer_local_idx):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry["valid"]:
                    # ADR 0033 §12: use last_ack_mask snapshot, NOT current consumer_mask
                    nack_mask = entry["last_ack_mask"]
                    # Fire broadcast_nack directly (see _fu_real_complete_method
                    # for explanation of why this is done here instead of in
                    # up_fu_nack @update_once).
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
        # Receives nack broadcast from IQ parent (which received
        # broadcast_nack from producing cluster). Buffers mask for
        # @update_ff to increment pending_src_count on matching entries
        # (undo a previous speculative wakeup decrement).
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
            # R20: guard checks pending_squash availability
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
        # -------------------------------------------------------------------
        def _non_spec_method(seqnum):
            s.pending_non_spec_release = seqnum

        def _non_spec_rdy():
            return s.pending_non_spec_release == 0

        s.scheduleNonSpec = CalleeIfcCL(
            method=_non_spec_method,
            rdy=_non_spec_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 2-4: @update_once — select + issue (reads state_* only)
        #
        # INTIQ-1 fix: @update_once does NOT mutate state_*.
        # It reads committed state_* to select up to cfg_issue_width
        # oldest-ready instructions, buffers issue ops in pending_issues.
        # Actual deallocation, wakeup application, and insert happen in
        # @update_ff (Layer 5).
        # -------------------------------------------------------------------
        @update_once
        def up_process():
            # --- Select + Issue (N×N age matrix, read state_* only) ---
            # ADR 0033 §9: Skip entries with issued=True (already issued,
            # waiting for fu_real_complete). Issued entries do NOT
            # participate in age ordering (don't block younger entries).
            # R24: pre-allocated claimed array instead of set()
            #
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
            # considering BOTH pending_squash (set same-cycle by ic_squash,
            # consumed by up_commit @update_ff) AND state_squash_boundary
            # (committed). Without this, a 1-cycle race allows the IQ to
            # issue an instruction that should be squashed: ic_squash sets
            # pending_squash during @update_once (called by WriteBack's
            # mispredict handler), but up_process reads state_squash_boundary
            # which is still the OLD value (pending not yet committed by
            # @update_ff). The constraint M(ic_squash) < U(up_process)
            # guarantees ic_squash runs before up_process, so pending_squash
            # IS set — we just need to READ it. When pending_squash is set,
            # ALL entries with seqnum > boundary are pre-squash (post-squash
            # entries haven't been fetched/dispatched yet), so max_sn is
            # effectively infinity.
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
                    # Fix 13: Check squash FIRST. Squashed entries (including
                    # non-spec) must be drained as NOPs. The previous code
                    # checked is_non_spec BEFORE squash, causing squashed
                    # non-spec entries (e.g., CSR instructions) to be skipped
                    # forever — the IQ fills up and blocks dispatch.
                    # rv64ui-p-bge fix: check sticky per-entry "squashed" flag
                    # FIRST (catches late-arriving wrong-path entries that
                    # escaped max_sn). Fall back to dynamic boundary check for
                    # same-cycle ic_squash case (entries not yet marked by
                    # @update_ff).
                    entry_sq = entry.get("squashed", False)
                    if (
                        not entry_sq
                        and entry["inst"]
                        and _eff_bnd[entry["tid"]] > 0
                    ):
                        bnd = _eff_bnd[entry["tid"]]
                        max_sn = _eff_max_sn[entry["tid"]]
                        if bnd < entry["inst"].seqnum <= max_sn:
                            entry_sq = True
                    # Skip non-spec entries ONLY if NOT squashed (they need
                    # scheduleNonSpec from Commit to release them).
                    if not entry_sq and entry["is_non_spec"]:
                        continue
                    # Honor source dependencies for ALL entries (including
                    # squashed). Squashed entries still wait for producers
                    # so that producers deallocate (clearing their
                    # consumer_mask) before the consumer's slot is recycled.
                    if not entry["all_srcs_ready"]:
                        continue
                    is_oldest = True
                    for j in range(s.cfg_iq_size):
                        # ADR 0033 §9: exclude issued entries from age ordering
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
                    # Branch serialization: don't issue a younger non-squashed
                    # CondBranch if there's an older NON-SQUASHED CondBranch
                    # still in the IQ (whether issued or not). Prevents
                    # wrong-path conditional branches from completing before
                    # older conditional branches resolve, which would redirect
                    # the pipeline incorrectly.
                    # Only CondBranch (BNE/BEQ/BLT/...) is serialized — these
                    # don't write registers, so no circular dependency is
                    # possible. DirectBranch (JAL/JALR) is exempt because it
                    # writes rd and blocking it could deadlock if a younger
                    # CondBranch depends on its result.
                    # Exemptions (to avoid deadlock):
                    #  - entry i is squashed (entry_sq): drain as NOP
                    #  - older branch j is squashed: it won't resolve normally
                    #
                    # rv64ui-p-bge fix: REMOVED the "older branch j has
                    # already issued" exemption. The prior exemption assumed
                    # "it's in the FU pipeline and will complete before the
                    # younger's redirect." This is WRONG: the mispredict
                    # signal from WriteBack takes 2+ cycles to propagate
                    # back to the IQ (WB → iew_to_commit [registered] →
                    # backward_ctrl [registered] → up_control → ic_squash →
                    # IQ pending_squash). During those cycles, a younger
                    # wrong-path CondBranch can issue, compute its own
                    # (wrong) target, and fire its OWN mispredict redirect
                    # to the fail handler (observed: seq=517 BGE mispredict
                    # at 0x800001a8, then seq=523 issues from wrong path,
                    # computes actual=0x800004b0=FAIL_HANDLER, fires
                    # mispredict before ic_squash for seq=517 arrives).
                    # The fix: younger CondBranches must wait until older
                    # CondBranches are FULLY DEALLOCATED (entry becomes
                    # invalid, i.e., fu_real_complete has fired and IQ
                    # entry is recycled). Only then is the older branch's
                    # result known and the mispredict signal en route.
                    if s.cfg_serialize_branches and is_oldest and not entry_sq:
                        _inst_i = entry["inst"]
                        if (
                            _inst_i
                            and getattr(_inst_i, "op_class", None)
                            == P.OpClass_CondBranch
                        ):
                            for j in range(s.cfg_iq_size):
                                if j == i:
                                    continue
                                j_entry = s.state_entries[j]
                                if not j_entry["valid"]:
                                    continue
                                _inst_j = j_entry["inst"]
                                if not (
                                    _inst_j
                                    and getattr(_inst_j, "op_class", None)
                                    == P.OpClass_CondBranch
                                ):
                                    continue
                                if not s.state_age_matrix[j][i]:
                                    continue
                                j_sq = j_entry.get("squashed", False)
                                if (
                                    not j_sq
                                    and _inst_j
                                    and _eff_bnd[j_entry["tid"]] > 0
                                ):
                                    jbnd = _eff_bnd[j_entry["tid"]]
                                    jmax_sn = _eff_max_sn[j_entry["tid"]]
                                    if jbnd < _inst_j.seqnum <= jmax_sn:
                                        j_sq = True
                                if j_sq:
                                    continue
                                is_oldest = False
                                break
                    if is_oldest:
                        best_idx = i
                        break
                if best_idx < 0:
                    break
                # Backpressure: ReadOperand's fromIQ has 1 slot. If occupied,
                # defer issue to next cycle to prevent overwrite.
                if not s.iq_issue.rdy():
                    break
                claimed[best_idx] = True
                entry = s.state_entries[best_idx]
                # Squash check at issue time.
                # rv64ui-p-bge fix: check sticky per-entry "squashed" flag
                # FIRST (catches late-arriving wrong-path entries). Fall back
                # to dynamic boundary check for same-cycle ic_squash case.
                tid = entry["tid"]
                squashed = entry.get("squashed", False)
                if not squashed and entry["inst"] and _eff_bnd[tid] > 0:
                    bnd = _eff_bnd[tid]
                    max_sn = _eff_max_sn[tid]
                    if bnd < entry["inst"].seqnum <= max_sn:
                        squashed = True
                # Issue via CallerIfcCL (combinational — same cycle).
                # ReadOperand buffers into pending_fromiq in fromIQ(),
                # committed to state_fromiq by @update_ff, processed
                # in the NEXT tick's @update_once (1-tick buffered path).
                s.iq_issue(
                    _make_iq_issue_req(
                        inst=entry["inst"],
                        fu_idx=0,  # FU allocation deferred
                        squashed=squashed,
                    )
                )
                # ADR 0033 §9: Buffer "mark issued" op for @update_ff.
                # Entry is NOT deallocated at issue — it survives to retain
                # consumer_mask for wakeup broadcast at fu_real_complete.
                # R24: += instead of .append
                s.pending_issues += [
                    {
                        "idx": best_idx,
                        "inst": entry["inst"],
                    }
                ]

        s.up_process = up_process

        # -------------------------------------------------------------------
        # Layer 4: @update_once — (REMOVED) fire _broadcast_wakeup for pending fu_real_completes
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
        # -------------------------------------------------------------------
        @update_once
        def up_fu_complete():
            pass

        s.up_fu_complete = up_fu_complete

        # -------------------------------------------------------------------
        # Layer 4: @update_once — (REMOVED) fire broadcast_wakeup for pending fu_early_completes
        #
        # ADR 0033 §12: The wakeup broadcast is now fired directly in
        # _fu_early_complete_method (see _fu_real_complete_method for
        # explanation). This block is kept as a no-op to preserve the
        # @update_once registration. The acked_mask/last_ack_mask mutations
        # are committed by @update_ff section 3e.
        # -------------------------------------------------------------------
        @update_once
        def up_fu_early_complete():
            pass

        s.up_fu_early_complete = up_fu_early_complete

        # -------------------------------------------------------------------
        # Layer 4: @update_once — (REMOVED) fire broadcast_nack for pending fu_nacks
        #
        # ADR 0033 §12: The nack broadcast is now fired directly in
        # _fu_nack_method (see _fu_real_complete_method for explanation).
        # This block is kept as a no-op to preserve the @update_once
        # registration. The acked_mask clear is committed by @update_ff 3f.
        # -------------------------------------------------------------------
        @update_once
        def up_fu_nack():
            pass

        s.up_fu_nack = up_fu_nack

        # -------------------------------------------------------------------
        # Layer 5: @update_ff — apply all deferred state mutations
        #
        # Order: dealloc issued entries → apply insert → apply add_consumer →
        #        apply fu_real_complete dealloc → apply wb_wakeup →
        #        apply non-spec release → apply squash.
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
                s.pending_free_indices = []  # R17
                s.pending_non_spec_release = 0
                s.pending_add_consumers = []  # ADR 0033 §3
                s.pending_increment_src_counts = []  # ADR 0033 §4, §5
                s.pending_fu_real_completes = []  # ADR 0033 §9, §10
                s.pending_wakeups = []  # ADR 0033 §10
                s.pending_fu_early_completes = []  # ADR 0033 §12
                s.pending_fu_nacks = []  # ADR 0033 §12
                s.pending_nacks = []  # ADR 0033 §12
            else:
                # --- 1. Mark issued entries (ADR 0033 §9: don't dealloc at issue) ---
                # Entry is marked issued=True (NOT deallocated). The entry
                # survives to retain consumer_mask for wakeup broadcast at
                # fu_real_complete time. Dealloc happens in section 3c when
                # fu_real_complete fires. Age_matrix is NOT cleared — issued
                # entries still participate in age ordering for younger
                # entries (but are excluded from is_oldest check in select).
                # R23: use range(N) instead of iterating list
                for pi in range(s.cfg_iq_size):
                    if pi >= len(s.pending_issues):
                        break
                    issue_op = s.pending_issues[pi]
                    idx = issue_op["idx"]
                    s.state_entries[idx]["issued"] = True
                s.pending_issues.clear()

                # --- 2. (REMOVED) Apply wakeups ---
                # ADR 0033 §15: Legacy dependGraph-based wakeup application
                # REMOVED. Wakeup is now counter-based via wb_wakeup
                # (section 3d below) + pending_src_count decrement.

                # --- 3. Apply dispatch inserts (ADR 0033: idx pre-allocated) ---
                # pending_inserts is now list of (idx, req) tuples — the slot
                # was determined combinationally in _dispatch_method.
                for _ins_idx in range(len(s.pending_inserts)):
                    idx, req = s.pending_inserts[_ins_idx]
                    entry = s.state_entries[idx]
                    entry["valid"] = True
                    entry["inst"] = req.inst
                    entry["tid"] = req.inst.tid if req.inst else 0
                    entry["seqnum"] = req.inst.seqnum if req.inst else 0
                    # Non-speculative: set flag, mark all srcs ready
                    # (no real data dependencies), block issue until
                    # scheduleNonSpec from Commit.
                    entry["is_non_spec"] = getattr(
                        req, "is_non_speculative", False
                    )
                    # Lost-wakeup fix: check scoreboard at insert time.
                    # ready_src_idx from rename may be stale (producer
                    # completed between rename and dispatch). Query the
                    # current scoreboard state to catch missed wakeups.
                    # _sb_ref is set by IEWCL via object.__setattr__.
                    _sb = getattr(s, "_sb_ref", None)
                    nps = len(req.phys_src_reg) if req.phys_src_reg else 0
                    for s_idx in range(s.cfg_max_src_regs):
                        if s_idx >= req.num_src_regs:
                            break
                        _rsi_val = (
                            bool(req.ready_src_idx[s_idx])
                            if s_idx < len(req.ready_src_idx)
                            else True
                        )
                        src_ready = _rsi_val
                        _sb_val_dbg = -1
                        _flat_dbg = -1
                        if not src_ready and _sb is not None:
                            if s_idx < nps:
                                _flat_dbg = req.phys_src_reg[s_idx].flat_index
                                if 0 <= _flat_dbg < s.cfg_num_phys_regs:
                                    _sb_val_dbg = _sb.state_reg_scoreboard[
                                        _flat_dbg
                                    ]
                                    if _sb_val_dbg:
                                        unset_pending = False
                                        for pu in _sb.pending_unset:
                                            if (
                                                pu.valid
                                                and pu.phys_reg.flat_index
                                                == _flat_dbg
                                            ):
                                                unset_pending = True
                                                break
                                        if not unset_pending:
                                            src_ready = True
                        entry["src_ready"][s_idx] = src_ready
                    # R_FV08: explicit loop instead of all()
                    _all_ready = True
                    for s_idx in range(s.cfg_max_src_regs):
                        if s_idx >= req.num_src_regs:
                            break
                        if not entry["src_ready"][s_idx]:
                            _all_ready = False
                            break
                    entry["all_srcs_ready"] = _all_ready
                    # ADR 0033: dependGraph registration removed — consumer_mask
                    # is set by Dispatch via add_consumer() after iq_dispatch
                    # returns the local index. ADR 0033 fields re-initialized
                    # at insert time (entry may have been recycled).
                    entry["consumer_mask"] = 0
                    entry["pending_src_count"] = (
                        0  # set by Dispatch via add_consumer
                    )
                    entry["issued"] = False
                    entry["acked_mask"] = 0
                    entry["last_ack_mask"] = 0
                    # rv64ui-p-bge fix: Set sticky per-entry squash flag at
                    # insert time. Pre-squash entries (boundary < seqnum <=
                    # max_sn) that arrive at the IQ AFTER the squash (from
                    # rename/decode, not in IQ at squash time) escape the
                    # dynamic boundary check at issue time because their
                    # seqnum > max_sn. The per-entry flag catches them here.
                    #
                    # IMPORTANT: Use max_sn upper bound for state_squash_boundary
                    # to avoid marking RECOVERY-path entries as squashed.
                    # Recovery-path entries (fetched after squash, from the
                    # redirect target) also have seqnum > boundary, but they
                    # are NOT wrong-path — they must execute. Without the
                    # max_sn bound, recovery-path entries arriving while the
                    # boundary is still active (wrong-path entries haven't
                    # drained yet) get incorrectly marked as squashed,
                    # causing a deadlock.
                    #
                    # For pending_squash (same-cycle as ic_squash): max_sn
                    # isn't computed yet (computed in @update_ff), so use
                    # 0x7FFFFFFF. This is safe because entries in
                    # pending_inserts at ic_squash time are pre-squash.
                    _ins_sn = entry["seqnum"]
                    _ins_tid = entry["tid"]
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
                    # Update age matrix: new entry is youngest
                    for j in range(s.cfg_iq_size):
                        if s.state_entries[j]["valid"] and j != idx:
                            s.state_age_matrix[j][idx] = True
                s.pending_inserts.clear()

                # --- 3b. Apply add_consumer ops (ADR 0033 §3) ---
                # For each (producer_local_idx, consumer_global_id), set bit
                # consumer_global_id in the producer's consumer_mask.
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
                # Order: applied AFTER add_consumer (3b) so producer mask
                # is set, BEFORE wb_wakeup (3d) so count is accurate.
                for ici in range(len(s.pending_increment_src_counts)):
                    c_idx = s.pending_increment_src_counts[ici]
                    if 0 <= c_idx < s.cfg_iq_size:
                        entry = s.state_entries[c_idx]
                        if entry["valid"]:
                            entry["pending_src_count"] += 1
                            if entry["pending_src_count"] > 0:
                                entry["all_srcs_ready"] = False
                s.pending_increment_src_counts.clear()

                # --- 3c. Apply fu_real_complete deallocs (ADR 0033 §9, §10) ---
                # Deallocate the producer's entry. The wakeup broadcast is
                # fired by up_fu_complete (@update_once) using the captured
                # mask. This block CLEARS pending_fu_real_completes after
                # deallocating (BUGFIX: was previously cleared in
                # up_fu_complete @update_once, but pymtl3 runs @update_once
                # BEFORE @update_ff, so section 3c never saw any entries).
                if s.pending_fu_real_completes:
                    for fci in range(len(s.pending_fu_real_completes)):
                        _wakeup_mask, p_idx = s.pending_fu_real_completes[fci]
                        if 0 <= p_idx < s.cfg_iq_size:
                            entry = s.state_entries[p_idx]
                            if entry["valid"]:
                                entry["valid"] = False
                                entry["inst"] = None
                                entry["issued"] = (
                                    False  # ADR 0033 §9: clear issued on dealloc
                                )
                                entry["consumer_mask"] = 0
                            entry["acked_mask"] = 0
                            entry["last_ack_mask"] = 0
                            # Clear age_matrix row and col
                            for j in range(s.cfg_iq_size):
                                s.state_age_matrix[p_idx][j] = False
                                s.state_age_matrix[j][p_idx] = False
                s.pending_fu_real_completes.clear()

                # --- 3d. Apply _wb_wakeup decrements (ADR 0033 §4, §10) ---
                # For each pending wakeup_mask, iterate valid entries; if
                # entry's global ID bit is set in the mask, decrement
                # pending_src_count. If count reaches 0, set all_srcs_ready.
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
                                    # All producers completed — entry is ready
                                    # (only if not already issued)
                                    if not entry["issued"]:
                                        entry["all_srcs_ready"] = True
                s.pending_wakeups.clear()

                # --- 3e. Apply fu_early_complete (ADR 0033 §12) ---
                # For each (wakeup_mask, local_idx): snapshot last_ack_mask
                # = wakeup_mask and set acked_mask bits. The broadcast was
                # already fired by up_fu_early_complete (@update_once) using
                # the captured wakeup_mask. This block CLEARS
                # pending_fu_early_completes after applying (BUGFIX: was
                # previously cleared in up_fu_early_complete @update_once).
                for eci in range(len(s.pending_fu_early_completes)):
                    wakeup_mask, p_idx = s.pending_fu_early_completes[eci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry["valid"]:
                            # Snapshot for future NACK (ADR 0033 §12)
                            entry["last_ack_mask"] = wakeup_mask
                            # Mark these consumers as acked (so fu_real_complete
                            # skips them in consumer_mask & ~acked_mask)
                            entry["acked_mask"] |= wakeup_mask
                s.pending_fu_early_completes.clear()

                # --- 3f. Apply fu_nack (ADR 0033 §12) ---
                # For each (nack_mask, local_idx): clear acked_mask bits.
                # The broadcast was already fired by up_fu_nack (@update_once)
                # using the captured nack_mask (= last_ack_mask snapshot, NOT
                # current consumer_mask). Clearing acked_mask means a subsequent
                # fu_real_complete will broadcast ALL consumers (including those
                # previously acked but now NACKed). This block CLEARS
                # pending_fu_nacks after applying (BUGFIX: was previously
                # cleared in up_fu_nack @update_once).
                for nci in range(len(s.pending_fu_nacks)):
                    _nack_mask, p_idx = s.pending_fu_nacks[nci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry["valid"]:
                            # Clear all acked bits — undo the speculative ack
                            entry["acked_mask"] = 0
                s.pending_fu_nacks.clear()

                # --- 3g. Apply wb_nack increments (ADR 0033 §12) ---
                # For each pending nack_mask, iterate valid entries; if entry's
                # global ID bit is set in the mask, increment pending_src_count
                # (undo a previous speculative wakeup decrement). If entry was
                # ready (count was 0), unready it.
                for ni in range(len(s.pending_nacks)):
                    nack_mask = s.pending_nacks[ni]
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if not entry["valid"]:
                            continue
                        my_global_id = s.cfg_cluster_base + i
                        if nack_mask & (1 << my_global_id):
                            entry["pending_src_count"] += 1
                            # Entry is no longer ready — a producer was NACKed
                            if entry["all_srcs_ready"] and not entry["issued"]:
                                entry["all_srcs_ready"] = False
                s.pending_nacks.clear()

                # --- 4. Apply non-spec release (Commit → IQ) ---
                if s.pending_non_spec_release > 0:
                    target_seq = s.pending_non_spec_release
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if (
                            entry["valid"]
                            and entry["is_non_spec"]
                            and entry["seqnum"] == target_seq
                        ):
                            entry["is_non_spec"] = False
                            break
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
            # (written by add_consumer) to include same-cycle consumer bits
            # in the wakeup_mask. M<M ensures add_consumer runs first.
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
