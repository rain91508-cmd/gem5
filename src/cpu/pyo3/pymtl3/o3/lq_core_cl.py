"""LQCoreCL — Load Queue + violation detector + forwarding trigger sub-block.

Spec reference: LSQ_Block_Spec.md §2.1 (LQ entries), §2.5 (violation CAM),
§3.3 (load execute), §3.7 (violation detection)

Owns: LQ entry array, violation detector (violation_check CalleeIfcCL called
by SQ), forwarding trigger (forward_query CallerIfcCL calls SQ), D-Cache
response handling, execute response to WriteBack.

Physical addresses only for violation CAM (CONTEXT.md mandate).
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

from .interfaces.fu_complete_ifc import LSQExecuteRespBundle
from .interfaces.lsq_dcache_ifc import (
    LoadDCacheResp,
    LoadToDCacheReq,
)
from .interfaces.types import (
    FaultInfo,
    as_fault_info,
    fault_code_of,
)
from .params import O3Params as P


# TEMPORARY verification counters (Design B load-side `older_stores_scanned`
# selector non-vacuity; task 3d of the ADR-0042 correction).  Module-level
# ints, deliberately NOT model state (the same probe idiom plan §15 used for
# the OCC_PROBE), so they add no registered variables.  Read by the
# LSQ_AGE_CHECK periodic summary in up_process_lq_dump; a fresh process per
# test is assumed (sun/sched_bisect runner), so they start at zero.
_BIT_PROBE = {
    "pop_blocked": 0,  # LQ pops held because the entry bit was UNSET
    "pop_released": 0,  # LQ pops that proceeded (bit SET)
    "scan_skipped": 0,  # scan candidates skipped because the bit was SET
}


class LQCoreCL(Component):
    """LQ Core sub-block: LQ entries + violation detector + forwarding trigger."""

    def construct(
        s,
        cfg_lq_size=P.LQSize,
        cfg_max_threads=P.MaxThreads,
        cfg_cache_block_size=64,
        cfg_sq_size=P.SQSize,
        cfg_LSQDepCheckShift=0,  # GAP-R3-6: address shift for violation CAM
        cfg_ResponseBufferDepth=1,  # GAP-R3-4: dcache resp FIFO depth
        cfg_DcacheReadPorts=3,  # Batch 6: Stage C D-Cache read-port budget
        cfg_ISS_LAT=P.ISS_LAT,  # ADR 0033 §12 Q15
        cfg_L1_HIT_LAT=P.L1_HIT_LAT,  # ADR 0033 §12 Q15
        cfg_L2_HIT_LAT=P.L2_HIT_LAT,
        # R12 (plan-set 2026-11-02 P5): pin the speculative-wake chain depth
        # instead of deriving it.  -1 keeps the derived depth
        # (cfg_L*_HIT_LAT - cfg_ISS_LAT); a value >= 0 pins it.  A caller that
        # owns the resolve-latency policy (the cachehier TB: a real variable-
        # latency hierarchy, spec's degenerate no-speculative-ack case) declares
        # the depth at construct instead of poking the field afterwards.
        cfg_l1_shift_depth_override=-1,
        cfg_l2_shift_depth_override=-1,
    ):  # ADR 0033 §12 Q15
        s.cfg_lq_size = cfg_lq_size
        s.cfg_max_threads = cfg_max_threads
        s.cfg_cache_block_size = cfg_cache_block_size
        s.cfg_sq_size = cfg_sq_size
        s.cfg_LSQDepCheckShift = cfg_LSQDepCheckShift  # GAP-R3-6
        s.cfg_ResponseBufferDepth = cfg_ResponseBufferDepth  # GAP-R3-4
        s.cfg_DcacheReadPorts = cfg_DcacheReadPorts  # Batch 6
        # ADR 0033 §12 Q15: Speculative wakeup timing parameters.
        # Invariant: L2_HIT_LAT >= L1_HIT_LAT (enforced at construct time).
        s.cfg_ISS_LAT = cfg_ISS_LAT
        s.cfg_L1_HIT_LAT = cfg_L1_HIT_LAT
        s.cfg_L2_HIT_LAT = cfg_L2_HIT_LAT
        assert cfg_L2_HIT_LAT >= cfg_L1_HIT_LAT, (
            f"ADR 0033 §12 Q15 invariant violated: L2_HIT_LAT "
            f"({cfg_L2_HIT_LAT}) must be >= L1_HIT_LAT ({cfg_L1_HIT_LAT})"
        )

        # Class B: module-level helpers moved into construct() as local
        # functions so R32 (external calls) treats them as local helpers.
        def _sext_load_data(data, size, is_signed):
            """Sign-extend load data from size bytes to 64-bit unsigned.

            For signed loads (lb/lh/lw/ld), sign-extend from size*8 bits.
            For unsigned loads (lbu/lhu/lwu), zero-extend (mask to 64 bits).
            For 8-byte loads (ld/lwu is not 8), no extension needed.
            """
            if size >= 8:
                result = data & 0xFFFFFFFFFFFFFFFF
            elif is_signed:
                bit_width = size * 8
                sign_bit = 1 << (bit_width - 1)
                result = (data & (sign_bit - 1)) - (data & sign_bit)
                result = result & 0xFFFFFFFFFFFFFFFF
            else:
                result = data & ((1 << (size * 8)) - 1)
            return result

        def _finalize_load_data(data, size, is_signed, dest_flat_index):
            """Form the architectural value a load writes to its destination.

            Applies integer sign/zero-extension via _sext_load_data, then
            RISC-V float-load NaN-boxing: flw loads 32 bits into an FLEN=64
            float register and NaN-boxes the result (high 32 bits set to all
            1s); flh (Zfh plan-set P10, ADR 0036 extension) loads 16 bits and
            NaN-boxes with the 48-bit mask (bits [63:16] set to all 1s).
            The destination physical-register flat index identifies the
            class: flat indices in [FlatIndexBase_Float, FlatIndexBase_Vec)
            are float regs.  This restores correct flw/fsd round-trips (fsd
            stores the full NaN-boxed 64-bit value; Spike gold trace:
            flw f1 -> 0xffffffff40000000).
            """
            val = _sext_load_data(data, size, is_signed)
            if (
                P.FlatIndexBase_Float <= dest_flat_index < P.FlatIndexBase_Vec
            ):
                if size == 4:
                    val |= 0xFFFFFFFF00000000
                elif size == 2:
                    val |= 0xFFFFFFFFFFFF0000
            return val & 0xFFFFFFFFFFFFFFFF

        # ADR 0022: bit-field tag encoding [is_sq:1][is_frag1:1][idx:N].
        # N = ceil(log2(max(LQSize, SQSize))) — 5 for size=32.
        s.cfg_tag_n = max(1, (max(cfg_lq_size, cfg_sq_size) - 1).bit_length())
        # Per-thread partition size (Spec §2.1)
        if cfg_max_threads > 0:
            s.cfg_lq_per_thread = cfg_lq_size // cfg_max_threads
        else:
            s.cfg_lq_per_thread = cfg_lq_size

        # cl_check: const_func
        def _make_lq_entries():
            result = [None] * s.cfg_lq_size
            for i in range(s.cfg_lq_size):
                result[i] = {
                    "valid": False,
                    "seqnum": 0,
                    # P1 (plan-set 2026-09-05): ROB slot index (identity key).
                    "rob_idx": 0,
                    "alloc_no": 0,
                    # SRE-cancel (B): the load's SRE id (from Dispatch, via the
                    # insert ifc).  Threaded out with the violation report so
                    # Commit's SRE cancel test can index the load's own epoch on
                    # the memory-violation squash path.  -1 = unknown sentinel.
                    "sre_id": -1,
                    "phys_addr": 0,
                    "size": 0,
                    "is_signed": False,  # sign-extend load data (lb/lh/lw)
                    "eff_addr_valid": False,
                    "completed": False,
                    # P3 (plan-set 2026-09-05 round 4): LDA-issued flag —
                    # True once set_execute_fields applied (execute_load
                    # processed: vaddr written, DTLB triggered, L1/L2 spec
                    # slots pushed). Reset on every insert. Gates the Q13
                    # narrowed squash walk (only in-flight loads) and the
                    # retained Q16 shift-register-clear half.
                    "lda_issued": False,
                    "sq_head": 0,
                    "data": 0,
                    "pc": 0,
                    "strictly_ordered": False,
                    "possible_load_violation": False,
                    "split": None,
                    "fsm": "idle",
                    "tid": 0,
                    # Bug 5: dest_phys_reg for WriteBack. Set at dispatch by
                    # parent.up_process (same direct-write pattern as
                    # predicted_producer_seq).  Used by LSQExecuteRespBundle
                    # construction at execute_resp call sites so WriteBack
                    # knows which physical register to write load data to.
                    "dest_phys_reg": 0,
                    # ACT4 x0-poison fix (ruled (a)): dest-existence bit
                    # next to dest_phys_reg.  False = the load's dest was
                    # discarded at Decode (e.g. `ld x0`); dest_phys_reg is
                    # then don't-care and every completion site suppresses
                    # its register side effects (no sb_setReg, resp carries
                    # dest_valid=False → WriteBack derives dest_count=0).
                    "dest_valid": False,
                    # ADR 0021 (C4): is_lr flag for LL/SC reservation clear on
                    # snoop ReExec (Spec §3.7).  Set by insert when the load is
                    # a load-reserved (LR) instruction.
                    "is_lr": False,
                    # GAP-R3-2: data-prefetch load skips SQ forward CAM
                    # (still accesses D-Cache to warm the cache).
                    "is_data_prefetch": False,
                    # ADR 0029: FENCE load-barrier entry — REMOVED by ADR 0041.
                    # The dummy LQ fence entry is gone entirely (a FENCE
                    # allocates NO LQ entry; its anchor is the SQ barrier
                    # placeholder).  The is_load_barred LQ scan this flag fed
                    # is deleted with it.
                    # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag for
                    # hlv/hsv — set at insert; carried to the DTLB request so
                    # the TB two-stage walker translates this access.
                    "force_virt": False,
                    # ADR 0024 D3 (H4): AMO LQ+SQ pair flag. Set at insert_load
                    # for AMO instructions. Causes forward_query to SKIP this
                    # LQ's own SQ entry (same seqnum) — the AMO LQ needs the
                    # OLD value from D-Cache, not the new value from its SQ.
                    "is_atomic": False,
                    "is_acquire": False,  # rv64ua: aq acquire barrier (Tier-2)
                    "sq_idx": -1,  # rv64ua: paired AMO SQ entry (for set_amo_data)
                    # C1: Partial-forwarding stall (Spec §3.6,
                    # LQCoreCL_SubBlock_Spec.md §3.2).  When forward_query
                    # returns partial=True (a younger store partially overlaps
                    # the load), the load stalls internally in the LSQ
                    # (ADR 0020: LSQ-owns-re-execution — no IQ re-issue).
                    # stalled=True makes the entry invisible to CAMs/snoops
                    # (eff_addr_valid also cleared).  Un-stalled by
                    # store_complete_notify(stalling_store_seq).
                    "stalled": False,
                    "stalling_store_seq": 0,
                    # C10 (Cycle C fix): SQ index of a waiting_data store
                    # discovered by forward_query at execute time. Set by
                    # up_once_load_translated when forward_query returns
                    # found_waiting_data=True. Checked by
                    # up_once_dependents_unstall against the broadcast sq_idx
                    # to un-stall dynamically-dependent loads. Replaces the
                    # previous in-place mutation of state_sq[idx].dependents
                    # by forward_query (which was an R15 violation and created
                    # constraint Cycle C).
                    "waiting_sq_idx": -1,
                    # Design B (2026-09-26, plan-set seqnum-age-key-removal
                    # §13.1/§14): SQ ALLOCATION SNAPSHOT at this load's
                    # dispatch = the SQ's monotone per-thread allocation
                    # counter value at the load's insert point (including the
                    # same-cycle older pending store — the identical
                    # adjustment the SQ ring tail / `sq_head` receives in
                    # LSQParentCL).  Replaces the retired
                    # `youngest_older_store_sq_idx` hold pointer.
                    # FUNCTIONAL KEY: in the store->load violation scan "this
                    # load is younger than the scanning store" is
                    #     entry["sq_snap"] > store_sq_alloc
                    # HW contract: 5-bit SQ index + 1 generation bit = 6 bits,
                    # modulus 2*SQSize, ordered with the wrap-aware half-range
                    # rule 0 < ((sq_snap - store_sq_alloc) mod 2*SQSize)
                    # < SQSize.  The true distance is <= SQSize because every
                    # store allocated after this load's dispatch point is
                    # still live (stores commit in order, and a store behind
                    # an un-translated store cannot commit) — see the bound
                    # assert in up_once_violation_process.  The model keeps a
                    # PLAIN MONOTONE INT (exactly how P7 modelled the ROB
                    # position, ADR 0010) and compares with `>`.
                    "sq_snap": 0,
                    # Design B load-side selector (2026-09-26, ADR 0042
                    # correction): True iff every store older than this load
                    # (sq_alloc < sq_snap) had already completed its
                    # translate-time violation scan when the SQ's per-thread
                    # watermark was last committed.  It is the MATERIALISED
                    # form of the (now retired) pop-gate predicate
                    # `state_sq_oldest_unscanned >= 0 and
                    # state_sq_oldest_unscanned < sq_snap` — i.e. exactly its
                    # complement — and is re-derived every cycle in
                    # up_process from the committed watermark.  Cleared on
                    # every (re)allocation at insert (a recycled entry must
                    # start UNSET).  Used by BOTH the LQ pop hold (sampled by
                    # the later staged writers) and the store->load violation
                    # scan (set => the load is older than any store scanning
                    # later => skip WITHOUT comparing snapshots).
                    "older_stores_scanned": False,
                    # C3: TLBI stale re-translation (Spec §3.8, §3.9,
                    # LQCoreCL_SubBlock_Spec.md §1.10-§1.12, §3.8, §3.9).
                    # has_stale_translation is set by tlbi_inv @update_ff on
                    # in-flight entries (eff_addr_valid=1 && !completed=1) for
                    # the invalidated tid.  An eager @update_once scan
                    # re-issues DTLB translate_req with the entry's stored
                    # vaddr.  Cleared only when the D-Cache response arrives
                    # (full re-execution: DTLB -> D-Cache -> clear, §3.11).
                    "has_stale_translation": False,
                    # C3 prerequisite: persist vaddr for re-translation.
                    # vaddr is the original virtual address from execute_load;
                    # re-translation requires it to re-issue DTLB.
                    "vaddr": 0,
                    # C10: Split/unaligned D-Cache access fragment fields
                    # (Spec §2, §3.10, §3.11, ADR 0021 C10).  When a load
                    # crosses a 4KB page boundary, the parent splits it into
                    # two fragments.  frag0_received/frag1_received track
                    # D-Cache response arrival; when BOTH received, merge:
                    #   data = frag0_data | (frag1_data << (frag0_size*8))
                    # Partial fault: frag0_fault has priority (lower addr).
                    # Reset to 0/False after merge so a subsequent snoop
                    # ReExec can re-issue and re-merge cleanly.
                    "frag0_data": 0,
                    "frag0_fault": 0,
                    "frag0_received": False,
                    "frag1_data": 0,
                    "frag1_fault": 0,
                    "frag1_received": False,
                    # ADR 0024 Decision 2 (C2): StoreSet predicted producer
                    # seqnum. Set by parent.insert_load via
                    # s.store_set.check_inst(pc) at dispatch time. 0 means no
                    # prediction (load is not expected to depend on any
                    # in-flight store); nonzero is the predicted producer's
                    # seqnum, used by the scheduler to serialize this load
                    # behind the producer.
                    "predicted_producer_seq": 0,
                    # ADR 0024 D3 (C3): pending_producers counter — number of
                    # in-flight predicted producer stores this load is waiting
                    # on. Incremented by the parent at insert_load for each
                    # predicted producer; decremented by up_once_dependents_unstall
                    # on each dependents_update broadcast from an SQ entry whose
                    # bit lq_idx is set. When >0, up_once_load_translated GATES
                    # load execution (no forward_query / dcache_load_pa_req) and
                    # parks the entry in fsm='stalled'. When it reaches 0, the
                    # un-stall block re-triggers fsm='translated' so Stage B/C
                    # re-run (LSQ-owns-re-execution — no IQ re-issue, ADR 0020).
                    "pending_producers": 0,
                    # ADR 0028: inst_list_idx removed (fu_or_lsq_done_idx eliminated;
                    # IQ entry freed at issue time, no instList release needed).
                    # ADR 0033 §9 Q13 + §10: cluster_id and iq_local_id are
                    # set by parent.up_process when execute_load is processed
                    # (carried from pending_exec_load_slots dict).  LSQ owns
                    # fu_real_complete for LDA; these fields are read by every
                    # LDA completion site to fire fu_real_complete to IQ.
                    "cluster_id": 0,
                    "iq_local_id": 0,
                }
            return result

        s.state_lq = _make_lq_entries()
        # Staged per-writer buffer chain (ADR: R14b single-writer next).
        # Each entry-writer @update_once owns exactly ONE next_lq_* buffer and
        # seeds it from the previous writer's buffer, so interface calls inlined
        # in a writer read that writer's own in-progress edits.  Chain order:
        #   B(violation) -> A(process) -> D(unstall_pf) -> dep -> tlbi -> G
        # Each seed is a SHALLOW list alias (list(prev)), so every next_lq_*[i]
        # is the SAME dict object as state_lq[i].  This preserves external
        # between-tick pokes to state_lq[i][field] (sub-block tests): the
        # @update_ff commit rebinds state_lq to the previous tail, but it points
        # back to the identical dict objects that were poked, so the chain
        # carries them forward.  "split" is read-only / whole-replaced within the
        # chain, so sharing dict objects across writers is safe.
        # The commit @update_ff writes the tail (next_lq_G) back to state_lq.
        s.next_lq_B = _make_lq_entries()
        s.next_lq_A = _make_lq_entries()
        s.next_lq_D = _make_lq_entries()
        s.next_lq_dep = _make_lq_entries()
        s.next_lq_tlbi = _make_lq_entries()
        s.next_lq_G = _make_lq_entries()
        # Per-thread head/tail/count (Spec §2.1)
        s.state_lq_head = [0] * s.cfg_max_threads
        s.state_lq_tail = [0] * s.cfg_max_threads
        s.state_lq_count = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # ADR 0033 §12 Q15: L1 speculation shift register.
        # Hardware-style latency pipeline that fires fu_early_complete at
        # `T_issue + L1_HIT_LAT - ISS_LAT` (speculative, before L1 hit/miss
        # known). Each slot holds a pending (cluster_id, iq_local_id) entry;
        # empty slots are marked valid=False.
        # Depth = L1_HIT_LAT - ISS_LAT. With default ISS_LAT=1, L1_HIT_LAT=1,
        # depth = 0 — degenerate (early-ack fires same cycle as issue, no
        # speculation benefit). Set L1_HIT_LAT >= 2 to enable speculation.
        # Shift direction: [0] = pop-side (fires this cycle), [-1] = push-side.
        # -------------------------------------------------------------------
        # R12: a value >= 0 pins the depth; -1 derives it as documented above.
        s.cfg_l1_shift_depth = (
            cfg_l1_shift_depth_override
            if cfg_l1_shift_depth_override >= 0
            else max(0, s.cfg_L1_HIT_LAT - s.cfg_ISS_LAT)
        )

        # cl_check: const_func
        # D4-race fix (ADR 0033 §12 Q15): slot payload carries the producing
        # load's seqnum so the IQ can suppress a stale fu_early_complete on
        # seqnum mismatch (local index recycled to a younger load).
        def _make_l1_shift_slot():
            return {
                "valid": False,
                "cluster_id": 0,
                "iq_local_id": 0,
                "seqnum": 0,
            }

        # Pure factory: reads only s.cfg_l1_shift_depth, writes only local
        # `result`, calls _make_l1_shift_slot (also const_func), returns the
        # built list. Marked const_func so R_FV12 accepts it as the initializer
        # for state_l1_spec_shift_reg (shift register slot array).
        # cl_check: const_func
        def _make_l1_shift_reg():
            result = [None] * s.cfg_l1_shift_depth
            for i in range(s.cfg_l1_shift_depth):
                result[i] = _make_l1_shift_slot()
            return result

        # P1 class L: the L1/L2 shift registers are written in BOTH
        # @update_once (pop/shift in up_once_l1_shift/l2_shift) and @update_ff
        # (push_l1_spec/push_l2_spec applied in up_clear).  The dual-context
        # write is intentional — R_VAR multi-context waiver (the +1-cycle
        # @update_ff push route is the grill-authorized mechanism).
        # cl_check: allow=R_VAR
        s.state_l1_spec_shift_reg = _make_l1_shift_reg()

        # -------------------------------------------------------------------
        # ADR 0033 §12 Q15: L2 speculation shift register.
        # Hardware-style latency pipeline that fires fu_early_complete at
        # `T_tlb + L2_HIT_LAT - ISS_LAT` (speculative, after L1 NACK and
        # PA read is issued to L2). Reuses fu_early_complete CallerIfcCL —
        # IQ's acked_mask is idempotent (Q6.2).
        # Depth = L2_HIT_LAT - ISS_LAT. Invariant: L2_HIT_LAT >= L1_HIT_LAT
        # (enforced at construct time) — guarantees L2 ack arrives strictly
        # after L1 NACK, so IQ sees (ack, nack, ack) sequence.
        # Shift direction matches L1: [0]=pop-side, [-1]=push-side.
        # -------------------------------------------------------------------
        # R12: a value >= 0 pins the depth; -1 derives it as documented above.
        s.cfg_l2_shift_depth = (
            cfg_l2_shift_depth_override
            if cfg_l2_shift_depth_override >= 0
            else max(0, s.cfg_L2_HIT_LAT - s.cfg_ISS_LAT)
        )

        # cl_check: const_func
        # D4-race fix (ADR 0033 §12 Q15): slot payload carries the producing
        # load's seqnum (see _make_l1_shift_slot).
        def _make_l2_shift_slot():
            return {
                "valid": False,
                "cluster_id": 0,
                "iq_local_id": 0,
                "seqnum": 0,
            }

        # Pure factory: reads only s.cfg_l2_shift_depth, writes only local
        # `result`, calls _make_l2_shift_slot (also const_func), returns the
        # built list. Marked const_func so R_FV12 accepts it as the initializer
        # for state_l2_spec_shift_reg (shift register slot array).
        # cl_check: const_func
        def _make_l2_shift_reg():
            result = [None] * s.cfg_l2_shift_depth
            for i in range(s.cfg_l2_shift_depth):
                result[i] = _make_l2_shift_slot()
            return result

        # cl_check: allow=R_VAR  (P1 class L dual-context write, see L1)
        s.state_l2_spec_shift_reg = _make_l2_shift_reg()

        # D4-race fix (ADR 0033 §12 Q15): scan both L1/L2 speculation shift
        # registers and clear any slot matching (cluster_id, iq_local_id).
        # This GENERALIZES the Q16 force-ack clear to normal load completion:
        # a load real-completes at T_tlb+1 (DCACHE_HIT_CYCLES=1) but its L2
        # shift entry pops at T_tlb + L2_HIT_LAT - ISS_LAT (T_tlb+9 with
        # L2_HIT_LAT=10) — ~8 cycles LATER. Without this cancel the stale pop
        # fires fu_early_complete for an IQ local index that has since been
        # recycled to a younger load, waking the younger load's consumers with
        # stale data. Clearing at completion makes the natural pop silent.
        # cl_check: allow=R15  Same-tick shift register visibility required so
        # the natural pop (up_once_l1_shift/up_once_l2_shift) observes the
        # cleared slot. Mirrors up_once_force_ack_clear (Q16).
        def _cancel_shift_speculation(cluster_id, iq_local_id):
            for j in range(s.cfg_l1_shift_depth):
                slot = s.state_l1_spec_shift_reg[j]
                if (
                    slot["valid"]
                    and slot["cluster_id"] == cluster_id
                    and slot["iq_local_id"] == iq_local_id
                ):
                    if os.environ.get("BGE_DEBUG"):
                        print(
                            f"[LQ_CANCEL] l1 slot={j} "
                            f"cluster={cluster_id} iq={iq_local_id}",
                            flush=True,
                        )
                    slot["valid"] = False  # cl_check: allow=R15
                    slot["cluster_id"] = 0  # cl_check: allow=R15
                    slot["iq_local_id"] = 0  # cl_check: allow=R15
                    slot["seqnum"] = 0  # cl_check: allow=R15
            for j in range(s.cfg_l2_shift_depth):
                slot = s.state_l2_spec_shift_reg[j]
                if (
                    slot["valid"]
                    and slot["cluster_id"] == cluster_id
                    and slot["iq_local_id"] == iq_local_id
                ):
                    if os.environ.get("BGE_DEBUG"):
                        print(
                            f"[LQ_CANCEL] l2 slot={j} "
                            f"cluster={cluster_id} iq={iq_local_id}",
                            flush=True,
                        )
                    slot["valid"] = False  # cl_check: allow=R15
                    slot["cluster_id"] = 0  # cl_check: allow=R15
                    slot["iq_local_id"] = 0  # cl_check: allow=R15
                    slot["seqnum"] = 0  # cl_check: allow=R15
            # P7 (D5) pending-clear (2026-08-12 grill G1): the P1-class-L
            # push_l1_spec/push_l2_spec CalleeIfcCL methods buffer their push
            # into pending_push_l1/l2_spec, applied by up_clear (@update_ff,
            # +1 cycle — grill decision 2026-08-11). A load that stalls on a
            # store dependency in the SAME cycle its speculation push is
            # buffered would otherwise survive this cancel (which scans only
            # the committed shift register) and pop later, firing a stale
            # fu_early_complete to wake the dependent consumer to stale data.
            # Clear a matching pending push so up_clear skips the eventual
            # apply — the cancel is idempotent across BOTH the committed
            # state_l1/l2_spec_shift_reg AND the pending push buffer.
            if (
                s.pending_push_l1_spec_valid
                and s.pending_push_l1_spec_cluster_id == cluster_id
                and s.pending_push_l1_spec_iq_local_id == iq_local_id
            ):
                s.pending_push_l1_spec_valid = False
                s.pending_push_l1_spec_cluster_id = 0
                s.pending_push_l1_spec_iq_local_id = 0
                s.pending_push_l1_spec_seqnum = 0
            if (
                s.pending_push_l2_spec_valid
                and s.pending_push_l2_spec_cluster_id == cluster_id
                and s.pending_push_l2_spec_iq_local_id == iq_local_id
            ):
                s.pending_push_l2_spec_valid = False
                s.pending_push_l2_spec_cluster_id = 0
                s.pending_push_l2_spec_iq_local_id = 0
                s.pending_push_l2_spec_seqnum = 0

        # Design B (2026-09-26, §14): the DERIVED commit hold.  Per-thread
        # copy of SQStoreCL's `sq_oldest_unscanned` — the allocation index of
        # the oldest live un-scanned store (see the push in SQStoreCL), or -1
        # when no un-scanned store exists.  The LQ pop gate holds a load while
        # `sq_oldest_unscanned` is older than the load's own `sq_snap`.  No
        # per-entry hold state and no clear CAM: the value is a pure function
        # of the SQ's live state, delivered by a change-triggered push.
        s.state_sq_oldest_unscanned = [-1] * s.cfg_max_threads
        # Shadow checker counters (plan §13.3) — DIAGNOSTIC ONLY, incremented
        # inside the env-gated scan; plain Python ints (same pattern as the
        # retired §12 YOUNGEST_PROBE counters).
        s._next_b_agechk_evals = 0
        s._next_b_agechk_scans = 0
        s._next_b_agechk_mismatch = 0
        s._next_b_agechk_old_younger = 0
        s._next_b_agechk_new_younger = 0
        s._next_b_agechk_violations = 0

        # Sticky violation state (Spec §3.7, ADR 0003) — per-thread
        s.state_violation_valid = [False] * s.cfg_max_threads
        # GAP-R3-3: ignored-responses stat counter (C++ stats.ignoredResponses)
        s.state_ignored_responses = [0] * s.cfg_max_threads
        # R15: pending buffer for @update_once → @update_ff commit
        s.pending_ignored_responses_inc = [0] * s.cfg_max_threads
        s.state_violator_store_seq = [0] * s.cfg_max_threads
        s.state_violator_store_pc = [0] * s.cfg_max_threads
        s.state_violator_load_seq = [0] * s.cfg_max_threads
        s.state_violator_load_pc = [0] * s.cfg_max_threads
        # Perf counter: LQ_VIOL-class store-violation-check squashes
        # (extensible perf facility, plan-set 2026-09-02).  Incremented in
        # up_clear (@update_ff) when a detected violation is committed to the
        # sticky per-thread state (pending_violation_commit).  The perf table
        # "store-violation-check squashes" row is this count.
        s._state_perf_store_violation = 0

        # R32/R_FV08: construct-local wrappers for the interfaces/types
        # helpers (plan-set fv-lsq, checker advice "use local helper
        # functions defined in construct()").  _make_fault_info returns a
        # FRESH descriptor per call — the fault object is stored by reference
        # downstream (same idiom as read_operand_base_cl
        # ._make_direct_fault_info).
        def _make_fault_info():
            return FaultInfo()

        def _fault_code_of(f):
            return fault_code_of(f)

        # Pending requests (Layer 1)
        # ANALYZER-DIAG (env-gated LRSC_DEBUG cycle counter).  R_VAR/R14
        # advice (plan-set fv-lsq P6): renamed _diag_cycle -> _state_diag_cycle
        # — its only write context is up_clear (@update_ff).
        s._state_diag_cycle = 0
        # Batch3-fix: multi-slot insert queue + per-tid tail/count delta
        # (the single-slot pending_insert_* scalars let same-cycle call
        # N+1 overwrite call N; superseded — scalar removal in batch 11).
        s.pending_insert_queue = []
        s.pending_insert_delta = {}
        s.pending_insert = False
        s.pending_insert_lq_idx = (
            0  # ADR 0024 D1: passed in from parent (dispatch-time alloc)
        )
        s.pending_insert_seqnum = 0
        s.pending_insert_rob_idx = 0  # P1
        s.pending_insert_alloc_no = 0  # P7
        # SRE-cancel (B): the load's SRE id carried through the insert ifc.
        # -1 = not supplied (hard error at Commit's guard).
        s.pending_insert_sre_id = -1
        s.pending_insert_size = 0
        s.pending_insert_is_signed = False  # sign-extend for lb/lh/lw
        s.pending_insert_sq_head = 0
        s.pending_insert_pc = 0
        s.pending_insert_strictly_ordered = False
        s.pending_insert_vaddr = 0  # C3: persist vaddr for re-translation
        s.pending_insert_is_lr = False  # G4: LL/SC load-reserved flag
        s.pending_insert_is_acquire = False  # rv64ua
        s.pending_insert_sq_idx = -1  # rv64ua
        s.pending_insert_is_atomic = (
            False  # H4: ADR 0024 D3 AMO LQ+SQ pair flag
        )
        s.pending_insert_tid = 0
        # P1 class D: decode fields now set by the child's insert handler
        # (parent no longer writes them directly to state_lq).
        s.pending_insert_is_data_prefetch = False  # GAP-R3-2
        # ADR 0041: pending_insert_is_fence_load (ADR 0029) is DELETED with
        # the dummy LQ fence entry.
        s.pending_insert_dest_phys_reg = 0  # Bug 5
        s.pending_insert_predicted_producer_sq_idx = 0  # ADR 0024 D5
        s.pending_insert_predicted_producer_seq = 0  # ADR 0024 D5
        s.pending_insert_force_virt = False  # Hypervisor: hlv/hsv
        # Design B (2026-09-26): SQ allocation snapshot carried through the
        # insert ifc (computed at dispatch by the parent, applied in
        # up_process).  Replaces the retired youngest_older_store_sq_idx.
        s.pending_insert_sq_snap = 0
        # Design B (2026-09-26, §14): oldest_unscanned_update pending buffer.
        # SQStoreCL pushes the per-thread allocation index of the OLDEST
        # un-scanned live store whenever that value changes (-1 = none), and
        # LQCoreCL derives each load's commit hold from it in up_clear.  This
        # replaces the retired clear_youngest_pointer CAM broadcast: no
        # per-entry pointer state, no LQ-wide equality scan.
        s.pending_oldest_unscanned_valid = [False] * s.cfg_max_threads
        s.pending_oldest_unscanned_val = [-1] * s.cfg_max_threads
        # P1 class F/G: set_execute_fields — execute-load vaddr + mem-IQ
        # identity + split.  Multi-slot buffer (up to cfg_load_ports loads
        # issue per cycle).  Applied in up_process.
        s.pending_execute_fields_count = 0
        s.pending_execute_fields_idx = [0] * s.cfg_lq_size
        s.pending_execute_fields_vaddr = [0] * s.cfg_lq_size
        s.pending_execute_fields_cluster_id = [0] * s.cfg_lq_size
        s.pending_execute_fields_iq_local_id = [0] * s.cfg_lq_size
        s.pending_execute_fields_split = [None] * s.cfg_lq_size
        # ADR 0041: the fence_complete pending buffer (ADR 0029) is DELETED —
        # the placeholder is disabled by its trigger's completion event
        # (sq_idx-keyed), not by seqnum CAM matching.
        # P1 class L: L1/L2 speculation shift-register push.  Buffered here,
        # applied in up_clear (@update_ff) — ACCEPT +1 cycle (grill decision).
        s.pending_push_l1_spec_valid = False
        s.pending_push_l1_spec_cluster_id = 0
        s.pending_push_l1_spec_iq_local_id = 0
        s.pending_push_l1_spec_seqnum = 0
        s.pending_push_l2_spec_valid = False
        s.pending_push_l2_spec_cluster_id = 0
        s.pending_push_l2_spec_iq_local_id = 0
        s.pending_push_l2_spec_seqnum = 0

        # Batch 5: dict queue replaces the single-slot scalars — up to
        # cfg_DTLBPorts translate results may arrive per cycle.  P1 class K
        # semantics unchanged (split-frag / fault / fsm / eff_addr_valid
        # applied by up_process; DECISION 1 fault descriptor).
        s.pending_set_phys_addrs = []

        s.pending_violation = False
        s.pending_violation_store_pa = 0
        s.pending_violation_store_size = 0
        s.pending_violation_lq_head = 0
        # Design B: the FUNCTIONAL age key (the store's own monotone SQ
        # allocation index) plus the canWB flag, which is ASSERT-ONLY (the
        # distance-bound assert is valid only for an uncommitted store).
        s.pending_violation_store_sq_alloc = 0
        s.pending_violation_store_canwb = False
        # DIAGNOSTIC-ONLY (shadow checker, plan §13): the retired seqnum key.
        s.pending_violation_store_seq = 0
        s.pending_violation_store_pc = 0
        s.pending_violation_tid = 0

        s.pending_violation_ack = False
        s.pending_violation_ack_tid = 0

        # Sticky violation commit staging (set by @update_once, committed by @update_ff)
        s.pending_violation_commit = False
        s.pending_violation_commit_tid = 0
        s.pending_violation_commit_store_seq = 0
        s.pending_violation_commit_store_pc = 0
        s.pending_violation_commit_load_seq = 0
        s.pending_violation_commit_load_pc = 0

        # GAP-R3-4: dcache_resp FIFO — pre-allocated ring buffer (R24/R_FV03 fix)
        # CalleeIfcCL → pending_push; @update_ff commits to state_fifo_*
        # Batch3-fix: multi-push queue (the single-slot pending scalars
        # let same-cycle call N+1 overwrite call N; scalar removal in
        # batch 11).
        s.pending_dc_fired = 0  # Batch 6: per-cycle DcacheReadPorts budget usage
        s.pending_dcache_resp_push_queue = []
        s.pending_dcache_resp_push = False
        s.pending_dcache_resp_push_idx = 0
        s.pending_dcache_resp_push_is_frag1 = False
        s.pending_dcache_resp_push_data = 0
        s.pending_dcache_resp_push_fault = 0
        s.state_dcache_resp_fifo_data = [None] * s.cfg_ResponseBufferDepth
        s.state_dcache_resp_fifo_head = 0
        s.state_dcache_resp_fifo_tail = 0
        s.state_dcache_resp_fifo_count = 0
        # R15: pending_next for drain — @update_once buffers, @update_ff commits
        s.pending_fifo_drain = False
        s.pending_next_fifo_head = 0
        s.pending_next_fifo_count = 0
        # Currently processed entry (drained from FIFO head)
        s.pending_dcache_resp = False
        s.pending_dcache_resp_idx = 0
        s.pending_dcache_resp_is_frag1 = False
        s.pending_dcache_resp_data = 0
        s.pending_dcache_resp_fault = 0
        # GAP-R3-4: dcache_resp_stall CallerIfcCL — fires when FIFO is full
        s.dcache_resp_stall = CallerIfcCL()  # @export

        # LSQP-2: squash entry operations — parent buffers squash indices,
        # @update_ff applies them (instead of parent directly mutating state).
        s.pending_squash_entries = []  # list of LQ indices to invalidate

        # ADR 0033 §12 Q16: Force-early-complete on squash. CalleeIfcCL
        # force_ack_squashed_speculation appends (cluster_id, iq_local_id)
        # keys of squashed LQ entries here; @update_once
        # up_once_force_ack_clear consumes the list and clears matching
        # L1/L2 shift register slots so the natural pop is silent.
        # R24/R23: pre-allocated fixed-size arrays + count replaces dynamic
        # list. Bound is cfg_lq_size (at most one key per LQ entry per cycle).
        s.pending_force_ack_keys_cluster = [0] * s.cfg_lq_size
        s.pending_force_ack_keys_iq_id = [0] * s.cfg_lq_size
        s.pending_force_ack_keys_count = 0  # number of valid entries

        # Pending snoop invalidation (Spec §1.7, ADR 0016) — D-Cache snoop
        # marks in-flight loads with possible_load_violation flag.
        s.pending_snoop = False
        s.pending_snoop_addr = 0
        s.pending_snoop_is_resp = False
        s.pending_snoop_processed = False

        # Pending commit_loads (Spec §1.3, C2) — pop LQ head entries at commit
        s.pending_commit_load = [False] * s.cfg_max_threads
        s.pending_commit_load_seqnum = [0] * s.cfg_max_threads
        # P7: the retiring head's alloc position (-1 = seqnum path)
        s.pending_commit_load_pos = [-1] * s.cfg_max_threads

        # Pending store_complete_notify (Spec §3.6, C1) — un-stall loads
        # waiting on a partially-forwarding store that has now completed.
        s.pending_store_complete_notify = False
        s.pending_store_complete_notify_seqnum = 0

        # ADR 0024 D3 (C3): pending dependents_update — buffered by the
        # dependents_update CalleeIfcCL (Layer 1); consumed by
        # up_once_dependents_unstall (Layer 2-4). Carries (sq_idx, dependents_bv)
        # broadcast from SQStoreCL when an SQ entry reaches fsm='executed'.
        s.pending_dependents_update = False
        s.pending_dependents_update_sq_idx = 0
        s.pending_dependents_update_dependents = None

        # Processed flags
        s.pending_insert_processed = False
        s.pending_violation_processed = False
        s.pending_dcache_resp_processed = False

        # A1+B1 fix: pending force_complete — CalleeIfcCL force_complete
        # (called by parent.up_process in squashed/predicated LDA fast paths)
        # writes this pending flag; up_process processes it AFTER the insert
        # (which sets completed=False). Without this, the parent's direct
        # write to state_lq[idx]["completed"]=True would be overwritten by
        # the insert (parent.up_process runs before lq.up_process due to
        # M(insert) < U(up_process) → U(parent.up_process) < U(up_process)).
        s.pending_force_complete = False
        s.pending_force_complete_idx = 0
        s.pending_force_complete_processed = False

        # Pending commit values (for @update_ff)
        s.pending_insert_tail = 0
        s.pending_insert_count = 0

        # Violation result
        s.pending_violation_detected = False
        s.pending_violation_seqnum = 0

        # R2 (2026-11-01): deferred-violation fire queue (Layer-1 buffer of
        # the deferred_violation CalleeIfcCL; consumed by up_process).
        s.pending_deferred_queue = []

        # C3: pending TLBI invalidation (Spec §1.10, §3.8) - per-thread.
        # Buffered by tlbi_inv CalleeIfcCL; consumed by up_once_tlbi_stale_mark
        # which applies stale markings DIRECTLY in @update_once (no longer
        # deferred to @update_ff). U(scan) < U(mark) constraint prevents
        # the cross-component cycle through DTLB→parent.
        s.pending_tlbi_inv = [False] * s.cfg_max_threads
        # pending_stale_mark_indices is no longer used (mark applies directly).
        # Kept for reset compatibility; safe to remove in a future cleanup.
        s.pending_stale_mark_indices = []

        # CL discipline: pending_producer_updates buffers set_pending_producers
        # calls (Layer 1 -> pending_*).  @update_ff commits to state_lq.
        # Safe to defer 1 cycle because a newly inserted load cannot reach
        # up_once_load_translated until DTLB translation completes (>= 1 cycle).
        # R24/R23: pre-allocated fixed-size arrays + count replaces dynamic
        # list. Bound is cfg_lq_size (at most one update per LQ entry per cycle).
        s.pending_producer_updates_idx = [0] * s.cfg_lq_size
        s.pending_producer_updates_count_val = [0] * s.cfg_lq_size
        s.pending_producer_updates_count = 0  # number of valid entries

        # CallerIfcCL outputs
        s.forward_query = (
            CallerIfcCL()
        )  # @export  (tag, phys_addr, size, load_sq_snap)
        s.lsq_execute_resp = CallerIfcCL()  # @export  (LSQExecuteRespBundle via
        # create_load/create_store; Batch 11/G11: bare fault field DELETED, fault_info carried)
        s.violation_signal = (
            CallerIfcCL()
        )  # @export  (tid, seqnum, pc, rob_idx, sre_id)
        s.dcache_load_pa_req = (
            CallerIfcCL()
        )  # @export  LoadToDCacheReq(paddr, size, data, bank_map, idx, is_frag1, memory_type, cflow_hint)
        # ADR 0033 §9 Q13 + §10: fu_real_complete — fires (cluster_id,
        # iq_local_id) at every LDA completion site owned by LQCoreCL:
        #   - D-Cache response (non-split, split frag0 merge, split frag1 merge)
        #   - Forward hit (Stage B/C in up_once_load_translated)
        # Parent owns the squashed LDA fast path and translation-fault paths
        # (those fire fu_real_complete directly on the parent's port, which
        # is //= wired to this CallerIfcCL via alias).
        s.fu_real_complete = (
            CallerIfcCL()
        )  # @export  (cluster_id, iq_local_id)
        # ADR 0033 §10 Primary path: sb_setReg — fires (dest_phys_reg,) at
        # every LDA completion site owned by LQCoreCL, in lockstep with
        # fu_real_complete (cycle N). WriteBack fires rf_write at N+1 and
        # uses bypass_query to resolve the 1-cycle value bypass hazard.
        # Parent owns the translation-fault path fires (parent up_process);
        # Q13 squashed LDA fast path SUPPRESSES sb_setReg (no dest write).
        s.sb_setReg = CallerIfcCL()  # @export  (dest_phys_reg,)
        # ADR 0033 §12 Speculative Wakeup: fu_early_complete — fires
        # (cluster_id, iq_local_id) at L1 hit (when load data returns).
        # Allows consumers to speculatively issue 1 cycle before the load
        # data is written back. The 1-cycle value-bypass hazard is resolved
        # by WriteBack's bypass_query CAM (ADR 0033 §10 Primary path).
        # LSQ only — LSQ owns early-ack for LDA (FUPool owns for non-LDA).
        # pymtl3 //= is 1-to-1, so IQ exposes a SECOND
        # fu_early_complete_from_lsq CalleeIfcCL for LSQ (mirrors
        # fu_real_complete_from_lsq pattern).
        s.fu_early_complete = (
            CallerIfcCL()
        )  # @export  (cluster_id, iq_local_id)
        # ADR 0033 §12 Speculative Wakeup: fu_nack — fires (cluster_id,
        # iq_local_id) at L1 miss. Undoes the speculative wakeup: consumers
        # must re-issue after the cache line is refilled. LSQ only — FUPool
        # never fires NACK (fixed-latency FUs always complete successfully).
        s.fu_nack = CallerIfcCL()  # @export  (cluster_id, iq_local_id)
        # GAP-4A: set_reservation CallerIfcCL — fires (addr, tid) when LR completes
        s.set_reservation = CallerIfcCL()  # @export (addr, tid)
        # rv64ua: set_amo_data CallerIfcCL — fires (sq_idx, old_val) at AMO LQ
        # completion; wired to SQStore.set_amo_data (computes the RMW new value).
        s.set_amo_data = CallerIfcCL()  # @export (sq_idx, old_val)
        # ADR 0021 (C4): LL/SC reservation clear on snoop ReExec (Spec §3.7).
        # When a snoop invalidates a cache block containing an in-flight LR
        # (load-reserved), the reservation must be cleared.  The reservation
        # lives on SQStoreCL; LQCoreCL signals via this CallerIfcCL.
        # Wiring to SQStoreCL/parent is done later.
        s.ll_sc_clear_reservation = CallerIfcCL()  # @export  (tid,)
        # C3: Re-translation request for stale entries (Spec §1.11, §3.9).
        # up_once_tlbi_stale_scan calls translate_req(tag, vaddr, tid) for
        # entries with has_stale_translation=1.  Parent wires
        # lq_core.translate_req //= dtlb_probe.translate_req.
        s.translate_req = CallerIfcCL()  # @export  (tag, vaddr, tid)
        # #122 rev 2: lq_core publishes NO status.  The parent computes
        # free_lq_entries(tid) from this child's COMMITTED state_lq_count at
        # each use (a legal committed-state read), so no routed LQ status and
        # no status_to_parent port exist.

        # Layer 1: insert CalleeIfcCL — dispatch insert (no phys_addr)
        # ADR 0024 D1: lq_idx is passed in from the parent (dispatch-time
        # allocation with combinational return).  size/vaddr/is_lr are
        # EXECUTE-time fields owned by execute_load; they default to None
        # so the insert handler skips setting them (parent's insert_load
        # doesn't pass them).  Sub-block tests that pass them directly
        # get the legacy populate behavior for backward compatibility.
        def _insert_method():
            def method(
                lq_idx,
                seqnum,
                size=None,
                sq_head=0,
                pc=0,
                strictly_ordered=False,
                tid=0,
                vaddr=None,
                is_lr=None,
                is_atomic=False,
                is_signed=False,
                is_acquire=False,  # rv64ua: aq acquire barrier (Tier-2)
                sq_idx=-1,  # rv64ua: paired AMO SQ entry (for set_amo_data)
                # P1 class D: decode fields now passed through the insert ifc
                # (parent no longer writes them directly to state_lq).
                is_data_prefetch=False,  # GAP-R3-2
                # ADR 0041: is_fence_load (ADR 0029) removed with the dummy
                # LQ fence entry.
                dest_phys_reg=0,  # Bug 5
                # ACT4 x0-poison fix: dest-existence bit (see entry field).
                # Default True = legacy direct-insert callers (block
                # tests) keep today's writeback behavior; the parent
                # always forwards Dispatch's explicit stamp.
                dest_valid=True,
                predicted_producer_sq_idx=0,  # ADR 0024 D5 REVERSAL
                predicted_producer_seq=0,  # ADR 0024 D5 REVERSAL
                force_virt=False,  # Hypervisor: hlv/hsv two-stage walk
                # Design B: SQ allocation snapshot at dispatch (the functional
                # age key of the store->load violation scan).
                sq_snap=0,
                # P1 (plan-set 2026-09-05): ROB slot index (identity key).
                rob_idx=0,
                alloc_no=0,
                # SRE-cancel (B): the load's SRE id (mirrors rob_idx/alloc_no).
                sre_id=-1,
            ):
                # Batch3-fix: buffer to a multi-slot queue (one entry per
                # same-cycle insert call; the drain loop in
                # up_process_insert consumes them all).
                s.pending_insert_queue.append(
                    {
                        "lq_idx": lq_idx,  # ADR 0024 D1
                        "seqnum": seqnum,
                        "rob_idx": rob_idx,  # P1
                        "alloc_no": alloc_no,  # P7
                        "sre_id": sre_id,  # SRE-cancel (B)
                        "size": size,
                        "is_signed": is_signed,
                        "sq_head": sq_head,
                        "pc": pc,
                        "strictly_ordered": strictly_ordered,
                        "tid": tid,
                        "vaddr": vaddr,  # C3: persist vaddr
                        "is_lr": is_lr,  # G4: LL/SC
                        "is_atomic": is_atomic,  # H4: ADR 0024 D3
                        "is_acquire": is_acquire,  # rv64ua
                        "sq_idx": sq_idx,  # rv64ua
                        "is_data_prefetch": is_data_prefetch,  # P1 D
                        "dest_phys_reg": dest_phys_reg,  # P1 D
                        "dest_valid": dest_valid,  # ACT4 x0-poison fix
                        "predicted_producer_sq_idx": (  # P1 D
                            predicted_producer_sq_idx
                        ),
                        "predicted_producer_seq": (  # P1 D
                            predicted_producer_seq
                        ),
                        "force_virt": force_virt,  # Hypervisor
                        "sq_snap": sq_snap,
                    }
                )

            return method

        s.insert = CalleeIfcCL(method=_insert_method(), rdy=lambda: True)

        # Layer 1: set_phys_addr CalleeIfcCL — called when DTLB translation
        # completes.  P1 class K: extended to cover the split-frag / fault /
        # fsm / eff_addr_valid paths the parent used to write directly to
        # state_lq in its translate_result processing.  The method computes
        # the translation OUTCOME from the committed entry state (the earlier
        # fragment's result is already committed, since DTLB's registered
        # translate_result fires at most 1/cycle) and returns it to the parent
        # so the parent can fire its side effects (lsq_execute_resp /
        # fu_real_complete / sb_setReg / fu_nack / L2 push).  The state
        # writes are applied by up_process.
        def _set_phys_addr_method():
            # DECISION 1: fault is a FaultInfo descriptor; returns
            # (outcome, fault_val) where fault_val is a FaultInfo so the
            # parent can fire the fault-carrying lsq_execute_resp (F3:
            # mtval = faulting VA).  Legacy int faults normalized.
            def method(idx, phys_addr, fault=0, is_frag1=False, l1_hit=False):
                fault = as_fault_info(fault)
                outcome = "invalid"
                fault_val = FaultInfo()
                if 0 <= idx < s.cfg_lq_size:
                    entry = s.state_lq[idx]
                    if entry["valid"]:
                        if entry["split"] is not None:
                            # Split load translation — both fragments must be
                            # translated before the entry advances.
                            if is_frag1:
                                if entry["split"].get("frag0_valid", False):
                                    f0 = entry["split"].get("frag0_fault", 0)
                                    if (
                                        fault.fault_code != 0
                                        or _fault_code_of(f0) != 0
                                    ):
                                        outcome = "fault_complete"
                                        fault_val = (
                                            fault
                                            if fault.fault_code != 0
                                            else FaultInfo(
                                                fault_valid=True,
                                                fault_code=_fault_code_of(f0),
                                                fault_addr=entry["split"].get(
                                                    "frag0_vaddr", 0
                                                ),
                                            )
                                        )
                                    else:
                                        outcome = "ok"
                                else:
                                    outcome = "pending"
                            else:
                                if entry["split"].get("frag1_valid", False):
                                    f1 = entry["split"].get("frag1_fault", 0)
                                    if (
                                        fault.fault_code != 0
                                        or _fault_code_of(f1) != 0
                                    ):
                                        outcome = "fault_complete"
                                        fault_val = (
                                            fault
                                            if fault.fault_code != 0
                                            else FaultInfo(
                                                fault_valid=True,
                                                fault_code=_fault_code_of(f1),
                                                fault_addr=entry["split"].get(
                                                    "frag1_vaddr", 0
                                                ),
                                            )
                                        )
                                    else:
                                        outcome = "ok"
                                else:
                                    outcome = "pending"
                        else:
                            # Non-split load translation.
                            if is_frag1:
                                # A frag1 result on a non-split entry is a
                                # no-op (only split entries issue frag1 tags).
                                outcome = "invalid"
                            elif fault.fault_code != 0:
                                outcome = "fault_complete"
                                fault_val = fault
                            else:
                                outcome = "ok"
                # Batch 5: same-cycle peer-fragment correction.  With the
                # multi-port DTLB both fragments of one split entry can
                # return in the SAME cycle; the outcome is computed from
                # committed state, which does not yet reflect the peer
                # fragment buffered earlier this cycle.  A "pending"
                # outcome is upgraded by scanning the pending queue for
                # that peer (the state writes themselves are order-safe:
                # next_lq_A entries are shared dicts, so the second
                # fragment's up_process application sees the first).
                if outcome == "pending":
                    for _prev in s.pending_set_phys_addrs:
                        if (
                            _prev["idx"] == idx
                            and _prev["is_frag1"] != is_frag1
                        ):
                            _pf = _prev["fault"]
                            _pcode = (
                                _pf.fault_code
                                if hasattr(_pf, "fault_code")
                                else _pf
                            )
                            if fault.fault_code != 0 or _pcode != 0:
                                outcome = "fault_complete"
                                fault_val = (
                                    fault if fault.fault_code != 0 else _pf
                                )
                            else:
                                outcome = "ok"
                            break
                s.pending_set_phys_addrs.append(
                    {
                        "idx": idx,
                        "paddr": phys_addr,
                        "fault": fault,
                        "is_frag1": is_frag1,
                        "l1_hit": l1_hit,
                    }
                )
                return (outcome, fault_val)

            return method

        s.set_phys_addr = CalleeIfcCL(
            method=_set_phys_addr_method(), rdy=lambda: True
        )

        # P1 class F/G: set_execute_fields CalleeIfcCL — execute-load fields
        # (vaddr + mem-IQ identity + split).  Multi-slot buffer (up to
        # cfg_load_ports loads issue per cycle).  Applied in up_process.
        def _set_execute_fields_method():
            def method(idx, vaddr, cluster_id=0, iq_local_id=0, split=None):
                if s.pending_execute_fields_count < s.cfg_lq_size:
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
            rdy=lambda: s.pending_execute_fields_count < s.cfg_lq_size,
        )

        # ADR 0041: the fence_complete CalleeIfcCL (ADR 0029) is DELETED —
        # the placeholder is disabled by its trigger's completion event
        # (sq_idx-keyed), not by seqnum CAM matching.  The port chain
        # (parent/iew caller wiring) is removed with it.

        # P1 class L: push_l1_spec CalleeIfcCL (ADR 0033 §12 Q15) — push
        # (cluster_id, iq_local_id, seqnum) to the L1 speculation shift
        # register's push-side slot.  Applied in up_clear (@update_ff) —
        # ACCEPT +1 cycle (grill decision 2026-08-11).
        def _push_l1_spec_method():
            def method(cluster_id, iq_local_id, seqnum=0):
                s.pending_push_l1_spec_valid = True
                s.pending_push_l1_spec_cluster_id = cluster_id
                s.pending_push_l1_spec_iq_local_id = iq_local_id
                s.pending_push_l1_spec_seqnum = seqnum

            return method

        s.push_l1_spec = CalleeIfcCL(
            method=_push_l1_spec_method(), rdy=lambda: True
        )

        # P1 class L: push_l2_spec CalleeIfcCL (ADR 0033 §12 Q15) — push to
        # the L2 speculation shift register's push-side slot.  Applied in
        # up_clear (@update_ff) — ACCEPT +1 cycle.
        def _push_l2_spec_method():
            def method(cluster_id, iq_local_id, seqnum=0):
                s.pending_push_l2_spec_valid = True
                s.pending_push_l2_spec_cluster_id = cluster_id
                s.pending_push_l2_spec_iq_local_id = iq_local_id
                s.pending_push_l2_spec_seqnum = seqnum

            return method

        s.push_l2_spec = CalleeIfcCL(
            method=_push_l2_spec_method(), rdy=lambda: True
        )

        # Layer 1: violation_check CalleeIfcCL (called by SQ)
        # Design B (2026-09-26): payload extended with the store's own
        # monotone SQ allocation index (`store_sq_alloc`, FUNCTIONAL — the age
        # key) and `store_canwb` (ASSERT-ONLY qualifier: the distance-bound
        # assert holds only while the store is uncommitted).  `store_seqnum`
        # is now DIAGNOSTIC ONLY — it feeds the env-gated shadow checker
        # (plan §13), never a functional decision.
        def _violation_method():
            def method(
                store_pa,
                store_size,
                lq_head,
                store_seqnum=0,
                store_pc=0,
                tid=0,
                store_sq_alloc=0,
                store_canwb=False,
            ):
                s.pending_violation = True
                s.pending_violation_store_pa = store_pa
                s.pending_violation_store_size = store_size
                s.pending_violation_lq_head = lq_head
                s.pending_violation_store_seq = store_seqnum
                s.pending_violation_store_pc = store_pc
                s.pending_violation_tid = tid
                s.pending_violation_store_sq_alloc = store_sq_alloc
                s.pending_violation_store_canwb = store_canwb
                s.pending_violation_processed = False

            return method

        s.violation_check = CalleeIfcCL(
            method=_violation_method(), rdy=lambda: True
        )

        # Layer 1: deferred_violation CalleeIfcCL (R2, 2026-11-01 — deferred
        # violation repair).  Called by the parent's translate_result path
        # when a load whose mark (`deferred_viol_check`) says the translate-
        # time scan skipped it has now completed translation and overlaps an
        # older store.  Buffers the fire; up_process (running after
        # parent.up_process) raises the SAME repair path as the scan:
        # sticky+ack state + violation_signal with the LOAD as squash target.
        def _deferred_violation_method():
            def method(idx, store_seqnum=0, store_pc=0):
                s.pending_deferred_queue.append(
                    {
                        "idx": idx,
                        "store_seq": store_seqnum,
                        "store_pc": store_pc,
                    }
                )

            return method

        s.deferred_violation = CalleeIfcCL(
            method=_deferred_violation_method(),
            rdy=lambda: len(s.pending_deferred_queue) < s.cfg_lq_size,
        )

        # Layer 1: violation_ack CalleeIfcCL — clears sticky violation state (Spec §1.1, §3.7)
        def _violation_ack_method():
            def method(tid=0):
                s.pending_violation_ack = True
                s.pending_violation_ack_tid = tid

            return method

        s.violation_ack = CalleeIfcCL(
            method=_violation_ack_method(), rdy=lambda: True
        )

        # Layer 1: dcache_resp CalleeIfcCL — buffer to pending_push (R15/R19/R24 fix)
        def _dcache_resp(resp):
            # Batch3-fix: buffer to a multi-push queue (one entry per
            # same-cycle call; the @update_ff commit drains them all).
            s.pending_dcache_resp_push_queue.append(
                {
                    "idx": resp.idx,
                    "is_frag1": resp.is_frag1,
                    "data": resp.data,
                    "fault": resp.fault,
                }
            )

        def _dcache_resp_rdy():
            # R20: guard checks queued pushes + pending slot + ring
            # buffer availability (Batch3-fix: the push slot became a
            # queue; the method's only write target is the queue).
            occupied = len(s.pending_dcache_resp_push_queue)
            if s.pending_dcache_resp:
                occupied += 1
            return (
                s.state_dcache_resp_fifo_count + occupied
                <= s.cfg_ResponseBufferDepth
            )

        s.dcache_resp = CalleeIfcCL(
            method=_dcache_resp,
            rdy=_dcache_resp_rdy,
        )

        # Layer 1: snoop_inv CalleeIfcCL — D-Cache snoop invalidation
        # (Spec §1.7, ADR 0016).  Sets possible_load_violation flag on
        # in-flight loads whose PA overlaps the snooped cache block.
        # The ReExec/force-squash path (§1.7) is a separate concern; this
        # method only handles the load-on-load violation prep (ADR 0016).
        def _snoop_inv_method():
            def method(addr, is_resp=False):
                s.pending_snoop = True
                s.pending_snoop_addr = addr
                s.pending_snoop_is_resp = is_resp
                s.pending_snoop_processed = False

            return method

        s.snoop_inv = CalleeIfcCL(method=_snoop_inv_method(), rdy=lambda: True)

        # Layer 1: commit_loads CalleeIfcCL (Spec §1.3, C2)
        # Called by Commit to retire loads. Buffers to pending_commit_load[tid];
        # @update_ff pops LQ head entries up to the retiring head's allocation
        # position (P7, ADR 0010; pre-P7: seqnum <= youngest_seqnum).
        def _commit_loads_method():
            def method(tid=0, youngest_seqnum=0, retire_pos=-1):
                s.pending_commit_load[tid] = True
                s.pending_commit_load_seqnum[tid] = youngest_seqnum
                # P7: retiring head's alloc position (pos-path pop)
                s.pending_commit_load_pos[tid] = retire_pos

            return method

        s.commit_loads = CalleeIfcCL(
            method=_commit_loads_method(), rdy=lambda: True
        )

        # Layer 1: store_complete_notify CalleeIfcCL (Spec §3.6, C1)
        # Called by SQStoreCL when a store completes its D-Cache writeback.
        # Buffers the completing store's seqnum to pending state; the
        # up_once_unstall_partial_forward @update_once block scans LQ for
        # stalled loads waiting on that seqnum and un-stalls them.
        def _store_complete_notify_method():
            def method(seqnum=0):
                s.pending_store_complete_notify = True
                s.pending_store_complete_notify_seqnum = seqnum

            return method

        s.store_complete_notify = CalleeIfcCL(
            method=_store_complete_notify_method(), rdy=lambda: True
        )

        # Layer 1: oldest_unscanned_update CalleeIfcCL (Design B, 2026-09-26,
        # plan §14).  Replaces the retired clear_youngest_pointer.  SQStoreCL
        # pushes (tid, alloc_idx) every time its per-thread
        # `sq_oldest_unscanned` changes; alloc_idx is the allocation index of
        # the oldest live store that has not yet had its violation scan run,
        # or -1 when there is none.  Buffered here; up_clear commits it to
        # state_sq_oldest_unscanned, which the LQ pop gate compares against
        # each head load's sq_snap.  A stale (older) value can only over-hold
        # a load, never release it early, because the pushed value is derived
        # from COMMITTED SQ state one cycle behind the scan itself.
        def _oldest_unscanned_update_method():
            def method(tid=-1, alloc_idx=-1):
                if not (0 <= tid < s.cfg_max_threads):
                    return
                s.pending_oldest_unscanned_valid[tid] = True
                s.pending_oldest_unscanned_val[tid] = alloc_idx

            return method

        s.oldest_unscanned_update = CalleeIfcCL(
            method=_oldest_unscanned_update_method(), rdy=lambda: True
        )

        # Layer 1: dependents_update CalleeIfcCL (Spec §1.13, §3.6, ADR 0024 D3)
        # Called by SQStoreCL when an SQ entry reaches fsm='executed' (data +
        # PA valid). Carries (sq_idx, dependents_bv) where dependents_bv is a
        # bit vector (list of bools, width cfg_lq_size) in global LQ index
        # space. Buffers to pending state; up_once_dependents_unstall
        # @update_once AND-matches each LQ index against the bitvector and
        # decrements pending_producers on matching entries, un-stalling when
        # the counter reaches 0.
        def _dependents_update_method():
            def method(sq_idx=0, dependents=None):
                s.pending_dependents_update = True
                s.pending_dependents_update_sq_idx = sq_idx
                s.pending_dependents_update_dependents = dependents

            return method

        s.dependents_update = CalleeIfcCL(
            method=_dependents_update_method(), rdy=lambda: True
        )

        # Layer 1: set_pending_producers CalleeIfcCL — StoreSet predicted
        # producer setup (Spec §1.13, ADR 0024 D3/C3).  Called by the
        # parent's up_process to set the pending_producers counter on an LQ
        # entry for a StoreSet-predicted producer store.  When >0,
        # up_once_load_translated GATES load execution (parks in fsm='stalled').
        #
        # Replaces the parent's direct write to
        # s.lq_core.state_lq[lq_idx]["pending_producers"] = 1 (R15/R26
        # violation — parent writing child state).  Now the child writes its
        # own state via this method, following the same direct-state-write
        # CL discipline: buffers to pending_producer_updates (Layer 1 ->
        # pending_*); @update_ff commits to state_lq (Layer 5).  The 1-cycle
        # deferral is safe because the load cannot reach load_translated
        # until DTLB translation completes (>= 1 cycle after insert).
        def _set_pending_producers_method():
            def method(lq_idx, count):
                if 0 <= lq_idx < s.cfg_lq_size:
                    # R24: pre-allocated array + count replaces dynamic .append.
                    s.pending_producer_updates_idx[
                        s.pending_producer_updates_count
                    ] = lq_idx
                    s.pending_producer_updates_count_val[
                        s.pending_producer_updates_count
                    ] = count
                    s.pending_producer_updates_count += 1

            return method

        s.set_pending_producers = CalleeIfcCL(
            method=_set_pending_producers_method(), rdy=lambda: True
        )

        # Layer 1: tlbi_inv CalleeIfcCL (Spec §1.10, §3.8, ADR 0021 C3)
        # Called by parent (TLBI controller) to invalidate translations for a
        # tid.  Buffers to pending_tlbi_inv[tid]; @update_ff marks all
        # in-flight entries for tid (eff_addr_valid=1 && !completed=1) as
        # stale: has_stale_translation=1, eff_addr_valid=0, completed=0.
        # Full flush only (no addr-range filtering).
        def _tlbi_inv_method():
            def method(tid=0):
                s.pending_tlbi_inv[tid] = True

            return method

        s.tlbi_inv = CalleeIfcCL(method=_tlbi_inv_method(), rdy=lambda: True)

        # LSQP-2: squash_entry CalleeIfcCL — parent queues squash indices.
        # @update_ff processes them (sets valid=False) instead of parent
        # directly mutating state_lq[idx]["valid"].
        def _squash_entry_method():
            def method(idx):
                s.pending_squash_entries.append(idx)

            return method

        s.squash_entry = CalleeIfcCL(
            method=_squash_entry_method(),
            rdy=lambda: True,
        )

        # ADR 0033 §12 Q16: Force-early-complete on squash. Called from
        # LSQParent's ic_squash handler. Walks LQ entries for tid with
        # seqnum > squashed_num.
        #
        # P3 round 4 (plan-set 2026-09-05, user-directed): the Q16
        # fu_early_complete FIRE is DELETED. Liveness proof: all consumers
        # of a squashed producer are themselves squashed, and the oldest
        # squashed op has only non-squashed producers, so the drain cascade
        # terminates — force-ack was an O(depth) acceleration, not liveness.
        # The walk's SHIFT-REGISTER-CLEAR half is RETAINED, narrowed to the
        # in-flight class (`lda_issued and not completed`): only those loads
        # pushed (cluster_id, iq_local_id) into the L1/L2 speculation shift
        # registers (push happens at set_execute_fields/execute processing),
        # so only they need up_once_force_ack_clear to cancel their slots.
        # Un-issued loads (lda_issued=False) never entered a shift register;
        # completed loads' slots already popped naturally (the pop fires
        # fu_early_complete). The IQ-slot free for the in-flight class is
        # owned by the Q13 narrowed walk in lsq_parent (fu_real_complete).
        def _force_ack_squashed_speculation_method():
            def method(tid, squashed_num, boundary_pos=None):
                # P7: the seqnum fallback was REMOVED by directive.
                if boundary_pos is None:
                    raise RuntimeError(
                        "P7: LQ force_ack_squashed_speculation without a "
                        "boundary position — the seqnum fallback was "
                        "removed by directive"
                    )
                # Layer-1 callee: reads the committed snapshot (state_lq) for a
                # deterministic view independent of the in-tick writer chain.
                for lq_idx in range(s.cfg_lq_size):
                    e = s.state_lq[lq_idx]
                    if (
                        e["valid"]
                        and e["tid"] == tid
                        and (
                            e.get("alloc_no", -1) > boundary_pos
                        )
                    ):
                        if e["lda_issued"] and not e["completed"]:
                            # Retained shift-register-clear half: queue the
                            # key so up_once_force_ack_clear cancels the
                            # load's L1/L2 speculation slots (pending_*
                            # write — R19 compliant). R24: pre-allocated
                            # array + count replaces dynamic .append.
                            if os.environ.get("BGE_DEBUG") or os.environ.get(
                                "BGE_EAC_DEBUG"
                            ):
                                print(
                                    f"[LQ_FORCE_ACK_SKIP] seq={e['seqnum']} "
                                    f"cluster={e['cluster_id']} "
                                    f"iq={e['iq_local_id']} "
                                    f"issued={e['lda_issued']} "
                                    f"completed={e['completed']} "
                                    f"shift_clear=queued",
                                    flush=True,
                                )
                            s.pending_force_ack_keys_cluster[
                                s.pending_force_ack_keys_count
                            ] = e["cluster_id"]
                            s.pending_force_ack_keys_iq_id[
                                s.pending_force_ack_keys_count
                            ] = e["iq_local_id"]
                            s.pending_force_ack_keys_count += 1
                        elif e["lda_issued"]:
                            # P3 diagnostic: a completed squashed load is
                            # skipped — its IQ slot was already freed by the
                            # real/squash completion which acked its
                            # dependents, and its shift-reg slots popped
                            # naturally.
                            if os.environ.get("BGE_DEBUG") or os.environ.get(
                                "BGE_EAC_DEBUG"
                            ):
                                print(
                                    f"[LQ_FORCE_ACK_SKIP] seq={e['seqnum']} "
                                    f"cluster={e['cluster_id']} "
                                    f"iq={e['iq_local_id']} "
                                    f"issued={e['lda_issued']} "
                                    f"completed={e['completed']} "
                                    f"shift_clear=none",
                                    flush=True,
                                )
                        # else: un-issued load (lda_issued=False) — never
                        # entered a shift register; its IQ slot is freed by
                        # the Q12-for-LDA fast path at NOP-issue. Silent.

            return method

        s.force_ack_squashed_speculation = CalleeIfcCL(
            method=_force_ack_squashed_speculation_method(),
            rdy=lambda: True,
        )

        # A1+B1 fix: force_complete(lq_idx) — called by parent.up_process in
        # the squashed/predicated LDA fast paths to mark the LQ entry
        # completed=True. Writes a pending flag that up_process processes
        # AFTER the insert (which sets completed=False). This is needed
        # because parent.up_process runs BEFORE lq.up_process (due to
        # M(insert) < U(up_process) propagation), so the parent's direct
        # write to state_lq[idx]["completed"]=True would be overwritten by
        # the insert's completed=False reset.
        def _force_complete_method():
            def method(lq_idx):
                s.pending_force_complete = True
                s.pending_force_complete_idx = lq_idx
                s.pending_force_complete_processed = False

            return method

        s.force_complete = CalleeIfcCL(
            method=_force_complete_method(),
            rdy=lambda: True,
        )

        # C3: has_stale(tid) — combinational read for sync barrier polling
        # (Spec §1.12).  Parent polls both lq_core.has_stale(tid) and
        # sq_store.has_stale(tid); asserts tlbi_sync_comp(tid) when both
        # return False.  Returns True if any entry for tid has
        # has_stale_translation=1.  Exposed as CalleeIfcCL (R26) — parent
        # wires via //= and calls through a CallerIfcCL port.
        def _has_stale(tid=0):
            # Layer-1 callee: reads the committed snapshot (state_lq).
            for idx in range(s.cfg_lq_size):
                entry = s.state_lq[idx]
                if entry["valid"] and entry["tid"] == tid:
                    if entry["has_stale_translation"]:
                        return True
            return False

        s.has_stale = CalleeIfcCL(method=_has_stale, rdy=lambda: True)

        # R33: Local helper to extract dcache_resp FIFO fields without
        # string literals appearing in s.X = ... assignments.
        def _extract_resp_fields(entry):
            return (
                entry["idx"],
                entry["is_frag1"],
                entry["data"],
                entry["fault"],
            )

        # Layer 2-4: @update_once entry-writer chain (R14b single-writer next).
        # The former up_copy_lq_state_to_next staging block is removed: each
        # writer now seeds its OWN next_lq_* buffer from the previous writer in
        # the chain (see per-block seed lines below).  Same-cycle read-after-
        # write visibility is preserved WITHIN each writer (it reads/writes its
        # own buffer) and ACROSS writers by tick ordering + chained seeding.
        # ------------------------------------------------------------------
        # Batch 6: batch response drain/processing helpers (spec §7:
        # "≤ ResponseBufferDepth staged, drained in @update_once").
        # The legacy path drained ONE response per cycle, which starved
        # DcacheReadPorts-wide issue; the batch loop drains and processes
        # every staged response in the SAME @update_once pass.
        # R15 discipline unchanged: state fifo head/count stay frozen
        # during @update_once; the batch reads slots (head+_seq) and
        # buffers the FINAL head/count into pending_next_* for the
        # @update_ff commit. The pending slot self-clears after each
        # processed response so the loop can proceed to the next one.
        # ------------------------------------------------------------------
        def _lq_drain_one_resp(_seq):
            # _seq: index within this tick's batch (0-based).
            head = (
                s.state_dcache_resp_fifo_head + _seq
            ) % s.cfg_ResponseBufferDepth
            entry = s.state_dcache_resp_fifo_data[head]
            s.pending_next_fifo_head = (
                s.state_dcache_resp_fifo_head + _seq + 1
            ) % s.cfg_ResponseBufferDepth
            s.pending_next_fifo_count = (
                s.state_dcache_resp_fifo_count - _seq - 1
            )
            s.pending_fifo_drain = True
            s.pending_dcache_resp = True
            _idx, _is_frag1, _data, _fault = _extract_resp_fields(entry)
            s.pending_dcache_resp_idx = _idx
            s.pending_dcache_resp_is_frag1 = _is_frag1
            s.pending_dcache_resp_data = _data
            s.pending_dcache_resp_fault = _fault
            s.pending_dcache_resp_processed = False

        def _lq_process_one_resp():
            if s.pending_dcache_resp and not s.pending_dcache_resp_processed:
                lq_idx = s.pending_dcache_resp_idx
                is_frag1 = s.pending_dcache_resp_is_frag1
                if is_frag1:
                    # Frag1 response for a split load.
                    if lq_idx < s.cfg_lq_size and s.next_lq_A[lq_idx]["valid"]:
                        entry = s.next_lq_A[lq_idx]
                        entry["frag1_data"] = s.pending_dcache_resp_data
                        entry["frag1_fault"] = s.pending_dcache_resp_fault
                        entry["frag1_received"] = True
                        # Merge if both fragments received.
                        if entry["frag0_received"]:
                            f0_data = entry["frag0_data"]
                            f0_fault = entry["frag0_fault"]
                            f1_data = entry["frag1_data"]
                            f1_fault = entry["frag1_fault"]
                            f0_size = entry["split"]["frag0_size"]
                            merged_data = f0_data | (f1_data << (f0_size * 8))
                            merged_fault = (
                                f0_fault if f0_fault != 0 else f1_fault
                            )
                            entry["data"] = merged_data
                            entry["completed"] = True
                            entry["fsm"] = "complete"
                            entry["has_stale_translation"] = False
                            entry["frag0_received"] = False
                            entry["frag1_received"] = False
                            # D4-race fix (ADR 0033 §12 Q15): the completing
                            # load's L1/L2 speculation shift entry pops ~8
                            # cycles after real-completion — by then the IQ
                            # local index may be recycled to a younger load.
                            # Cancel the pending shift entry so the pop is
                            # silent (mirrors up_once_force_ack_clear Q16,
                            # generalized to normal completion).
                            _cancel_shift_speculation(
                                entry["cluster_id"], entry["iq_local_id"]
                            )
                            # Bug 5: fire LSQExecuteRespBundle (not 3 positional args)
                            if os.environ.get("BGE_DEBUG"):
                                print(
                                    f"[LQ_COMP] seq={entry['seqnum']} pr={entry['dest_phys_reg']} "
                                    f"site=nonsplit",
                                    flush=True,
                                )
                            s.lsq_execute_resp(
                                LSQExecuteRespBundle.create_load(
                                    entry["seqnum"],
                                    entry["tid"],
                                    _finalize_load_data(
                                        merged_data,
                                        entry["size"],
                                        entry["is_signed"],
                                        entry["dest_phys_reg"],
                                    ),
                                    entry["dest_phys_reg"],
                                    fault_info=as_fault_info(merged_fault),
                                    rob_idx=entry["rob_idx"],
                                    alloc_no=entry.get("alloc_no", 0),
                                    dest_valid=entry["dest_valid"],  # ACT4 x0-poison fix
                                )
                            )
                            # ADR 0033 §9: LDA completion — fire fu_real_complete
                            # so IQ deallocates the entry + wakes dependents.
                            s.fu_real_complete(
                                entry["cluster_id"], entry["iq_local_id"]
                            )
                            # ADR 0033 §10 Primary path: fire sb_setReg at N
                            # (same cycle as fu_real_complete). WriteBack fires
                            # rf_write at N+1; bypass_query resolves the 1-cycle
                            # value bypass hazard.
                            # ACT4 x0-poison fix: no dest -> no sb_setReg.
                            if entry["dest_valid"]:
                                s.sb_setReg(entry["dest_phys_reg"])
                            # GAP-4A: LR completion sets reservation
                            if entry.get("is_lr"):
                                s.set_reservation(
                                    entry["phys_addr"],
                                    entry["tid"],
                                    entry["pc"],
                                )
                            # rv64ua: AMO completion — compute the RMW new value
                            # in the paired SQ (set_amo_data).  The LR-reservation
                            # clear is moved to the AMO SQ's COMMITTED writeback.
                            if entry.get("is_atomic"):
                                s.set_amo_data(entry["sq_idx"], entry["data"])
                    s.pending_dcache_resp_processed = True
                elif lq_idx < s.cfg_lq_size and s.next_lq_A[lq_idx]["valid"]:
                    entry = s.next_lq_A[lq_idx]
                    # C10: If this is a split load in waiting_split_resp,
                    # route frag0 response to the merge path.
                    if (
                        entry["split"] is not None
                        and entry["fsm"] == "waiting_split_resp"
                    ):
                        entry["frag0_data"] = s.pending_dcache_resp_data
                        entry["frag0_fault"] = s.pending_dcache_resp_fault
                        entry["frag0_received"] = True
                        # Merge if both fragments received.
                        if entry["frag1_received"]:
                            f0_data = entry["frag0_data"]
                            f0_fault = entry["frag0_fault"]
                            f1_data = entry["frag1_data"]
                            f1_fault = entry["frag1_fault"]
                            f0_size = entry["split"]["frag0_size"]
                            merged_data = f0_data | (f1_data << (f0_size * 8))
                            merged_fault = (
                                f0_fault if f0_fault != 0 else f1_fault
                            )
                            entry["data"] = merged_data
                            entry["completed"] = True
                            entry["fsm"] = "complete"
                            entry["has_stale_translation"] = False
                            entry["frag0_received"] = False
                            entry["frag1_received"] = False
                            # D4-race fix (ADR 0033 §12 Q15): the completing
                            # load's L1/L2 speculation shift entry pops ~8
                            # cycles after real-completion — by then the IQ
                            # local index may be recycled to a younger load.
                            # Cancel the pending shift entry so the pop is
                            # silent (mirrors up_once_force_ack_clear Q16,
                            # generalized to normal completion).
                            _cancel_shift_speculation(
                                entry["cluster_id"], entry["iq_local_id"]
                            )
                            # Bug 5: fire LSQExecuteRespBundle (not 3 positional args)
                            if os.environ.get("BGE_DEBUG"):
                                print(
                                    f"[LQ_COMP] seq={entry['seqnum']} pr={entry['dest_phys_reg']} "
                                    f"site=nonsplit",
                                    flush=True,
                                )
                            s.lsq_execute_resp(
                                LSQExecuteRespBundle.create_load(
                                    entry["seqnum"],
                                    entry["tid"],
                                    _finalize_load_data(
                                        merged_data,
                                        entry["size"],
                                        entry["is_signed"],
                                        entry["dest_phys_reg"],
                                    ),
                                    entry["dest_phys_reg"],
                                    fault_info=as_fault_info(merged_fault),
                                    rob_idx=entry["rob_idx"],
                                    alloc_no=entry.get("alloc_no", 0),
                                    dest_valid=entry["dest_valid"],  # ACT4 x0-poison fix
                                )
                            )
                            # ADR 0033 §9: LDA completion — fire fu_real_complete
                            # so IQ deallocates the entry + wakes dependents.
                            s.fu_real_complete(
                                entry["cluster_id"], entry["iq_local_id"]
                            )
                            # ADR 0033 §10 Primary path: fire sb_setReg at N
                            # (same cycle as fu_real_complete). See header comment.
                            # ACT4 x0-poison fix: no dest -> no sb_setReg.
                            if entry["dest_valid"]:
                                s.sb_setReg(entry["dest_phys_reg"])
                            # GAP-4A: LR completion sets reservation
                            if entry.get("is_lr"):
                                s.set_reservation(
                                    entry["phys_addr"],
                                    entry["tid"],
                                    entry["pc"],
                                )
                            # rv64ua: AMO completion — compute the RMW new value
                            # in the paired SQ (set_amo_data).  The LR-reservation
                            # clear is moved to the AMO SQ's COMMITTED writeback.
                            if entry.get("is_atomic"):
                                s.set_amo_data(entry["sq_idx"], entry["data"])
                        s.pending_dcache_resp_processed = True
                    else:
                        # Non-split load response.
                        # fsm check: only process if the load is still
                        # waiting for this D-Cache response. If the fsm
                        # was reset to 'translated' by up_once_violation_process
                        # (because an older store's PA became known and
                        # overlaps), this response carries stale data and
                        # must be ignored — forward_query will re-run and
                        # either forward from the store or re-issue a
                        # D-Cache request.
                        if entry["fsm"] == "waiting_resp":
                            entry["data"] = s.pending_dcache_resp_data
                            entry["completed"] = True
                            entry["fsm"] = "complete"
                            if os.environ.get("LRSC_DEBUG") and entry.get(
                                "is_lr"
                            ):
                                print(
                                    f"[LRSC_LR_DC] cyc={getattr(s, '_state_diag_cycle', 0)} "
                                    f"lq_idx={lq_idx} seq={entry['seqnum']} pc=0x{entry['pc']:x} "
                                    f"dc_data=0x{s.pending_dcache_resp_data:x}",
                                    flush=True,
                                )
                            # C3: clear stale-translation flag on D-Cache response
                            # (full re-execution complete: DTLB -> D-Cache -> clear,
                            # Spec §3.11).  This is the ONLY site that clears
                            # has_stale_translation.
                            entry["has_stale_translation"] = False
                            # D4-race fix (ADR 0033 §12 Q15): cancel the
                            # completing load's L1/L2 speculation shift entry
                            # so its late pop is silent (see split-merge sites).
                            _cancel_shift_speculation(
                                entry["cluster_id"], entry["iq_local_id"]
                            )
                            # Bug 5: fire LSQExecuteRespBundle (not 3 positional args).
                            # C9: no try/except — direct factory call.
                            if os.environ.get("BGE_DEBUG"):
                                print(
                                    f"[LQ_COMP] seq={entry['seqnum']} pr={entry['dest_phys_reg']} "
                                    f"site=nonsplit",
                                    flush=True,
                                )
                            s.lsq_execute_resp(
                                LSQExecuteRespBundle.create_load(
                                    entry["seqnum"],
                                    entry["tid"],
                                    _finalize_load_data(
                                        s.pending_dcache_resp_data,
                                        entry["size"],
                                        entry["is_signed"],
                                        entry["dest_phys_reg"],
                                    ),
                                    entry["dest_phys_reg"],
                                    fault_info=as_fault_info(
                                        s.pending_dcache_resp_fault
                                    ),
                                    rob_idx=entry["rob_idx"],
                                    alloc_no=entry.get("alloc_no", 0),
                                    dest_valid=entry["dest_valid"],  # ACT4 x0-poison fix
                                )
                            )
                            # ADR 0033 §9: LDA completion — fire fu_real_complete
                            # so IQ deallocates the entry + wakes dependents.
                            s.fu_real_complete(
                                entry["cluster_id"], entry["iq_local_id"]
                            )
                            # ADR 0033 §10 Primary path: fire sb_setReg at N
                            # (same cycle as fu_real_complete). See header comment.
                            # ACT4 x0-poison fix: no dest -> no sb_setReg.
                            if entry["dest_valid"]:
                                s.sb_setReg(entry["dest_phys_reg"])
                            # GAP-4A: LR completion sets reservation
                            if entry.get("is_lr"):
                                s.set_reservation(
                                    entry["phys_addr"],
                                    entry["tid"],
                                    entry["pc"],
                                )
                            # rv64ua: AMO completion — compute the RMW new value
                            # in the paired SQ (set_amo_data).  The LR-reservation
                            # clear is moved to the AMO SQ's COMMITTED writeback.
                            if entry.get("is_atomic"):
                                s.set_amo_data(entry["sq_idx"], entry["data"])
                            # Load-on-load violation scan (ADR 0016) — when a
                            # younger load completes, scan OLDER LQ entries
                            # (same thread, from lq_head to this tag exclusive)
                            # for possible_load_violation flag + PA overlap.
                            # If found, signal violation via the existing
                            # sticky+ack path (ADR 0003); squash from older load.
                            # Oldest-wins: drop if violation already valid.
                            if not s.state_violation_valid[entry["tid"]]:
                                ltid = entry["tid"]
                                lbase = ltid * s.cfg_lq_per_thread
                                local_tag = lq_idx - lbase
                                local_head = s.state_lq_head[ltid]
                                shift = s.cfg_LSQDepCheckShift  # GAP-R3-6
                                cb_ss = entry["phys_addr"] >> shift
                                cb_se2 = (
                                    entry["phys_addr"] + entry["size"] - 1
                                ) >> shift
                                for loli_offset in range(
                                    s.cfg_lq_size // s.cfg_max_threads
                                ):
                                    loli_local = (
                                        local_head + loli_offset
                                    ) % s.cfg_lq_per_thread
                                    if loli_local == local_tag:
                                        break
                                    loli_idx = lbase + loli_local
                                    older = s.next_lq_A[loli_idx]
                                    if (
                                        not older["valid"]
                                        or not older["eff_addr_valid"]
                                    ):
                                        continue
                                    if not older["possible_load_violation"]:
                                        continue
                                    os_ = older["phys_addr"] >> shift
                                    oe2 = (
                                        older["phys_addr"] + older["size"] - 1
                                    ) >> shift
                                    if os_ <= cb_se2 and cb_ss <= oe2:
                                        trigger_seq = entry["seqnum"]
                                        trigger_pc = entry["pc"]
                                        older_seq = older["seqnum"]
                                        older_pc = older["pc"]
                                        s.pending_violation_commit = True
                                        s.pending_violation_commit_tid = ltid
                                        s.pending_violation_commit_store_seq = (
                                            trigger_seq
                                        )
                                        s.pending_violation_commit_store_pc = (
                                            trigger_pc
                                        )
                                        s.pending_violation_commit_load_seq = (
                                            older_seq
                                        )
                                        s.pending_violation_commit_load_pc = (
                                            older_pc
                                        )
                                        # Fire violation_signal for load-on-load
                                        # violation (snoop-triggered). IEW Spec
                                        # §2.5 (ADR 0003 sticky+ack; ADR 0020
                                        # LSQ-owns-reexec): the push is the
                                        # FUNCTIONAL LSQ→IEW delivery path and
                                        # carries the squash target
                                        # (tid, load_seq, load_pc) plus the
                                        # invalidated load's rob_idx AND sre_id
                                        # (SRE-cancel B: Commit's guard indexes
                                        # the load's own epoch — no seqnum
                                        # fall-back). `older_*` is the
                                        # invalidated load = squash target.
                                        # pending_violation_commit* state below
                                        # stays LSQ-internal (StoreSet training +
                                        # sticky-guard commit).
                                        s.violation_signal(
                                            ltid,
                                            older_seq,
                                            older_pc,
                                            older["rob_idx"],
                                            older.get("sre_id", -1),
                                        )
                                        break
                        s.pending_dcache_resp_processed = True
                else:
                    # GAP-R3-3: entry freed/reused → count discarded response
                    if lq_idx < s.cfg_lq_size * s.cfg_max_threads:
                        dtid = lq_idx // s.cfg_lq_per_thread
                        s.pending_ignored_responses_inc[
                            dtid
                        ] += 1  # R15: buffer via pending
                    s.pending_dcache_resp_processed = True


        @update_once
        def up_process():
            # Seed A's buffer from B (shallow alias: same dict objects, preserving
            # any external pokes captured by B's state_lq alias).
            s.next_lq_A = list(s.next_lq_B)
            # Design B load-side selector (2026-09-26, ADR 0042 correction):
            # materialise each valid LQ entry's `older_stores_scanned` bit
            # from the SQ's per-thread watermark.  The watermark
            # `state_sq_oldest_unscanned[tid]` is the allocation index of the
            # OLDEST live store with `eff_addr_valid == 0` (ADR 0041
            # placeholder semantics: an ACTIVE placeholder counts as
            # unscanned, a DISABLED one is transparent), or -1 when no
            # un-scanned store exists.  The bit is SET iff no store older than
            # this load is un-scanned:
            #     watermark == -1  or  entry.sq_snap <= watermark
            # exactly the complement of the retired pop-gate comparison
            # (`watermark >= 0 and watermark < sq_snap`), and the materialised
            # form the pop gate and the violation scan now read.
            #
            # Written on next_lq_A so every later staged writer observes it.
            # It reads COMMITTED `state_sq_oldest_unscanned` (up_clear, the
            # @update_ff, runs before this block), so the value is one cycle
            # behind the SQ state it describes.  The lag is conservative: a
            # stale bit can only be UNSET-extra, which holds a pop one cycle
            # longer and routes a scan candidate into the (bounded) snapshot
            # comparison rather than skipping it — never an early release and
            # never a missed violator.  That lag is also load-bearing for the
            # scan: the store currently scanning had its own scan pending when
            # the previous cycle's bit was computed, so its presence keeps the
            # candidate's bit UNSET and the comparison runs.
            for _bst in range(s.cfg_max_threads):
                _bwm = s.state_sq_oldest_unscanned[_bst]
                _bbase = _bst * s.cfg_lq_per_thread
                for _bl in range(s.cfg_lq_size):
                    if _bl >= s.cfg_lq_per_thread:
                        break
                    _be = s.next_lq_A[_bbase + _bl]
                    if not _be["valid"]:
                        continue
                    _be["older_stores_scanned"] = (
                        _bwm < 0 or _be.get("sq_snap", 0) <= _bwm
                    )
            # Process insert — dispatch insert (phys_addr set later by set_phys_addr)
            # ADR 0024 D1: lq_idx is passed in from the parent (dispatch-time
            # allocation).  state_lq_tail is kept as a mirror (advanced in
            # up_clear) for violation scan / forward_query partition walks.
            # Batch3-fix: drain the whole multi-slot insert queue
            # (same-cycle order = queue order = parent call order).
            for _ins in s.pending_insert_queue:
                tid = _ins["tid"]
                idx = _ins["lq_idx"]  # ADR 0024 D1: use passed-in idx
                entry = s.next_lq_A[idx]
                entry["valid"] = True
                entry["seqnum"] = _ins["seqnum"]
                entry["rob_idx"] = _ins["rob_idx"]  # P1
                entry["alloc_no"] = _ins["alloc_no"]  # P7
                entry["sre_id"] = _ins["sre_id"]  # SRE-cancel (B)
                entry["phys_addr"] = 0
                # ADR 0024 D1: size/vaddr/is_lr are EXECUTE-time fields owned
                # by execute_load (written directly to the entry by parent's
                # up_process).  Insert sets them ONLY when explicitly passed
                # (not None) — sub-block tests pass them directly for backward
                # compatibility; parent's insert_load omits them so execute_load
                # owns them (prevents tick-N+1 overwrite in combined-call pattern).
                if _ins["size"] is not None:
                    entry["size"] = _ins["size"]
                # P1 class D: is_signed is now passed through the insert ifc
                # (the parent no longer writes state_lq directly).  Applied
                # here so sign-extended loads (lb/lh/lw) get the correct flag.
                entry["is_signed"] = _ins["is_signed"]
                if _ins["vaddr"] is not None:
                    entry["vaddr"] = _ins["vaddr"]
                if _ins["is_lr"] is not None:
                    entry["is_lr"] = _ins["is_lr"]
                # H4 (ADR 0024 D3): AMO LQ+SQ pair flag — set at insert_load
                # (dispatch) so forward_query can skip this LQ's own SQ entry.
                entry["is_atomic"] = _ins["is_atomic"]
                entry["is_acquire"] = _ins["is_acquire"]  # rv64ua
                entry["sq_idx"] = _ins["sq_idx"]  # rv64ua
                entry["eff_addr_valid"] = False
                entry["completed"] = False
                # P3 (plan-set 2026-09-05 round 4): reset the LDA-issued
                # flag on EVERY insert (entry reuse safety — a re-allocated
                # entry must not inherit the previous occupant's issued
                # state). Set True by set_execute_fields (execute_load
                # processing).
                entry["lda_issued"] = False
                # Fix 4 (rv64ua lrsc): reset the execute-time mem-IQ identity on
                # insert (entry reuse safety). cluster_id/iq_local_id are written
                # ONLY by execute processing (lsq_parent_cl.py ~1626), so a
                # re-allocated entry otherwise carries the PREVIOUS occupant's
                # identity; the squash-walk fu_real_complete fire (Fix 2) would
                # then hit a ghost identity and dealloc an unrelated live mem-IQ
                # slot (rv64ui-p-sd regression).
                entry["cluster_id"] = 0
                entry["iq_local_id"] = 0
                entry["sq_head"] = _ins["sq_head"]
                entry["data"] = 0
                entry["pc"] = _ins["pc"]
                entry["strictly_ordered"] = _ins["strictly_ordered"]
                entry["fsm"] = "idle"
                entry["tid"] = tid
                # C1: reset stall state on insert (entry may be reused after
                # commit_loads frees it; clear any stale stall from prior load)
                entry["stalled"] = False
                entry["stalling_store_seq"] = 0
                entry["waiting_sq_idx"] = -1  # C10: clear dynamic dep
                # ADR 0024 D3 (C3): reset pending_producers on insert (entry
                # reuse safety — a freed slot may carry a stale counter from a
                # prior load). The parent sets pending_producers AFTER insert
                # commits (next cycle) when a StoreSet-predicted producer exists.
                entry["pending_producers"] = 0
                # ADR 0028: done_notified removed (C5 fu_or_lsq_done scan eliminated).
                # C3: reset stale-translation state on insert.  vaddr is an
                # execute-time field (set by execute_load) and is persisted
                # across TLBI re-translation — NOT set here.
                entry["has_stale_translation"] = False
                # P1 class D: decode fields now set by the child's insert
                # handler (parent no longer writes them directly to state_lq).
                entry["is_data_prefetch"] = _ins["is_data_prefetch"]
                # ADR 0041: entry["is_fence_load"] write removed (field is
                # deleted from the entry struct).
                entry["dest_phys_reg"] = _ins["dest_phys_reg"]
                entry["dest_valid"] = _ins["dest_valid"]  # ACT4 fix
                entry["predicted_producer_sq_idx"] = (
                    _ins["predicted_producer_sq_idx"]
                )
                entry["predicted_producer_seq"] = (
                    _ins["predicted_producer_seq"]
                )
                entry["force_virt"] = _ins["force_virt"]  # Hypervisor
                # Design B: SQ allocation snapshot set at dispatch.
                # Entry-reuse safety: overwritten on every insert.
                entry["sq_snap"] = _ins["sq_snap"]
                # Design B load-side selector: a recycled entry must start
                # with the bit UNSET.  The per-cycle watermark block at the
                # top of up_process runs BEFORE this insert processing, so a
                # fresh insert is evaluated on the NEXT cycle — the accepted
                # 1-cycle lag (see that block's comment).
                entry["older_stores_scanned"] = False
                s.pending_insert_delta[tid] = (
                    s.pending_insert_delta.get(tid, 0) + 1
                )
            s.pending_insert_queue = []

            # A1+B1 fix: Process force_complete — set completed=True on the
            # entry AFTER insert (which sets completed=False). The parent
            # calls force_complete(lq_idx) in the squashed/predicated LDA
            # fast paths. Must run AFTER insert processing so the entry
            # exists and isn't overwritten.
            if (
                s.pending_force_complete
                and not s.pending_force_complete_processed
            ):
                idx = s.pending_force_complete_idx
                if idx < s.cfg_lq_size and s.next_lq_A[idx]["valid"]:
                    s.next_lq_A[idx]["completed"] = True
                s.pending_force_complete_processed = True

            # P1 class F/G: Process set_execute_fields — write execute-time
            # fields (vaddr + mem-IQ identity + split) on the LQ entry.
            for _c in range(s.cfg_lq_size):
                if _c >= s.pending_execute_fields_count:
                    break
                idx = s.pending_execute_fields_idx[_c]
                if idx < s.cfg_lq_size and s.next_lq_A[idx]["valid"]:
                    entry = s.next_lq_A[idx]
                    entry["vaddr"] = s.pending_execute_fields_vaddr[_c]
                    entry["cluster_id"] = s.pending_execute_fields_cluster_id[
                        _c
                    ]
                    entry["iq_local_id"] = (
                        s.pending_execute_fields_iq_local_id[_c]
                    )
                    # P3 (plan-set 2026-09-05 round 4): mark the load as
                    # LDA-issued (execute_load processed: vaddr written,
                    # DTLB triggered, L1/L2 spec slots pushed). Gates the
                    # Q13 narrowed squash walk and the retained Q16
                    # shift-register-clear half.
                    entry["lda_issued"] = True
                    if s.pending_execute_fields_split[_c] is not None:
                        entry["split"] = s.pending_execute_fields_split[_c]
                    else:
                        entry["split"] = None
            s.pending_execute_fields_count = 0

            # Design B (§14): the clear_youngest_pointer CAM consumption block
            # is DELETED.  There is no per-entry hold pointer left to clear —
            # the hold is derived in up_clear from the single per-thread
            # state_sq_oldest_unscanned value (pushed by SQStoreCL).

            # Process set_phys_addr — DTLB translation completed.  P1 class K:
            # extended to cover the split-frag / fault / fsm / eff_addr_valid
            # paths the parent used to write directly to state_lq.  The side
            # effects (fault bundles / fu_nack / L2 push) are fired by the
            # parent based on the method's returned outcome.
            # Batch 5: drain the whole queue — up to cfg_DTLBPorts results
            # arrive per cycle from the multi-port DTLBProbe result FIFO.
            for _spa in s.pending_set_phys_addrs:
                idx = _spa["idx"]
                if idx < s.cfg_lq_size and s.next_lq_A[idx]["valid"]:
                    entry = s.next_lq_A[idx]
                    paddr = _spa["paddr"]
                    fault = _spa["fault"]
                    is_frag1 = _spa["is_frag1"]
                    if entry["split"] is not None:
                        # Split load translation — both fragments must be
                        # translated before the entry advances.  Reads use
                        # .get() so minimal test split dicts don't KeyError.
                        if is_frag1:
                            entry["split"]["frag1_valid"] = True
                            entry["split"]["frag1_paddr"] = paddr
                            entry["split"]["frag1_fault"] = fault
                            if entry["split"].get("frag0_valid", False):
                                f0 = entry["split"].get("frag0_fault", 0)
                                f1 = entry["split"]["frag1_fault"]
                                if (
                                    _fault_code_of(f0) != 0
                                    or _fault_code_of(f1) != 0
                                ):
                                    entry["completed"] = True
                                    entry["fsm"] = "complete"
                                else:
                                    entry["eff_addr_valid"] = True
                                    entry["phys_addr"] = entry["split"][
                                        "frag0_paddr"
                                    ]
                                    if entry["fsm"] == "idle":
                                        entry["fsm"] = "translated"
                        else:
                            entry["split"]["frag0_valid"] = True
                            entry["split"]["frag0_paddr"] = paddr
                            entry["split"]["frag0_fault"] = fault
                            if entry["split"].get("frag1_valid", False):
                                f0 = entry["split"]["frag0_fault"]
                                f1 = entry["split"].get("frag1_fault", 0)
                                if (
                                    _fault_code_of(f0) != 0
                                    or _fault_code_of(f1) != 0
                                ):
                                    entry["completed"] = True
                                    entry["fsm"] = "complete"
                                else:
                                    entry["eff_addr_valid"] = True
                                    entry["phys_addr"] = paddr
                                    if entry["fsm"] == "idle":
                                        entry["fsm"] = "translated"
                    else:
                        # Non-split load translation.
                        if is_frag1:
                            # A frag1 result on a non-split entry is a no-op
                            # (only split entries issue frag1 tags).
                            pass
                        elif fault.fault_code != 0:
                            entry["completed"] = True
                            entry["fsm"] = "complete"
                        else:
                            entry["phys_addr"] = paddr
                            entry["eff_addr_valid"] = True
                            if entry["fsm"] == "idle":
                                entry["fsm"] = "translated"
            # Batch 5: the queue is cleared HERE (consumer side), not in
            # up_clear -- @update_ff runs before @update_once in a tick,
            # so an up_clear-side clear would drop requests appended
            # since the previous tick.
            s.pending_set_phys_addrs = []

            # R2 (2026-11-01, deferred violation repair): consume the
            # deferred_violation fires staged by the parent's translate_result
            # path.  The repair uses the SAME path the translate-time scan
            # uses: sticky+ack state (oldest-wins; a second violation on the
            # same thread before violation_ack is dropped, not queued) and
            # violation_signal with the invalidated LOAD as the squash target.
            for _dv in s.pending_deferred_queue:  # cl_check: allow=R23  (bounded per-tick call queue, same shape as pending_set_phys_addrs)
                idx = _dv["idx"]
                if not (0 <= idx < s.cfg_lq_size):
                    continue
                entry = s.next_lq_A[idx]
                if not entry["valid"]:
                    continue
                tid = entry["tid"]
                if s.state_violation_valid[tid] or s.pending_violation_commit:
                    break  # sticky guard: drop (Spec §3.7)
                s.pending_violation_detected = True
                s.pending_violation_commit = True
                s.pending_violation_commit_tid = tid
                s.pending_violation_commit_store_seq = _dv["store_seq"]
                s.pending_violation_commit_store_pc = _dv["store_pc"]
                s.pending_violation_commit_load_seq = entry["seqnum"]
                s.pending_violation_commit_load_pc = entry["pc"]
                s.violation_signal(
                    tid,
                    entry["seqnum"],
                    entry["pc"],
                    entry["rob_idx"],
                    entry.get("sre_id", -1),
                )
                break  # one fire per tick (the sticky drops the rest)
            s.pending_deferred_queue = []

            # Batch 6: batch drain -- process EVERY staged response this
            # cycle (spec §7: drained in @update_once, one @update_once
            # pass per batch). Loop bound is the state count snapshot;
            # each iteration self-clears the pending slot so the next
            # staged response proceeds within the same pass.
            _n_staged = s.state_dcache_resp_fifo_count
            for _seq in range(_n_staged):
                if s.pending_dcache_resp:
                    break  # unprocessed leftover occupies the slot
                _lq_drain_one_resp(_seq)
                _lq_process_one_resp()
                s.pending_dcache_resp = False
                s.pending_dcache_resp_processed = False

            # Process snoop_inv — ADR 0021 (C4) Snoop ReExec (Spec §3.7).
            # Scan in-flight LQ entries for PA overlap with the snooped cache
            # block.  On match: clear completed, re-issue dcache_load_pa_req
            # with EXISTING PA (NO DTLB re-trigger — snoop invalidates the
            # cache line, not the translation), set possible_load_violation,
            # set fsm=waiting_resp.  TSO force-squash: once one hit is found
            # in a thread, all younger same-tid loads get ReExec'd (preserve
            # TSO memory ordering).  LL/SC: if matching load has is_lr flag,
            # clear reservation via ll_sc_clear_reservation CallerIfcCL.
            # Committed/completed loads NOT scanned (already popped by
            # commit_loads or have final data).
            if s.pending_snoop and not s.pending_snoop_processed:
                block_addr = s.pending_snoop_addr & ~(
                    s.cfg_cache_block_size - 1
                )
                block_end = block_addr + s.cfg_cache_block_size - 1
                force_squash_per_tid = [False] * s.cfg_max_threads
                for sn_idx in range(s.cfg_lq_size):
                    sn_entry = s.next_lq_A[sn_idx]
                    if not sn_entry["valid"] or not sn_entry["eff_addr_valid"]:
                        continue
                    if sn_entry["completed"]:
                        continue  # committed/in-flight completed NOT re-executed
                    # G9: Split-load snoop scan — check BOTH frag0 and frag1 PAs
                    # (Spec §3.7, ADR 0021 C10).  For non-split loads, check
                    # phys_addr+size as before.
                    if sn_entry["split"] is not None:
                        sp = sn_entry["split"]
                        f0_s = sp["frag0_paddr"]
                        f0_e = f0_s + sp["frag0_size"] - 1
                        f1_s = sp["frag1_paddr"]
                        f1_e = f1_s + sp["frag1_size"] - 1
                        hit = (f0_s <= block_end and block_addr <= f0_e) or (
                            f1_s <= block_end and block_addr <= f1_e
                        )
                    else:
                        sn_ls = sn_entry["phys_addr"]
                        sn_le2 = sn_entry["phys_addr"] + sn_entry["size"] - 1
                        hit = sn_ls <= block_end and block_addr <= sn_le2
                    # TSO force-squash: if a hit was found for this thread,
                    # all younger same-tid loads get ReExec'd even if their
                    # PA doesn't overlap (preserve TSO memory ordering).
                    if not hit and force_squash_per_tid[sn_entry["tid"]]:
                        hit = True
                    if not hit:
                        continue
                    # ReExec: clear completed, re-issue D-Cache with existing
                    # PA (NO DTLB re-trigger).
                    sn_entry["completed"] = False
                    sn_entry["possible_load_violation"] = True
                    # G9: Split-load ReExec — re-issue BOTH fragments and
                    # reset frag_received flags (Spec §3.7, ADR 0021 C10).
                    if sn_entry["split"] is not None:
                        sp = sn_entry["split"]
                        s.dcache_load_pa_req(  # cl_check: allow=R32  LoadToDCacheReq is an external @dataclass msg constructor (Spec §1.5)
                            LoadToDCacheReq(
                                paddr=sp["frag0_paddr"],
                                size=sp["frag0_size"],
                                idx=sn_idx,
                                is_frag1=False,
                                cflow_hint=sn_idx,
                            )
                        )
                        s.dcache_load_pa_req(  # cl_check: allow=R32  LoadToDCacheReq is an external @dataclass msg constructor (Spec §1.5)
                            LoadToDCacheReq(
                                paddr=sp["frag1_paddr"],
                                size=sp["frag1_size"],
                                idx=sn_idx,
                                is_frag1=True,
                                cflow_hint=sn_idx,
                            )
                        )
                        sn_entry["frag0_received"] = False
                        sn_entry["frag1_received"] = False
                        sn_entry["fsm"] = "waiting_split_resp"
                        s.pending_dc_fired += 2  # Batch 6: budget accounting
                    else:
                        s.dcache_load_pa_req(  # cl_check: allow=R32  LoadToDCacheReq is an external @dataclass msg constructor (Spec §1.5)
                            LoadToDCacheReq(
                                paddr=sn_entry["phys_addr"],
                                size=sn_entry["size"],
                                idx=sn_idx,
                                is_frag1=False,
                                cflow_hint=sn_idx,
                            )
                        )
                        sn_entry["fsm"] = "waiting_resp"
                        s.pending_dc_fired += 1  # Batch 6: budget accounting
                    # TSO force-squash latch: set once first hit found in this
                    # thread so subsequent younger same-tid loads are ReExec'd.
                    force_squash_per_tid[sn_entry["tid"]] = True
                    # LL/SC: if is_lr, clear reservation.  Reservation lives on
                    # SQStoreCL — signal via CallerIfcCL (Spec §3.7).
                    # rv64ua: pass the snooped address — clear_reservation is
                    # address-aware (cache-line match).
                    if sn_entry.get("is_lr", False):
                        s.ll_sc_clear_reservation(
                            s.pending_snoop_addr, sn_entry["tid"]
                        )
                s.pending_snoop_processed = True

        s.up_process = up_process

        # A1+B1 (Cycle A/B fix): up_once_violation_process — extracted from
        # up_process to break the constraint cycle between LQCoreCL and
        # LSQParentCL.
        #
        # Data flow: SQStoreCL.up_once_store_translated calls
        # violation_check CalleeIfcCL (writes pending_violation*) → this block
        # reads pending_violation*, scans LQ for address overlap, and writes
        # pending_violation_detected / pending_violation_commit* → parent's
        # up_process reads pending_violation_detected.
        #
        # Constraints (data-flow-accurate, no parent-child ordering):
        #   M(violation_check) < U(up_once_violation_process)
        #     → propagates to U(SQStoreCL.up_once_store_translated)
        #       < U(up_once_violation_process)
        #   U(up_once_violation_process) < U(LSQParentCL.up_process)
        #     (added in lsq_parent_cl.py — parent reads pending_violation_detected)
        #
        # This breaks the cycle:
        #   U(parent.up_process) < U(up_process)           [insert M<U]
        #   U(up_once_violation_process) < U(parent.up_process)  [violation flow]
        # No cycle because up_process and up_once_violation_process are
        # different @update_once blocks with no data flow between them.
        #
        # Design B: per-thread SQ size (the SQ key's half-range limit).  Plain
        # closure constant (not an `s.` attribute) so the checker's cfg_*
        # registration rules do not apply to it.
        _B_SQ_PER_THREAD = s.cfg_sq_size // s.cfg_max_threads

        @update_once
        def up_once_violation_process():
            # FIRST writer in the staged chain: alias state_lq (shallow: each
            # next_lq_B[i] IS the same dict object as state_lq[i]).  We must NOT
            # deepcopy here — sub-block tests poke state_lq[i][field] directly
            # BETWEEN ticks, and the @update_ff commit (up_clear) runs BEFORE this
            # block, rebinding state_lq to the previous tick's chain tail.  A
            # shallow alias preserves those pokes: the committed list points back
            # to the very same dict objects that were poked, so the chain carries
            # them forward intact.  This mirrors the original up_copy semantics
            # (next_lq = list(state_lq)).  "split" is read-only / whole-replaced
            # within the chain (never mutated in place), so sharing is safe.
            s.next_lq_B = s.state_lq
            # Process violation_check — scan LQ for address overlap (PA-based)
            # Sticky+ack: drop if violation already valid (oldest-store-wins, Spec §3.7)
            # Per-thread partition scan + per-thread sticky state (Spec §2.1, §3.7)
            if s.pending_violation and not s.pending_violation_processed:
                vtid = s.pending_violation_tid
                if not s.state_violation_valid[vtid]:
                    shift = s.cfg_LSQDepCheckShift  # GAP-R3-6
                    ss = s.pending_violation_store_pa >> shift
                    se2 = (
                        s.pending_violation_store_pa
                        + s.pending_violation_store_size
                        - 1
                    ) >> shift
                    violation_found = False
                    violator_seqnum = 0
                    violator_snap = 0  # Design B: age key of the winner
                    violator_pc = 0
                    violator_idx = -1
                    violator_rob_idx = 0
                    violator_sre_id = -1  # SRE-cancel (B): winner's SRE id
                    # Design B shadow checker (plan §13): the retired seqnum
                    # verdict is computed side-by-side from the same inputs at
                    # the same site and MUST AGREE.  The counters and the raise
                    # are UNCONDITIONAL (counter state is not env-dependent);
                    # only the per-event trace print is env-gated.
                    s._next_b_agechk_scans += 1

                    # Part B (defensive hardening, plan §3.3, Spec §3.7
                    # snoop-scan pattern): scan the FULL per-thread LQ range
                    # with `valid`/`tid` guards, instead of the previous
                    # head/tail-bounded walk (`local_idx = head; ...;
                    # if local_idx == tail: break`). The `valid` guard is the
                    # key robustness property — it makes the scan correct
                    # regardless of ring head/tail state. With Part A the
                    # ring stays well-formed so this scan regains its full
                    # window; with Part B, even if a future bug malforms the
                    # ring, the scan still finds all valid younger loads
                    # (no silent violation-drop). The previous
                    # head/tail-bounded scan would visit ONLY the hole at
                    # the head (1 entry) when the ring was malformed
                    # (head<tail, count>>tail-head), missing all 30 valid
                    # younger loads for rv64ui-p-sh test 22.
                    # Design B (2026-09-26) keeps the SAME full-range guarded
                    # iteration and the same overlap/TSO guards; only the AGE
                    # KEY changed (seqnum -> sq_snap) and the oldest-wins
                    # minimum moved to that key.  The `lq_head` parameter of
                    # `violation_check` carries the store's SQ index (the
                    # push site passes `idx`); it was already fully dead for
                    # the scan bounds and stays dead there.
                    # R_FV02: cfg_lq_per_thread is assigned inside an if/else
                    # in construct, so the checker's cfg registration (which
                    # does not recurse into If bodies) does not register it.
                    # Model fallback: bound by cfg_lq_size (top-level cfg),
                    # guard on cfg_lq_per_thread (<= cfg_lq_size always).
                    base = vtid * s.cfg_lq_per_thread
                    for local_idx in range(s.cfg_lq_size):
                        if local_idx >= s.cfg_lq_per_thread:
                            break
                        idx = base + local_idx
                        entry = s.next_lq_B[idx]
                        # Skip invalid (holes) or other-thread entries.
                        # The `valid` guard makes the scan correct
                        # regardless of ring head/tail state.
                        if not entry["valid"] or entry["tid"] != vtid:
                            continue
                        if not entry["eff_addr_valid"]:
                            # R2 (2026-11-01): NOT a silent hole — the deferred
                            # violation repair (LSQParentCL translate_result
                            # path) re-checks every load at its own translation
                            # completion against the stores whose scans it
                            # outlived, with this same window law.
                            continue
                        strictly_ordered = entry.get("strictly_ordered", False)
                        if strictly_ordered:
                            continue
                        # Design B load-side selector (2026-09-26, ADR 0042
                        # correction).  The FUNCTIONAL age verdict is decided
                        # by the load's materialised bit, NOT by the scanning
                        # store's canWB:
                        #   * bit SET  — every store older than this load has
                        #     completed translation, so a store that scans
                        #     later (the one scanning now is translating) must
                        #     have sq_alloc >= sq_snap, i.e. this load is OLDER
                        #     and cannot be a violator.  SKIP it WITHOUT
                        #     comparing snapshots.  This is exactly what makes
                        #     the packed 6-bit key exact: these lingering loads
                        #     are the large / negative-distance ones.
                        #   * bit UNSET — some store O older than the load is
                        #     un-translated, hence resident (un-translated =>
                        #     cannot complete => cannot be popped; the SQ frees
                        #     in order, so the live set is a contiguous window
                        #     of length <= SQSize with head <= sq_alloc(O) <
                        #     sq_snap).  With the scanning store also resident
                        #     (it is uncommitted), store_alloc - sq_snap and
                        #     sq_snap - store_alloc are BOTH < SQSize, so the
                        #     snapshot comparison below is exact in both
                        #     directions (asserted).
                        d_sq = (
                            entry["sq_snap"]
                            - s.pending_violation_store_sq_alloc
                        )
                        bit_set = entry.get("older_stores_scanned", False)
                        if bit_set:
                            # TEMPORARY probe (task 3d): candidate excluded
                            # by the bit rather than by the snapshot compare.
                            _BIT_PROBE["scan_skipped"] += 1
                        if (
                            not bit_set
                            and not s.pending_violation_store_canwb
                        ):
                            # Distance-bound assert (plan §5 assert (b)), now
                            # TWO-SIDED.  The proof above bounds the MAGNITUDE
                            # of d_sq for the compared (bit-unset) candidates
                            # in BOTH directions: |d_sq| < SQSize.  Strict `<`
                            # because the packed key is exact only while the
                            # true distance is strictly inside the half range
                            # (|d_sq| == SQSize is the ambiguous boundary).
                            # Deliberately NOT asserted for a committed store
                            # (store_canwb, the TLBI re-translation re-scan):
                            # the proof's bound needs the scanning store
                            # resident because it is UNCOMMITTED; a committed
                            # re-scan may have freed stores, so the raw
                            # distance is unbounded — plan §2 case 2's
                            # Load-Order argument covers that path instead
                            # (every valid LQ entry is younger).  The retired
                            # one-sided `d_sq <= SQSize` (only inside d_sq >= 1)
                            # could never see the negative direction.
                            assert (
                                -_B_SQ_PER_THREAD
                                < d_sq
                                < _B_SQ_PER_THREAD
                            ), (
                                "Design B: sq_snap distance magnitude exceeds "
                                "SQSize "
                                f"(d={d_sq} load_sq_snap={entry['sq_snap']} "
                                f"store_alloc="
                                f"{s.pending_violation_store_sq_alloc} "
                                f"store_canwb="
                                f"{s.pending_violation_store_canwb} "
                                f"bit_set={bit_set} "
                                f"load_sn={entry['seqnum']} "
                                f"load_rob={entry.get('rob_idx', -1)} "
                                f"store_sn={s.pending_violation_store_seq} "
                                f"store_sq_idx="
                                f"{s.pending_violation_lq_head})"
                            )
                        # ---- Design B shadow checker (plan §13) ------------
                        # The RETIRED seqnum verdict is computed side-by-side
                        # from the same inputs at the same site for EVERY valid
                        # candidate (bit set or not).  UNCONDITIONAL (counter
                        # state + raise are not env-dependent): the seqnum read
                        # feeds no functional decision, only this check, and a
                        # divergence is a HARD RAISE with full context.  Only
                        # the verbose print is env-gated.  A bit-SET entry's
                        # seqnum verdict must agree (bit set => the load is
                        # older => seqnum(L) < seqnum(S), so old_younger=False
                        # == load_younger).
                        load_younger = (not bit_set) and (d_sq >= 1)
                        s._next_b_agechk_evals += 1
                        old_younger = (
                            entry["seqnum"] > s.pending_violation_store_seq
                        )
                        if old_younger:
                            s._next_b_agechk_old_younger += 1
                        if load_younger:
                            s._next_b_agechk_new_younger += 1
                        if old_younger != load_younger:
                            s._next_b_agechk_mismatch += 1
                            if os.environ.get("LSQ_AGE_CHECK"):
                                print(
                                    "[LSQ_AGE_CHECK] MISMATCH "
                                    f"load_sn={entry['seqnum']} "
                                    f"load_rob_idx={entry.get('rob_idx', -1)} "
                                    f"load_sq_idx={idx} "
                                    f"load_sq_snap={entry['sq_snap']} "
                                    f"store_sn={s.pending_violation_store_seq} "
                                    f"store_sq_idx="
                                    f"{s.pending_violation_lq_head} "
                                    f"store_sq_alloc="
                                    f"{s.pending_violation_store_sq_alloc} "
                                    f"store_canwb="
                                    f"{s.pending_violation_store_canwb} "
                                    f"seqnum_verdict={old_younger} "
                                    f"snapshot_verdict={load_younger} "
                                    f"d_sq={d_sq}",
                                    flush=True,
                                )
                            raise RuntimeError(
                                "Design B shadow-checker MISMATCH: the "
                                "retired seqnum age key and the new "
                                "sq_snap age key disagree "
                                f"(load_sn={entry['seqnum']} "
                                f"store_sn="
                                f"{s.pending_violation_store_seq} "
                                f"load_sq_snap={entry['sq_snap']} "
                                f"store_sq_alloc="
                                f"{s.pending_violation_store_sq_alloc} "
                                f"d_sq={d_sq} "
                                f"seqnum_verdict={old_younger} "
                                f"snapshot_verdict={load_younger})"
                            )
                        if not load_younger:
                            continue
                        ls = entry["phys_addr"] >> shift
                        le2 = (entry["phys_addr"] + entry["size"] - 1) >> shift
                        if ls <= se2 and ss <= le2:
                            # Address overlap with an older store.
                            # Spec §3.4 Stage C: ANY such younger
                            # load is a violator — completion state
                            # is NOT an exclusion. Flag it for a
                            # full pipeline squash+refetch (IEW
                            # squashes from violator_seqnum and
                            # re-fetches from violator_pc,
                            # iew_cl.py up_mispredict). We do NOT
                            # silently reset fsm to 'translated'
                            # for in-flight loads: the spec models
                            # this as a hard violation, and the
                            # re-fetch re-executes the load after
                            # the store's value is visible
                            # (D-Cache writeback / forward). The
                            # reset trick dropped the squash and
                            # could leave a pending stale D-Cache
                            # response in flight.
                            # Oldest-wins (Spec §3.4): explicit minimum of the
                            # AGE KEY over the whole range — now the SQ
                            # allocation snapshot, `min(sq_snap)`.  The re-key
                            # is a pure replacement of the seqnum minimum
                            # (plan §6 Q2b option (a)).  NOT a positional
                            # first-match: the scan deliberately walks the
                            # FULL per-thread range with guards (Part B), and
                            # ring index order is not program order (valid
                            # entries start at the ring head, not at index 0),
                            # so a positional first-match would re-import the
                            # head/tail-bounded hazard that once cost this scan
                            # 30 missed violators (rv64ui-p-sh test 22).
                            if (
                                not violation_found
                                or entry["sq_snap"] < violator_snap
                            ):
                                violation_found = True
                                violator_snap = entry["sq_snap"]
                                violator_seqnum = entry["seqnum"]
                                violator_pc = entry["pc"]
                                violator_idx = idx
                                violator_rob_idx = entry["rob_idx"]
                                violator_sre_id = entry["sre_id"]

                    s.pending_violation_detected = violation_found
                    s.pending_violation_seqnum = violator_seqnum
                    if violation_found:
                        s._next_b_agechk_violations += 1
                        if os.environ.get("DF_TRACE_P175"):
                            import os as _os_lq

                            if _os_lq.environ.get("DF_TRACE_P175"):
                                print(
                                    f"[LQ_VIOL] store_sn={s.pending_violation_store_seq} "
                                    f"store_pc=0x{s.pending_violation_store_pc:x} "
                                    f"store_pa=0x{s.pending_violation_store_pa:x} "
                                    f"violator_sn={violator_seqnum} "
                                    f"violator_pc=0x{violator_pc:x}",
                                    flush=True,
                                )
                        # Stage sticky state for @update_ff commit (per-thread)
                        s.pending_violation_commit = True
                        s.pending_violation_commit_tid = vtid
                        s.pending_violation_commit_store_seq = (
                            s.pending_violation_store_seq
                        )
                        s.pending_violation_commit_store_pc = (
                            s.pending_violation_store_pc
                        )
                        s.pending_violation_commit_load_seq = violator_seqnum
                        s.pending_violation_commit_load_pc = violator_pc
                        # Fire violation_signal CallerIfcCL — the FUNCTIONAL
                        # LSQ→IEW delivery path (IEW Spec §2.5; ADR 0003
                        # sticky+ack; ADR 0020 LSQ-owns-reexec). The push
                        # carries the squash target (tid, load_seq, load_pc):
                        # `violator_*` is the invalidated load. IEW's
                        # _ViolationSink captures it → up_violation →
                        # pending_mem_violation → up_mispredict → iew_to_commit.
                        # pending_violation_commit* state above stays
                        # LSQ-internal (StoreSet training + sticky-guard commit);
                        # IEW no longer polls it.
                        s.violation_signal(
                            vtid,
                            violator_seqnum,
                            violator_pc,
                            violator_rob_idx,
                            violator_sre_id,
                        )
                else:
                    s.pending_violation_detected = False
                s.pending_violation_processed = True

        s.up_once_violation_process = up_once_violation_process

        # Layer 2-4: @update_once — un-stall partial-forward (Spec §3.6, C1)
        # When store_complete_notify(seqnum) fires (a store completed its
        # D-Cache writeback), scan LQ for stalled loads waiting on that
        # seqnum and un-stall them: restore eff_addr_valid, set fsm='translated'
        # so up_once_load_translated re-runs Stage B (forward CAM) / Stage C.
        # Runs BEFORE up_once_load_translated so un-stalled entries are picked
        # up in the SAME cycle (constraint below).
        # cl_check: allow=R15  Same-tick state_lq visibility (stalled/fsm)
        # required so up_once_load_translated picks up un-stalled entries.
        @update_once
        def up_once_unstall_partial_forward():
            # Chain seed: reconstruct from A's buffer.
            s.next_lq_D = list(s.next_lq_A)
            if s.pending_store_complete_notify:
                notify_seq = s.pending_store_complete_notify_seqnum
                for idx in range(s.cfg_lq_size):
                    entry = s.next_lq_D[idx]
                    if not entry["valid"] or not entry.get("stalled", False):
                        continue
                    if entry["stalling_store_seq"] == notify_seq:
                        entry["stalled"] = False
                        entry["stalling_store_seq"] = 0
                        entry["eff_addr_valid"] = True
                        entry["fsm"] = "translated"  # re-trigger Stage B
                        if os.environ.get("LRSC_DEBUG"):
                            print(
                                f"[LRSC_UNSTALL] cyc={getattr(s, '_state_diag_cycle', 0)} "
                                f"lq_idx={idx} seq={entry['seqnum']} pc=0x{entry['pc']:x} "
                                f"notify_seq={notify_seq}",
                                flush=True,
                            )
                s.pending_store_complete_notify = False
                s.pending_store_complete_notify_seqnum = 0

        s.up_once_unstall_partial_forward = up_once_unstall_partial_forward

        # ADR 0024 D3 (C3): dependent-loads un-stall (Spec §3.6, §1.13).
        # When dependents_update(sq_idx, dependents_bv) fires (an SQ entry
        # reached fsm='executed' — data + PA valid), AND-match each LQ index
        # against the bitvector.  For each LQ entry with its bit set,
        # decrement pending_producers; when the counter reaches 0, un-stall
        # the load (stalled=False, restore eff_addr_valid, fsm='translated')
        # so up_once_load_translated re-runs Stage B (forward CAM, the
        # producer may now forward) / Stage C (D-Cache req) in the SAME cycle.
        # Runs BEFORE up_once_load_translated (constraint below) so un-stalled
        # entries are picked up immediately.  Guard on pending_producers > 0
        # prevents negative underflow on spurious broadcasts.
        # C10: Also check waiting_sq_idx for dynamically-discovered
        # dependencies (from forward_query at execute time). These are NOT
        # in the dependents bit vector (which is only set at dispatch by
        # StoreSet prediction). The waiting_sq_idx field is set by
        # up_once_load_translated when forward_query returns
        # found_waiting_data=True.
        # cl_check: allow=R15  Same-tick state_lq visibility (stalled/fsm/
        # pending_producers) required so un-stalled loads resume this cycle.
        @update_once
        def up_once_dependents_unstall():
            # Chain seed: reconstruct from D's buffer.
            s.next_lq_dep = list(s.next_lq_D)
            if s.pending_dependents_update:
                bv = s.pending_dependents_update_dependents
                sq_idx = s.pending_dependents_update_sq_idx
                if bv is not None:
                    for lq_idx in range(s.cfg_lq_size):
                        # C10: match if either the static bit vector has
                        # this LQ bit set OR the LQ entry's waiting_sq_idx
                        # matches the broadcast sq_idx (dynamic discovery).
                        static_match = lq_idx < len(bv) and bv[lq_idx]
                        entry = s.next_lq_dep[lq_idx]
                        dynamic_match = entry.get(
                            "waiting_sq_idx", -1
                        ) == sq_idx and entry.get("stalled", False)
                        if not static_match and not dynamic_match:
                            continue
                        if not entry["valid"]:
                            continue
                        if entry["pending_producers"] > 0:
                            entry["pending_producers"] -= 1
                            if os.environ.get("LRSC_DEBUG"):
                                print(
                                    f"[LRSC_UNSTALDEC] cyc={getattr(s, '_state_diag_cycle', 0)} "
                                    f"bcast_sq={sq_idx} lq={lq_idx} "
                                    f"lseq={entry['seqnum']} "
                                    f"pp_now={entry['pending_producers']}",
                                    flush=True,
                                )
                            if entry["pending_producers"] == 0 and entry.get(
                                "stalled", False
                            ):
                                entry["stalled"] = False
                                entry["stalling_store_seq"] = 0
                                entry["waiting_sq_idx"] = -1  # C10: clear
                                entry["eff_addr_valid"] = True
                                entry["fsm"] = (
                                    "translated"  # re-trigger Stage B/C
                                )
                s.pending_dependents_update = False
                s.pending_dependents_update_sq_idx = 0
                s.pending_dependents_update_dependents = None

        s.up_once_dependents_unstall = up_once_dependents_unstall

        # C3: TLBI stale mark (Spec §3.8, ADR 0021 C3)
        # Consume pending_tlbi_inv[tid] and mark in-flight entries for tid
        # as stale.  Stale filter: eff_addr_valid=1 && !completed=1 (matches
        # gem5 markAsStaleTranslation, lsq.cc:1142-1145).  Sets
        # has_stale_translation=1, clears eff_addr_valid (force re-translation)
        # and completed (force re-execution).  Full flush only — no
        # addr-range filtering.
        #
        # Fix: apply markings DIRECTLY in @update_once (not deferred to
        # @update_ff via pending_stale_mark_indices). @update_ff writes are
        # not visible until the NEXT tick (registered semantics), causing a
        # 1-cycle delay where has_stale_translation wasn't set until tick N+1.
        # Direct @update_once writes are visible within the same tick AND
        # persist to the next tick.
        #
        # Constraint: U(scan) < U(mark) — scan runs BEFORE mark so it reads
        # the OLD has_stale_translation (False). This prevents scan from
        # re-issuing translate_req in the same cycle as mark, which would
        # create a constraint cycle: U(mark) < U(scan) < M(translate_req) <
        # U(DTLB.up_process) < M(translate_result) < U(parent.up_process) <
        # M(tlbi_inv) < U(mark). With U(scan) < U(mark), scan re-translates
        # in the NEXT cycle (1-cycle delay for re-translation, but
        # has_stale_translation is visible after 1 tick as required).
        # cl_check: allow=R15  Same-tick state_lq visibility required:
        # has_stale_translation/eff_addr_valid must be visible to
        # up_once_tlbi_stale_scan (runs after mark) within the same tick.
        @update_once
        def up_once_tlbi_stale_mark():
            # Chain seed: reconstruct from dep's buffer.
            s.next_lq_tlbi = list(s.next_lq_dep)
            for tid in range(s.cfg_max_threads):
                if not s.pending_tlbi_inv[tid]:
                    continue
                for idx in range(s.cfg_lq_size):
                    entry = s.next_lq_tlbi[idx]
                    if not entry["valid"]:
                        continue
                    if entry["tid"] != tid:
                        continue
                    if entry["eff_addr_valid"] and not entry["completed"]:
                        # Apply stale marking directly in @update_once.
                        # Visible within this tick AND persists to next tick.
                        entry["has_stale_translation"] = True
                        entry["eff_addr_valid"] = False
                        entry["completed"] = False
                s.pending_tlbi_inv[tid] = False

        s.up_once_tlbi_stale_mark = up_once_tlbi_stale_mark

        # C3: TLBI stale re-translation scan (Spec §3.9, ADR 0021 C3)
        # Eager re-translation: each cycle, scan LQ for entries with
        # has_stale_translation=1 and re-issue DTLB translate_req with the
        # entry's stored vaddr.  The DTLB response will arrive asynchronously
        # via set_phys_addr (which sets eff_addr_valid=1, fsm='translated'),
        # then up_once_load_translated re-runs Stage B/C with the NEW PA.
        # When the D-Cache response arrives, has_stale_translation is cleared
        # (full re-execution: DTLB -> D-Cache -> clear, §3.11).
        @update_once
        def up_once_tlbi_stale_scan():
            # Outside the writer chain (read-only): reads the committed snapshot
            # state_lq, which holds the OLD has_stale_translation (constraint
            # U(scan) < U(mark) — see comment above); re-translation is deferred
            # to the next tick by design.
            for idx in range(s.cfg_lq_size):
                entry = s.state_lq[idx]
                if not entry["valid"]:
                    continue
                if not entry["has_stale_translation"]:
                    continue
                # Eager re-translation: re-issue DTLB with stored vaddr.
                # FORCE_VIRT (5th arg) only for hlv/hsv (block-test mocks
                # capture 4 args).  Gap 2: ident = the entry's rob_idx
                # (kwarg — invisible to positional-capture mocks).
                # C3 translate-typing (2026-11-20 cluster ruling; MMU §3.8
                # "the REQUESTER's own access type"; §3.12 pair-atomicity):
                # a stale AMO LQ half re-issues as STORE/AMO (is_load=False
                # — the v1 wire's store/AMO class: 15/7, W enforced); LR and
                # plain loads keep the LOAD class (13/5).  Mirrors the
                # parent's execute-path presentation.
                _xlate_is_load = not (
                    entry.get("is_atomic", False)
                    and not entry.get("is_lr", False)
                )
                if entry.get("force_virt", False):
                    s.translate_req(
                        idx,
                        entry["vaddr"],
                        entry["tid"],
                        _xlate_is_load,
                        True,
                        ident=entry.get("rob_idx", 0),
                    )
                else:
                    s.translate_req(
                        idx,
                        entry["vaddr"],
                        entry["tid"],
                        _xlate_is_load,
                        ident=entry.get("rob_idx", 0),
                    )

        s.up_once_tlbi_stale_scan = up_once_tlbi_stale_scan

        # Layer 2-4: @update_once — load translated continuation (Spec §6.1, §3.3)
        # When fsm=='translated', resume Stage B (forward CAM) / Stage C (D-Cache req)
        # Spec §3.10: strictly-ordered load not at LQ commit head polls internally.
        # GAP-4B/ADR 0020: LSQ-owns-re-execution — no IQ re-issue. The load stays
        # in fsm='translated' with eff_addr_valid=True, re-checking local_idx ==
        # lq_head each cycle. When commit_loads advances head past this entry,
        # it proceeds to forward/D-Cache. The old reschedule_to_iq CallerIfcCL
        # has been removed — the IQ is no longer in the re-execution loop.
        # C1: If forward_query returns partial=True, stall the load internally
        # (ADR 0020: LSQ-owns-re-execution — no IQ re-issue).
        # ADR 0024 D3 (C3): GATE on pending_producers > 0 — if the load is
        # predicted dependent on an in-flight producer store, park in
        # fsm='stalled' (no forward_query / dcache_load_pa_req) until
        # up_once_dependents_unstall decrements the counter to 0 and
        # re-triggers fsm='translated'.
        # cl_check: allow=R15  Same-tick state_lq visibility (fsm/eff_addr_valid/
        # stalled) required for multi-stage @update_once pipeline (Stage B/C).
        @update_once
        def up_once_load_translated():
            # LAST writer in the staged chain: reconstruct from tlbi's buffer.
            s.next_lq_G = list(s.next_lq_tlbi)
            # Batch 6: DcacheReadPorts-wide issue budget (Spec §1.5/§3.3
            # Stage C). snoop ReExec (up_process, earlier this tick) already
            # spent its share via pending_dc_fired; Stage C spends the
            # remainder. A load that cannot issue stays 'translated' and
            # retries next cycle (spec §3.3 Stage C pseudo-code).
            _dc_left = s.cfg_DcacheReadPorts - s.pending_dc_fired
            for idx in range(s.cfg_lq_size):
                if s.next_lq_G[idx]["fsm"] != "translated":
                    continue
                if not s.next_lq_G[idx]["valid"]:
                    continue
                entry = s.next_lq_G[idx]

                # ADR 0024 D3 (C3): dependent-loads gating.  If waiting on a
                # predicted producer store, park in 'stalled' so the load
                # doesn't consume the SQ CAM / D-Cache port prematurely.
                # up_once_dependents_unstall (runs before this block) will
                # re-trigger fsm='translated' when pending_producers hits 0.
                if entry.get("pending_producers", 0) > 0:
                    entry["stalled"] = True
                    entry["eff_addr_valid"] = False
                    entry["fsm"] = "stalled"
                    # P7 (D5): cancel L1/L2 speculation shift entries when the
                    # load stalls on a predicted producer. The natural pop
                    # would otherwise broadcast fu_early_complete and wake the
                    # consumer to read stale data before the store data lands.
                    _cancel_shift_speculation(
                        entry["cluster_id"], entry["iq_local_id"]
                    )
                    continue

                # GAP-4B/ADR 0020: Strictly-ordered load not at LQ commit head
                # → poll internally. Keep fsm="translated", eff_addr_valid,
                # re-check each cycle. commit_loads advances head;
                # when load reaches head, this check passes.
                # (Old spec §3.10 reschedule_to_iq path removed — LSQ-owns-
                # re-execution, no IQ involvement.)
                if entry["strictly_ordered"]:
                    tid = entry["tid"]
                    base = tid * s.cfg_lq_per_thread
                    local_idx = idx - base
                    if local_idx != s.state_lq_head[tid]:
                        continue

                seqnum = entry["seqnum"]

                # C10: Split/unaligned D-Cache access (Spec §3.10, ADR 0021 C10).
                # If split is not None, skip Stage B (forward — split loads
                # never forward) and issue TWO dcache_load_pa_req calls:
                # frag0 with tag=idx, frag1 with tag=(1<<N)|idx (ADR 0022).
                # Transition to 'waiting_split_resp'; merge on both responses.
                if entry["split"] is not None:
                    if _dc_left < 2:
                        continue  # port budget < 2: retry next cycle
                    split_info = entry["split"]
                    frag0_pa = split_info["frag0_paddr"]
                    frag0_sz = split_info["frag0_size"]
                    frag1_pa = split_info["frag1_paddr"]
                    frag1_sz = split_info["frag1_size"]
                    s.dcache_load_pa_req(  # cl_check: allow=R32  LoadToDCacheReq is an external @dataclass msg constructor (Spec §1.5)
                        LoadToDCacheReq(
                            paddr=frag0_pa,
                            size=frag0_sz,
                            idx=idx,
                            is_frag1=False,
                            cflow_hint=idx,
                        )
                    )
                    s.dcache_load_pa_req(  # cl_check: allow=R32  LoadToDCacheReq is an external @dataclass msg constructor (Spec §1.5)
                        LoadToDCacheReq(
                            paddr=frag1_pa,
                            size=frag1_sz,
                            idx=idx,
                            is_frag1=True,
                            cflow_hint=idx,
                        )
                    )
                    _dc_left -= 2
                    s.pending_dc_fired += 2
                    entry["fsm"] = "waiting_split_resp"
                    continue

                phys_addr = entry["phys_addr"]
                size = entry["size"]
                sq_snap = entry["sq_snap"]

                # Stage B: SQ CAM forward search (combinational)
                # ADR 0027: forward_query returns 6-tuple
                # (hit, partial, data, stalling_seq, found_waiting_data, waiting_sq_idx)
                # H4 (ADR 0024 D3) + P2 (plan-set 2026-09-05): pass
                # load_is_atomic + load_sq_idx so the SQ CAM can skip the
                # AMO's own SQ entry — identity is the paired SQ slot index
                # (entry["sq_idx"], set at dispatch), not the seqnum.
                fwd_hit = False
                fwd_partial = False
                fwd_data = 0
                fwd_stalling_seq = 0
                fwd_waiting_data = False  # ADR 0027
                # GAP-R3-2: data-prefetch loads skip SQ forward CAM entirely
                if entry.get("is_data_prefetch", False):
                    result = None  # no CAM lookup → proceed to D-Cache
                else:
                    result = s.forward_query(
                        idx,
                        phys_addr,
                        size,
                        sq_snap,
                        tid=entry["tid"],
                        load_is_atomic=entry["is_atomic"],
                        load_sq_idx=entry["sq_idx"],
                    )
                if result is not None:
                    fwd_hit = result[0] if len(result) > 0 else False
                    fwd_partial = result[1] if len(result) > 1 else False
                    fwd_data = result[2] if len(result) > 2 else 0
                    fwd_stalling_seq = result[3] if len(result) > 3 else 0
                    fwd_waiting_data = result[4] if len(result) > 4 else False

                # ADR 0027: waiting_data store matched — dynamic dependency.
                # C10: Track the waiting_sq_idx on the LQ entry (instead of
                # the old in-place mutation of state_sq[idx].dependents by
                # forward_query). up_once_dependents_unstall checks this
                # field against the broadcast sq_idx to un-stall.
                # Increment pending_producers and stall; do NOT send
                # dcache_load_pa_req. up_once_dependents_unstall will
                # un-stall when STD arrives (store fsm='executed' →
                # dependents_broadcast).
                if fwd_waiting_data:
                    entry["pending_producers"] += 1
                    entry["stalled"] = True
                    entry["eff_addr_valid"] = False
                    entry["fsm"] = "stalled"
                    # P7 (D5): cancel L1/L2 speculation shift entries when the
                    # load stalls on a store whose data is not ready (ADR 0027
                    # dynamic dependency). The natural pop would fire
                    # fu_early_complete speculatively and wake the consumer to
                    # read stale data; cancel-at-stall makes the pop silent.
                    _cancel_shift_speculation(
                        entry["cluster_id"], entry["iq_local_id"]
                    )
                    # C10: store the SQ index of the waiting_data store
                    # for matching in up_once_dependents_unstall.
                    # fwd_waiting_data comes from forward_query's return
                    # value (result[5]).
                    fwd_waiting_sq_idx = result[5] if len(result) > 5 else -1
                    entry["waiting_sq_idx"] = fwd_waiting_sq_idx
                elif fwd_hit:
                    entry["data"] = fwd_data
                    entry["completed"] = True
                    entry["fsm"] = "complete"
                    if os.environ.get("LRSC_DEBUG") and entry.get("is_lr"):
                        print(
                            f"[LRSC_LR_FWD] cyc={getattr(s, '_state_diag_cycle', 0)} "
                            f"lq_idx={idx} seq={seqnum} pc=0x{entry['pc']:x} "
                            f"fwd_data=0x{fwd_data:x}",
                            flush=True,
                        )
                    # D4-race fix (ADR 0033 §12 Q15): cancel the completing
                    # load's L1/L2 speculation shift entry so its late pop is
                    # silent (see split-merge sites). A forward hit had an L2
                    # shift entry pushed at T_tlb (L1 missed before the SQ CAM
                    # hit) — its pop at T_tlb + L2_HIT_LAT - ISS_LAT would
                    # otherwise fire a stale fu_early_complete.
                    _cancel_shift_speculation(
                        entry["cluster_id"], entry["iq_local_id"]
                    )
                    # Bug 5: fire LSQExecuteRespBundle (not 3 positional args).
                    # C9: no try/except — direct factory call.
                    # is_async=False: forward hit is combinational (no D-Cache).
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_load(
                            seqnum,
                            entry["tid"],
                            _finalize_load_data(
                                fwd_data,
                                entry["size"],
                                entry["is_signed"],
                                entry["dest_phys_reg"],
                            ),
                            entry["dest_phys_reg"],
                            is_async=False,
                            rob_idx=entry["rob_idx"],
                            alloc_no=entry.get("alloc_no", 0),
                            dest_valid=entry["dest_valid"],  # ACT4 x0-poison fix
                        )
                    )
                    # ADR 0033 §9: LDA completion — fire fu_real_complete
                    # so IQ deallocates the entry + wakes dependents.
                    s.fu_real_complete(
                        entry["cluster_id"], entry["iq_local_id"]
                    )
                    # rv64ua: AMO forward-hit completion — the old value came
                    # from the forwarding CAM (not D-Cache); compute the RMW new
                    # value in the paired SQ.
                    if entry.get("is_atomic"):
                        s.set_amo_data(entry["sq_idx"], entry["data"])
                    # ADR 0033 §10 Primary path: fire sb_setReg at N
                    # (same cycle as fu_real_complete). See header comment.
                    # ACT4 x0-poison fix: no dest -> no sb_setReg.
                    if entry["dest_valid"]:
                        s.sb_setReg(entry["dest_phys_reg"])
                elif fwd_partial:
                    # C1: Partial overlap from a younger store → stall internally
                    # (ADR 0020: LSQ-owns-re-execution).  Clear eff_addr_valid
                    # so downstream CAMs/snoops skip this entry.  No D-Cache req.
                    entry["stalled"] = True
                    entry["stalling_store_seq"] = fwd_stalling_seq
                    entry["eff_addr_valid"] = False
                    entry["fsm"] = "stalled"
                    if os.environ.get("LRSC_DEBUG"):
                        print(
                            f"[LRSC_STALL] cyc={getattr(s, '_state_diag_cycle', 0)} "
                            f"lq_idx={idx} seq={seqnum} pc=0x{entry['pc']:x} "
                            f"on_store_seq={fwd_stalling_seq} fwd_hit={fwd_hit}",
                            flush=True,
                        )
                else:
                    # Stage C: no forward -> D-Cache load request
                    if _dc_left < 1:
                        continue  # port budget exhausted: retry next cycle
                    _dc_left -= 1
                    s.pending_dc_fired += 1
                    s.dcache_load_pa_req(  # cl_check: allow=R32  LoadToDCacheReq is an external @dataclass msg constructor (Spec §1.5)
                        LoadToDCacheReq(
                            paddr=phys_addr,
                            size=size,
                            idx=idx,
                            is_frag1=False,
                            cflow_hint=idx,
                        )
                    )
                    entry["fsm"] = "waiting_resp"

        s.up_once_load_translated = up_once_load_translated

        # -------------------------------------------------------------------
        # ADR 0033 §12 Q15: L1 speculation shift register — shift + pop + fire.
        # Each cycle:
        #   1. Check pop-side (slot[0]): if valid, fire fu_early_complete and
        #      release (Fire-and-release semantics — slot releases immediately
        #      when its entry pops; lifecycle tracking is owned by LQ entry
        #      state).
        #   2. Shift all entries down by one position: slot[i] = slot[i+1].
        #      Clear push-side slot[-1] (it's now moved to slot[-2]).
        # Depth = L1_HIT_LAT - ISS_LAT. With depth=0 (default ISS_LAT=1,
        # L1_HIT_LAT=1), the block is a no-op — early-ack must be fired by
        # the parent at T_issue (degenerate case, not handled here).
        # -------------------------------------------------------------------
        # cl_check: allow=R15  Shift register state must update in same tick
        # to fire fu_early_complete at the correct cycle.
        @update_once
        def up_once_l1_shift():
            if s.cfg_l1_shift_depth == 0:
                return
            # Step 1: Pop-side check + fire.
            pop_slot = s.state_l1_spec_shift_reg[0]
            if pop_slot["valid"]:
                # ADR 0033 §12 Q15: fire fu_early_complete at
                # T_issue + L1_HIT_LAT - ISS_LAT (speculative, before L1
                # hit/miss known). IQ's acked_mask is idempotent — re-ack
                # on natural completion is a no-op (same bit set twice).
                # D4-race fix: carry the producing load's seqnum so the IQ
                # can suppress a stale fire on seqnum mismatch (recycled
                # local index).
                s.fu_early_complete(
                    pop_slot["cluster_id"],
                    pop_slot["iq_local_id"],
                    pop_slot["seqnum"],
                )
                # Fire-and-release: slot releases immediately on pop.
                pop_slot["valid"] = False
                pop_slot["cluster_id"] = 0
                pop_slot["iq_local_id"] = 0
                pop_slot["seqnum"] = 0
            # Step 2: Shift entries down (slot[i] = slot[i+1]).
            for i in range(s.cfg_l1_shift_depth - 1):
                s.state_l1_spec_shift_reg[i] = s.state_l1_spec_shift_reg[i + 1]
            # Step 3: Clear push-side slot (now occupied by shifted-out
            # reference; replace with fresh empty slot for next push).
            s.state_l1_spec_shift_reg[-1] = _make_l1_shift_slot()

        s.up_once_l1_shift = up_once_l1_shift

        # -------------------------------------------------------------------
        # ADR 0033 §12 Q15: L2 speculation shift register — shift + pop + fire.
        # Same algorithm as L1 (pop slot[0] → fire fu_early_complete → release
        # → shift down → clear push-side). Reuses fu_early_complete CallerIfcCL
        # — IQ's acked_mask is idempotent, so re-ack from L2 is a no-op if L1
        # already acked. Depth = L2_HIT_LAT - ISS_LAT.
        # -------------------------------------------------------------------
        # cl_check: allow=R15  Shift register state must update in same tick
        # to fire fu_early_complete at the correct cycle.
        @update_once
        def up_once_l2_shift():
            if s.cfg_l2_shift_depth == 0:
                return
            # Step 1: Pop-side check + fire.
            pop_slot = s.state_l2_spec_shift_reg[0]
            if pop_slot["valid"]:
                # ADR 0033 §12 Q15: fire fu_early_complete at
                # T_tlb + L2_HIT_LAT - ISS_LAT (speculative, after L1 NACK).
                # D4-race fix: carry the producing load's seqnum so the IQ
                # can suppress a stale fire on seqnum mismatch (recycled
                # local index).
                if os.environ.get("BGE_DEBUG"):
                    print(
                        f"[L2_POP] cluster={pop_slot['cluster_id']} "
                        f"iq={pop_slot['iq_local_id']} seq={pop_slot['seqnum']}",
                        flush=True,
                    )
                s.fu_early_complete(
                    pop_slot["cluster_id"],
                    pop_slot["iq_local_id"],
                    pop_slot["seqnum"],
                )
                # Fire-and-release: slot releases immediately on pop.
                pop_slot["valid"] = False
                pop_slot["cluster_id"] = 0
                pop_slot["iq_local_id"] = 0
                pop_slot["seqnum"] = 0
            # Step 2: Shift entries down (slot[i] = slot[i+1]).
            for i in range(s.cfg_l2_shift_depth - 1):
                s.state_l2_spec_shift_reg[i] = s.state_l2_spec_shift_reg[i + 1]
            # Step 3: Clear push-side slot for next push.
            s.state_l2_spec_shift_reg[-1] = _make_l2_shift_slot()

        s.up_once_l2_shift = up_once_l2_shift

        # -------------------------------------------------------------------
        # ADR 0033 §12 Q16: Force-ack clear — consumes pending_force_ack_keys
        # populated by force_ack_squashed_speculation CalleeIfcCL, and clears
        # matching L1/L2 shift register slots so the natural pop in
        # up_once_l1_shift/up_once_l2_shift is silent (no redundant re-fire).
        # IQ's acked_mask is idempotent, but the ADR §Q16 specifies "pop is
        # silent (no second fire)" — avoids the wasteful redundant call.
        # Must run BEFORE up_once_l1_shift/up_once_l2_shift (U constraints
        # below) so the cleared slot is observed by the natural pop.
        # -------------------------------------------------------------------
        # cl_check: allow=R15  Same-tick shift register visibility required
        # so l1/l2 shift blocks observe the cleared slot this cycle.
        @update_once
        def up_once_force_ack_clear():
            if s.pending_force_ack_keys_count == 0:
                return
            # R23: iterate range(cfg_lq_size) + count guard instead of
            # iterating the variable container directly.
            for i in range(s.cfg_lq_size):
                if i >= s.pending_force_ack_keys_count:
                    break
                target_cluster = s.pending_force_ack_keys_cluster[i]
                target_iq_id = s.pending_force_ack_keys_iq_id[i]
                # D4-race fix: shared helper (same scan used by the normal
                # load-completion cancel sites below).
                _cancel_shift_speculation(target_cluster, target_iq_id)
            s.pending_force_ack_keys_count = 0

        s.up_once_force_ack_clear = up_once_force_ack_clear

        s.add_constraints(
            U(up_process) < U(up_once_load_translated),
            M(s.commit_loads) < U(up_process),
            # Design B (§14): oldest_unscanned_update stores before up_process
            # (same-cycle ordering; up_clear then commits the buffered value to
            # state_sq_oldest_unscanned, which the pop gate reads).  The caller
            # side (SQStoreCL up_once_oldest_unscanned_push) propagates
            # U(SQ...) < U(up_process) exactly like the retired Revision-6b
            # clear_youngest_pointer constraint did.
            M(s.oldest_unscanned_update) < U(up_process),
            M(s.oldest_unscanned_update.rdy) < U(up_process),
            # C1: store_complete_notify stores before un-stall block reads
            M(s.store_complete_notify) < U(up_once_unstall_partial_forward),
            # C1: un-stall runs before load_translated so un-stalled entries
            # (fsm set to 'translated') are picked up in the SAME cycle.
            U(up_once_unstall_partial_forward) < U(up_once_load_translated),
            # ADR 0024 D3 (C3): dependents_update stores before un-stall reads
            M(s.dependents_update) < U(up_once_dependents_unstall),
            # C3: dependent-loads un-stall runs before load_translated so
            # un-stalled entries (fsm set to 'translated', pending_producers=0)
            # are picked up in the SAME cycle.
            U(up_once_dependents_unstall) < U(up_once_load_translated),
            # C3: tlbi_inv stores before stale_mark reads
            M(s.tlbi_inv) < U(up_once_tlbi_stale_mark),
            M(s.tlbi_inv.rdy) < U(up_once_tlbi_stale_mark),
            # C3: stale_scan runs BEFORE stale_mark so it reads the OLD
            # has_stale_translation (False). This prevents scan from
            # re-issuing translate_req in the same cycle as mark, which
            # would create a constraint cycle:
            # U(mark) < U(scan) < M(translate_req) < U(DTLB.up_process)
            # < M(translate_result) < U(parent.up_process) < M(tlbi_inv)
            # < U(mark). With U(scan) < U(mark), scan re-translates in the
            # NEXT cycle (1-cycle delay for re-translation). Mark applies
            # stale markings directly in @update_once, so has_stale_translation
            # is visible after 1 tick (fixes the 1-cycle delay caused by
            # @update_ff's registered semantics).
            U(up_once_tlbi_stale_scan) < U(up_once_tlbi_stale_mark),
            # C3: stale_scan runs before load_translated so re-translated
            # entries (set by set_phys_addr in a prior cycle) proceed without
            # being re-scanned.
            U(up_once_tlbi_stale_scan) < U(up_once_load_translated),
            # ADR 0033 §12 Q16: force-ack clear runs BEFORE the natural
            # L1/L2 shift so the cleared slot is observed by the pop.
            #
            # Data flow (both methods read AND write state_l1/l2_spec_shift_reg):
            #   1. force_ack_clear WRITES (clears matching slots) — scans all
            #      slots, sets valid=False for entries matching pending_force_ack_keys
            #   2. l1_shift/l2_shift READS slot[0] (pop) — sees the cleared slot
            #      and does NOT fire fu_early_complete (ADR §Q16: "pop is silent")
            #
            # Correct constraint: U(force_ack_clear) < U(l1_shift) — writer
            # before reader. Both methods run in the SAME cycle (no 1-cycle
            # latency); the constraint enforces write-before-read ordering.
            #
            # PendingVarCheckPass false positive: the pass sees l1_shift as
            # writer (shift + clear push-side) and force_ack_clear as reader
            # (scan loop), suggesting U(l1_shift) < U(force_ack_clear). This
            # is WRONG — it would cause l1_shift to pop and fire
            # fu_early_complete BEFORE force_ack_clear clears the slot,
            # violating ADR §Q16. The pass can't detect bidirectional
            # read-write relationships (both methods read AND write the same
            # state). See pyo3-debug skill Trap #15 limitation #3.
            U(up_once_force_ack_clear) < U(up_once_l1_shift),
            U(up_once_force_ack_clear) < U(up_once_l2_shift),
            # F3.3 (2026-08-12, grill-approved): cancel sites in up_process and
            # up_once_load_translated (_cancel_shift_speculation) WRITE
            # state_l1/l2_spec_shift_reg (clear valid). The shift pops
            # READ slot[0]. Same-cycle inversion (pop before cancel) fires
            # a stale fu_early_complete. Order the cancel sites before the
            # pops. up_process < up_once_load_translated already, so
            # constraining up_once_load_translated transitively covers
            # up_process; P<L1/P<L2 explicit for documentation.
            U(up_process) < U(up_once_l1_shift),
            U(up_process) < U(up_once_l2_shift),
            U(up_once_load_translated) < U(up_once_l1_shift),
            U(up_once_load_translated) < U(up_once_l2_shift),
            # PendingVarCheckPass: missing constraint
            # rdy variants for the M<U constraints above (rdy lambda reads
            # the same pending_* fields as the method body).
            M(s.dependents_update.rdy) < U(up_once_dependents_unstall),
            M(s.store_complete_notify.rdy)
            < U(up_once_unstall_partial_forward),
            # Cycle 4 verification: force_ack is called by LSQParent.ic_squash
            # (CalleeIfcCL), which is called by IEW.up_control (@update_once).
            # NOT by WriteBack.up_process as previously claimed. The cycle
            # through lsq_execute_resp doesn't exist because force_ack_clear
            # and up_once_load_translated are different @update_once blocks.
            M(s.force_ack_squashed_speculation) < U(up_once_force_ack_clear),
            M(s.force_ack_squashed_speculation.rdy)
            < U(up_once_force_ack_clear),
            # snoop_inv: called from LSQParentCL.snoop_inv CalleeIfcCL method
            # (a top-level CalleeIfcCL, NOT an update block). M<U therefore
            # does NOT propagate to any U<U constraint — no cycle possible.
            M(s.snoop_inv) < U(up_process),
            M(s.snoop_inv.rdy) < U(up_process),
            # A1+B1 (Cycle A/B fix): M(s.insert) and M(s.set_phys_addr)
            # < U(up_process) are now ADDED (previously omitted to avoid
            # cycles). The cycle is broken by extracting violation_check
            # processing into up_once_violation_process (a separate
            # @update_once block). Data flow:
            #   parent.up_process → insert/set_phys_addr (writes pending_*)
            #   → up_process reads pending_* (M<U → U(parent) < U(up_process))
            #   up_once_violation_process writes pending_violation_detected
            #   → parent.up_process reads it (U<U added in parent)
            # No cycle: up_process and up_once_violation_process have no
            # data flow between them.
            M(s.insert) < U(up_process),
            M(s.set_phys_addr) < U(up_process),
            M(s.insert.rdy) < U(up_process),
            M(s.set_phys_addr.rdy) < U(up_process),
            # R2 (2026-11-01): deferred_violation is called by
            # parent.up_process (translate_result path) and consumed by
            # up_process — same M<U propagation as insert/set_phys_addr.
            M(s.deferred_violation) < U(up_process),
            M(s.deferred_violation.rdy) < U(up_process),
            # P1 class F: set_execute_fields is called by parent.up_process
            # in the execute_load processing; M<U orders it before up_process
            # applies the buffered fields (same-cycle M<U, legitimate).
            M(s.set_execute_fields) < U(up_process),
            M(s.set_execute_fields.rdy) < U(up_process),
            # A1+B1 fix: force_complete is called by parent.up_process in
            # the squashed/predicated LDA fast paths. M<U propagates to
            # U(parent.up_process) < U(up_process), which is already implied
            # by M(insert) above. Adding explicitly for data-flow clarity.
            M(s.force_complete) < U(up_process),
            M(s.force_complete.rdy) < U(up_process),
            # P7 (D5) pending-clear (2026-08-12 grill G1): push_l1_spec /
            # push_l2_spec buffer into pending_push_l1/l2_spec, which the
            # same-cycle cancel (_cancel_shift_speculation, called from
            # up_once_load_translated) reads. The M<U guarantees the push
            # lands BEFORE the cancel scans the pending buffer in the same
            # tick (same-cycle M<U, legitimate; propagates to
            # U(parent.up_process) < U(up_once_load_translated)).
            M(s.push_l1_spec) < U(up_once_load_translated),
            M(s.push_l2_spec) < U(up_once_load_translated),
            # A1+B1: violation_check now feeds up_once_violation_process
            # (extracted from up_process). M<U propagates to
            # U(SQStoreCL.up_once_store_translated)
            # < U(up_once_violation_process), which is data-flow-correct
            # (SQ writes pending_violation*, LQ reads it).
            M(s.violation_check) < U(up_once_violation_process),
            M(s.violation_check.rdy) < U(up_once_violation_process),
            # Memory-ordering fix: up_once_violation_process resets
            # non-completed overlapping loads' fsm to 'translated' (so
            # forward_query re-runs with the store's PA now known). Must
            # run BEFORE up_process (D-Cache response handler) so the
            # reset fsm is visible when the response handler checks
            # fsm == 'waiting_resp'. Without this, a same-cycle D-Cache
            # response could complete the load with stale data before
            # the violation handler resets it.
            U(up_once_violation_process) < U(up_process),
            # Staged per-writer buffer chain (R14b single-writer next):
            #   B(violation) -> A(process) -> D(unstall_pf) -> dep -> tlbi -> G
            # Each writer seeds its own next_lq_* from the previous writer, so
            # the ordering below guarantees each seed reads a COMPLETED buffer.
            # (B < A is already enforced by U(up_once_violation_process) <
            #  U(up_process) above.)
            U(up_process) < U(up_once_unstall_partial_forward),  # A < D
            U(up_once_unstall_partial_forward)
            < U(up_once_dependents_unstall),  # D < dep
            U(up_once_dependents_unstall)
            < U(up_once_tlbi_stale_mark),  # dep < tlbi
            U(up_once_tlbi_stale_mark)
            < U(up_once_load_translated),  # tlbi < G
        )

        # Layer 5: @update_ff
        @update_ff
        def up_clear():
            if s.reset:
                s.state_lq = _make_lq_entries()
                # R17: reset the staged per-writer chain buffers to the empty
                # entry shape.  On a non-reset tick these are immediately
                # reseeded by the shallow alias (next_lq_B = state_lq), so this
                # has no behavioral effect — it only satisfies the R17 reset
                # requirement for every declared next_lq_* variable.
                s.next_lq_B = _make_lq_entries()
                s.next_lq_A = _make_lq_entries()
                s.next_lq_D = _make_lq_entries()
                s.next_lq_dep = _make_lq_entries()
                s.next_lq_tlbi = _make_lq_entries()
                s.next_lq_G = _make_lq_entries()
                s.state_lq_head = [0] * s.cfg_max_threads
                s.state_lq_tail = [0] * s.cfg_max_threads
                s.state_lq_count = [0] * s.cfg_max_threads
                # ADR 0033 §12 Q15: reset L1 speculation shift register.
                s.state_l1_spec_shift_reg = _make_l1_shift_reg()
                # ADR 0033 §12 Q15: reset L2 speculation shift register.
                s.state_l2_spec_shift_reg = _make_l2_shift_reg()
                s.pending_insert_queue = []
                s.pending_insert_delta = {}
                s.pending_insert = False
                s.pending_insert_lq_idx = 0  # ADR 0024 D1
                s.pending_insert_seqnum = 0
                s.pending_insert_rob_idx = 0  # P1
                s.pending_insert_alloc_no = 0  # P7
                s.pending_insert_sre_id = -1  # R17 (SRE-cancel B)
                s.pending_insert_size = 0
                s.pending_insert_is_signed = False
                s.pending_insert_sq_head = 0
                s.pending_insert_tid = 0
                s.pending_set_phys_addrs = []
                s.pending_deferred_queue = []  # R2 reset
                # P1 class F/G: reset the execute-field buffer.
                s.pending_execute_fields_count = 0
                s.pending_execute_fields_idx = [0] * s.cfg_lq_size
                s.pending_execute_fields_vaddr = [0] * s.cfg_lq_size
                s.pending_execute_fields_cluster_id = [0] * s.cfg_lq_size
                s.pending_execute_fields_iq_local_id = [0] * s.cfg_lq_size
                s.pending_execute_fields_split = [None] * s.cfg_lq_size
                # ADR 0041: fence_complete pending state reset removed (the
                # seqnum CAM chain is deleted).
                # P1 class L: reset L1/L2 spec push pending state.
                s.pending_push_l1_spec_valid = False
                s.pending_push_l1_spec_cluster_id = 0
                s.pending_push_l1_spec_iq_local_id = 0
                s.pending_push_l1_spec_seqnum = 0
                s.pending_push_l2_spec_valid = False
                s.pending_push_l2_spec_cluster_id = 0
                s.pending_push_l2_spec_iq_local_id = 0
                s.pending_push_l2_spec_seqnum = 0
                s.pending_violation = False
                s.pending_violation_store_pa = 0
                s.pending_violation_store_size = 0
                s.pending_violation_lq_head = 0
                s.pending_violation_store_sq_alloc = 0  # Design B
                s.pending_violation_store_canwb = False  # Design B
                s.pending_violation_store_seq = 0  # DIAGNOSTIC (checker)
                s.pending_violation_store_pc = 0
                s.pending_violation_tid = 0
                # Design B (§14): reset the derived-hold registers + the
                # shadow-checker counters.
                s.state_sq_oldest_unscanned = [-1] * s.cfg_max_threads
                s.pending_oldest_unscanned_valid = [
                    False
                ] * s.cfg_max_threads
                s.pending_oldest_unscanned_val = [-1] * s.cfg_max_threads
                s._next_b_agechk_evals = 0
                s._next_b_agechk_scans = 0
                s._next_b_agechk_mismatch = 0
                s._next_b_agechk_old_younger = 0
                s._next_b_agechk_new_younger = 0
                s._next_b_agechk_violations = 0
                s.pending_violation_ack = False
                s.pending_violation_ack_tid = 0
                s.pending_violation_commit = False
                s.pending_violation_commit_tid = 0
                s.pending_violation_commit_store_seq = 0
                s.pending_violation_commit_store_pc = 0
                s.pending_violation_commit_load_seq = 0
                s.pending_violation_commit_load_pc = 0
                s.state_violation_valid = [False] * s.cfg_max_threads
                s.state_ignored_responses = [0] * s.cfg_max_threads  # GAP-R3-3
                s.pending_ignored_responses_inc = [
                    0
                ] * s.cfg_max_threads  # R15
                s.state_violator_store_seq = [0] * s.cfg_max_threads
                s.state_violator_store_pc = [0] * s.cfg_max_threads
                s.state_violator_load_seq = [0] * s.cfg_max_threads
                s.state_violator_load_pc = [0] * s.cfg_max_threads
                s._state_perf_store_violation = 0
                # R17: reset the ANALYZER-DIAG cycle counter to its construct
                # initial value (0).
                s._state_diag_cycle = 0
                s.pending_insert_pc = 0
                s.pending_insert_strictly_ordered = False
                s.pending_insert_vaddr = 0  # C3: reset vaddr
                s.pending_insert_is_lr = False  # G4: reset LL/SC flag
                s.pending_insert_is_atomic = False  # H4: reset AMO flag
                s.pending_insert_is_acquire = False  # rv64ua
                s.pending_insert_sq_idx = -1  # rv64ua
                # P1 class D: reset the new insert decode fields.
                s.pending_insert_is_data_prefetch = False  # GAP-R3-2
                # ADR 0041: pending_insert_is_fence_load reset removed.
                s.pending_insert_dest_phys_reg = 0  # Bug 5
                s.pending_insert_predicted_producer_sq_idx = 0
                s.pending_insert_predicted_producer_seq = 0
                s.pending_insert_force_virt = False  # Hypervisor
                # Design B: reset the SQ allocation snapshot pending field.
                # The clear_youngest_pointer pending buffer is deleted (§14).
                s.pending_insert_sq_snap = 0
                s.pending_dcache_resp = False
                s.pending_dcache_resp_idx = 0
                s.pending_dcache_resp_is_frag1 = False
                s.pending_dcache_resp_data = 0
                s.pending_dcache_resp_fault = 0
                s.pending_dcache_resp_push_queue = []
                s.pending_dcache_resp_push = False
                s.pending_dcache_resp_push_idx = 0
                s.pending_dcache_resp_push_is_frag1 = False
                s.pending_dcache_resp_push_data = 0
                s.pending_dcache_resp_push_fault = 0
                s.pending_snoop = False
                s.pending_snoop_addr = 0
                s.pending_snoop_is_resp = False
                s.pending_snoop_processed = False
                # C2: reset commit_loads pending state
                s.pending_commit_load = [False] * s.cfg_max_threads
                s.pending_commit_load_seqnum = [0] * s.cfg_max_threads
                s.pending_commit_load_pos = [-1] * s.cfg_max_threads
                # C1: reset store_complete_notify pending state
                s.pending_store_complete_notify = False
                s.pending_store_complete_notify_seqnum = 0
                # ADR 0024 D3 (C3): reset dependents_update pending state
                s.pending_dependents_update = False
                s.pending_dependents_update_sq_idx = 0
                s.pending_dependents_update_dependents = None
                # C3: reset tlbi_inv pending state
                s.pending_tlbi_inv = [False] * s.cfg_max_threads
                s.pending_insert_processed = False
                s.pending_violation_processed = False
                s.pending_dcache_resp_processed = False
                # A1+B1 fix: reset force_complete pending state
                s.pending_force_complete = False
                s.pending_force_complete_idx = 0
                s.pending_force_complete_processed = False
                s.pending_insert_delta = {}
                s.state_dcache_resp_fifo_data = [
                    None
                ] * s.cfg_ResponseBufferDepth
                s.state_dcache_resp_fifo_head = 0
                s.state_dcache_resp_fifo_tail = 0
                s.state_dcache_resp_fifo_count = 0
                s.pending_fifo_drain = False
                s.pending_next_fifo_head = 0
                s.pending_next_fifo_count = 0
                s.pending_dc_fired = 0
                s.pending_squash_entries = []  # R17: reset squash entries
                s.pending_violation_detected = False
                s.pending_violation_seqnum = 0
                # ADR 0033 §12 Q16: reset force-ack keys list.
                s.pending_force_ack_keys_cluster = [0] * s.cfg_lq_size
                s.pending_force_ack_keys_iq_id = [0] * s.cfg_lq_size
                s.pending_force_ack_keys_count = 0
                s.pending_stale_mark_indices = (
                    []
                )  # C3: reset stale mark indices
                s.pending_producer_updates_idx = [0] * s.cfg_lq_size
                s.pending_producer_updates_count_val = [0] * s.cfg_lq_size
                s.pending_producer_updates_count = 0
            else:
                # Commit the tail of the staged writer chain (next_lq_G) back
                # to the committed snapshot (R14b: single writer per next_*).
                # REBIND (state_lq becomes the same list object as next_lq_G):
                # this is idempotent across the @update_ff edge, and because the
                # chain is a SHALLOW alias (each next_lq_*[i] is the same dict as
                # state_lq[i]), external pokes to state_lq[i][field] between ticks
                # are preserved — the rebound list points back to the very same
                # dict objects that were poked, and B's seed (next_lq_B = state_lq)
                # carries them forward.  This restores the original up_copy
                # semantics (next_lq = list(state_lq)).
                s.state_lq = s.next_lq_G  # commit chain tail -> state_
                # C3: stale markings now applied directly in
                # up_once_tlbi_stale_mark (@update_once) — no @update_ff
                # commit needed. pending_stale_mark_indices is no longer used.
                # Batch3-fix: multi-slot insert commit — apply the
                # per-tid tail/count deltas accumulated by the drain
                # loop (one delta unit per accepted insert).
                for _t, _d in s.pending_insert_delta.items():
                    s.state_lq_tail[_t] = (
                        s.state_lq_tail[_t] + _d
                    ) % s.cfg_lq_per_thread
                    s.state_lq_count[_t] = s.state_lq_count[_t] + _d
                s.pending_insert_delta = {}
                # Batch 5: the set_phys_addr queue is NOT cleared here --
                # up_clear (@update_ff) runs BEFORE up_process
                # (@update_once) in a tick; the consumer clears it right
                # after its drain loop.
                # A1+B1 fix: commit force_complete pending state
                if s.pending_force_complete_processed:
                    s.pending_force_complete = False
                    s.pending_force_complete_processed = False
                # ADR 0041: the fence_complete LQ CAM (ADR 0029) is DELETED —
                # the placeholder is disabled by its trigger's completion
                # event (sq_idx-keyed), not by seqnum matching.
                # P1 class L: apply L1/L2 speculation shift-register pushes.
                # Buffered by push_l1_spec/push_l2_spec CalleeIfcCL; applied
                # here (@update_ff) — ACCEPT +1 cycle (grill decision
                # 2026-08-11; speculative wakeup timing shifts by one cycle).
                if s.pending_push_l1_spec_valid:
                    if s.cfg_l1_shift_depth > 0:
                        push_slot = s.state_l1_spec_shift_reg[-1]
                        push_slot["valid"] = True
                        push_slot["cluster_id"] = (
                            s.pending_push_l1_spec_cluster_id
                        )
                        push_slot["iq_local_id"] = (
                            s.pending_push_l1_spec_iq_local_id
                        )
                        push_slot["seqnum"] = s.pending_push_l1_spec_seqnum
                    s.pending_push_l1_spec_valid = False
                if s.pending_push_l2_spec_valid:
                    if s.cfg_l2_shift_depth > 0:
                        push_slot = s.state_l2_spec_shift_reg[-1]
                        push_slot["valid"] = True
                        push_slot["cluster_id"] = (
                            s.pending_push_l2_spec_cluster_id
                        )
                        push_slot["iq_local_id"] = (
                            s.pending_push_l2_spec_iq_local_id
                        )
                        push_slot["seqnum"] = s.pending_push_l2_spec_seqnum
                    s.pending_push_l2_spec_valid = False
                if s.pending_violation_processed:
                    s.pending_violation = False
                    s.pending_violation_processed = False
                    s.pending_violation_detected = False
                if s.pending_violation_commit:
                    vtid = s.pending_violation_commit_tid
                    # Perf counter: one store-violation detected and committed
                    # (LQ_VIOL-class).  This fires once per violation event.
                    s._state_perf_store_violation += 1
                    s.state_violation_valid[vtid] = True
                    s.state_violator_store_seq[vtid] = (
                        s.pending_violation_commit_store_seq
                    )
                    s.state_violator_store_pc[vtid] = (
                        s.pending_violation_commit_store_pc
                    )
                    s.state_violator_load_seq[vtid] = (
                        s.pending_violation_commit_load_seq
                    )
                    s.state_violator_load_pc[vtid] = (
                        s.pending_violation_commit_load_pc
                    )
                    s.pending_violation_commit = False
                if s.pending_violation_ack:
                    atid = s.pending_violation_ack_tid
                    s.state_violation_valid[atid] = False
                    s.state_violator_store_seq[atid] = 0
                    s.state_violator_store_pc[atid] = 0
                    s.state_violator_load_seq[atid] = 0
                    s.state_violator_load_pc[atid] = 0
                    s.pending_violation_ack = False
                # R15: commit pending_next drain → state ring buffer.
                # MUST run BEFORE push commit: when both drain and push happen
                # in the same @update_ff cycle, drain's count assignment (from
                # pending_next_fifo_count, computed in the prior @update_once)
                # would overwrite push's count increment. Committing drain
                # first ensures push's += 1 applies to the post-drain count.
                s.pending_dc_fired = 0  # Batch 6: new per-cycle budget
                if s.pending_fifo_drain:
                    s.state_dcache_resp_fifo_head = s.pending_next_fifo_head
                    s.state_dcache_resp_fifo_count = s.pending_next_fifo_count
                    s.pending_fifo_drain = False
                # R15/R19 fix: commit queued pushes → state ring buffer
                # (Batch3-fix: drain the whole push queue, one ring slot
                # per entry; rdy() guarantees fifo_count + len(queue) <=
                # depth so the ring cannot overflow here).
                for _rq in s.pending_dcache_resp_push_queue:
                    tail = s.state_dcache_resp_fifo_tail
                    s.state_dcache_resp_fifo_data[tail] = {
                        "idx": _rq["idx"],
                        "is_frag1": _rq["is_frag1"],
                        "data": _rq["data"],
                        "fault": _rq["fault"],
                    }
                    s.state_dcache_resp_fifo_tail = (
                        tail + 1
                    ) % s.cfg_ResponseBufferDepth
                    s.state_dcache_resp_fifo_count += 1
                s.pending_dcache_resp_push_queue = []
                if s.pending_dcache_resp_processed:
                    s.pending_dcache_resp = False
                    s.pending_dcache_resp_processed = False
                if s.pending_snoop_processed:
                    s.pending_snoop = False
                    s.pending_snoop_processed = False
                # LSQP-2: process squash entries — parent queues indices,
                # @update_ff invalidates + cleans up stale state.
                # R23/R_FV02: use range(cfg_lq_size) with break guard
                # BUGFIX: decrement state_lq_count.  Without this,
                # free_lq_entries underflows (count stays high while entries
                # are invalid), blocking new load allocations and deadlocking
                # the pipeline.  Tail is NOT rolled back — squashed entries
                # become "holes" that are skipped by the alloc pointer.  This
                # wastes some LQ slots but avoids overwriting valid entries
                # that may exist between the squash point and the tail
                # (correct-path loads dispatched after the squash).
                n_squash = len(s.pending_squash_entries)
                squash_tid = None
                squash_count = 0
                for si in range(s.cfg_lq_size):
                    if si >= n_squash:
                        break
                    idx = s.pending_squash_entries[si]
                    if idx < s.cfg_lq_size and s.state_lq[idx]["valid"]:
                        e = s.state_lq[idx]
                        e["valid"] = False
                        e["pending_producers"] = 0
                        e["stalled"] = False
                        e["stalling_store_seq"] = 0
                        squash_tid = e["tid"]
                        squash_count += 1
                if squash_count > 0 and squash_tid is not None:
                    s.state_lq_count[squash_tid] -= squash_count
                s.pending_squash_entries.clear()
                # R15: commit pending_ignored_responses → state
                for i in range(s.cfg_max_threads):
                    s.state_ignored_responses[
                        i
                    ] += s.pending_ignored_responses_inc[i]
                    s.pending_ignored_responses_inc[i] = 0
                # C2: commit_loads — pop LQ head entries with seqnum <= youngest
                # R_FV01: for-range with bounded iterations (max per-thread LQ size)
                # Part A (root-cause fix, plan §3.3): distinguish a hole
                # (squashed invalid head) from a not-ready-to-commit valid head.
                # Previously both cases were conflated by
                # `if not entry["valid"] or entry["seqnum"] > cl_seq: break`,
                # leaving the head parked on a hole forever (ring invariant
                # corrupted: head<tail but count >> tail-head, observed
                # head=2/tail=3/count=30 for rv64ui-p-sh test 22). Now three
                # cases at the head each iteration:
                #   (1) invalid (hole): advance head mod cfg_lq_per_thread; do
                #       NOT decrement state_lq_count (already decremented at
                #       squash); do NOT free (already invalid); `continue`.
                #   (2) valid and seqnum <= cl_seq: pop as before (free entry,
                #       advance head, decrement count).
                #   (3) valid and seqnum > cl_seq, or count == 0: break
                #       (unchanged — correct not-ready / empty breaks, distinct
                #       from the hole case).
                # Invariant restored: state_lq_head[tid] always points at the
                # oldest VALID LQ entry for tid (or equals state_lq_tail[tid]
                # when empty). Bounded loop (still capped at cfg_lq_size) —
                # cannot livelock.
                #
                # Design B (§14): commit the SQ's pushed sq_oldest_unscanned
                # BEFORE the pop loop so the derived hold uses the freshest
                # value in the same cycle it arrives.  Safe to apply
                # immediately: SQStoreCL computes it from COMMITTED SQ state
                # (eff_addr_valid already set), and the corresponding
                # translate-time violation scan was fired one cycle BEFORE
                # that state committed — so any load released here was already
                # visible to its scanning store's scan.
                for _tid in range(s.cfg_max_threads):
                    if s.pending_oldest_unscanned_valid[_tid]:
                        s.state_sq_oldest_unscanned[_tid] = (
                            s.pending_oldest_unscanned_val[_tid]
                        )
                        s.pending_oldest_unscanned_valid[_tid] = False
                for cl_tid in range(s.cfg_max_threads):
                    if s.pending_commit_load[cl_tid]:
                        cl_seq = s.pending_commit_load_seqnum[cl_tid]
                        cl_base = cl_tid * s.cfg_lq_per_thread
                        cl_popped = 0
                        # R_FV02: cfg_lq_size is a raw cfg_ param (NOT derived like cfg_lq_per_thread)
                        for _ in range(s.cfg_lq_size):
                            if s.state_lq_count[cl_tid] == 0:
                                break
                            cl_idx = cl_base + s.state_lq_head[cl_tid]
                            entry = s.state_lq[cl_idx]
                            # Case (1): hole at head — advance past it, continue.
                            if not entry["valid"]:
                                s.state_lq_head[cl_tid] = (
                                    s.state_lq_head[cl_tid] + 1
                                ) % s.cfg_lq_per_thread
                                continue
                            # Case (3a): valid head but not ready to commit.
                            # P7: position-domain pop — stop at the first
                            # entry younger than the retiring head.  The
                            # seqnum fallback was REMOVED by directive: a
                            # pop without the retiring position is a hard
                            # error.
                            if s.pending_commit_load_pos[cl_tid] < 0:
                                raise RuntimeError(
                                    "P7: commit_loads pop without a retire "
                                    "position (pending_commit_load_pos="
                                    f"{s.pending_commit_load_pos[cl_tid]}) — "
                                    "the seqnum fallback was removed by "
                                    "directive"
                                )
                            if (
                                entry.get("alloc_no", -1)
                                > s.pending_commit_load_pos[cl_tid]
                            ):
                                break
                            # Design B load-side selector (2026-09-26, ADR
                            # 0042 correction): the commit hold is the
                            # materialised `older_stores_scanned` bit.  A load
                            # may not pop while some OLDER store has not yet
                            # run its translate-time violation scan (the scan
                            # must still be able to find this load in the LQ),
                            # i.e. while the bit is UNSET.  The bit is derived
                            # every cycle in up_process from the SQ's
                            # per-thread `state_sq_oldest_unscanned` watermark
                            # (previously compared here directly; the bit is
                            # that predicate's complement in materialised
                            # form).  A stale bit can only over-hold by one
                            # cycle.
                            if not entry.get("older_stores_scanned", False):
                                _BIT_PROBE["pop_blocked"] += 1
                                break
                            # Case (2): pop the entry.
                            entry["valid"] = False
                            entry["completed"] = False
                            entry["fsm"] = "idle"
                            s.state_lq_head[cl_tid] = (
                                s.state_lq_head[cl_tid] + 1
                            ) % s.cfg_lq_per_thread
                            s.state_lq_count[cl_tid] -= 1
                            cl_popped += 1
                            # TEMPORARY probe (task 3d): a pop proceeded with
                            # the bit set (i.e. released).
                            _BIT_PROBE["pop_released"] += 1
                        s.pending_commit_load[cl_tid] = False
                        s.pending_commit_load_seqnum[cl_tid] = 0
                        s.pending_commit_load_pos[cl_tid] = -1

                # CL discipline: commit pending_producer_updates -> state_lq
                # R23: iterate range(cfg_lq_size) + count guard instead of
                # iterating the variable container directly.
                if s.pending_producer_updates_count > 0:
                    for i in range(s.cfg_lq_size):
                        if i >= s.pending_producer_updates_count:
                            break
                        pp_idx = s.pending_producer_updates_idx[i]
                        pp_count = s.pending_producer_updates_count_val[i]
                        if 0 <= pp_idx < s.cfg_lq_size:
                            s.state_lq[pp_idx]["pending_producers"] = pp_count
                    s.pending_producer_updates_count = 0
                # ANALYZER-DIAG (env-gated): cycle counter for LRSC debug
                # traces.  fv-lsq (plan-set P6): the counter increment stays
                # in @update_ff (R14 advice — its write context); the
                # dump/print side effects moved to up_process_lq_dump
                # (@update_once) because print() in @update_ff is R_FV08.
                # The counter is now a registered variable (renamed per
                # R_VAR advice), so plain reads replace the getattr() guards.
                # Design B shadow checker: the cycle counter also advances
                # under LSQ_AGE_CHECK so the periodic checker summary below is
                # guaranteed to print (a zero-evaluation run must still be
                # quotable — plan §13.3 non-vacuity).
                if os.environ.get("LRSC_DEBUG") or os.environ.get(
                    "LSQ_AGE_CHECK"
                ):
                    s._state_diag_cycle = s._state_diag_cycle + 1

        s.up_clear = up_clear

        # ANALYZER-DIAG (env-gated LRSC_DEBUG): LQ-dump builder + print site.
        # fv-lsq (plan-set P6): moved out of up_clear (@update_ff) — print()
        # is a side effect forbidden in a transition function (R_FV08) — into
        # a dedicated @update_once.  The dump buffer is PRE-ALLOCATED to the
        # exact static bound cfg_lq_size (one element per LQ entry, written
        # append-iff-valid by index + count) instead of _parts.append()
        # (R24).  Dead in normal runs (env gate); output text is identical to
        # the pre-move dump.
        @update_once
        def up_process_lq_dump():
            if os.environ.get("LRSC_DEBUG"):
                if (s._state_diag_cycle % 500) == 0:
                    _parts = [""] * s.cfg_lq_size
                    _pn = 0
                    for _i in range(s.cfg_lq_size):
                        _le = s.state_lq[_i]
                        if _le.get("valid", False):
                            _parts[_pn] = (
                                f"i{_i}:s{_le['seqnum']}:{_le['fsm']}"
                                f"{'E' if _le.get('eff_addr_valid') else 'e'}"
                                f"{'S' if _le.get('stalled') else ''}"
                                f"snap{_le.get('sq_snap', 0)}"
                                f"pp{_le.get('pending_producers', 0)}"
                                f"w{_le.get('waiting_sq_idx', -1)}"
                                f"sss{_le.get('stalling_store_seq', 0)}"
                                f"{'C' if _le.get('completed') else ''}"
                            )
                            _pn += 1
                    print(
                        f"[LQ_DUMP] cyc={s._state_diag_cycle} "
                        f"count={s.state_lq_count[0]} "
                        f"head={s.state_lq_head[0]} tail={s.state_lq_tail[0]} "
                        f"{' '.join(_parts[:min(_pn, 14)])}",
                        flush=True,
                    )
            # Design B shadow-checker periodic summary (plan §13.3): printed
            # under LSQ_AGE_CHECK every 2000 cycles AND at cycle 0, so even a
            # run with ZERO evaluations yields a quotable line (silence must
            # never be mistaken for agreement).  `mismatches` MUST be 0.
            if os.environ.get("LSQ_AGE_CHECK") and (
                s._state_diag_cycle % 2000
            ) == 0:
                print(
                    f"[LSQ_AGE_CHECK] cyc={s._state_diag_cycle} "
                    f"scans={s._next_b_agechk_scans} "
                    f"evals={s._next_b_agechk_evals} "
                    f"seqnum_younger={s._next_b_agechk_old_younger} "
                    f"snapshot_younger={s._next_b_agechk_new_younger} "
                    f"mismatches={s._next_b_agechk_mismatch} "
                    f"violations={s._next_b_agechk_violations} "
                    # TEMPORARY probe (task 3d): load-side selector
                    # non-vacuity.
                    f"bit_pop_blocked={_BIT_PROBE['pop_blocked']} "
                    f"bit_pop_released={_BIT_PROBE['pop_released']} "
                    f"bit_scan_skipped={_BIT_PROBE['scan_skipped']}",
                    flush=True,
                )

        s.up_process_lq_dump = up_process_lq_dump

    def line_trace(s):
        return "LQCoreCL"
