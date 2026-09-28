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
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .dtlb_probe_cl import DTLBProbeCL
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.fu_complete_ifc import LSQExecuteRespBundle
from .interfaces.lsq_dcache_ifc import (
    LoadDCacheResp,
    StoreDCacheResp,
    VAProbeResp,
)
from .interfaces.types import (
    FaultInfo,
    as_fault_info,
)
from .lq_core_cl import LQCoreCL
from .params import O3Params as P
from .sq_store_cl import SQStoreCL
from .store_set_cl import StoreSetCL


class LSQParentCL(Component):
    """LSQ Parent: wires DTLBProbeCL + SQStoreCL + LQCoreCL."""

    def construct(
        s,
        cfg_lq_size=P.LQSize,
        cfg_sq_size=P.SQSize,
        cfg_max_threads=P.MaxThreads,
        cfg_load_ports=P.LoadPorts,
        cfg_store_ports=P.StorePorts,
        cfg_LSQDepCheckShift=0,  # GAP-R3-6
        cfg_ISS_LAT=P.ISS_LAT,  # ADR 0033 §12 Q15
        cfg_L1_HIT_LAT=P.L1_HIT_LAT,  # ADR 0033 §12 Q15
        cfg_L2_HIT_LAT=P.L2_HIT_LAT,
    ):  # ADR 0033 §12 Q15
        s.cfg_lq_size = cfg_lq_size
        s.cfg_sq_size = cfg_sq_size
        s.cfg_max_threads = cfg_max_threads
        # ADR 0033 §12 Q15: speculation timing params forwarded to LQCoreCL.
        s.cfg_ISS_LAT = cfg_ISS_LAT
        s.cfg_L1_HIT_LAT = cfg_L1_HIT_LAT
        s.cfg_L2_HIT_LAT = cfg_L2_HIT_LAT
        # H2 (Spec §1.2): per-port execute pending arrays indexed
        # [0..LoadPorts-1] / [0..StorePorts-1] so the IQ may issue up to
        # LoadPorts/StorePorts memory ops per cycle.  Each slot is None (free)
        # or a dict with all execute fields.  rdy() checks "any slot is None".
        s.cfg_load_ports = cfg_load_ports
        s.cfg_store_ports = cfg_store_ports
        # ADR 0022: bit-field tag encoding [is_sq:1][is_frag1:1][idx:N].
        # N = ceil(log2(max(LQSize, SQSize))) — 5 for size=32.
        s.cfg_tag_n = max(1, (max(cfg_lq_size, cfg_sq_size) - 1).bit_length())
        # Per-thread partition sizes (Spec §2.1)
        if cfg_max_threads > 0:
            s.cfg_lq_per_thread = cfg_lq_size // cfg_max_threads
            s.cfg_sq_per_thread = cfg_sq_size // cfg_max_threads
        else:
            s.cfg_lq_per_thread = cfg_lq_size
            s.cfg_sq_per_thread = cfg_sq_size

        # --- Sub-blocks (real components) ---
        # P1 R30 (2026-08-11): every sub-block CalleeIfcCL port is now
        # exposed at parent level via checker-recognized forms (//= or
        # s.X = s.child.port 1-level aliases) — the per-instantiation
        # allow=R30 suppressions are removed.
        s.dtlb_probe = DTLBProbeCL(cfg_lq_size, cfg_sq_size, cfg_max_threads)
        # ADR 0028: cfg_done_notify_gate removed (C5 fu_or_lsq_done scan eliminated).
        # C1: pass cfg_load_ports to bound up_once_dependents_broadcast scan.
        s.sq_store = SQStoreCL(
            cfg_sq_size, cfg_max_threads, cfg_load_ports=cfg_load_ports
        )
        s.lq_core = LQCoreCL(
            cfg_lq_size,
            cfg_max_threads,
            cfg_LSQDepCheckShift=cfg_LSQDepCheckShift,
            cfg_ISS_LAT=cfg_ISS_LAT,
            cfg_L1_HIT_LAT=cfg_L1_HIT_LAT,
            cfg_L2_HIT_LAT=cfg_L2_HIT_LAT,
        )
        # ADR 0024 Decision 2 (C2): StoreSetCL — 4th LSQ sub-block.
        # LSQ-private predictor (SSIT/LFST/storeList/clear-counter).
        # No CallerIfcCL outputs — purely reactive.  Trained by
        # s.ss_violation() (called from up_process on LQCoreCL
        # violation detection), queried combinationally by check_inst(pc)
        # at dispatch time (plain method, not CalleeIfcCL), and squashed
        # by s.ss_squash() on ic_squash.
        s.store_set = StoreSetCL(
            cfg_SSITSize=P.SSITSize,
            cfg_SSITAssoc=P.SSITAssoc,
            cfg_LFSTSize=P.LFSTSize,
            cfg_store_set_clear_period=P.store_set_clear_period,
            cfg_sq_size=cfg_sq_size,
        )  # cl_check: allow=R30

        # --- Cross-component //= wiring ---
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
        # as parent_translate_req for initial translation).  Conditional on
        # sub-block having the port (added in C3 implementation).
        if hasattr(s.lq_core, "translate_req"):
            s.lq_core.translate_req //= s.dtlb_probe.translate_req
        # G7: SQStoreCL C3 re-translation also wires to DTLB probe.
        if hasattr(s.sq_store, "translate_req"):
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
        # gate and TSO serialization (storeInFlight).  Spec §3.5/§3.6.
        # commit_stores is defined below in Layer 1 (direct-forward, no pending).

        # DTLB completion path: translate_result -> set_phys_addr on LQ/SQ
        s.parent_lq_set_phys_addr = CallerIfcCL()
        s.parent_lq_set_phys_addr //= s.lq_core.set_phys_addr

        s.parent_sq_set_phys_addr = CallerIfcCL()
        s.parent_sq_set_phys_addr //= s.sq_store.set_phys_addr

        # C3 (R15/R26 fix): CallerIfcCL ports for StoreSet predicted producer
        # dependents/pending_producers setup.  Replaces direct parent writes to
        # s.sq_store.state_sq[...]["dependents"][...] and
        # s.lq_core.state_lq[...]["pending_producers"] in up_process.
        # Children now own their state writes via CalleeIfcCL methods.
        # ADR 0024 D5 REVERSAL: parent_sq_set_dependent now wires to
        # s.sq_store.set_dependent (direct-index + in-flight check, returns
        # bool); was s.sq_store.set_dependent_by_seq (CAM scan by seqnum).
        s.parent_sq_set_dependent = CallerIfcCL()
        s.parent_sq_set_dependent //= s.sq_store.set_dependent

        s.parent_lq_set_pending_producers = CallerIfcCL()
        s.parent_lq_set_pending_producers //= s.lq_core.set_pending_producers

        # ADR 0024 D5 REVERSAL: CallerIfcCL for populate_lfst — fired at
        # dispatch (up_process processing pending_insert_store) to populate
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
        s.parent_sq_set_store_data //= s.sq_store.set_store_data
        # P1 class H: squashed-store bypass completion routed through the
        # child's force_complete CalleeIfcCL (mirrors parent_lq_force_complete).
        s.parent_sq_force_complete = CallerIfcCL()
        s.parent_sq_force_complete //= s.sq_store.force_complete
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
        # CalleeIfcCL inputs: direct-forward methods defined below (Layer 1).
        # dtlb_resp, dcache_va_probe_resp — see Layer 1 section.
        # LSQP-1: VIPT speculative L1 path now complete parent→DTLBProbe→external.

        # --- External CallerIfcCL outputs ---
        # C8: Sub-block-driven outputs are aliased to sub-block ports so
        # external callers connect directly to the source. Parent-driven
        # outputs (mdu_violation, squash_complete, tlbi_sync_comp,
        # violation_signal) remain as parent CallerIfcCLs.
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
        s.squash_complete = CallerIfcCL(Type=int)  # @export (Spec §1.4, §3.8)
        s.tlbi_sync_comp = CallerIfcCL(
            Type=int
        )  # @export (Spec §1.9, ADR 0013)

        # --- Status output signals (Spec §1.4) — per-thread arrays ---
        s.state_drain_done = True  # aggregate: True if all threads drained
        s.state_free_lq_entries = [s.cfg_lq_per_thread] * s.cfg_max_threads
        s.state_free_sq_entries = [s.cfg_sq_per_thread] * s.cfg_max_threads
        s.state_has_stores_to_wb = (
            False  # aggregate: True if any thread has stores
        )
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

        # --- Squash/drain pending state ---
        s.pending_squash = False
        s.pending_squash_num = 0
        # P7: boundary alloc position (None = fixture/legacy seqnum path)
        s.pending_squash_pos = None
        s.pending_squash_tid = 0
        # 1-cycle pulse: set in up_process (@update_once), cleared in up_clear
        # (@update_ff).  Uses pending_* prefix — R_VAR pending-clear exception
        # applies to the @update_ff clear-write.
        s.pending_squash_complete = False
        s.state_draining = False
        s.pending_drain = False
        s.pending_drain_tid = 0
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
        # inst_list_idx, squashed, processed).  N2 (ADR 0024 D6): size/is_lr/
        # is_sc are now insert-time fields, NOT in the slot dict.  rdy() returns True if any slot
        # is None.  up_process iterates all non-None slots; up_clear clears
        # processed slots.  Replaces the former single-entry scalar pending
        # state (pending_exec_load*, pending_exec_store*) which limited
        # throughput to 1 load + 1 store per cycle.
        s.pending_exec_load_slots = [None] * s.cfg_load_ports
        s.pending_exec_store_slots = [None] * s.cfg_store_ports

        # C3: pending TLBI invalidation (Spec §1.9, ADR 0013/0021).  Buffered
        # by tlbi_inv CalleeIfcCL; up_process forwards to both sub-blocks.
        s.pending_tlbi_inv = False
        s.pending_tlbi_inv_tid = 0
        s.pending_tlbi_inv_addr = 0
        # G7: Per-tid TLBI sync tracking (Spec §1.9).  Set when tlbi_inv(tid)
        # arrives; cleared when both sub-blocks report has_stale(tid)==False.
        s.pending_tlbi_sync = [False] * s.cfg_max_threads

        # ADR 0024 Decision 1: Dispatch-time LSQ allocation with combinational
        # return.  insert_load/insert_store are CalleeIfcCL methods that
        # compute lq_idx/sq_idx from state_lq_alloc/state_sq_alloc BEFORE the
        # increment (combinational read of state_*), buffer the dispatch fields
        # to pending_insert_load/pending_insert_store, and RETURN the idx.
        # up_process forwards to LQCoreCL.insert/SQStoreCL.insert; up_clear
        # commits the alloc increment.  This is an acceptable CL 5-Layer
        # violation (Layer 1 reads state_*) since the method does not WRITE
        # state_* — the write still happens in @update_ff.
        s.pending_insert_load = False
        s.pending_insert_load_seqnum = 0
        s.pending_insert_load_rob_idx = 0  # P1
        s.pending_insert_load_alloc_no = 0  # P7
        s.pending_insert_load_dispatch_slot = -1  # Design C
        # SRE-cancel (B): the load's SRE id (from Dispatch).  Sentinel -1 so a
        # load that never carries one is a hard error at Commit's guard rather
        # than a silent key on epoch 0 (which is legal).
        s.pending_insert_load_sre_id = -1
        s.pending_insert_load_tid = 0
        s.pending_insert_load_pc = 0
        s.pending_insert_load_strictly_ordered = False
        s.pending_insert_load_lq_idx = 0
        s.pending_insert_load_processed = False
        s.pending_insert_load_is_atomic = (
            False  # H4: ADR 0024 D3 AMO LQ+SQ pair
        )
        # N2 (ADR 0024 D6): decode info set at insert (dispatch) time, not execute.
        s.pending_insert_load_mem_size = 0
        s.pending_insert_load_is_lr = False
        s.pending_insert_load_is_acquire = False  # rv64ua
        s.pending_insert_load_sq_idx = -1  # rv64ua
        s.pending_insert_load_is_signed = False  # sign-extend lb/lh/lw
        s.pending_insert_load_is_data_prefetch = False  # GAP-R3-2
        # ADR 0041: pending_insert_load_is_fence_load (ADR 0029) is DELETED
        # with the dummy LQ fence entry.
        # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag for hlv/hsv —
        # forwarded to the LQ entry so the DTLB request selects the TB
        # two-stage walker.
        s.pending_insert_load_force_virt = False
        # Bug 5: dest_phys_reg for WriteBack (plumbed from dispatch).
        # Written directly to state_lq[lq_idx] in up_process (same
        # direct-write pattern as predicted_producer_seq below).
        s.pending_insert_load_dest_phys_reg = 0
        # C2 + ADR 0024 D5 REVERSAL: StoreSet predicted producer.  check_inst
        # now returns producer_sq_idx (3rd return, was seqnum).  The producer
        # seqnum (recycle-guard tag for set_dependent) is read from
        # sq[sq_idx].seqnum in up_process (Cycle N) — at dispatch the producer
        # is guaranteed alive (LFST valid ⟺ not translated).  _producer_seq
        # is repurposed as that seqnum tag; _producer_sq_idx is the new index.
        s.pending_insert_load_producer_sq_idx = 0
        s.pending_insert_load_producer_seq = (
            0  # seqnum tag (set in up_process)
        )
        # Design B (2026-09-26): SQ allocation snapshot for the load, computed
        # at dispatch (up_process) from SQStoreCL's monotone per-thread
        # allocation counter.  This is the functional age key of the
        # store->load violation scan (replaces the retired Revision-6b
        # youngest_older_store_sq_idx).
        s.pending_insert_load_sq_snap = 0
        # C3: Two-phase dependents setup (Spec §1.13, ADR 0024 D3).  In
        # Cycle N, up_process forwards insert to LQCoreCL, probes the
        # producer's liveness at sq[producer_sq_idx], and buffers the
        # dependents setup to pending_insert_load_dependents_setup.  In
        # Cycle N+1, LQCoreCL.up_process processes the insert (resets
        # pending_producers=0 for entry reuse safety), THEN up_process
        # (constrained to run after LQCoreCL.up_process) calls
        # set_dependent(producer_sq_idx, lq_idx) — P2: tagged by the
        # producer's sq_idx (seqnum tag retired) — which returns True only
        # if the producer is still in-flight (not yet translated); on True,
        # set pending_producers=1 on the LQ entry.
        # This avoids the parent's write being clobbered by LQCoreCL's
        # insert handler reset.
        s.pending_insert_load_dependents_setup = False
        s.pending_insert_load_dependents_lq_idx = 0
        s.pending_insert_load_dependents_producer_sq_idx = 0
        # P2: the producer seqnum tag is retired — the setup is tagged with
        # the producer sq_idx only (recycle-guard = sq_idx equality).

        s.pending_insert_store = False
        s.pending_insert_store_seqnum = 0
        s.pending_insert_store_rob_idx = 0  # P1
        s.pending_insert_store_alloc_no = 0  # P7
        s.pending_insert_store_dispatch_slot = -1  # Design C
        s.pending_insert_store_tid = 0
        s.pending_insert_store_pc = 0
        s.pending_insert_store_is_atomic = False
        s.pending_insert_store_sq_idx = 0
        s.pending_insert_store_processed = False
        # N2 (ADR 0024 D6): decode info set at insert (dispatch) time, not execute.
        s.pending_insert_store_mem_size = 0
        s.pending_insert_store_is_sc = False
        s.pending_insert_store_is_release = False  # rv64ua
        s.pending_insert_store_dest_phys_reg = 0  # rv64ua SC
        # R33: AMO-op name is a string protocol token shared across dispatch_cl
        # (producer `_mnemonic_to_amo_op`) -> this pending slot -> sq_store_cl
        # (`entry["amo_op"]` / `_amo_compute_new`), crossing the StoreToSQReq
        # boundary. Enum = 4-file protocol change, user-DECLINED in the 2026-08-11
        # fv-strict campaign (plan-set 2026-08-11-plan-set-fv-strict-clean.md,
        # committed 704298a34f) -- same ruling applied here.
        # cl_check: allow=R33
        s.pending_insert_store_amo_op = ""  # rv64ua
        s.pending_insert_store_is_fence_store = False  # ADR 0029
        # ADR 0041: barrier bit for the SQ anchor — True for FENCE/aq
        # placeholders and rl stores (set via insert_store's barrier kwarg).
        s.pending_insert_store_is_barrier = False
        # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag for hlv/hsv —
        # forwarded to the SQ entry so the DTLB request selects the TB
        # two-stage walker.
        s.pending_insert_store_force_virt = False
        # C2 + ADR 0024 D5 REVERSAL: StoreSet predicted producer.  check_inst
        # now returns producer_sq_idx (3rd return, was seqnum).  _producer_seq
        # is informational-only on the SQ entry (stores don't stall on StoreSet
        # predictions) and stays 0 (no seqnum from check_inst).  _producer_sq_idx
        # is captured for the SQ entry's predicted_producer_sq_idx field (debug).
        s.pending_insert_store_producer_seq = 0
        s.pending_insert_store_producer_sq_idx = 0
        # ADR 0024 D5 REVERSAL: SSID for THIS store (from check_inst's second
        # return value).  Forwarded to sq_store.insert; used by clear_lfst at
        # fsm='translated' (SQStoreCL fires clear_lfst via its CallerIfcCL).
        # populate_lfst is fired by the parent's up_process (dispatch) via
        # parent_ss_populate_lfst.  ssid=0 means no SSIT entry for this PC.
        s.pending_insert_store_ssid = 0
        # C4: non_spec flag for atomics/SC (Spec §1.13).  Computed in
        # insert_store Layer 1 from is_atomic; forwarded to sq_store.insert.
        s.pending_insert_store_non_spec = False
        # ADR 0018: CBO-as-store — cache_maintenance flag + cbo_type field.
        # Forwarded to sq_store.insert; dcache_store_pa_req carries cbo_type.
        s.pending_insert_store_cache_maintenance = False
        s.pending_insert_store_cbo_type = 0

        # LQ/SQ allocation (per-thread local index within partition, Spec §2.1)
        # Global tag for DTLB = tid * cfg_lq_per_thread + state_lq_alloc[tid]
        s.state_lq_alloc = [0] * s.cfg_max_threads
        s.state_sq_alloc = [0] * s.cfg_max_threads
        s.pending_lq_alloc_next = 0
        s.pending_sq_alloc_next = 0

        # translate_result from DTLBProbe (sets phys_addr on LQ/SQ entries)
        s.pending_translate_result = False
        s.pending_translate_result_tag = 0
        s.pending_translate_result_paddr = 0
        # DECISION 1: FaultInfo descriptor (mcause/mtval/...)
        s.pending_translate_result_fault = FaultInfo()
        s.pending_translate_result_processed = False
        # ADR 0033 §12 Q15: L1 hit/miss info propagated from DTLBProbeCL's
        # VA probe response. l1_hit=False triggers fu_nack to undo the
        # speculative fu_early_complete issued by L1 shift register.
        s.pending_translate_result_l1_hit = False

        # --- Layer 1: execute_load CalleeIfcCL (ADR 0024 D1 refined) ---
        # Refined signature: takes lq_idx (dispatch-allocated by insert_load)
        # instead of seqnum.  No allocation — just fills execute-time fields
        # (vaddr) on the pre-allocated entry and triggers DTLB.  N2 (D6):
        # size/is_lr are insert-time fields (insert_load), NOT execute.
        # C5: inst_list_idx carried from execute_load (Spec §1.10) - stored
        # on the LQ entry so fu_or_lsq_done_idx can fire at completion.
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
                inst_list_idx=0,
                squashed=False,
                predicated=False,  # GAP-R3-1: predicated-false fast path
                cluster_id=0,
                iq_local_id=0,
            ):  # ADR 0033 §10
                for p in range(s.cfg_load_ports):
                    if s.pending_exec_load_slots[p] is None:
                        s.pending_exec_load_slots[p] = {
                            "lq_idx": lq_idx,  # ADR 0024 D1
                            "vaddr": vaddr,
                            "tid": tid,
                            "inst_list_idx": inst_list_idx,  # C5
                            "squashed": squashed,  # C6
                            "predicated": predicated,  # GAP-R3-1
                            "cluster_id": cluster_id,  # ADR 0033 §10
                            "iq_local_id": iq_local_id,  # ADR 0033 §10
                            # P3 H3 guard (plan-set 2026-09-05 round 4):
                            # capture the LQ entry's seqnum at call time —
                            # the load owns the entry now. If the entry is
                            # already invalid at processing time, the #6
                            # fire only proceeds when the entry's seqnum
                            # still matches (a recycled entry would carry a
                            # different seqnum).
                            "seqnum": s.lq_core.state_lq[lq_idx]["seqnum"],
                            "processed": False,
                        }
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
        # Both buffer to per-port pending_exec_store_slots with store_uop field.
        def _exec_store_addr_method():
            def method(
                sq_idx,
                vaddr,
                tid,
                inst_list_idx=0,
                squashed=False,
                cluster_id=0,  # rv64ua: SC entry fu_real_complete routing
                iq_local_id=0,  # rv64ua: SC entry fu_real_complete routing
            ):
                for p in range(s.cfg_store_ports):
                    if s.pending_exec_store_slots[p] is None:
                        s.pending_exec_store_slots[p] = {
                            "sq_idx": sq_idx,
                            "vaddr": vaddr,
                            "data": 0,
                            "tid": tid,
                            "inst_list_idx": inst_list_idx,
                            "squashed": squashed,
                            "cluster_id": cluster_id,
                            "iq_local_id": iq_local_id,
                            "store_uop": "ADDR",  # ADR 0027
                            "processed": False,
                        }
                        return

            return method

        s.execute_store_addr = CalleeIfcCL(
            method=_exec_store_addr_method(),
            rdy=lambda: any(
                slot is None for slot in s.pending_exec_store_slots
            ),
        )

        # ADR 0027: STD (Store Data) — data-only execute from ReadOperand
        def _exec_store_data_method():
            def method(sq_idx, data, tid, inst_list_idx=0, squashed=False):
                for p in range(s.cfg_store_ports):
                    if s.pending_exec_store_slots[p] is None:
                        s.pending_exec_store_slots[p] = {
                            "sq_idx": sq_idx,
                            "vaddr": 0,
                            "data": data,
                            "tid": tid,
                            "inst_list_idx": inst_list_idx,
                            "squashed": squashed,
                            "store_uop": "DATA",  # ADR 0027
                            "processed": False,
                        }
                        return

            return method

        s.execute_store_data = CalleeIfcCL(
            method=_exec_store_data_method(),
            rdy=lambda: any(
                slot is None for slot in s.pending_exec_store_slots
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
        def _insert_load_method():
            def method(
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
                lq_idx = tid * s.cfg_lq_per_thread + s.state_lq_alloc[tid]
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
                s.pending_insert_load_producer_sq_idx = (
                    producer_sq_idx if valid else 0
                )
                s.pending_insert_load_producer_seq = (
                    0  # snapshot in up_process
                )
                s.pending_insert_load = True
                s.pending_insert_load_seqnum = seqnum
                s.pending_insert_load_tid = tid
                s.pending_insert_load_pc = pc
                s.pending_insert_load_strictly_ordered = strictly_ordered
                s.pending_insert_load_is_atomic = is_atomic  # H4: ADR 0024 D3
                s.pending_insert_load_mem_size = mem_size  # N2: ADR 0024 D6
                s.pending_insert_load_is_lr = is_lr  # N2: ADR 0024 D6
                s.pending_insert_load_is_signed = is_signed
                s.pending_insert_load_is_data_prefetch = (
                    is_data_prefetch  # GAP-R3-2
                )
                # ADR 0041: pending_insert_load_is_fence_load removed.
                s.pending_insert_load_force_virt = force_virt  # Hypervisor
                s.pending_insert_load_dest_phys_reg = dest_phys_reg  # Bug 5
                s.pending_insert_load_is_acquire = is_acquire  # rv64ua
                s.pending_insert_load_sq_idx = sq_idx  # rv64ua
                s.pending_insert_load_rob_idx = rob_idx  # P1
                s.pending_insert_load_alloc_no = alloc_no  # P7
                s.pending_insert_load_dispatch_slot = dispatch_slot  # Design C
                s.pending_insert_load_sre_id = sre_id  # SRE-cancel (B)
                s.pending_insert_load_lq_idx = lq_idx
                s.pending_insert_load_processed = False
                return lq_idx

            return method

        # BUGFIX: rdy() must return False when a pending insert exists.
        # The pending_insert_load_* fields are a SINGLE-slot buffer (only 1
        # insert processed per cycle).  Without this guard, if dispatch
        # dispatches multiple loads in the same cycle (dispatch_width>1),
        # the second insert_load call OVERWRITES the first's pending state,
        # causing the first load to get an lq_idx but never actually be
        # inserted into the LQ — the load is "lost" (in ROB but not in LQ).
        # Returning False after the first call serializes loads to 1/cycle,
        # matching the single-slot pending buffer capacity.
        s.insert_load = CalleeIfcCL(
            method=_insert_load_method(), rdy=lambda: not s.pending_insert_load
        )

        # --- Layer 1: insert_store CalleeIfcCL (ADR 0024 Decision 1) ---
        # Dispatch-time SQ allocation with COMBINATIONAL return of sq_idx.
        # Computes sq_idx = tid * cfg_sq_per_thread + state_sq_alloc[tid]
        # (read of state_* BEFORE increment), buffers dispatch fields to
        # pending_insert_store, and RETURNS sq_idx.  up_process forwards to
        # SQStoreCL.insert; up_clear commits the alloc increment.
        def _insert_store_method():
            def method(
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
                amo_op="",  # rv64ua: AMO op (from mnemonic at dispatch)
                force_virt=False,  # Hypervisor: hlv/hsv two-stage walk
                rob_idx=0,  # P1: ROB slot index (identity key for WB/ROB)
                alloc_no=0,  # P7: alloc position (range-check key)
                # Design C: within-bundle program-order slot
                # (Dispatch's view_idx). -1 = not supplied (loud error
                # if a same-cycle pair is ever evaluated with it).
                dispatch_slot=-1,
            ):
                sq_idx = tid * s.cfg_sq_per_thread + s.state_sq_alloc[tid]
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
                s.pending_insert_store_producer_seq = 0
                s.pending_insert_store_producer_sq_idx = (
                    _producer_sq_idx if valid else 0
                )
                # ADR 0024 D5 REVERSAL: store the SSID regardless of valid
                # (the SSID is needed by clear_lfst at translation even if
                # LFST is not currently populated — a prior same-SSID store
                # may have populated it).  ssid=0 means no SSIT entry for this
                # PC (no prediction possible → populate/clear skipped).
                s.pending_insert_store_ssid = ssid
                s.pending_insert_store = True
                s.pending_insert_store_seqnum = seqnum
                s.pending_insert_store_tid = tid
                s.pending_insert_store_pc = pc
                s.pending_insert_store_is_atomic = is_atomic
                s.pending_insert_store_mem_size = mem_size  # N2: ADR 0024 D6
                s.pending_insert_store_is_sc = is_sc  # N2: ADR 0024 D6
                s.pending_insert_store_is_release = is_release  # rv64ua
                s.pending_insert_store_dest_phys_reg = (
                    dest_phys_reg  # rv64ua SC
                )
                s.pending_insert_store_amo_op = amo_op  # rv64ua
                s.pending_insert_store_is_fence_store = (
                    is_fence_store  # ADR 0029
                )
                s.pending_insert_store_is_barrier = barrier  # ADR 0041
                s.pending_insert_store_force_virt = force_virt  # Hypervisor
                s.pending_insert_store_rob_idx = rob_idx  # P1
                s.pending_insert_store_alloc_no = alloc_no  # P7
                s.pending_insert_store_dispatch_slot = dispatch_slot  # Design C
                s.pending_insert_store_sq_idx = sq_idx
                s.pending_insert_store_processed = False
                # rv64ua (D2): PLAIN atomics are SPECULATIVE — drop the blanket
                # non_spec. Only SC (dest 0/1 produced at writeback => canWB must
                # not wait for commit) and fences keep the commit-gated path.
                s.pending_insert_store_non_spec = is_sc or is_fence_store
                # ADR 0018: CBO-as-store fields forwarded to sq_store.insert.
                s.pending_insert_store_cache_maintenance = cache_maintenance
                s.pending_insert_store_cbo_type = cbo_type
                return sq_idx

            return method

        # BUGFIX: rdy() must return False when a pending insert exists.
        # Same single-slot buffer issue as insert_load.  Without this guard,
        # if dispatch dispatches multiple stores in the same cycle
        # (dispatch_width>1), the second insert_store call OVERWRITES the
        # first's pending state — the first store gets an sq_idx but is never
        # inserted into the SQ.  This was the root cause of stores at pc=0x40
        # (seq=455/471/487) being in ROB but NOT in SQ: they were dispatched
        # in the same cycle as another store (pc=0x48) and their pending
        # state was overwritten.  Serializing to 1 store/cycle matches the
        # single-slot pending buffer and sq_store's 1-insert/cycle capacity.
        s.insert_store = CalleeIfcCL(
            method=_insert_store_method(),
            rdy=lambda: not s.pending_insert_store,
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
        #     storeInFlight under TSO (Spec §3.10).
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

        # --- Layer 1: ic_drain CalleeIfcCL (Spec §1.3) ---
        def _ic_drain_method():
            def method(tid=0):
                s.pending_drain = True
                s.pending_drain_tid = tid

            return method

        s.ic_drain = CalleeIfcCL(method=_ic_drain_method(), rdy=lambda: True)

        # --- Layer 1: tlbi_inv CalleeIfcCL (Spec §1.9, ADR 0013) ---
        def _tlbi_inv_method():
            def method(tid=0, addr=0):
                s.pending_tlbi_inv = True
                s.pending_tlbi_inv_tid = tid
                s.pending_tlbi_inv_addr = addr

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

        # ADR 0041: the fence_complete CalleeIfcCL and the is_load_barred /
        # is_store_barred seqnum scans (ADR 0029) are DELETED.  Ordering is
        # anchored by SQ barrier placeholders: younger loads are held through
        # the Revision-6b youngest-older-store mechanism (the active
        # placeholder IS their youngest-older-store, regardless of address)
        # and released by the placeholder's disable event (FENCE: commit;
        # aq: execute).  Younger stores need no extra gating — SQ program
        # order + the commit boundary (canWB set by commit_stores) already
        # serialize them behind the placeholder's commit.

        # M2 (Spec §1.4): ldstq_count(tid) — combinational read of sub-block
        # state_* (per spec §1.4 "combinational reads of state_*").  Returns
        # total LSQ occupancy (LQ + SQ) for the Fetch SMT LSQCount policy.
        # Plain method (not CalleeIfcCL), like check_inst / has_stale.
        def _ldstq_count(tid):
            return (
                s.lq_core.state_lq_count[tid]
                + s.sq_store.state_store_count[tid]
            )

        s.ldstq_count = _ldstq_count

        # --- Layer 1: translate_result CalleeIfcCL (from DTLBProbe) ---
        # DTLB completion: set phys_addr on the LQ/SQ entry identified by tag.
        # LSQP-1: translate_result IS connected internally (dtlb_probe.translate_result
        # //= s.translate_result), but the CALLEE ports on dtlb_probe (dtlb_resp,
        # dcache_va_probe_resp) need parent-level CalleeIfcCLs that forward to them.
        def _translate_result_method():
            # DECISION 1: fault is a FaultInfo descriptor (legacy ints from
            # block tests normalized via as_fault_info).
            def method(tag, paddr, fault, l1_hit, l1_data):
                s.pending_translate_result = True
                s.pending_translate_result_tag = tag
                s.pending_translate_result_paddr = paddr
                s.pending_translate_result_fault = as_fault_info(fault)
                s.pending_translate_result_l1_hit = l1_hit
                s.pending_translate_result_processed = False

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
        # D-Cache → LQ load-data response.  P1 R30: CallerIfcCL pass-through
        # to lq_core.dcache_resp.
        s.dcache_load_resp = CallerIfcCL()
        s.dcache_load_resp //= s.lq_core.dcache_resp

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
                    if entry["valid"]:
                        s.store_complete(entry["tid"], resp.idx, resp.is_frag1)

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
            if s.pending_insert_load_dependents_setup:
                producer_sq_idx = (
                    s.pending_insert_load_dependents_producer_sq_idx
                )
                lq_idx = s.pending_insert_load_dependents_lq_idx
                # Direct-index SQ + in-flight check (delegated to SQStoreCL).
                # Returns True only if producer still in-flight (not
                # translated).  P2 (plan-set 2026-09-05): the recycle-guard
                # tag is the producer's sq_idx itself — the seqnum tag is
                # retired (equality on a live entry is recycle-safe per the
                # P1 argument, plus the child's valid-bit checks).
                should_set = s.parent_sq_set_dependent(producer_sq_idx, lq_idx)
                # Set pending_producers=1 on the LQ entry ONLY when the
                # producer is still in-flight (after LQCoreCL insert handler
                # reset it to 0 in this cycle).
                if should_set:
                    s.parent_lq_set_pending_producers(lq_idx, 1)
                s.pending_insert_load_dependents_setup = False
                s.pending_insert_load_dependents_lq_idx = 0
                s.pending_insert_load_dependents_producer_sq_idx = 0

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
            if s.pending_insert_load and not s.pending_insert_load_processed:
                tid = s.pending_insert_load_tid
                sq_head = tid * s.cfg_sq_per_thread + s.state_sq_alloc[tid]
                # Same-cycle ordering decision (also used for the sq_snap
                # adjustment below): a pending store for this thread is an
                # OLDER store ONLY when it was dispatched earlier in the same
                # batch.  A YOUNGER same-cycle store must be excluded — the
                # load reads memory / older stores; the younger store is
                # handled by violation detection when its PA is known.
                # Including a younger store stalls the load on a store that
                # depends on it (ld->addi->sd->ld cycle) → full-ROB deadlock.
                # NOTE (flagged, out of Design B scope): this decision itself
                # still uses the same-cycle seqnum compare (plan-set site C,
                # Ruling C re-keys it on pending_insert_*_alloc_no).
                # Design C: the within-bundle slot index decides the
                # same-cycle age; the seqnum verdict is kept as a shadow
                # checker (plan §13) that raises on mismatch.  The checker
                # only evaluates when a real same-cycle pair exists, so the
                # `checks` count is the non-vacuity number.
                _c_pair = (
                    s.pending_insert_store
                    and s.pending_insert_store_tid == tid
                    and not s.pending_insert_store_processed
                )
                _c_seq = _c_pair and (
                    s.pending_insert_store_seqnum
                    < s.pending_insert_load_seqnum
                )
                _c_slot = False
                if _c_pair:
                    _c_ss = s.pending_insert_store_dispatch_slot
                    _c_ls = s.pending_insert_load_dispatch_slot
                    if _c_ss < 0 or _c_ls < 0:
                        raise RuntimeError(
                            "Design C: same-cycle load/store pair without a "
                            f"dispatch_slot (store={_c_ss} load={_c_ls}) — a "
                            "missing slot is a hard error (plan Ruling C)"
                        )
                    _c_slot = _c_ss < _c_ls
                    _C["checks"] += 1
                    if _c_seq:
                        _C["seq_older"] += 1
                    if _c_slot:
                        _C["slot_older"] += 1
                    # UNCONDITIONAL checker (not env-dependent): the dispatch
                    # slot decides the same-cycle age, and the seqnum verdict
                    # must agree.  Only the trace print below is env-gated.
                    if _c_slot != _c_seq:
                        _C["mismatch"] += 1
                        raise RuntimeError(
                            "Design C checker: dispatch_slot order disagrees "
                            "with seqnum order ("
                            f"slot {_c_ss}<{_c_ls} = {_c_slot}, seq "
                            f"{s.pending_insert_store_seqnum}<"
                            f"{s.pending_insert_load_seqnum} = {_c_seq})"
                        )
                    if os.environ.get("LSQ_SLOT_CHECK"):
                        print(
                            f"[DESC] store_slot={_c_ss}"
                            f" load_slot={_c_ls}"
                            f" slot_older={int(_c_slot)}"
                            f" seq_older={int(_c_seq)}"
                            f" checks={_C['checks']}"
                            f" so={_C['seq_older']}"
                            f" lo={_C['slot_older']}"
                            f" mism={_C['mismatch']}",
                            file=sys.stderr,
                            flush=True,
                        )
                _same_cycle_older = _c_pair and _c_slot
                if _same_cycle_older:
                    sq_head += 1
                # Design B (2026-09-26, plan §13.1/§14): SQ ALLOCATION
                # SNAPSHOT for this load = the SQ's MONOTONE per-thread
                # allocation counter at the load's dispatch point — i.e. the
                # index that the next store allocated after this point will
                # receive.  This is the functional age key of the store->load
                # violation scan ("this load is younger than the scanning
                # store" ⟺ load.sq_snap > store.sq_alloc).
                #
                # The same-cycle older pending store has NOT been committed to
                # the SQ counter yet (its insert commits in the SQ's up_clear
                # after this cycle), so add 1 exactly as `sq_head` does above;
                # that store's own sq_alloc is then snap-1, classifying it as
                # older.  A same-cycle YOUNGER store gets sq_alloc == snap and
                # is correctly classified as not-older.  This retires the
                # Revision-6b youngest_older_store_sq_idx walk entirely: the
                # commit hold is now DERIVED in the LQ pop gate from
                # SQStoreCL's per-thread sq_oldest_unscanned (which applies
                # the same ADR 0041 placeholder-transparency rule, there at
                # the SQ side).
                s.pending_insert_load_sq_snap = s.sq_store.state_sq_alloc_count[
                    tid
                ] + (1 if _same_cycle_older else 0)
                # C2 + ADR 0024 D5 REVERSAL: snapshot the StoreSet predicted
                # producer's liveness (valid && not translated) at dispatch —
                # at dispatch the producer is guaranteed alive (LFST valid ⟺
                # not translated), and one cycle later (Cycle N) the slot is
                # still alive (translation doesn't free it).  P2 (plan-set
                # 2026-09-05): the producer's seqnum is no longer the
                # recycle-guard tag (the tag IS the sq_idx now, checked by
                # the child at Cycle N+1); the seqnum is still snapshotted as
                # a DIAGNOSTIC payload persisted on the LQ entry via the
                # insert ifc (predicted_producer_seq — no functional readers).
                producer_sq_idx = s.pending_insert_load_producer_sq_idx
                producer_seqnum = 0
                producer_alive = False
                if producer_sq_idx != 0:
                    producer_entry = s.sq_store.state_sq[producer_sq_idx]
                    if (
                        producer_entry["valid"]
                        and not producer_entry["eff_addr_valid"]
                    ):
                        producer_alive = True
                        producer_seqnum = producer_entry["seqnum"]
                s.parent_lq_insert(
                    s.pending_insert_load_lq_idx,
                    s.pending_insert_load_seqnum,
                    rob_idx=s.pending_insert_load_rob_idx,  # P1
                    alloc_no=s.pending_insert_load_alloc_no,  # P7
                    sre_id=s.pending_insert_load_sre_id,  # SRE-cancel (B)
                    tid=tid,
                    pc=s.pending_insert_load_pc,
                    strictly_ordered=s.pending_insert_load_strictly_ordered,
                    sq_head=sq_head,
                    is_atomic=s.pending_insert_load_is_atomic,  # H4: ADR 0024 D3
                    is_acquire=s.pending_insert_load_is_acquire,  # rv64ua
                    sq_idx=s.pending_insert_load_sq_idx,  # rv64ua
                    # P1 class D: decode fields passed through the insert ifc
                    # (the child's insert handler sets them — the parent no
                    # longer writes state_lq directly).
                    size=s.pending_insert_load_mem_size,  # N2: ADR 0024 D6
                    is_signed=s.pending_insert_load_is_signed,
                    is_lr=s.pending_insert_load_is_lr,  # N2: ADR 0024 D6
                    is_data_prefetch=(
                        s.pending_insert_load_is_data_prefetch  # GAP-R3-2
                    ),
                    # ADR 0041: is_fence_load kwarg removed (no LQ fence entry).
                    dest_phys_reg=s.pending_insert_load_dest_phys_reg,  # Bug 5
                    predicted_producer_sq_idx=producer_sq_idx,  # ADR 0024 D5
                    predicted_producer_seq=producer_seqnum,  # ADR 0024 D5
                    force_virt=s.pending_insert_load_force_virt,  # Hypervisor
                    sq_snap=s.pending_insert_load_sq_snap,  # Design B
                )
                # C3: Buffer dependents setup for Cycle N+1 (two-phase
                # pattern).  LQCoreCL's insert handler resets
                # pending_producers=0 for entry reuse safety; the parent
                # calls set_dependent (in-flight check) + conditionally sets
                # pending_producers=1 in Cycle N+1 AFTER the reset (guaranteed
                # by U(lq_core.up_process) < U(up_process) constraint).
                # P2 (plan-set 2026-09-05): the setup is tagged with the
                # producer's sq_idx only — liveness was probed at Cycle N
                # (producer_alive) and is re-checked by the child at N+1.
                if producer_sq_idx != 0 and producer_alive:
                    s.pending_insert_load_dependents_setup = True
                    s.pending_insert_load_dependents_lq_idx = (
                        s.pending_insert_load_lq_idx
                    )
                    s.pending_insert_load_dependents_producer_sq_idx = (
                        producer_sq_idx
                    )
                s.pending_insert_load_processed = True

            # ADR 0024 Decision 1: Process insert_store — forward to SQStoreCL.insert
            # (dispatch-time allocation).  sq_idx was computed combinationally
            # in the CalleeIfcCL method.
            if s.pending_insert_store and not s.pending_insert_store_processed:
                tid = s.pending_insert_store_tid
                sq_head = tid * s.cfg_sq_per_thread + s.state_sq_alloc[tid]
                s.parent_sq_insert(
                    s.pending_insert_store_sq_idx,
                    s.pending_insert_store_seqnum,
                    rob_idx=s.pending_insert_store_rob_idx,  # P1
                    alloc_no=s.pending_insert_store_alloc_no,  # P7
                    tid=tid,
                    pc=s.pending_insert_store_pc,
                    is_atomic=s.pending_insert_store_is_atomic,
                    sq_head=sq_head,
                    non_spec=s.pending_insert_store_non_spec,  # C4 / D2
                    ssid=s.pending_insert_store_ssid,  # ADR 0024 D5 (N1)
                    size=s.pending_insert_store_mem_size,  # N2: ADR 0024 D6
                    is_sc=s.pending_insert_store_is_sc,  # N2: ADR 0024 D6
                    is_release=s.pending_insert_store_is_release,  # rv64ua
                    amo_op=s.pending_insert_store_amo_op,  # rv64ua
                    dest_phys_reg=s.pending_insert_store_dest_phys_reg,  # rv64ua SC
                    cache_maintenance=s.pending_insert_store_cache_maintenance,  # ADR 0018
                    cbo_type=s.pending_insert_store_cbo_type,  # ADR 0018
                    # P1 class E: decode fields passed through the insert ifc
                    # (the child's insert handler sets them — the parent no
                    # longer writes state_sq directly; the redundant
                    # dest_phys_reg/amo_op/size/is_sc/is_release direct writes
                    # are deleted since the child already handles them).
                    is_fence_store=s.pending_insert_store_is_fence_store,  # ADR 0029
                    barrier=s.pending_insert_store_is_barrier,  # ADR 0041
                    predicted_producer_seq=(
                        s.pending_insert_store_producer_seq  # C2 / ADR 0024 D5
                    ),
                    predicted_producer_sq_idx=(
                        s.pending_insert_store_producer_sq_idx  # ADR 0024 D5
                    ),
                    force_virt=s.pending_insert_store_force_virt,  # Hypervisor
                )
                # ADR 0024 D5 REVERSAL (Part 2): fire populate_lfst at dispatch.
                # The SQ entry is now allocated (sq_store.insert above) with
                # sq_idx + seqnum.  populate_lfst buffers to
                # StoreSetCL.pending_populate_*, committed by StoreSetCL.up_commit
                # @update_ff next cycle (LFST[ssid] = sq_idx, storeList[sq_idx]
                # = ssid — P5: the seqnum payload is retired).  Skip when
                # ssid == 0 (no SSIT entry for this PC → no prediction
                # possible).  This is the missing dispatch-time populate that
                # replaces the removed up_once_store_executed → issue_store
                # firing at fsm='executed'.
                # ADR 0041: barrier PLACEHOLDERS (is_fence_store) never
                # populate LFST — they never translate, so a dependent tagged
                # with the placeholder's sq_idx would dangle forever.
                if (
                    s.pending_insert_store_ssid != 0
                    and not s.pending_insert_store_is_fence_store
                ):
                    s.parent_ss_populate_lfst(
                        s.pending_insert_store_ssid,
                        s.pending_insert_store_sq_idx,
                    )
                s.pending_insert_store_processed = True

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
                if slot is None or slot["processed"]:
                    continue
                lq_idx = slot["lq_idx"]
                load_seqnum = s.lq_core.state_lq[lq_idx]["seqnum"]
                # C6: Squashed-bypass path (Spec §3.11) — skip ALL memory
                # access (DTLB, CAM, D-Cache, AMO RMW, LR/SC), short-circuit
                # to execute_resp.  The entry may already be invalidated by
                # the squash walk (up_clear @update_ff runs before up_process
                # @update_once), but seqnum remains readable.
                # ADR 0028: fu_or_lsq_done_idx removed (IQ entry freed at issue).
                # ADR 0025: ro_inst_executed removed (completion arrival IS executed).
                if slot["squashed"]:
                    # Bug 5: fire LSQExecuteRespBundle with squashed=True.
                    # dest_phys_reg still needed so WriteBack can wake dependents.
                    # is_async=False: no D-Cache access (squash short-circuit).
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_load(
                            load_seqnum,
                            slot["tid"],
                            0,
                            0,
                            s.lq_core.state_lq[lq_idx]["dest_phys_reg"],
                            squashed=True,
                            is_async=False,
                            rob_idx=s.lq_core.state_lq[lq_idx]["rob_idx"],
                        )
                    )
                    # ADR 0033 §9 Q13: squashed LDA fast path — fire
                    # fu_real_complete IMMEDIATELY at execute_load cycle
                    # (same cycle as squashed-bypass lsq_execute_resp), NOT
                    # at op_lat or D-Cache response.  The IQ entry must be
                    # deallocated + dependents woken in this cycle so the
                    # squashed load does not occupy IQ capacity.  LSQ owns
                    # this fire (FUPool skips LDA in its Q12 fast path).
                    s.fu_real_complete(slot["cluster_id"], slot["iq_local_id"])
                    # A1+B1 fix: use force_complete via the CallerIfcCL port
                    # instead of direct state write. parent.up_process runs
                    # BEFORE lq.up_process (M(insert) < U(up_process)), so a
                    # direct write to state_lq[idx]["completed"]=True would be
                    # overwritten by insert's completed=False reset.
                    s.parent_lq_force_complete(lq_idx)
                    slot["processed"] = True
                elif slot.get(
                    "predicated"
                ):  # GAP-R3-1: predicated-false fast path
                    # Skip DTLB/CAM/D-Cache; same short-circuit as squashed-bypass.
                    # Result=0 per spec §3.3 "execute_resp with zero result".
                    # Bug 5: fire LSQExecuteRespBundle (not 3 positional args).
                    # squashed=False: predicated-false still writes 0 to dest reg.
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_load(
                            load_seqnum,
                            slot["tid"],
                            0,
                            0,
                            s.lq_core.state_lq[lq_idx]["dest_phys_reg"],
                            is_async=False,
                            rob_idx=s.lq_core.state_lq[lq_idx]["rob_idx"],
                        )
                    )
                    # A1+B1 fix: use force_complete (same reason as squashed path)
                    s.parent_lq_force_complete(lq_idx)
                    slot["processed"] = True
                else:
                    tid = slot["tid"]
                    vaddr = slot["vaddr"]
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
                    if not entry["valid"]:
                        if entry["seqnum"] == slot["seqnum"]:
                            s.fu_real_complete(
                                slot["cluster_id"], slot["iq_local_id"]
                            )
                        slot["processed"] = True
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
                    _aq_sq_idx = entry.get("sq_idx", -1)
                    if entry.get("is_acquire", False) and _aq_sq_idx >= 0:
                        s.parent_sq_disable_barrier(_aq_sq_idx)
                    size = entry[
                        "size"
                    ]  # N2: read insert-time value for split detection
                    # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag from
                    # the LQ entry — the TB two-stage walker keys on it.
                    force_virt = entry.get("force_virt", False)

                    # ADR 0005: split detection — page boundary is 4KB (0x1000)
                    page_offset = vaddr & 0xFFF
                    is_split = (page_offset + size) > 0x1000
                    split_dict = None
                    if is_split:
                        frag0_size = 0x1000 - page_offset
                        frag1_size = size - frag0_size
                        frag1_vaddr = (vaddr & ~0xFFF) + 0x1000
                        split_dict = {
                            "frag0_valid": False,
                            "frag1_valid": False,
                            "frag0_fault": 0,
                            "frag1_fault": 0,
                            "frag0_paddr": 0,
                            "frag1_paddr": 0,
                            "frag0_size": frag0_size,
                            "frag1_size": frag1_size,
                            "frag0_vaddr": vaddr,
                            "frag1_vaddr": frag1_vaddr,
                        }
                        # Issue two DTLB translate_reqs (ADR 0005, ADR 0022):
                        # frag0 uses tag=lq_idx (is_sq=0, is_frag1=0);
                        # frag1 uses tag=(1<<N)|lq_idx (is_sq=0, is_frag1=1).
                        # FORCE_VIRT (5th arg) is passed only for hlv/hsv so
                        # the block-test mocks (4-arg capture) keep working.
                        if force_virt:
                            s.parent_translate_req(tag, vaddr, tid, True, True)
                            frag1_tag = (1 << s.cfg_tag_n) | tag
                            s.parent_translate_req(
                                frag1_tag, frag1_vaddr, tid, True, True
                            )
                        else:
                            s.parent_translate_req(tag, vaddr, tid, True)
                            frag1_tag = (1 << s.cfg_tag_n) | tag
                            s.parent_translate_req(
                                frag1_tag, frag1_vaddr, tid, True
                            )
                    else:
                        # Single DTLB translate_req (split field cleared via
                        # set_execute_fields split=None).
                        if force_virt:
                            s.parent_translate_req(tag, vaddr, tid, True, True)
                        else:
                            s.parent_translate_req(tag, vaddr, tid, True)
                    # P1 class F/G: vaddr + mem-IQ identity + split routed
                    # through the child's set_execute_fields (buffered,
                    # applied in the child's up_process to next_lq_A).
                    s.parent_lq_set_execute_fields(
                        lq_idx,
                        vaddr,
                        slot["cluster_id"],
                        slot["iq_local_id"],
                        split_dict,
                    )
                    # ADR 0024 D1: NO alloc increment — insert_load already did it
                    slot["processed"] = True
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
                            slot["cluster_id"],
                            slot["iq_local_id"],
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
            # H2 (Spec §1.2): iterate all per-port store slots — same loop
            # pattern as execute_load above.  Up to StorePorts stores may be
            # issued per cycle.
            for p in range(s.cfg_store_ports):
                slot = s.pending_exec_store_slots[p]
                if slot is None or slot["processed"]:
                    continue
                sq_idx = slot["sq_idx"]
                store_seqnum = s.sq_store.state_sq[sq_idx]["seqnum"]
                # C6: Squashed-bypass path (Spec §3.11) — skip ALL memory
                # access, short-circuit to execute_resp.
                # ADR 0028: fu_or_lsq_done_idx removed (IQ entry freed at issue).
                # ADR 0025: ro_inst_executed removed (completion arrival IS executed).
                if slot["squashed"]:
                    # Bug 5: fire LSQExecuteRespBundle (not 3 positional args).
                    # Stores have dest_count=0 (no PhysRegFile write).
                    # create_store_bypass sets squashed=True, dest_count=0.
                    s.lsq_execute_resp(
                        LSQExecuteRespBundle.create_store_bypass(
                            store_seqnum,
                            slot["tid"],
                            squashed=True,
                            rob_idx=s.sq_store.state_sq[sq_idx]["rob_idx"],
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
                    # discriminator is sq_entry["is_sc"] (insert-time, survives the bypass;
                    # the bypass skips the ADDR processing that would write the SQ entry's
                    # cluster_id/iq_local_id, which stay 0) AND store_uop=="ADDR" (the SC's
                    # paired STD slot has no cluster/iq identity and already deallocated at
                    # issue). Slot values are the identity source.
                    if (
                        s.sq_store.state_sq[sq_idx]["is_sc"]
                        and slot.get("store_uop") == "ADDR"
                    ):
                        s.fu_real_complete(
                            slot["cluster_id"], slot["iq_local_id"]
                        )
                    slot["processed"] = True
                else:
                    tid = slot["tid"]
                    vaddr = slot["vaddr"]
                    tag = sq_idx  # for SQ DTLB tag computation
                    store_uop = slot.get(
                        "store_uop"
                    )  # ADR 0027: "ADDR" or "DATA"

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
                    if not sq_entry["valid"]:
                        if (
                            sq_entry.get("is_sc")
                            and slot.get("store_uop") == "ADDR"
                            and slot.get("cluster_id", 0) != 0
                        ):
                            s.fu_real_complete(
                                slot["cluster_id"], slot["iq_local_id"]
                            )
                        slot["processed"] = True
                        continue  # skip DTLB for the squashed store
                    # ADR 0028: inst_list_idx removed (fu_or_lsq_done_idx eliminated).
                    # ADR 0027: STA sets vaddr + triggers DTLB; STD sets data.
                    # The legacy None (unified) branch is REMOVED.
                    # P1 class I: the ADDR/DATA execute-time fields are routed
                    # through the child's set_execute_fields / set_store_data
                    # (buffered, applied in the child's up_process_insert).
                    if store_uop == "ADDR":
                        size = sq_entry["size"]
                        # Hypervisor (plan-set 2026-08-13): FORCE_VIRT flag
                        # from the SQ entry — the TB two-stage walker keys on
                        # it for hsv.
                        force_virt = sq_entry.get("force_virt", False)
                        # ADR 0027: DTLB only for STA (store_uop == "ADDR")
                        page_offset = vaddr & 0xFFF
                        is_split = (page_offset + size) > 0x1000
                        split_dict = None
                        if is_split:
                            frag0_size = 0x1000 - page_offset
                            frag1_size = size - frag0_size
                            frag1_vaddr = (vaddr & ~0xFFF) + 0x1000
                            split_dict = {
                                "frag0_valid": False,
                                "frag1_valid": False,
                                "frag0_fault": 0,
                                "frag1_fault": 0,
                                "frag0_paddr": 0,
                                "frag1_paddr": 0,
                                "frag0_size": frag0_size,
                                "frag1_size": frag1_size,
                                "frag0_vaddr": vaddr,
                                "frag1_vaddr": frag1_vaddr,
                                "frag0_done": False,
                                "frag1_done": False,
                            }
                            sq_tag = (1 << (s.cfg_tag_n + 1)) | tag
                            if force_virt:
                                s.parent_translate_req(
                                    sq_tag, vaddr, tid, False, True
                                )
                            else:
                                s.parent_translate_req(
                                    sq_tag, vaddr, tid, False
                                )
                            frag1_tag = sq_tag | (1 << s.cfg_tag_n)
                            if force_virt:
                                s.parent_translate_req(
                                    frag1_tag, frag1_vaddr, tid, False, True
                                )
                            else:
                                s.parent_translate_req(
                                    frag1_tag, frag1_vaddr, tid, False
                                )
                        else:
                            sq_tag = (1 << (s.cfg_tag_n + 1)) | tag
                            if force_virt:
                                s.parent_translate_req(
                                    sq_tag, vaddr, tid, False, True
                                )
                            else:
                                s.parent_translate_req(
                                    sq_tag, vaddr, tid, False
                                )
                        s.parent_sq_set_execute_fields(
                            sq_idx,
                            vaddr,
                            slot["cluster_id"],
                            slot["iq_local_id"],
                            split_dict,
                        )
                    if store_uop == "DATA":
                        s.parent_sq_set_store_data(sq_idx, slot["data"])
                    slot["processed"] = True

            # ADR 0021 C6: store commit is handled by the commit_stores
            # CalleeIfcCL (direct-forward to sq_store.commit_stores) — no
            # pending state, no up_process handling needed.  The two-stage
            # pipeline (canWB → up_once_writeback_stores) runs autonomously
            # in SQStoreCL.

            # Process translate_result: set phys_addr on LQ and/or SQ entry
            # ADR 0005: handle split fragment translations separately.
            # ADR 0022: bit-field tag decode [is_sq:1][is_frag1:1][idx:N].
            if (
                s.pending_translate_result
                and not s.pending_translate_result_processed
            ):
                tag = s.pending_translate_result_tag
                paddr = s.pending_translate_result_paddr
                fault = s.pending_translate_result_fault
                # ADR 0033 §12 Q15: L1 hit/miss from DTLBProbeCL's VA probe.
                l1_hit = s.pending_translate_result_l1_hit
                N = s.cfg_tag_n
                idx_mask = (1 << N) - 1
                actual_idx = tag & idx_mask
                is_frag1 = (tag >> N) & 1
                is_sq = (tag >> (N + 1)) & 1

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
                        _fi = (
                            fault_val
                            if isinstance(fault_val, FaultInfo)
                            else _make_fault_info_from_code(fault_val)
                        )
                        s.lsq_execute_resp(
                            LSQExecuteRespBundle.create_load(
                                entry["seqnum"],
                                entry["tid"],
                                0,
                                _fi.fault_code,
                                entry["dest_phys_reg"],
                                is_async=False,
                                fault_info=_fi,
                                rob_idx=entry["rob_idx"],
                            )
                        )
                        # ADR 0033 §9: Translation fault LDA completion — fire
                        # fu_real_complete.
                        s.fu_real_complete(
                            entry["cluster_id"], entry["iq_local_id"]
                        )
                        # ADR 0033 §10 Primary path: fire sb_setReg at N (same
                        # cycle as fu_real_complete).  A fault completion is
                        # non-squashed — the dest gets the fault result for
                        # dependent wakeup (WriteBack routes fault to ROB).
                        s.sb_setReg(entry["dest_phys_reg"])
                    elif outcome == "ok":
                        # ADR 0033 §12 Q15/Q2: L2 speculation push + fu_nack
                        # fire ONLY on the non-split success path (the split
                        # completion path never speculates L2).  L1 hit cancels
                        # L2 speculation; L1 miss fires fu_nack to undo the
                        # speculative L1 fu_early_complete.
                        if (
                            entry["split"] is None
                            and entry["valid"]
                            and not l1_hit
                        ):
                            if s.lq_core.cfg_l2_shift_depth > 0:
                                # P1 class L: L2 push routed through the
                                # child's push_l2_spec (buffered, applied in
                                # the child's up_clear @update_ff) — ACCEPT
                                # +1 cycle (grill decision 2026-08-11).
                                s.parent_lq_push_l2_spec(
                                    entry["cluster_id"],
                                    entry["iq_local_id"],
                                    entry["seqnum"],
                                )
                            s.fu_nack(
                                entry["cluster_id"], entry["iq_local_id"]
                            )
                s.pending_translate_result_processed = True

            # Fire squash_complete pulse (Spec §3.8)
            if s.pending_squash_complete:
                if s.squash_complete.rdy.method is not None:
                    s.squash_complete(s.pending_squash_tid)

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
                if hasattr(s.sq_store, "tlbi_inv"):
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
                    if lq_entry["valid"] and (
                        lq_entry.get("alloc_no", -1) > squash_pos
                    ):
                        # Q13 narrowed (round 4): fire only for IN-FLIGHT
                        # loads (lda_issued) that have NOT completed.
                        # G1a: read `completed` from the LIVE buffer
                        # (next_lq_A) — after lq_core.up_process this
                        # reflects a same-tick D-Cache completion, so the
                        # walk yields to the real completion (single fire).
                        _live_completed = s.lq_core.next_lq_A[idx].get(
                            "completed", False
                        )
                        if (
                            lq_entry.get("lda_issued", False)
                            and not _live_completed
                        ):
                            s.fu_real_complete(
                                lq_entry["cluster_id"], lq_entry["iq_local_id"]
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
                        sq_entry["valid"]
                        and sq_entry.get("alloc_no", -1) > squash_pos
                        and not sq_entry["canWB"]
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
                            sq_entry.get("is_sc")
                            and sq_entry.get("cluster_id", 0) != 0
                            and not sq_entry.get("wb_done", False)
                        ):
                            s.fu_real_complete(
                                sq_entry["cluster_id"], sq_entry["iq_local_id"]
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
                s.pending_squash_complete = True  # 1-cycle pulse
                s.pending_squash = False

        s.up_squash_walk = up_squash_walk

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
            M(s.ic_drain) < U(up_process),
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
            # pending_set_phys_addr* → LQCoreCL.up_process reads them) is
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
            # PendingVarCheckPass: M<M ordering between execute_store_addr
            # and execute_store_data. Both write to per-port
            # pending_exec_store_slots (searching for the first None slot
            # and filling it). Both rdys read the same list (any None check).
            # Without M<M, both rdys could see the same free slots and both
            # methods could target the same slot, causing a collision
            # (second write overwrites first). M(STA)<M(STD) serializes them:
            # STA fills a slot first, then STD's rdy sees one fewer free slot
            # and fills a different slot. One direction suffices — the reverse
            # is automatically resolved by the total order this creates.
            M(s.execute_store_addr) < M(s.execute_store_data),
            M(s.execute_store_addr.rdy) < M(s.execute_store_data),
        )

        # --- Layer 5: @update_ff ---
        # R32/R_FV08: construct-local fresh-object FaultInfo factory — the
        # fault descriptor is stored by reference downstream (LQ/SQ entry
        # "fault" fields, execute-resp bundles), so a shared pre-allocated
        # struct would alias across cycles; fresh per call (same idiom as
        # read_operand_base_cl._make_direct_fault_info).
        def _make_fault_info():
            return FaultInfo()

        # R32: construct-local factory for the legacy int-fault → FaultInfo
        # normalization at the execute-resp boundary (fresh object; the
        # bundle stores the reference).
        def _make_fault_info_from_code(fault_val):
            return FaultInfo(
                fault_valid=(fault_val != 0),
                fault_code=fault_val or 0,
            )

        @update_ff
        def up_clear():
            if s.reset:
                # H2 (Spec §1.2): reset per-port execute pending slot arrays.
                s.pending_exec_load_slots = [None] * s.cfg_load_ports
                s.pending_exec_store_slots = [None] * s.cfg_store_ports
                # C3: reset TLBI pending state
                s.pending_tlbi_inv = False
                s.pending_tlbi_inv_tid = 0
                s.pending_tlbi_inv_addr = 0
                s.pending_tlbi_sync = [False] * s.cfg_max_threads  # G7
                # ADR 0024 D1: reset insert_load/insert_store pending state
                s.pending_insert_load = False
                # R17: reset translate_result_l1_hit to match construct init.
                s.pending_translate_result_l1_hit = False
                s.pending_insert_load_seqnum = 0
                s.pending_insert_load_rob_idx = 0  # R17 (P1: missing reset)
                s.pending_insert_load_alloc_no = 0  # R17 (P7)
                s.pending_insert_load_dispatch_slot = -1
                s.pending_insert_load_sre_id = -1  # R17 (SRE-cancel B)
                s.pending_insert_load_tid = 0
                s.pending_insert_load_pc = 0
                s.pending_insert_load_strictly_ordered = False
                s.pending_insert_load_lq_idx = 0
                s.pending_insert_load_processed = False
                s.pending_insert_load_is_atomic = False  # H4: ADR 0024 D3
                s.pending_insert_load_mem_size = 0  # N2: ADR 0024 D6
                s.pending_insert_load_is_lr = False  # N2: ADR 0024 D6
                s.pending_insert_load_is_acquire = False  # rv64ua
                s.pending_insert_load_sq_idx = -1  # rv64ua
                s.pending_insert_load_is_signed = False
                s.pending_insert_load_is_data_prefetch = False  # GAP-R3-2
                # ADR 0041: pending_insert_load_is_fence_load reset removed.
                # R17: reset force_virt (Hypervisor hlv/hsv flag) — construct
                # init False, never reset before this fix.
                s.pending_insert_load_force_virt = False
                # R17: missing reset for dest_phys_reg (Bug 5).
                s.pending_insert_load_dest_phys_reg = 0
                s.pending_insert_load_producer_seq = 0  # C2
                # R17 (P1): reset the StoreSet predicted producer sq_idx
                # fields (siblings *_producer_seq / *_lq_idx reset above).
                s.pending_insert_load_producer_sq_idx = 0
                s.pending_insert_load_dependents_producer_sq_idx = 0
                # Design B: reset the SQ allocation snapshot pending value.
                s.pending_insert_load_sq_snap = 0
                # C3: reset two-phase dependents setup pending state
                s.pending_insert_load_dependents_setup = False
                s.pending_insert_load_dependents_lq_idx = 0
                s.pending_insert_store = False
                s.pending_insert_store_seqnum = 0
                s.pending_insert_store_rob_idx = 0  # R17 (P1: missing reset)
                s.pending_insert_store_alloc_no = 0  # R17 (P7)
                s.pending_insert_store_dispatch_slot = -1
                s.pending_insert_store_tid = 0
                s.pending_insert_store_pc = 0
                s.pending_insert_store_is_atomic = False
                s.pending_insert_store_sq_idx = 0
                s.pending_insert_store_processed = False
                s.pending_insert_store_mem_size = 0  # N2: ADR 0024 D6
                s.pending_insert_store_is_sc = False  # N2: ADR 0024 D6
                s.pending_insert_store_is_release = False  # rv64ua
                s.pending_insert_store_dest_phys_reg = 0  # rv64ua SC
                # cl_check: allow=R33 -- reset of the shared string protocol token
                # (see the declaration waiver above; Enum = 4-file protocol change).
                s.pending_insert_store_amo_op = ""  # rv64ua
                s.pending_insert_store_is_fence_store = False  # ADR 0029
                s.pending_insert_store_is_barrier = False  # ADR 0041
                # R17: reset store force_virt (Hypervisor hsv flag) — construct
                # init False, never reset before this fix.
                s.pending_insert_store_force_virt = False
                s.pending_insert_store_producer_seq = 0  # C2
                # R17 (P1): reset the store predicted producer sq_idx field.
                s.pending_insert_store_producer_sq_idx = 0
                s.pending_insert_store_ssid = 0  # ADR 0024 D5 (N1)
                s.pending_insert_store_cache_maintenance = False  # ADR 0018
                s.pending_insert_store_cbo_type = 0  # ADR 0018
                s.state_lq_alloc = [0] * s.cfg_max_threads
                s.state_sq_alloc = [0] * s.cfg_max_threads
                s.pending_lq_alloc_next = 0
                s.pending_sq_alloc_next = 0
                s.pending_translate_result = False
                s.pending_translate_result_tag = 0
                s.pending_translate_result_paddr = 0
                s.pending_translate_result_fault = _make_fault_info()
                s.pending_translate_result_processed = False
                s.pending_squash = False
                s.pending_squash_num = 0
                s.pending_squash_tid = 0
                # C2: reset StoreSet squash pending state
                s.pending_store_set_squash = False
                s.pending_squash_complete = False
                s.state_draining = False
                s.pending_drain = False
                s.pending_drain_tid = 0
                s.state_drain_done = True
                s.state_free_lq_entries = [
                    s.cfg_lq_per_thread
                ] * s.cfg_max_threads
                s.state_free_sq_entries = [
                    s.cfg_sq_per_thread
                ] * s.cfg_max_threads
                s.state_has_stores_to_wb = False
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
                s.pending_insert_store_non_spec = False
                # ADR 0041: reset the barrier insert pending flag.
                s.pending_insert_store_is_barrier = False
            else:
                # H2 (Spec §1.2): clear processed per-port execute slots so
                # they are free for the next call.  ADR 0024 D1: execute_load/
                # execute_store no longer allocate (insert_load/insert_store
                # handle allocation) — only slot cleanup is needed here.
                # Barred (non-processed) slots are left untouched so the load
                # retries on the next cycle's up_process.
                for p in range(s.cfg_load_ports):
                    slot = s.pending_exec_load_slots[p]
                    if slot is not None and slot["processed"]:
                        s.pending_exec_load_slots[p] = None
                for p in range(s.cfg_store_ports):
                    slot = s.pending_exec_store_slots[p]
                    if slot is not None and slot["processed"]:
                        s.pending_exec_store_slots[p] = None
                # ADR 0024 D1: commit insert_load/insert_store alloc increments
                if s.pending_insert_load_processed:
                    tid = s.pending_insert_load_tid
                    s.state_lq_alloc[tid] = (
                        s.state_lq_alloc[tid] + 1
                    ) % s.cfg_lq_per_thread
                    s.pending_insert_load = False
                    s.pending_insert_load_processed = False
                if s.pending_insert_store_processed:
                    tid = s.pending_insert_store_tid
                    s.state_sq_alloc[tid] = (
                        s.state_sq_alloc[tid] + 1
                    ) % s.cfg_sq_per_thread
                    s.pending_insert_store = False
                    s.pending_insert_store_processed = False
                if s.pending_translate_result_processed:
                    s.pending_translate_result = False
                    s.pending_translate_result_processed = False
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
                s.pending_squash_complete = False
                s.pending_update_next_cycle = False
                # R15: commit pending_next_sq_head_last → state_sq_head_last
                for tid_idx in range(s.cfg_max_threads):
                    if s.pending_next_sq_head_last[tid_idx] is not None:
                        s.state_sq_head_last[tid_idx] = (
                            s.pending_next_sq_head_last[tid_idx]
                        )
                        s.pending_next_sq_head_last[tid_idx] = None
                # Drain handling (Spec §1.3)
                if s.pending_drain:
                    s.state_draining = True
                    s.pending_drain = False
                # Status signal computation (Spec §1.4) — per-thread arrays
                # Aggregate drain_done: True if all threads drained
                all_drained = True
                for tid_idx in range(s.cfg_max_threads):
                    lq_count = s.lq_core.state_lq_count[tid_idx]
                    sq_count = s.sq_store.state_store_count[tid_idx]
                    s.state_free_lq_entries[tid_idx] = (
                        s.cfg_lq_per_thread - lq_count
                    )
                    s.state_free_sq_entries[tid_idx] = (
                        s.cfg_sq_per_thread - sq_count
                    )
                    if lq_count > 0 or sq_count > 0:
                        all_drained = False
                s.state_drain_done = all_drained
                # Aggregate has_stores_to_wb: True if any thread has stores
                # pending D-cache writeback (committed stores with canWB=True).
                # Spec: LSQ_Block_Spec.md §1.4 — has_stores_to_wb[tid] =
                # state_storesToWB[tid] > 0.
                #
                # BUGFIX: previously used state_store_count (all valid SQ
                # entries, including uncommitted/unexecuted younger stores),
                # which deadlocked non-speculative CSR instructions at the ROB
                # head — younger stores in the SQ blocked the CSR's
                # nonSpecInstReady release, but the CSR had to commit before
                # those stores could execute (cycle). Use state_storesToWB
                # (committed stores pending writeback) per the spec.
                any_stores = False
                for tid_idx in range(s.cfg_max_threads):
                    if (
                        s.sq_store.state_storesToWB[tid_idx] > 0
                        or s.sq_store.state_storeInFlight[tid_idx]
                        or (
                            s.sq_store.pending_store_complete
                            and s.sq_store.pending_store_complete_tid
                            == tid_idx
                        )
                        or (
                            s.sq_store.pending_commit_stores
                            and s.sq_store.pending_commit_stores_tid == tid_idx
                        )
                    ):
                        any_stores = True
                        break
                s.state_has_stores_to_wb = any_stores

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
        #   bc_free_lq_entries[tid]       - from state_free_lq_entries
        #   bc_free_sq_entries[tid]       - from state_free_sq_entries
        #   bc_iew_has_stores_to_wb[tid]  - from state_has_stores_to_wb
        # state_* fields are updated in up_clear @update_ff. Reading them
        # in @update_once (runs BEFORE @update_ff in same cycle) gives
        # last cycle's committed values - correct for a backward bus.
        # -------------------------------------------------------------------
        s.bc_contribution = CallerIfcCL(Type=BackwardCtrlBus)

        # R32: local helper wrapping external @dataclass constructor.
        # cl_check: const_func
        def _make_backward_bus():
            return BackwardCtrlBus()

        @update_once
        def up_bc_contribute():
            bus = _make_backward_bus()
            # Build lists of cfg_max_threads size (BackwardCtrlBus defaults
            # to P.MaxThreads which may be smaller than cfg_max_threads).
            bus.bc_free_lq_entries = list(s.state_free_lq_entries)
            bus.bc_free_sq_entries = list(s.state_free_sq_entries)
            bus.bc_iew_has_stores_to_wb = [
                s.state_has_stores_to_wb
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
        )

    def line_trace(s):
        return "LSQParentCL"
