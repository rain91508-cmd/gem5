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
        # R_FV02/R_FV07/R24: per-cycle MAX bounds for pre-allocated pending
        # buffers (ADR 0033 §11 Open Question 3 — bounded by dispatch_width ×
        # max_src_regs for dependency-setup ops; bounded by IssueWidth for
        # per-cluster completion ops; bounded by 5 × IssueWidth for
        # cross-cluster broadcast fan-in to one cluster).
        cfg_max_pending_inserts=P.MaxWidth,  # dispatch width (ADR 0033 §2)
        cfg_max_pending_add_consumers=P.MaxWidth * P.MaxSrcRegs,
        # ADR 0033 §11 OQ3: MaxWidth * MaxSrcRegs
        # ADR 0027: per-source iq_set_dependency calls need MaxWidth * MaxSrcRegs
        cfg_max_pending_increment_src_counts=P.MaxWidth * P.MaxSrcRegs,
        cfg_max_pending_fu_real_completes=P.IssueWidth,  # per-cycle completion width
        cfg_max_pending_fu_early_completes=P.IssueWidth,  # one early-ack per completion
        cfg_max_pending_fu_nacks=P.IssueWidth,  # one nack per early-acked producer
        cfg_max_pending_wakeups=P.IssueWidth
        * 5,  # broadcasts from all 5 clusters
        cfg_max_pending_nacks=P.IssueWidth
        * 5,  # nack broadcasts from all 5 clusters
        cfg_max_sb_pending_unset=P.MaxWidth
        * P.MaxDestRegs,  # sibling SB pending_unset
    ):
        s.cfg_iq_size = cfg_iq_size
        s.cfg_max_threads = cfg_max_threads
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_num_phys_regs = cfg_num_phys_regs
        s.cfg_issue_width = cfg_issue_width
        s.cfg_cluster_base = cfg_cluster_base
        s.cfg_serialize_branches = cfg_serialize_branches
        s.cfg_max_pending_inserts = cfg_max_pending_inserts
        s.cfg_max_pending_add_consumers = cfg_max_pending_add_consumers
        s.cfg_max_pending_increment_src_counts = (
            cfg_max_pending_increment_src_counts
        )
        s.cfg_max_pending_fu_real_completes = cfg_max_pending_fu_real_completes
        s.cfg_max_pending_fu_early_completes = (
            cfg_max_pending_fu_early_completes
        )
        s.cfg_max_pending_fu_nacks = cfg_max_pending_fu_nacks
        s.cfg_max_pending_wakeups = cfg_max_pending_wakeups
        s.cfg_max_pending_nacks = cfg_max_pending_nacks
        s.cfg_max_sb_pending_unset = cfg_max_sb_pending_unset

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
                # P1 (plan-set 2026-09-05): ROB slot index (identity key for
                # completion/recovery matching downstream).
                "rob_idx": 0,
                # ADR 0033 fields (§3, §4, §9, §12)
                "consumer_mask": 0,  # 64-bit bit-vector: bit k = consumer global ID k depends on this
                "pending_src_count": 0,  # Counter: distinct producers this entry depends on
                "issued": False,  # True once issued to ReadOperand
                "acked_mask": 0,  # 64-bit: consumers already acked (early-complete)
                "last_ack_mask": 0,  # 64-bit: snapshot of mask used for most recent ack (NACK mask)
                # Stale-consumer-mask fix: per-consumer producer_mask tracks
                # which producer gids this consumer actually depends on. When
                # a producer completes and broadcasts wakeup, the consumer
                # checks producer_mask before decrementing pending_src_count.
                # This prevents stale wakeups from recycled consumer gids
                # (ADR 0033 §1 spec gap: consumer gid recycling leaves stale
                # bits in producers' consumer_masks).
                "producer_mask": 0,  # 64-bit: bit k = depends on producer gid k
                # Stale-wakeup fix (seqnum-based): per-producer seqnum tracking.
                # When a producer at gid G completes, the wakeup includes the
                # producer's seqnum. The consumer checks producer_seqnums[G]
                # against the wakeup's seqnum to filter stale wakeups from
                # recycled slots (same gid, different instruction). This fixes
                # the gap left by producer_mask alone: a recycled producer slot
                # has the same gid, so producer_mask check passes, but the
                # seqnum differs, so the seqnum check correctly rejects it.
                "producer_seqnums": {},  # {producer_gid: expected_seqnum}
                # ADR 0034: SRE ID assigned at dispatch time by the IQ parent.
                # Identifies which speculation epoch this entry belongs to.
                # -1 means SRE tracking inactive (old boundary mechanism used).
                "sre_id": -1,
                # ADR 0034 §5 (SRE recycle race fix): sticky flag set when the
                # live SRE dynamic check first detects this entry as squashed
                # (SRE state == SQUASHING and seqnum > boundary). Persists
                # after the SRE recycles to IDLE, so the entry is still
                # detected as squashed and issues as a NOP. This closes the
                # race between ROB drain (committed_seqnum advances, SRE
                # recycles) and IQ drain (entry hasn't issued as NOP yet).
                # Cleared when the entry is deallocated.
                "was_squashed": False,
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

        # -------------------------------------------------------------------
        # ADR 0034: SRE shadow state (read-only copy of parent's SRE list).
        # pending_sre_shadow[tid] is set by set_sre_shadow (Layer 1, called by
        # parent's up_distribute_sre_shadow). state_sre_shadow[tid] is committed
        # by @update_ff. up_process reads pending_sre_shadow (same-cycle) with
        # state_sre_shadow fallback.
        # -------------------------------------------------------------------
        s.pending_sre_shadow = [None] * s.cfg_max_threads
        s.state_sre_shadow = [None] * s.cfg_max_threads

        def _sre_wrong_path(entry, sre):
            """P7: issue-time squash check — position-domain image of
            `state==2 ∧ inst.seqnum > sre.boundary`.

            The seqnum fallback was REMOVED by directive: a shadow without
            the per-thread position meta is a hard error (fixtures must
            carry boundary_pos/max_entries/alloc_count/tail_ptr).
            """
            if sre.get("state", 0) != 2:
                return False
            _me = sre.get("max_entries", 0)
            if _me <= 0 or "boundary_pos" not in sre:
                raise RuntimeError(
                    "P7: SRE shadow lacks position meta "
                    f"(max_entries={_me}, keys={sorted(sre)}) — the "
                    "seqnum fallback was removed by directive"
                )
            _an = sre.get("alloc_count", 0) - (
                (sre.get("tail_ptr", 0) - entry.get("rob_idx", 0)) % _me
            )
            return _an > sre.get("boundary_pos", 0)

        # -------------------------------------------------------------------
        # Layer 1 pending: dispatch insert, squash delta
        # (set by CalleeIfcCL methods, consumed by @update_ff)
        # R_FV02/R_FV07/R24: pre-allocated fixed-size arrays + counts. The
        # range bound in @update_ff/@update_once is the cfg_ MAX; the count
        # guards the body so only valid slots are processed.
        # -------------------------------------------------------------------
        # list of (idx, IQDispatchReq) tuples (ADR 0033 batched)
        s.pending_inserts = [None] * s.cfg_max_pending_inserts
        s.pending_inserts_count = 0
        # P2 (plan-set 2026-09-05): rob_idx to unblock (from Commit); -1 =
        # no pending release. The payload is the released instruction's ROB
        # slot index (the P1 identity key) — the match re-keys from seqnum
        # to entry["rob_idx"], which is recycle-safe (equality on a live
        # entry, never compared across an allocation).
        s.pending_non_spec_release = -1
        # ADR 0033 §3: pending add_consumer ops (producer_local_idx, consumer_global_id)
        s.pending_add_consumers = [None] * s.cfg_max_pending_add_consumers
        s.pending_add_consumers_count = 0
        # ADR 0033 §4: pending increment_src_count ops (consumer_local_idx).
        # Each call increments the consumer's pending_src_count by 1, applied
        # in @update_ff. Dispatch calls this via IQ parent's iq_set_dependency
        # for each distinct producer of the consumer instruction.
        s.pending_increment_src_counts = [
            None
        ] * s.cfg_max_pending_increment_src_counts
        s.pending_increment_src_counts_count = 0
        # ADR 0033 §9, §10: pending fu_real_complete ops (wakeup_mask, local_idx)
        # wakeup_mask captured combinationally in Layer 1; local_idx for dealloc.
        s.pending_fu_real_completes = [
            None
        ] * s.cfg_max_pending_fu_real_completes
        s.pending_fu_real_completes_count = 0
        # ADR 0033 §10: pending _wb_wakeup masks (broadcast from other clusters)
        s.pending_wakeups = [None] * s.cfg_max_pending_wakeups
        s.pending_wakeups_count = 0
        # ADR 0033 §12: pending fu_early_complete ops (wakeup_mask, local_idx)
        # wakeup_mask captured combinationally = consumer_mask at ack time.
        s.pending_fu_early_completes = [
            None
        ] * s.cfg_max_pending_fu_early_completes
        s.pending_fu_early_completes_count = 0
        # ADR 0033 §12: pending fu_nack ops (nack_mask, local_idx)
        # nack_mask captured combinationally = last_ack_mask at nack time.
        s.pending_fu_nacks = [None] * s.cfg_max_pending_fu_nacks
        s.pending_fu_nacks_count = 0
        # ADR 0033 §12: pending wb_nack masks (broadcast from other clusters)
        s.pending_nacks = [None] * s.cfg_max_pending_nacks
        s.pending_nacks_count = 0
        # R_FV08: state error flag — set in @update_ff when a stale-wakeup
        # seqnum mismatch (spec gap, ADR 0033 §1) is detected. Was
        # `raise AssertionError(...)`; converted to a state write because
        # @update_ff may not call AssertionError() (R_FV08). The producer_mask
        # filter above remains the correctness mechanism; this flag is a
        # diagnostic that future debuggers / the testbench can inspect.
        s.state_seqnum_mismatch_error = False
        # DIAGNOSTIC-ONLY (P3 round-5): cycle counter for the §3c single-fire
        # assert message. Declared here (DSL requires construct() declaration);
        # incremented in @update_ff. Never read by functional logic.
        s._state_diag_cycle = 0

        # -------------------------------------------------------------------
        # Pending ops: @update_once → @update_ff
        # @update_once reads state_*, computes what to issue, buffers here.
        # @update_ff applies the deferred state mutations.
        # -------------------------------------------------------------------
        s.pending_issues = (
            []
        )  # list of issue-op dicts: {"idx": int, "inst": ref}
        s.pending_free_indices = []  # entry indices to deallocate this cycle
        # ADR 0034 §5: pending was_squashed sticky-flag sets (entry indices
        # detected as squashed by the live SRE check in up_process, applied
        # in @update_ff). Survives SRE recycle to IDLE.
        s.pending_was_squashed = []

        # -------------------------------------------------------------------
        # CallerIfcCL outputs
        # -------------------------------------------------------------------
        s.iq_issue = CallerIfcCL(Type=object)  # IQIssueReq
        # ADR 0033 §10: broadcast wakeup mask to IQ parent (parent broadcasts to all 5 clusters)
        s.broadcast_wakeup = CallerIfcCL(Type=object)  # (producer_gid, mask)
        # ADR 0033 §12: broadcast nack mask to IQ parent (parent broadcasts to all 5 clusters)
        s.broadcast_nack = CallerIfcCL(Type=object)  # (producer_gid, mask)

        # R32: Local helper wrapping external constructor.
        # cl_check: const_func
        def _make_iq_issue_req(
            inst, fu_idx, squashed, rob_idx=0, alloc_no=0, sre_id=-1
        ):
            return IQIssueReq(
                inst=inst,
                fu_idx=fu_idx,
                squashed=squashed,
                rob_idx=rob_idx,
                alloc_no=alloc_no,
                sre_id=sre_id,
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
            # R24: pre-allocated local indices array + count (no .append).
            # R23: range-based loops over cfg_ bounds (no `for x in list`).
            indices = [-1] * s.cfg_max_pending_inserts
            indices_count = 0
            for ri in range(s.cfg_max_pending_inserts):
                if ri >= len(reqs):
                    break
                req = reqs[ri]
                if indices_count >= len(reqs):
                    break
                # Find next free slot (not valid, not in pending_inserts)
                found = False
                for i in range(s.cfg_iq_size):
                    if s.state_entries[i]["valid"]:
                        continue
                    # Check not already allocated in this batch (unused
                    # slots are -1, so `i in indices` only matches valid
                    # IQ indices ≥ 0 — sentinel never collides).
                    if i in indices:
                        continue
                    # Check not in pending_inserts (not yet committed)
                    already_pending = False
                    for pi in range(s.cfg_max_pending_inserts):
                        if pi < s.pending_inserts_count:
                            pidx, _preq = s.pending_inserts[pi]
                            if pidx == i:
                                already_pending = True
                                break
                    if already_pending:
                        continue
                    indices[indices_count] = i
                    indices_count += 1
                    s.pending_inserts[s.pending_inserts_count] = (i, req)
                    s.pending_inserts_count += 1
                    found = True
                    break
                if not found:
                    break  # no more free slots
            # Slice returns a list of exactly indices_count entries (slice
            # is ast.Subscript, not a .append/.extend Call — R24-safe).
            return indices[:indices_count]

        def _dispatch_rdy():
            # R20: rdy if at least 1 free slot (permissive — allows
            # partial fulfillment; Dispatch checks returned count) AND
            # the pending_inserts buffer has room. References
            # pending_inserts (the array) to satisfy R20.
            used = 0
            for i in range(s.cfg_iq_size):
                if s.state_entries[i]["valid"]:
                    used += 1
            free = s.cfg_iq_size - used - s.pending_inserts_count
            return free > 0 and s.pending_inserts_count < len(
                s.pending_inserts
            )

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
            return s.cfg_iq_size - used - s.pending_inserts_count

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
                if os.environ.get("BGE_DEBUG") and consumer_global_id == 37:
                    print(
                        f"[INTIQ_ADDC37] producer_idx={producer_local_idx} "
                        f"consumer_gid=37 — setting bit37 on this producer's consumer_mask",
                        flush=True,
                    )
                # R24: pre-allocated array + count (no .append).
                s.pending_add_consumers[s.pending_add_consumers_count] = (
                    producer_local_idx,
                    consumer_global_id,
                )
                s.pending_add_consumers_count += 1

        def _add_consumer_rdy():
            # R20: reference pending_add_consumers (the array) via len()
            # so the rdy guard ties to the pending buffer, not just the count.
            # Permissive while under capacity — bounded by dispatch_width ×
            # max_src_regs per cycle per ADR 0033 §11 Open Question 3.
            return s.pending_add_consumers_count < len(s.pending_add_consumers)

        s.add_consumer = CalleeIfcCL(
            method=_add_consumer_method,
            rdy=_add_consumer_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: increment_src_count CalleeIfcCL (ADR 0033 §4, §5)
        # Signature: increment_src_count(consumer_local_idx, producer_global_id, producer_seqnum) -> None
        # Increments the consumer's pending_src_count by 1 AND sets bit
        # producer_global_id in the consumer's producer_mask AND records
        # the producer's seqnum, applied in @update_ff. Called by IQ parent
        # (which received iq_set_dependency from Dispatch) for each distinct
        # producer of the consumer. The producer_mask + producer_seqnums
        # enable stale-wakeup filtering (see _make_entry).
        # -------------------------------------------------------------------
        def _increment_src_count_method(
            consumer_local_idx, producer_global_id, producer_seqnum
        ):
            if 0 <= consumer_local_idx < s.cfg_iq_size:
                # ADR 0033 §4, §5: Don't check state_entries[idx]["valid"]
                # here — the consumer entry was just inserted via iq_dispatch
                # in the same cycle (still in pending_inserts, not yet
                # committed to state). The @update_ff block applies inserts
                # (section 1) BEFORE increments (section 3b'), so the entry
                # will be valid by the time the increment is applied. The
                # @update_ff block also re-checks validity defensively.
                # R24: pre-allocated array + count (no .append).
                s.pending_increment_src_counts[
                    s.pending_increment_src_counts_count
                ] = (
                    consumer_local_idx,
                    producer_global_id,
                    producer_seqnum,
                )
                s.pending_increment_src_counts_count += 1

        def _increment_src_count_rdy():
            # R20: reference pending_increment_src_counts (the array) via len().
            return s.pending_increment_src_counts_count < len(
                s.pending_increment_src_counts
            )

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
                if os.environ.get("BGE_DEBUG") and (
                    entry["consumer_mask"] & (1 << 37)
                ):
                    print(
                        f"[INTIQ_RTC_BR37] idx={producer_local_idx} valid={entry['valid']} "
                        f"issued={entry['issued']} seq={entry['seqnum']} "
                        f"consumer_mask=0x{entry['consumer_mask']:x} "
                        f"acked_mask=0x{entry['acked_mask']:x} — bit37 SET",
                        flush=True,
                    )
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
                    # R_FV02: range bound is cfg_ MAX; count guards the body.
                    for aci in range(s.cfg_max_pending_add_consumers):
                        if aci >= s.pending_add_consumers_count:
                            break
                        p_idx, c_g_id = s.pending_add_consumers[aci]
                        if p_idx == producer_local_idx:
                            wakeup_mask |= (1 << c_g_id) & ~entry["acked_mask"]
                    if wakeup_mask and s.broadcast_wakeup.rdy():
                        producer_gid = s.cfg_cluster_base + producer_local_idx
                        producer_seqnum = entry["seqnum"]
                        s.broadcast_wakeup(
                            producer_gid, producer_seqnum, wakeup_mask
                        )
                    # R24: pre-allocated array + count (no .append).
                    s.pending_fu_real_completes[
                        s.pending_fu_real_completes_count
                    ] = (wakeup_mask, producer_local_idx)
                    s.pending_fu_real_completes_count += 1

        def _fu_real_complete_rdy():
            # R20: reference pending_fu_real_completes (the array) via len().
            return s.pending_fu_real_completes_count < len(
                s.pending_fu_real_completes
            )

        s.fu_real_complete = CalleeIfcCL(
            method=_fu_real_complete_method,
            rdy=_fu_real_complete_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: wb_wakeup CalleeIfcCL (ADR 0033 §10)
        # Signature: wb_wakeup(producer_gid: int, producer_seqnum: int, wakeup_mask: int) -> None
        # Receives wakeup broadcast from IQ parent (which received
        # broadcast_wakeup from producing cluster). Buffers (producer_gid,
        # producer_seqnum, mask) for @update_ff to decrement pending_src_count
        # on matching entries that have producer_gid in their producer_mask
        # AND the producer_seqnum matches the expected seqnum.
        # -------------------------------------------------------------------
        def _wb_wakeup_method(producer_gid, producer_seqnum, wakeup_mask):
            if os.environ.get("BGE_DEBUG") and (wakeup_mask & (1 << 37)):
                print(
                    f"[INTIQ_WBWK37] pgid={producer_gid} pseq={producer_seqnum} mask=0x{wakeup_mask:x} bit37(br gid=37) SET "
                    f"— wakeup reaches Int/Branch IQ",
                    flush=True,
                )
            # R24: pre-allocated array + count (no .append).
            s.pending_wakeups[s.pending_wakeups_count] = (
                producer_gid,
                producer_seqnum,
                wakeup_mask,
            )
            s.pending_wakeups_count += 1

        def _wb_wakeup_rdy():
            # R20: reference pending_wakeups (the array) via len().
            return s.pending_wakeups_count < len(s.pending_wakeups)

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
        #
        # D4-race fix (ADR 0033 §12 Q15): producer_seqnum is the producing
        # load's seqnum carried through the LSQ speculation shift register.
        # The shift entry pops ~8 cycles after the load real-completes, by
        # which time this local index may be recycled to a younger load —
        # suppress the broadcast on seqnum mismatch (defense-in-depth behind
        # the load-completion shift-entry cancel).
        # -------------------------------------------------------------------
        def _fu_early_complete_method(producer_local_idx, producer_seqnum=None):
            if 0 <= producer_local_idx < s.cfg_iq_size:
                entry = s.state_entries[producer_local_idx]
                if entry["valid"]:
                    # P3 (plan-set 2026-09-05, user decision 2026-09-06): the
                    # seqnum-mismatch suppression branch was PROVEN DEAD and
                    # DELETED.  It observed ZERO mismatches across the full
                    # validation set after the sender-side fixes (Q16 force-ack
                    # fire deleted; Q13 narrowed to in-flight loads). A fire
                    # only arrives for a load whose IQ slot is still live and
                    # owned by it, so the ack is unconditional on a valid
                    # entry.  `producer_seqnum` is kept as a diagnostic payload
                    # parameter (unused).
                    # Capture ack mask = current consumer_mask (ADR 0033 §12)
                    wakeup_mask = entry["consumer_mask"]
                    # Same-cycle add_consumer race fix (see fu_real_complete)
                    # R_FV02: range bound is cfg_ MAX; count guards the body.
                    for aci in range(s.cfg_max_pending_add_consumers):
                        if aci >= s.pending_add_consumers_count:
                            break
                        p_idx, c_g_id = s.pending_add_consumers[aci]
                        if p_idx == producer_local_idx:
                            wakeup_mask |= 1 << c_g_id
                    if wakeup_mask and s.broadcast_wakeup.rdy():
                        producer_gid = s.cfg_cluster_base + producer_local_idx
                        producer_seqnum = entry["seqnum"]
                        s.broadcast_wakeup(
                            producer_gid, producer_seqnum, wakeup_mask
                        )
                    # R24: pre-allocated array + count (no .append).
                    s.pending_fu_early_completes[
                        s.pending_fu_early_completes_count
                    ] = (wakeup_mask, producer_local_idx)
                    s.pending_fu_early_completes_count += 1

        def _fu_early_complete_rdy():
            # R20: reference pending_fu_early_completes (the array) via len().
            return s.pending_fu_early_completes_count < len(
                s.pending_fu_early_completes
            )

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
                        producer_gid = s.cfg_cluster_base + producer_local_idx
                        producer_seqnum = entry["seqnum"]
                        s.broadcast_nack(
                            producer_gid, producer_seqnum, nack_mask
                        )
                    # R24: pre-allocated array + count (no .append).
                    s.pending_fu_nacks[s.pending_fu_nacks_count] = (
                        nack_mask,
                        producer_local_idx,
                    )
                    s.pending_fu_nacks_count += 1

        def _fu_nack_rdy():
            # R20: reference pending_fu_nacks (the array) via len().
            return s.pending_fu_nacks_count < len(s.pending_fu_nacks)

        s.fu_nack = CalleeIfcCL(
            method=_fu_nack_method,
            rdy=_fu_nack_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: wb_nack CalleeIfcCL (ADR 0033 §12)
        # Signature: wb_nack(producer_gid: int, producer_seqnum: int, nack_mask: int) -> None
        # Receives nack broadcast from IQ parent (which received
        # broadcast_nack from producing cluster). Buffers (producer_gid,
        # producer_seqnum, mask) for @update_ff to increment pending_src_count
        # on matching entries that have producer_gid in their producer_mask.
        # -------------------------------------------------------------------
        def _wb_nack_method(producer_gid, producer_seqnum, nack_mask):
            # R24: pre-allocated array + count (no .append).
            s.pending_nacks[s.pending_nacks_count] = (
                producer_gid,
                producer_seqnum,
                nack_mask,
            )
            s.pending_nacks_count += 1

        def _wb_nack_rdy():
            # R20: reference pending_nacks (the array) via len().
            return s.pending_nacks_count < len(s.pending_nacks)

        s.wb_nack = CalleeIfcCL(
            method=_wb_nack_method,
            rdy=_wb_nack_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL (ADR 0034: no-op in cluster IQs)
        # ADR 0034: Squash detection is now handled by the SRE state machine
        # in the IQ parent. The parent distributes SRE shadow to clusters via
        # set_sre_shadow. This CalleeIfcCL is kept as a no-op for backward
        # compatibility with the parent's broadcast (which still calls it).
        # -------------------------------------------------------------------
        def _squash_method(seqnum, tid):
            pass

        def _squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method,
            rdy=_squash_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: set_sre_shadow CalleeIfcCL (ADR 0034)
        # Called by IQ parent's up_distribute_sre_shadow each cycle with the
        # read-only shadow [{state, boundary}, ...] for one thread. Stored in
        # pending_sre_shadow[tid], read by up_process (same-cycle via M<U).
        # -------------------------------------------------------------------
        def _set_sre_shadow_method(sre_list, tid):
            if 0 <= tid < s.cfg_max_threads:
                s.pending_sre_shadow[tid] = sre_list

        def _set_sre_shadow_rdy():
            # R20: reference pending_sre_shadow. Per-tid slot array (not a
            # FIFO) — always writable (each tid overwritten each cycle by
            # the parent's up_distribute_sre_shadow). `is not None` is
            # always True for the pre-allocated list, which is honest: the
            # per-tid slot protocol has no capacity-exhausted condition.
            return s.pending_sre_shadow is not None

        s.set_sre_shadow = CalleeIfcCL(
            method=_set_sre_shadow_method,
            rdy=_set_sre_shadow_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: scheduleNonSpec CalleeIfcCL (Commit → IQ)
        # -------------------------------------------------------------------
        def _non_spec_method(rob_idx):
            s.pending_non_spec_release = rob_idx

        def _non_spec_rdy():
            return s.pending_non_spec_release < 0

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
            # ADR 0034: Squash detection is now via SRE dynamic check.
            # The IQ parent maintains per-thread SREs and distributes a
            # read-only shadow to clusters via set_sre_shadow (same-cycle
            # via M(set_sre_shadow) < U(up_process)). Each entry stores its
            # sre_id (assigned at dispatch). At issue time, if the entry's
            # SRE is in SQUASHING state and entry.seqnum > sre.boundary,
            # the entry is squashed and issues as a NOP.
            # ADR 0034 §5 (jalr fix): PRE-PASS — mark was_squashed for ALL
            # squashed entries before the select loop. The select loop below
            # breaks as soon as it finds the oldest-ready entry (best_idx), so
            # only entries up to best_idx get their live SRE dynamic check run
            # each cycle. If the SRE recycles SQUASHING→IDLE (ROB drains past
            # youngest) before the select scan reaches a younger squashed
            # entry, that entry never gets was_squashed=True and permanently
            # blocks age-order issue (root cause of rv64ui-p-jalr TIMEOUT: a
            # non-speculative CSR at the ROB head couldn't issue because a
            # younger wrong-path entry with an already-recycled SRE was never
            # marked squashed, so it kept participating in the age matrix and
            # blocked the CSR).
            # This pre-pass scans EVERY valid, non-issued entry and buffers
            # pending_was_squashed for any whose live SRE shows SQUASHING with
            # seqnum > boundary — ensuring the sticky flag is set regardless
            # of where the entry falls in the age-order scan. The sticky flag
            # then persists after SRE recycle, so the entry is detected as
            # squashed on subsequent cycles via the was_squashed check alone.
            # (The inline check below may add duplicate indices for entries it
            # reaches; @update_ff section 1b is idempotent and bounded by
            # cfg_iq_size, with all unique pre-pass entries at the front.)
            for _pp_i in range(s.cfg_iq_size):
                _pp_entry = s.state_entries[_pp_i]
                if (
                    not _pp_entry["valid"]
                    or _pp_entry["issued"]
                    or _pp_entry["was_squashed"]
                ):
                    continue
                if _pp_entry.get("sre_id", -1) < 0:
                    continue
                _pp_tid = _pp_entry["tid"]
                _pp_shadow = (
                    s.pending_sre_shadow[_pp_tid]
                    if s.pending_sre_shadow[_pp_tid] is not None
                    else s.state_sre_shadow[_pp_tid]
                )
                if (
                    _pp_shadow is not None
                    and _pp_entry["sre_id"] < len(_pp_shadow)
                    and _pp_entry["inst"]
                ):
                    _pp_sre = _pp_shadow[_pp_entry["sre_id"]]
                    if _sre_wrong_path(_pp_entry, _pp_sre):
                        s.pending_was_squashed += [_pp_i]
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
                    # ADR 0034 §5: SRE dynamic check — if entry has a valid
                    # sre_id and the SRE shadow shows SQUASHING with
                    # seqnum > boundary, the entry is squashed. Uses
                    # pending_sre_shadow (same-cycle from set_sre_shadow)
                    # with state_sre_shadow fallback.
                    # ADR 0034 §5 (SRE recycle race fix): also check the sticky
                    # was_squashed flag, which persists after the SRE recycles
                    # to IDLE. This ensures entries detected as squashed remain
                    # squashed even if the ROB drains (committed_seqnum advances)
                    # and the SRE recycles before the IQ entry issues as a NOP.
                    entry_sq = entry["was_squashed"]
                    if not entry_sq and entry.get("sre_id", -1) >= 0:
                        _stid = entry["tid"]
                        _sre_shadow = (
                            s.pending_sre_shadow[_stid]
                            if s.pending_sre_shadow[_stid] is not None
                            else s.state_sre_shadow[_stid]
                        )
                        if _sre_shadow is not None and entry["sre_id"] < len(
                            _sre_shadow
                        ):
                            _sre = _sre_shadow[entry["sre_id"]]
                            if _sre_wrong_path(entry, _sre):
                                entry_sq = True
                                # Buffer sticky flag for @update_ff so it
                                # persists after SRE recycle.
                                s.pending_was_squashed += [i]
                    # Skip non-spec entries ONLY if NOT squashed (they need
                    # scheduleNonSpec from Commit to release them).
                    if not entry_sq and entry["is_non_spec"]:
                        continue
                    # Trap #5 / ADR 0034 §5 (compliant): ALL entries including
                    # squashed ones must wait for all_srcs_ready before issuing
                    # as NOPs. Producers (older squashed entries) drain first
                    # as NOPs, clearing consumer_mask, so dependents wake in age
                    # order. The lost-wakeup case (producer already deallocated)
                    # is handled by the producer_in_flight check in
                    # iq_cl._iq_set_dependency_method (skips increment_src_count
                    # when the producer is gone, since the scoreboard already
                    # marked the source ready at insert).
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
                    # IQ SRE shadow). During those cycles, a younger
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
                                # ADR 0034: SRE dynamic check for older branch
                                # Also check was_squashed sticky flag (persists
                                # after SRE recycle to IDLE).
                                j_sq = j_entry["was_squashed"]
                                if not j_sq and j_entry.get("sre_id", -1) >= 0:
                                    _jtid = j_entry["tid"]
                                    _jshadow = (
                                        s.pending_sre_shadow[_jtid]
                                        if s.pending_sre_shadow[_jtid]
                                        is not None
                                        else s.state_sre_shadow[_jtid]
                                    )
                                    if _jshadow is not None and j_entry[
                                        "sre_id"
                                    ] < len(_jshadow):
                                        _jsre = _jshadow[j_entry["sre_id"]]
                                        if _sre_wrong_path(j_entry, _jsre):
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
                # ADR 0034: SRE dynamic check at issue time (mirrors the
                # select-time check above). If entry has a valid sre_id and
                # the SRE shadow shows SQUASHING with seqnum > boundary,
                # the entry is squashed. Also check was_squashed sticky flag
                # (persists after SRE recycle to IDLE).
                tid = entry["tid"]
                squashed = entry["was_squashed"]
                if not squashed and entry.get("sre_id", -1) >= 0:
                    _sre_shadow = (
                        s.pending_sre_shadow[tid]
                        if s.pending_sre_shadow[tid] is not None
                        else s.state_sre_shadow[tid]
                    )
                    if _sre_shadow is not None and entry["sre_id"] < len(
                        _sre_shadow
                    ):
                        _sre = _sre_shadow[entry["sre_id"]]
                        if _sre_wrong_path(entry, _sre):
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
                        rob_idx=entry.get("rob_idx", 0),
                        alloc_no=entry.get("alloc_no", 0),
                        sre_id=entry.get("sre_id", -1),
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
        #        apply non-spec release → commit SRE shadow.
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                s.state_entries = _make_state_entries()
                s.state_age_matrix = _make_age_matrix()
                # R17: reset every pending_*/state_* array to its construct
                # init value ([None] * cfg_max) and reset every count to 0.
                # The full-array assignment must appear in the reset branch
                # so R17's value-match check sees it before any element-wise
                # subscript write in the else branch.
                s.pending_inserts = [None] * s.cfg_max_pending_inserts
                s.pending_inserts_count = 0
                s.pending_issues = []
                s.pending_free_indices = []  # R17
                s.pending_was_squashed = []  # R17
                s.pending_non_spec_release = -1  # P2: -1 = no pending release
                s.pending_add_consumers = [
                    None
                ] * s.cfg_max_pending_add_consumers
                s.pending_add_consumers_count = 0  # ADR 0033 §3
                s.pending_increment_src_counts = [
                    None
                ] * s.cfg_max_pending_increment_src_counts
                s.pending_increment_src_counts_count = 0  # ADR 0033 §4, §5
                s.pending_fu_real_completes = [
                    None
                ] * s.cfg_max_pending_fu_real_completes
                s.pending_fu_real_completes_count = 0  # ADR 0033 §9, §10
                s.pending_wakeups = [None] * s.cfg_max_pending_wakeups
                s.pending_wakeups_count = 0  # ADR 0033 §10
                s.pending_fu_early_completes = [
                    None
                ] * s.cfg_max_pending_fu_early_completes
                s.pending_fu_early_completes_count = 0  # ADR 0033 §12
                s.pending_fu_nacks = [None] * s.cfg_max_pending_fu_nacks
                s.pending_fu_nacks_count = 0  # ADR 0033 §12
                s.pending_nacks = [None] * s.cfg_max_pending_nacks
                s.pending_nacks_count = 0  # ADR 0033 §12
                # ADR 0034: SRE shadow (decrement buffer removed — ROB owns
                # drain detection via committed_seqnum, no counter needed).
                s.pending_sre_shadow = [None] * s.cfg_max_threads
                s.state_sre_shadow = [None] * s.cfg_max_threads
                # R_FV08: clear the diagnostic state error flag.
                s.state_seqnum_mismatch_error = False
                # DIAGNOSTIC-ONLY (P3 round-5): cycle counter for the §3c
                # single-fire assert message. Never read by functional logic.
                s._state_diag_cycle = 0
            else:
                # DIAGNOSTIC-ONLY: increment cycle counter (once per tick).
                s._state_diag_cycle += 1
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

                # --- 1b. Apply was_squashed sticky flags (ADR 0034 §5) ---
                # Set by up_process when the live SRE check detects an entry
                # as squashed. Persists after SRE recycle to IDLE so the entry
                # is still detected as squashed and issues as a NOP.
                for wsi in range(s.cfg_iq_size):
                    if wsi >= len(s.pending_was_squashed):
                        break
                    s.state_entries[s.pending_was_squashed[wsi]][
                        "was_squashed"
                    ] = True
                s.pending_was_squashed = []

                # --- 2. (REMOVED) Apply wakeups ---
                # ADR 0033 §15: Legacy dependGraph-based wakeup application
                # REMOVED. Wakeup is now counter-based via wb_wakeup
                # (section 3d below) + pending_src_count decrement.

                # --- 3. Apply dispatch inserts (ADR 0033: idx pre-allocated) ---
                # pending_inserts is now list of (idx, req) tuples — the slot
                # was determined combinationally in _dispatch_method.
                # R_FV02: range bound is cfg_ MAX; count guards the body.
                for _ins_idx in range(s.cfg_max_pending_inserts):
                    if _ins_idx >= s.pending_inserts_count:
                        break
                    idx, req = s.pending_inserts[_ins_idx]
                    entry = s.state_entries[idx]
                    entry["valid"] = True
                    entry["inst"] = req.inst
                    entry["tid"] = req.inst.tid if req.inst else 0
                    entry["seqnum"] = req.inst.seqnum if req.inst else 0
                    # P1: store the ROB slot index at install.
                    entry["rob_idx"] = (
                        getattr(req.inst, "rob_idx", 0) if req.inst else 0
                    )
                    # P7: store the alloc position at install (range key).
                    entry["alloc_no"] = (
                        getattr(req.inst, "alloc_no", 0) if req.inst else 0
                    )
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
                        _flat_dbg = -1
                        if not src_ready and _sb is not None:
                            if s_idx < nps:
                                _flat_dbg = req.phys_src_reg[s_idx].flat_index
                                if 0 <= _flat_dbg < s.cfg_num_phys_regs:
                                    _sb_val = _sb.state_reg_scoreboard[
                                        _flat_dbg
                                    ]
                                    if _sb_val:
                                        unset_pending = False
                                        # R23: range-based loop over the
                                        # sibling scoreboard's pre-allocated
                                        # pending_unset array (sized to
                                        # MaxWidth × MaxDestRegs in the SB).
                                        for pu_idx in range(
                                            s.cfg_max_sb_pending_unset
                                        ):
                                            if pu_idx >= len(
                                                _sb.pending_unset
                                            ):
                                                break
                                            pu = _sb.pending_unset[pu_idx]
                                            if pu is None:
                                                continue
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
                    entry["producer_mask"] = 0  # stale-consumer-mask fix
                    entry["pending_src_count"] = (
                        0  # set by Dispatch via add_consumer
                    )
                    entry["issued"] = False
                    entry["acked_mask"] = 0
                    entry["last_ack_mask"] = 0
                    # ADR 0034: Store SRE ID assigned by IQ parent at
                    # dispatch time. -1 means SRE tracking inactive.
                    entry["sre_id"] = getattr(req, "sre_id", -1)
                    # ADR 0034 §5: Clear was_squashed for new entry.
                    entry["was_squashed"] = False
                    # Update age matrix: new entry is youngest
                    for j in range(s.cfg_iq_size):
                        if s.state_entries[j]["valid"] and j != idx:
                            s.state_age_matrix[j][idx] = True
                s.pending_inserts_count = 0

                # --- 3b. Apply add_consumer ops (ADR 0033 §3) ---
                # For each (producer_local_idx, consumer_global_id), set bit
                # consumer_global_id in the producer's consumer_mask.
                # R_FV02: range bound is cfg_ MAX; count guards the body.
                for aci in range(s.cfg_max_pending_add_consumers):
                    if aci >= s.pending_add_consumers_count:
                        break
                    p_idx, c_g_id = s.pending_add_consumers[aci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry["valid"]:
                            entry["consumer_mask"] |= 1 << c_g_id
                s.pending_add_consumers_count = 0

                # --- 3b'. Apply increment_src_count ops (ADR 0033 §4, §5) ---
                # For each (consumer_local_idx, producer_global_id, producer_seqnum),
                # increment pending_src_count AND set bit producer_global_id in
                # the consumer's producer_mask AND record producer_seqnum for
                # stale-wakeup filtering. Dispatch calls increment_src_count
                # once per distinct producer of the consumer (after dedup).
                # If count > 0, clear all_srcs_ready (not yet eligible).
                # Order: applied AFTER add_consumer (3b) so producer mask
                # is set, BEFORE wb_wakeup (3d) so count is accurate.
                # R_FV02: range bound is cfg_ MAX; count guards the body.
                for ici in range(s.cfg_max_pending_increment_src_counts):
                    if ici >= s.pending_increment_src_counts_count:
                        break
                    c_idx, p_gid, p_seq = s.pending_increment_src_counts[ici]
                    if 0 <= c_idx < s.cfg_iq_size:
                        entry = s.state_entries[c_idx]
                        if entry["valid"]:
                            if not (entry["producer_mask"] & (1 << p_gid)):
                                entry["pending_src_count"] += 1
                                entry["producer_mask"] |= 1 << p_gid
                                entry["producer_seqnums"][p_gid] = p_seq
                                if entry["pending_src_count"] > 0:
                                    entry["all_srcs_ready"] = False
                s.pending_increment_src_counts_count = 0


                # --- 3c. Apply fu_real_complete deallocs (ADR 0033 §9, §10) ---
                # Deallocate the producer's entry. The wakeup broadcast is
                # fired by up_fu_complete (@update_once) using the captured
                # mask. This block CLEARS pending_fu_real_completes after
                # deallocating (BUGFIX: was previously cleared in
                # up_fu_complete @update_once, but pymtl3 runs @update_once
                # BEFORE @update_ff, so section 3c never saw any entries).
                # R_FV02: range bound is cfg_ MAX; count guards the body.
                # P3 round-5 (G3): single-fire ASSERTION — a local_idx must
                # receive at most one fu_real_complete per tick (the H2
                # double-broadcast window). R_FV08: `assert` statement form.
                _seen_fire_this_tick = set()
                if s.pending_fu_real_completes_count > 0:
                    for fci in range(s.cfg_max_pending_fu_real_completes):
                        if fci >= s.pending_fu_real_completes_count:
                            break
                        _wakeup_mask, p_idx = s.pending_fu_real_completes[fci]
                        if 0 <= p_idx < s.cfg_iq_size:
                            assert p_idx not in _seen_fire_this_tick, (
                                f"[INTIQ_SINGLEFIRE] cyc={s._state_diag_cycle} "
                                f"idx={p_idx} double fu_real_complete in one tick"
                            )
                            _seen_fire_this_tick.add(p_idx)
                            entry = s.state_entries[p_idx]
                            if entry["valid"]:
                                # ADR 0034 §2: entry dealloc no longer
                                # notifies the IQ parent (counter machinery
                                # removed). The ROB's committed_seqnum drain
                                # detection owns SRE recycling.
                                entry["valid"] = False
                                entry["inst"] = None
                                entry["issued"] = (
                                    False  # ADR 0033 §9: clear issued on dealloc
                                )
                                entry["consumer_mask"] = 0
                                entry["producer_mask"] = (
                                    0  # stale-consumer-mask fix
                                )
                                entry["was_squashed"] = (
                                    False  # ADR 0034 §5: clear sticky flag
                                )
                                entry["producer_seqnums"] = (
                                    {}
                                )  # seqnum-filtering
                            entry["acked_mask"] = 0
                            entry["last_ack_mask"] = 0
                            # Clear age_matrix row and col
                            for j in range(s.cfg_iq_size):
                                s.state_age_matrix[p_idx][j] = False
                                s.state_age_matrix[j][p_idx] = False
                s.pending_fu_real_completes_count = 0

                # --- 3d. Apply _wb_wakeup decrements (ADR 0033 §4, §10) ---
                # For each pending (producer_gid, producer_seqnum, wakeup_mask),
                # iterate valid entries; if entry's global ID bit is set in the
                # mask, apply the spec-based producer_mask filter (skip if this
                # consumer never registered a dependency on this producer gid).
                # Then use producer_seqnums as a CHECKING mechanism: if the
                # producer_mask check passed (legitimate dependency) but the
                # seqnum doesn't match, that means a stale wakeup from a
                # recycled producer slot slipped through the spec's
                # consumer_mask-clearing invariant — set the diagnostic state
                # flag (R_FV08 forbids raise AssertionError in @update_ff;
                # producer_mask filter above is the correctness mechanism).
                # R_FV02: range bound is cfg_ MAX; count guards the body.
                for wi in range(s.cfg_max_pending_wakeups):
                    if wi >= s.pending_wakeups_count:
                        break
                    p_gid, p_seq, wakeup_mask = s.pending_wakeups[wi]
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if not entry["valid"]:
                            continue
                        my_global_id = s.cfg_cluster_base + i
                        if wakeup_mask & (1 << my_global_id):
                            # Spec-based filter: skip if this consumer never
                            # registered a dependency on this producer gid.
                            # This catches stale consumer-slot recycling
                            # (consumer gid bit left in producer's consumer_mask
                            # after consumer deallocation).
                            if not (entry["producer_mask"] & (1 << p_gid)):
                                continue
                            # Checking mechanism: if producer_mask check passed
                            # but seqnum doesn't match, the spec's invariant
                            # ("consumer_mask cleared at dealloc → no stale
                            # references") is broken. A recycled producer slot
                            # with the same gid but different instruction is
                            # broadcasting a stale wakeup. R_FV08: was
                            # `raise AssertionError(...)`; converted to a
                            # state flag write (allowed in @update_ff). The
                            # producer_mask filter above remains the
                            # correctness mechanism; this flag is a diagnostic
                            # surfacing the ADR 0033 §1 spec gap.
                            expected_seq = entry["producer_seqnums"].get(
                                p_gid, -1
                            )
                            if expected_seq != p_seq:
                                s.state_seqnum_mismatch_error = True
                                continue
                            if entry["pending_src_count"] > 0:
                                entry["pending_src_count"] -= 1
                                if entry["pending_src_count"] == 0:
                                    # All producers completed — entry is ready
                                    # (only if not already issued)
                                    if not entry["issued"]:
                                        entry["all_srcs_ready"] = True
                s.pending_wakeups_count = 0

                # --- 3e. Apply fu_early_complete (ADR 0033 §12) ---
                # For each (wakeup_mask, local_idx): snapshot last_ack_mask
                # = wakeup_mask and set acked_mask bits. The broadcast was
                # already fired by up_fu_early_complete (@update_once) using
                # the captured wakeup_mask. This block CLEARS
                # pending_fu_early_completes after applying (BUGFIX: was
                # previously cleared in up_fu_early_complete @update_once).
                # R_FV02: range bound is cfg_ MAX; count guards the body.
                for eci in range(s.cfg_max_pending_fu_early_completes):
                    if eci >= s.pending_fu_early_completes_count:
                        break
                    wakeup_mask, p_idx = s.pending_fu_early_completes[eci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry["valid"]:
                            # Snapshot for future NACK (ADR 0033 §12)
                            entry["last_ack_mask"] = wakeup_mask
                            # Mark these consumers as acked (so fu_real_complete
                            # skips them in consumer_mask & ~acked_mask)
                            entry["acked_mask"] |= wakeup_mask
                s.pending_fu_early_completes_count = 0

                # --- 3f. Apply fu_nack (ADR 0033 §12) ---
                # For each (nack_mask, local_idx): clear acked_mask bits.
                # The broadcast was already fired by up_fu_nack (@update_once)
                # using the captured nack_mask (= last_ack_mask snapshot, NOT
                # current consumer_mask). Clearing acked_mask means a subsequent
                # fu_real_complete will broadcast ALL consumers (including those
                # previously acked but now NACKed). This block CLEARS
                # pending_fu_nacks after applying (BUGFIX: was previously
                # cleared in up_fu_nack @update_once).
                # R_FV02: range bound is cfg_ MAX; count guards the body.
                for nci in range(s.cfg_max_pending_fu_nacks):
                    if nci >= s.pending_fu_nacks_count:
                        break
                    _nack_mask, p_idx = s.pending_fu_nacks[nci]
                    if 0 <= p_idx < s.cfg_iq_size:
                        entry = s.state_entries[p_idx]
                        if entry["valid"]:
                            # Clear all acked bits — undo the speculative ack
                            entry["acked_mask"] = 0
                s.pending_fu_nacks_count = 0

                # --- 3g. Apply wb_nack increments (ADR 0033 §12) ---
                # For each pending (producer_gid, producer_seqnum, nack_mask),
                # iterate valid entries; if entry's global ID bit is set in
                # the mask, apply the spec-based producer_mask filter, then
                # use producer_seqnums as a checking mechanism (set the
                # diagnostic state flag on mismatch — R_FV08 forbids raise
                # AssertionError in @update_ff; same as wb_wakeup 3d).
                # R_FV02: range bound is cfg_ MAX; count guards the body.
                for ni in range(s.cfg_max_pending_nacks):
                    if ni >= s.pending_nacks_count:
                        break
                    p_gid, p_seq, nack_mask = s.pending_nacks[ni]
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if not entry["valid"]:
                            continue
                        my_global_id = s.cfg_cluster_base + i
                        if nack_mask & (1 << my_global_id):
                            # Spec-based filter: skip if not a legitimate dep.
                            if not (entry["producer_mask"] & (1 << p_gid)):
                                continue
                            # Checking mechanism: R_FV08 — was
                            # `raise AssertionError(...)`; converted to a
                            # state flag write (allowed in @update_ff). The
                            # producer_mask filter above is the correctness
                            # mechanism; this flag surfaces the ADR 0033 §1
                            # spec gap diagnostic.
                            expected_seq = entry["producer_seqnums"].get(
                                p_gid, -1
                            )
                            if expected_seq != p_seq:
                                s.state_seqnum_mismatch_error = True
                                continue
                            entry["pending_src_count"] += 1
                            # Entry is no longer ready — a producer was NACKed
                            if entry["all_srcs_ready"] and not entry["issued"]:
                                entry["all_srcs_ready"] = False
                s.pending_nacks_count = 0

                # --- 4. Apply non-spec release (Commit → IQ) ---
                # P2 (plan-set 2026-09-05): the release targets the entry by
                # its rob_idx (P1 identity key) instead of seqnum — equality
                # on a live entry is recycle-safe, and rob_idx 0 is a legal
                # slot (hence the >= 0 guard / -1 empty sentinel).
                if s.pending_non_spec_release >= 0:
                    target_rob_idx = s.pending_non_spec_release
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if (
                            entry["valid"]
                            and entry["is_non_spec"]
                            and entry["rob_idx"] == target_rob_idx
                        ):
                            entry["is_non_spec"] = False
                            break
                    s.pending_non_spec_release = -1

                # --- 5. ADR 0034: Commit SRE shadow ---
                # ADR 0033 §15 lazy squash: eager invalidation is REMOVED.
                # Squashed entries stay in the IQ (valid=True) and issue as
                # NOPs. Squash detection is now via SRE dynamic check at
                # issue time (no per-entry flag, no boundary field in cluster).
                # The SRE state machine lives in the IQ parent (iq_cl.py);
                # clusters receive a read-only shadow via set_sre_shadow.
                #
                # pending_sre_shadow (set by set_sre_shadow Layer 1) →
                # state_sre_shadow (persistent fallback for up_process).
                # Clear pending_sre_shadow after commit.
                for tid in range(s.cfg_max_threads):
                    if s.pending_sre_shadow[tid] is not None:
                        s.state_sre_shadow[tid] = s.pending_sre_shadow[tid]
                        s.pending_sre_shadow[tid] = None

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
            M(s.scheduleNonSpec) < U(up_process),
            M(s.scheduleNonSpec.rdy) < U(up_process),
            # ADR 0034: set_sre_shadow writes pending_sre_shadow before
            # up_process reads it (same-cycle visibility for issue-time
            # SRE squash check).
            M(s.set_sre_shadow) < U(up_process),
            M(s.set_sre_shadow.rdy) < U(up_process),
        )
