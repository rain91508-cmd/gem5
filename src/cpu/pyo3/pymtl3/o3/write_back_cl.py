"""WriteBackCL — Phase C result write CL component.

Spec reference: WriteBack_Block_Spec.md (all sections)
ADR 0025: No-CAM in-flight tracking (counter + squash boundary).

WB-NEW-1 fix: proper 5-layer pattern. CalleeIfcCL methods buffer completion
inserts into pending_ops list. @update_ff applies inserts to state_completion_buf
(sole writer). @update_once reads state_completion_buf, processes completions,
marks state_processed flags. @update_ff clears processed slots.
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

from .interfaces.fu_complete_ifc import (
    FUCompleteBundle,
    LSQExecuteRespBundle,
)
from .interfaces.types import (
    REG_CLASS_FFLAGS,
    FaultInfo,
    PhysRegId,
)
from .interfaces.wb_rob_ifc import WBToROBUpdate
from .params import O3Params as P


class WriteBackCL(Component):
    """WriteBack CL (Spec: WriteBack_Block_Spec.md, ADR 0025: No-CAM).

    WB-NEW-1: state_completion_buf/state_next_slot only written by @update_ff.
    CalleeIfcCL methods buffer to pending_completion_inserts;
    @update_ff applies them.
    """

    _WRITE_PORTS_PER_CLASS = [
        P.WritePorts_Int,
        P.WritePorts_Float,
        P.WritePorts_Vec,
        P.WritePorts_VecElem,
        P.WritePorts_VecPred,
        P.WritePorts_Mat,
        P.WritePorts_CC,
        P.WritePorts_FFlags,
    ]
    # ADR-0057 §1: per-class Phase-2 processing widths (formulas in
    # params.py).  In any consistent configuration they EQUAL the write
    # ports above (WritePorts[class] := WritebackWidth_<class>); the
    # Phase-2 budget charges a class only while BOTH its width and its
    # port count have room, so a test that drives the two apart is
    # bounded by the tighter one.
    _WRITEBACK_WIDTH_PER_CLASS = [
        P.WritebackWidth_Int,
        P.WritebackWidth_Float,
        P.WritebackWidth_Vec,
        P.WritebackWidth_VecElem,
        P.WritebackWidth_VecPred,
        P.WritebackWidth_Mat,
        P.WritebackWidth_CC,
        P.WritebackWidth_FFlags,
    ]
    _FLAT_INDEX_BASES = [
        P.FlatIndexBase_Int,
        P.FlatIndexBase_Float,
        P.FlatIndexBase_Vec,
        P.FlatIndexBase_VecElem,
        P.FlatIndexBase_VecPred,
        P.FlatIndexBase_Mat,
        P.FlatIndexBase_CC,
        P.FlatIndexBase_FFlags,
    ]
    _NUM_REG_CLASSES = 8

    def construct(
        s,
        cfg_max_width=P.MaxWidth,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_max_threads=P.MaxThreads,
        cfg_writeback_width_per_class=None,
        cfg_write_ports_per_class=None,
        cfg_resolve_drain_width=P.IssueWidth_Branch,
        cfg_control_width=P.WritebackWidth_Control,
        cfg_wb_mispredict_handler=None,
        cfg_wb_resolve_handler=None,
        cfg_wb_report_query=None,
    ):
        s.cfg_max_width = cfg_max_width
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_max_threads = cfg_max_threads
        # ADR-0057 §1/§3: the global WritebackWidth processing cap is
        # DELETED; Phase 2 spends per-class widths (this list) and the
        # per-thread Control width (cfg_control_width, for no-write /
        # faulting completions).  Phase 1's branch drain spends
        # cfg_resolve_drain_width per thread, independent of both.
        if cfg_writeback_width_per_class is None:
            cfg_writeback_width_per_class = list(
                WriteBackCL._WRITEBACK_WIDTH_PER_CLASS
            )
        s.cfg_writeback_width_per_class = list(
            cfg_writeback_width_per_class
        )
        s.cfg_resolve_drain_width = cfg_resolve_drain_width
        s.cfg_control_width = cfg_control_width
        if cfg_write_ports_per_class is None:
            cfg_write_ports_per_class = list(
                WriteBackCL._WRITE_PORTS_PER_CLASS
            )
        s.cfg_write_ports_per_class = list(cfg_write_ports_per_class)
        s.cfg_flat_index_bases = list(WriteBackCL._FLAT_INDEX_BASES)
        s.cfg_num_reg_classes = WriteBackCL._NUM_REG_CLASSES
        # G5 pattern: optional handler for mispredict interception.
        # When set (by IEW), called in addition to wb_mispredict CallerIfcCL.
        s._cfg_wb_mispredict_handler = cfg_wb_mispredict_handler
        # ADR-0048 P2.2: same G5 pattern for the RESOLVE event -- every branch
        # completion, correct included.  Deliberately a SECOND callable rather
        # than widening the mispredict one: the mispredict handler drives the
        # corrective (squash + re-application), this drives training, and a
        # branch that resolves correctly must train without squashing.
        s._cfg_wb_resolve_handler = cfg_wb_resolve_handler
        # ADR-0057 §3/§4: the drain's admission query, supplied by IEW.
        # `_wb_report_query(tid, need_resolve, need_corrective) -> bool`
        # answers whether the IEW per-source slots can accept this beat
        # (a free resolve lane, and the branch-squash slot when a
        # corrective rides).  The drain emits resolve + corrective as ONE
        # beat only when the query passes; otherwise the branch is held
        # unprocessed (producer hold, §4) and retried next cycle.  Absent
        # query (standalone tests) = always admissible.
        s._cfg_wb_report_query = cfg_wb_report_query

        # R32: Local wrapper for the external handler callable.
        # Undecorated helpers in construct() are not checked by R32.
        # P1: carries the completing branch's rob_idx (ROB slot identity)
        # so Commit's mispredict recovery keys rob_find on it.
        s._next_probe_b_wb_reports = 0

        def _report_gate(tid, need_resolve, need_corrective):
            if s._cfg_wb_report_query is None:
                return True
            return bool(
                s._cfg_wb_report_query(
                    tid, need_resolve, need_corrective
                )
            )

        s._report_gate = _report_gate

        def _invoke_mispredict_handler(
            seqnum, tid, actual_target, branch_taken, rob_idx=0, sre_id=-1
        ):
            if s._cfg_wb_mispredict_handler is not None:
                s._cfg_wb_mispredict_handler(
                    seqnum,
                    tid,
                    actual_target,
                    branch_taken,
                    rob_idx,
                    sre_id,
                )

        def _invoke_resolve_handler(tid, rob_idx, taken, target, mispredict):
            """ADR-0048 P2.2: report a resolved branch to the frontend trainer.

            Mirrors `_invoke_mispredict_handler` (same G5 pattern, R32-exempt
            helper).  An absent handler is a no-op, so the standalone WriteBack
            tests keep building a DUT with no IEW attached.
            """
            if s._cfg_wb_resolve_handler is not None:
                s._cfg_wb_resolve_handler(
                    tid, rob_idx, taken, target, mispredict
                )

        # -------------------------------------------------------------------
        # Persistent state — only @update_ff writes (WB-NEW-1 fix).
        # -------------------------------------------------------------------
        # cl_check: const_func
        def _empty_bundle():
            return FUCompleteBundle()

        # R_FV08: create unique instances via explicit loop, not comprehension
        # cl_check: const_func
        def _make_completion_buf():
            buf = [None] * s.cfg_max_width
            for i in range(s.cfg_max_width):
                buf[i] = FUCompleteBundle()
            return buf

        s.state_completion_buf = _make_completion_buf()
        s.next_completion_buf = _make_completion_buf()
        s.state_completion_processed = [False] * s.cfg_max_width
        s.pending_completion_processed = [False] * s.cfg_max_width
        s.state_next_slot = 0

        # -------------------------------------------------------------------
        # ADR-0057 §3: insertion-time classification + candidate lists.
        # Written ONLY by up_clear (@update_ff) at the placement step —
        # the same edge that makes the bundle visible in
        # state_completion_buf — and cleared when the slot clears.
        #   state_bundle_class_mask[slot]: the bundle's EFFECTIVE class
        #     mask (bit per register class).  The fault derivation is
        #     folded in (a faulting bundle's mask is empty — it spends
        #     Control, never a class width) and the dest-valid derivation
        #     is folded in (dests beyond dest_count, which the producers
        #     derive from the dest-valid bit, contribute nothing).
        #   state_bundle_is_branch[slot]: effect flag — the bundle is a
        #     branch completion (Phase 1's population).
        #   state_report_emitted / pending_report_emitted: the state /
        #     pending twin pair (same pattern as the processed flags)
        #     recording that Phase 1 has emitted this bundle's report
        #     beat (resolve and/or corrective).  Phase 2 never re-fires a
        #     report, and a resolve-eligible branch not yet reported is
        #     HELD out of Phase 2.
        # `squashed` is NEVER cached here: it mutates after insertion
        # (ic_squash, the Phase-0 pre-scan) and is read live from the
        # bundle in every phase.
        # -------------------------------------------------------------------
        s.state_bundle_class_mask = [0] * s.cfg_max_width
        s.state_bundle_is_branch = [False] * s.cfg_max_width
        s.state_report_emitted = [False] * s.cfg_max_width
        s.pending_report_emitted = [False] * s.cfg_max_width
        # Candidate lists (slot indices), maintained by up_clear:
        #   state_cand_list: every occupied slot, in SLOT order (Phase 2's
        #     walk — per-class traversal orders provably change the
        #     deferral set, so there is exactly one walk order).
        #   state_blist[tid]: the thread's branch slots in ALLOCATION
        #     order (Phase 1's oldest-first drain).
        #   state_class_cand_count[cls]: occupied slots whose mask names
        #     cls — counts ONLY, for Phase 2's early exit.
        s.state_cand_list = []
        s.state_blist = []
        for _tid in range(s.cfg_max_threads):
            s.state_blist.append([])
        s.state_class_cand_count = [0] * s.cfg_num_reg_classes
        # Free-slot stack (ADR-0057 Supersessions: the insert-drop is an
        # explicit, counted point instead of a silent fall-through).
        # Holds exactly the invalid slots; pop() yields the lowest slot
        # first at reset.  state_insert_drop_count is the zero-count
        # diagnostic: in correct operation no insert ever drops.
        s.state_free_slots = []
        for _sl in range(s.cfg_max_width - 1, -1, -1):
            s.state_free_slots.append(_sl)
        s.state_insert_drop_count = 0

        # In-flight tracking + squash boundary (only @update_ff writes).
        s.state_in_flight_count = [0] * s.cfg_max_threads
        s.state_squash_boundary = [0] * s.cfg_max_threads
        # BUGFIX: squash_max_seqnum snapshots the youngest pre-squash seqnum
        # at ic_squash time. The safety net only squashes completions with
        # `boundary < seqnum <= max_seqnum`. Post-squash completions
        # (seqnum > max_seqnum, from the redirect path) are NOT squashed.
        # Without this, the static `seqnum > boundary` check incorrectly
        # squashes post-squash completions because fetch's seqnum counter
        # is monotonic and never resets.
        s.state_squash_max_seqnum = [0] * s.cfg_max_threads
        # P7: position twins of the squash window (None = unset /
        # seqnum-path fixture).
        s.state_squash_pos = [None] * s.cfg_max_threads
        s.state_squash_max_pos = [None] * s.cfg_max_threads
        # P2 (plan-set 2026-09-29, ruling D3, arm b): the per-thread
        # "ROB squash walk active" level, fed by IEW every cycle from
        # bc_iew_rob_squashing.  While True, the squash window (state +
        # pending) is HELD — no auto-clear on in-flight drain — so a
        # pre-squash completion that escapes FUPool's marking is still
        # filtered here until the thread leaves ROBSquashing.  The window
        # is safe to hold: positions are monotone, so a post-squash
        # completion (alloc > tail_pos) never falls inside (pos, max_pos].
        s.state_rob_squash_hold = [False] * s.cfg_max_threads
        s.pending_rob_squash_hold_flag = [False] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Pending — Layer 1 CalleeIfcCL → @update_ff
        # WB-NEW-1: Insert ops buffered here. Max 3 simultaneous callers
        # (fu_complete, lsq_execute_resp, direct_complete) per cycle.
        # R_FV07: pre-allocated with explicit size [None] * cfg_max_width,
        # then .clear()'d so the runtime list starts empty (matching the
        # original [] semantics). CalleeIfcCL methods .append() at runtime
        # (Python lists grow dynamically); @update_ff .clear()'s each cycle.
        # len() thus tracks the actual item count, not the pre-alloc capacity.
        # Iteration is bounded by cfg_max_width elsewhere (R23/R_FV02).
        # -------------------------------------------------------------------
        s._state_pending_completion_inserts = [None] * s.cfg_max_width
        s._state_pending_completion_inserts.clear()
        s.pending_issued = [0] * s.cfg_max_threads  # ro_inst_issued delta
        s.pending_complete = [0] * s.cfg_max_threads  # completion delta
        s.pending_squash_boundary = [0] * s.cfg_max_threads  # ic_squash delta
        # P7: position twins of the pending squash window.
        s.pending_squash_pos = [None] * s.cfg_max_threads
        s.pending_squash_max_pos = [None] * s.cfg_max_threads
        s.pending_squash_max_seqnum = [
            0
        ] * s.cfg_max_threads  # ic_squash delta

        # -------------------------------------------------------------------
        # CallerIfcCL outputs
        # -------------------------------------------------------------------
        s.rf_write = [
            [CallerIfcCL() for _ in range(s.cfg_write_ports_per_class[cls])]
            for cls in range(s.cfg_num_reg_classes)
        ]
        # D9: fflags physical-register write ports — wired to the CSRFile's
        # fflags_write_<w> CalleeIfcCL (the physical fflags SRAM lives in
        # CSRFileCL per D9-1). The fflags class has no PhysRegFile storage,
        # so its dest writes route here instead of rf_write.
        s.fflags_write = [CallerIfcCL() for _ in range(P.WritePorts_FFlags)]
        # ADR 0033 §10 Primary path: sb_setReg CallerIfcCL REMOVED from
        # WriteBack. FU/LSQ now fires sb_setReg directly at cycle N (the
        # completion cycle). WriteBack's role is narrowed to: rf_write,
        # wb_rob_update, wb_fault, wb_csr_write. The value-bypass hazard
        # (FU/LSQ fires sb_setReg at N, but WriteBack's rf_write commits
        # at N+1, visible at N+2) is resolved by the bypass_query
        # CalleeIfcCL below — ReadOperand queries it before reading
        # PhysRegFile.
        s.wb_csr_write = CallerIfcCL()
        # D3: read port to the CSRFile for the fflags OR-accrual. WriteBack
        # reads the CURRENT fflags (CSR 0x001), ORs in the FPU exception flags
        # carried by a completing bundle (bundle.fp_flags), and fires the
        # aliased wb_csr_write — the fp-move fix already field-merges 0x001
        # into the composite fcsr at key 0x003, so the OR lands in fflags and
        # the untouched frm field is preserved. Flags ACCUMULATE (OR), never
        # overwrite. Wired to csr_file.read in iew_cl.py (//= at the IEW
        # level); @export documents that the parent wires this port.
        s.csr_read = CallerIfcCL()  # @export
        # R28+R29 (2026-07-13 fix): wb_mispredict CallerIfcCL REMOVED.
        # IEWCL (merged IEWControl per ADR 0020/0024) consumes mispredict
        # events via the G5 cfg_wb_mispredict_handler callable passed in
        # from the parent. The legacy CallerIfcCL was dead (never wired by
        # IEWCL — only the G5 callable is consumed) and required test stubs
        # to prevent NoneType crashes. See _invoke_mispredict_handler below.
        s.wb_fault = CallerIfcCL()
        # G10-6 (2026-09-30): FUPool-fallback fault hit counter (see the
        # fault_detect block in up_process). Always maintained; block
        # tests may assert == 0 for pure-LSQ scenarios. PYO3_LSQ_WBCHK=1
        # prints each hit; PYO3_LSQ_WBCHK=strict raises.
        s._next_fu_fallback_hits = 0
        s.wb_rob_update = CallerIfcCL()

        # -------------------------------------------------------------------
        # Layer 1: fu_complete CalleeIfcCL
        # WB-NEW-1: buffers insert op → @update_ff applies to state.
        # -------------------------------------------------------------------
        def _fu_complete_method():
            def method(bundle):
                s._state_pending_completion_inserts.append(bundle)
                s.pending_complete[bundle.tid] += 1

            return method

        s.fu_complete = CalleeIfcCL(
            method=_fu_complete_method(),
            rdy=lambda: True,
        )

        # -------------------------------------------------------------------
        # Layer 1: ro_inst_issued per-cluster CalleeIfcCLs (G3: 5 ports).
        # WB-NEW-7: All 5 ports do identical work (counter increment).
        # The cluster name is used only for PyMTL3 wiring — each port is a
        # distinct CalleeIfcCL to avoid MultiWriterError when IEWCL wires
        # 5 ReadOperand instances. The method body ignores the name.
        # -------------------------------------------------------------------
        def _make_ro_issued_method():
            # WB-NEW-7: cluster arg accepted but unused — all ports are
            # identical counters; the name exists only for IEWCL wiring.
            def method(tid):
                s.pending_issued[tid] += 1

            return method

        for cluster in ["int", "float", "branch", "vector", "mem"]:
            setattr(
                s,
                f"ro_inst_issued_{cluster}",
                CalleeIfcCL(method=_make_ro_issued_method(), rdy=lambda: True),
            )

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL
        # BUGFIX: now accepts max_seqnum (youngest pre-squash seqnum from IQ).
        # The safety net uses `boundary < seqnum <= max_seqnum` to distinguish
        # pre-squash completions (drain as NOPs) from post-squash completions
        # (from redirect path, issue normally).
        #
        # BUGFIX (rv64ui-p-bge): also directly mark bundles in
        # state_completion_buf whose seqnum > squash_seqnum as squashed=True.
        # These bundles were completed by FUPool in a PREVIOUS cycle and are
        # no longer in FUPool's state_complete_*/pending_compute_* arrays, so
        # FUPool's ic_squash cannot mark them. Without this, WB's safety net
        # must catch them via max_sn, but max_sn is computed from IQ entries
        # only — bundles already issued to FUPool/WB are not in IQ, so their
        # seqnums exceed max_sn and the safety net misses them.
        #
        # The bundle object reference is shared between FUPool and WB (fu_complete
        # appends the same object), so marking squashed=True here is observed
        # by up_process. The constraint M(ic_squash) < U(up_process) (declared
        # below) ensures ic_squash runs before up_process reads the bundles.
        # -------------------------------------------------------------------
        def _ic_squash_method():
            def method(
                tid, seqnum, max_seqnum,
                boundary_pos=None, max_sn_pos=None,
            ):
                s.pending_squash_boundary[tid] = seqnum
                s.pending_squash_max_seqnum[tid] = max_seqnum
                # P7: latch the position twins (None from fixtures).
                s.pending_squash_pos[tid] = boundary_pos
                s.pending_squash_max_pos[tid] = max_sn_pos
                for slot in range(s.cfg_max_width):
                    b = s.next_completion_buf[slot]
                    if b.valid and b.tid == tid:
                        # P7: the seqnum fallback was REMOVED by directive —
                        # a direct mark without the boundary position is a
                        # hard error.
                        if boundary_pos is None:
                            raise RuntimeError(
                                "P7: WB ic_squash direct mark without a "
                                "boundary position — the seqnum fallback "
                                "was removed by directive"
                            )
                        if getattr(b, "alloc_no", -1) > boundary_pos:
                            b.squashed = True

            return method

        s.ic_squash = CalleeIfcCL(method=_ic_squash_method(), rdy=lambda: True)

        # -------------------------------------------------------------------
        # P2 (b): walk-active level input (IEW forwards bc_iew_rob_squashing
        # here every cycle).  Buffered into pending; up_clear commits it to
        # state_rob_squash_hold and gates the squash-window auto-clear on it.
        #
        # R20 WAIVED by the same rule as IEW's violation_signal
        # (iew_cl.py "single-slot last-wins pulse"): this is a per-thread
        # LEVEL, rewritten by IEW on every call and consumed unconditionally
        # (committed to state_rob_squash_hold) every cycle, so a same-cycle
        # overwrite is not possible and rdy() is legitimately always ready.
        # -------------------------------------------------------------------
        def _ic_rob_squash_hold_method(tid, active):
            s.pending_rob_squash_hold_flag[tid] = active

        # cl_check: allow=R20
        s.ic_rob_squash_hold = CalleeIfcCL(
            method=_ic_rob_squash_hold_method,
            rdy=lambda: True,
        )

        # ic_drain CalleeIfcCL + drain_complete query REMOVED 2026-10-01
        # (dead-interface sweep): the IEW drain broadcast FSM had no live
        # trigger and no receiver ever read its flag. See
        # LSQ_Block_Spec.md §1.3 removal note.

        # -------------------------------------------------------------------
        # Layer 1: lsq_execute_resp CalleeIfcCL
        # WB-NEW-1: buffers insert op.
        # -------------------------------------------------------------------
        def _lsq_execute_resp_method():
            def method(bundle):
                fu_bundle = bundle.to_fu_complete_bundle()
                s._state_pending_completion_inserts.append(fu_bundle)
                s.pending_complete[fu_bundle.tid] += 1

            return method

        def _lsq_execute_resp_rdy():
            # WB-G2: backpressure when buffer is near capacity.
            # Count state entries + pending inserts (not yet applied).
            # WB-NEW-9: O(max_width) scan is acceptable for CL model
            # (small buffer, not performance-critical). A hardware
            # implementation would use a free-slot counter.
            used = sum(
                1
                for i in range(s.cfg_max_width)
                if s.next_completion_buf[i].valid
            )
            pending = len(s._state_pending_completion_inserts)
            return (used + pending) < s.cfg_max_width

        s.lsq_execute_resp = CalleeIfcCL(
            method=_lsq_execute_resp_method(),
            rdy=_lsq_execute_resp_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: direct_complete CalleeIfcCL
        # WB-NEW-1: buffers insert op.
        # -------------------------------------------------------------------
        def _direct_complete_method():
            def method(bundle):
                s._state_pending_completion_inserts.append(bundle)
                s.pending_complete[bundle.tid] += 1

            return method

        s.direct_complete = CalleeIfcCL(
            method=_direct_complete_method(),
            rdy=lambda: True,
        )
        # R3b (2026-08-14, plan-set rv64vv): per-cluster direct_complete_<c>
        # callee ports — pymtl3 //= is 1-to-1, and wiring two ReadOperand
        # clusters to the SINGLE shared direct_complete above collapses them
        # into one method group → UpblkCyclicError via the M<M constraints.
        # Mirror the bypass_query_* fan-out: five ports, each a DISTINCT
        # wrapper method (fresh _direct_complete_method() closure) so the
        # scheduler sees separate callees.  All append to the same
        # _state_pending_completion_inserts / pending_complete.
        for _cluster in ("int", "float", "branch", "vector", "mem"):
            setattr(
                s,
                f"direct_complete_{_cluster}",
                CalleeIfcCL(
                    method=_direct_complete_method(),
                    rdy=lambda: True,
                ),
            )

        # -------------------------------------------------------------------
        # Layer 1: bypass_query CalleeIfcCL (ADR 0033 §10 Primary path)
        #
        # Combinational CAM over state_completion_buf (pending-write
        # buffer). ReadOperand queries this BEFORE reading PhysRegFile:
        # if the producing instruction's completion is in the pending
        # buffer (rf_write fired at N+1's @update_once, but PhysRegFile
        # value only visible at N+2), the consumer at N+1 reads the
        # bypassed value instead of the stale PhysRegFile value.
        #
        # Bypass rules:
        #   - Skip invalid slots (no completion)
        #   - Skip squashed completions (don't write PhysRegFile —
        #     consumer reads OLD value restored by setRegSquash)
        #   - Match by dest_phys_reg[d] for d < dest_count
        #   - Return (hit=True, result_data[d].data) on first match
        #   - Return (hit=False, 0) if no match
        #
        # The CAM is a standard O3 design pattern. It is NOT the
        # PhysRegFile SRAM value-bypass (rejected in CONTEXT.md) —
        # the CAM is a separate small structure at WriteBack, queried
        # via a method call (not a combinational path through the
        # regfile macro).
        # -------------------------------------------------------------------
        def _bypass_query_method(phys_reg_flat):
            for slot in range(s.cfg_max_width):
                bundle = s.next_completion_buf[slot]
                if not bundle.valid:
                    continue
                if bundle.squashed:
                    continue
                # R_FV02: range bound must be cfg_max_dest_regs (constant);
                # bundle.dest_count is a runtime value, used as a guard.
                for d in range(s.cfg_max_dest_regs):
                    if d >= bundle.dest_count:
                        break
                    if bundle.wbinfo.dest_phys_reg[d] == phys_reg_flat:
                        if os.environ.get("BGE_DEBUG"):
                            print(
                                f"[BYPASS_HIT] pr={phys_reg_flat} src=state_buf "
                                f"slot={slot} sn={bundle.seqnum} tid={bundle.tid} "
                                f"data=0x{bundle.result_data[d].data:x} "
                                f"processed={s.state_completion_processed[slot]}",
                                flush=True,
                            )
                        return (True, bundle.result_data[d].data)
            # Also scan pending_completion_inserts (current-cycle M-phase
            # inserts not yet committed to state_completion_buf by
            # @update_ff). ADR 0033 §10 assumes consumer reads at N+1, but
            # in this CL model broadcast_wakeup (M phase) + IQ select
            # (U phase) + ReadOperand (U phase) can all happen in cycle N,
            # so the consumer CAN read in the same cycle as the producer's
            # completion. Without this scan, the bypass misses and the
            # consumer reads stale PhysRegFile data.
            # R23: iterate via range(cfg_max_width) + count guard instead of
            # `for bundle in s._state_pending_completion_inserts`. The buffer
            # is .clear()'d every @update_ff, holding at most ~3 inserts/cycle
            # (3 CalleeIfcCL callers); cfg_max_width bounds consistently with
            # the @update_ff consumer (which also caps at cfg_max_width).
            _n_pending = len(s._state_pending_completion_inserts)
            for pi in range(s.cfg_max_width):
                if pi >= _n_pending:
                    break
                bundle = s._state_pending_completion_inserts[pi]
                if not bundle.valid:
                    continue
                if bundle.squashed:
                    continue
                # R_FV02: range bound must be cfg_max_dest_regs (constant).
                for d in range(s.cfg_max_dest_regs):
                    if d >= bundle.dest_count:
                        break
                    if bundle.wbinfo.dest_phys_reg[d] == phys_reg_flat:
                        if os.environ.get("BGE_DEBUG"):
                            print(
                                f"[BYPASS_HIT] pr={phys_reg_flat} src=pending "
                                f"sn={bundle.seqnum} tid={bundle.tid} "
                                f"data=0x{bundle.result_data[d].data:x}",
                                flush=True,
                            )
                        return (True, bundle.result_data[d].data)
            return (False, 0)

        def _bypass_query_rdy():
            # Permanently asserted — queryable any cycle.
            return True

        s.bypass_query = CalleeIfcCL(
            method=_bypass_query_method,
            rdy=_bypass_query_rdy,
        )
        # ADR 0033 §10 Primary path: bypass_query_<cluster> — five CalleeIfcCL
        # ports all routing to the same _bypass_query_method. Required
        # because pymtl3 //= is 1-to-1: each ReadOperand cluster needs its
        # own //= target. Mirrors PhysRegFile's read_reg_* fan-out pattern.
        # Each ReadOperand cluster queries BEFORE reading PhysRegFile to
        # resolve the 1-cycle value-bypass hazard (sb_setReg at N,
        # rf_write visible at N+2).
        for _cluster in ("int", "float", "branch", "vector", "mem"):
            setattr(
                s,
                f"bypass_query_{_cluster}",
                CalleeIfcCL(
                    method=_bypass_query_method,
                    rdy=_bypass_query_rdy,
                ),
            )

        # -------------------------------------------------------------------
        # @update_once: read state_completion_buf, process completions
        # -------------------------------------------------------------------
        # 5-layer: mirror state into next_ so update_once writes land in next_.
        # The copy is the first statement of up_process (single @update_once
        # writer of next_completion_buf) — merged here so R14b (single-writer)
        # stays satisfied.
        @update_once
        def up_process():
            # FRAGILITY (R_VAR shallow-copy mirror): list() is a SHALLOW copy —
            # inner dict entries are shared with state_completion_buf. Same-cycle
            # read-after-write visibility for @update_once writers depends on
            # that aliasing. Do NOT switch to deepcopy / per-entry
            # reconstruction: it would silently add a 1-cycle delay and break
            # same-cycle semantics.
            s.next_completion_buf = list(s.state_completion_buf)
            # ADR-0057 §3: ONE pass, THREE phases.
            #   Phase 0 (below): the budget-free squash pre-scan.
            #   Phase 1: the dedicated per-thread branch drain (reports).
            #   Phase 2: the per-class budgeted scan over the slot-ordered
            #     candidate list (state_cand_list), spending
            #     cfg_writeback_width_per_class + the per-thread Control
            #     width; squashed bundles process free; multi-class
            #     bundles defer WHOLE.
            # port_alloc[cls] is the class's spend this pass; ports equal
            # widths by §1, and a bundle carries at most one dest per
            # class, so the spend counter is also the port index source.
            port_alloc = [0] * s.cfg_num_reg_classes
            _control_used = [0] * s.cfg_max_threads

            # Batched WB→ROB update (one WBToROBUpdate per cycle).
            # wb_slot is a COMPACTED index: it increments only for non-squashed
            # completions, so the bundle has no gaps (slot 0,1,2,… up to
            # wb_rob_update_size-1). `slot` is the state_completion_buf index
            # and is used to track processed slots for clearing.
            # cl_check: allow=R32
            _rob_update = WBToROBUpdate()
            _wb_slot = 0
            _non_squashed_count = 0

            # Pre-scan: find the oldest mispredict and mark all YOUNGER
            # completions in state_completion_buf as squashed BEFORE the
            # main loop processes them.
            #
            # PROBLEM: up_process iterates state_completion_buf by slot
            # index, not by seqnum. When two branches complete in the same
            # cycle (e.g., a correct-path BNE and a wrong-path BNE from a
            # mispredicted fall-through), both land in state_completion_buf.
            # If the younger wrong-path branch is in a LOWER slot, it's
            # processed FIRST. At that point:
            #   - bundle.squashed = False (FUPool didn't mark it; no ic_squash
            #     has fired yet at completion time)
            #   - state_squash_boundary = 0 (ic_squash hasn't been committed)
            # The wrong-path branch fires its OWN mispredict, redirecting
            # fetch to a WRONG target (e.g., fail handler at 0x800004b0
            # instead of the correct redirect target).
            #
            # FIX: Scan all completions for the OLDEST mispredict. When found,
            # mark ALL younger completions (seqnum > oldest_mispredict.seqnum,
            # same tid) as squashed=True. This is safe because any in-flight
            # completion younger than a mispredicting branch is on the wrong
            # path — post-squash (redirect-path) completions haven't been
            # fetched/issued/completed yet (the squash signal stops fetch).
            #
            # The bundle object reference is shared between FUPool and WB
            # (fu_complete appends the same object), so marking squashed=True
            # here is observed by the main loop below.
            _oldest_mispredict_pos = [None] * s.cfg_max_threads
            _oldest_mispredict_tid = -1
            for slot in range(s.cfg_max_width):
                b = s.next_completion_buf[slot]
                if not b.valid:
                    continue
                if (
                    s.state_completion_processed[slot]
                    or s.pending_completion_processed[slot]
                ):
                    continue
                if b.squashed:
                    continue
                if not b.branch_mispredict:
                    continue
                tid = b.tid
                # DEFECT E FIX: Skip WRONG-PATH mispredicts. A mispredict
                # whose seqnum is in the squash range (bnd < seqnum <=
                # max_sn) is itself on the wrong path — its redirect is
                # meaningless. Using it to squash younger completions
                # incorrectly squashes CORRECT-PATH (redirect-path)
                # instructions that arrived in the same completion buffer,
                # dropping their wb_rob_update and stalling the ROB head.
                # state_squash_boundary / state_squash_max_seqnum are
                # already read by the main-loop safety net below, so this
                # does not add new signal dependencies.
                _bnd = s.state_squash_boundary[tid]
                _max_sn = s.state_squash_max_seqnum[tid]
                # P7: the seqnum fallback was REMOVED by directive — an
                # active seqnum window without its position twin is a
                # hard error (fixtures must carry the position).
                if _bnd > 0 and s.state_squash_pos[tid] is None:
                    raise RuntimeError(
                        "P7: WB prescan active seqnum window without its "
                        f"position twin (bnd={_bnd}) — the seqnum fallback "
                        "was removed by directive"
                    )
                if s.state_squash_pos[tid] is not None:
                    # P7: position-domain wrong-path filter.
                    if (
                        s.state_squash_pos[tid]
                        < getattr(b, "alloc_no", -1)
                        <= s.state_squash_max_pos[tid]
                    ):
                        continue
                _b_an = getattr(b, "alloc_no", None)
                # P7: the seqnum pick was REMOVED by directive — a branch
                # bundle without its alloc position is a hard error.
                if _b_an is None:
                    raise RuntimeError(
                        "P7: WB mispredict prescan branch bundle without an "
                        f"alloc position (seq={b.seqnum}) — the seqnum "
                        "fallback was removed by directive"
                    )
                if (
                    _oldest_mispredict_pos[tid] is None
                    or _b_an < _oldest_mispredict_pos[tid]
                ):
                    # Oldest = smallest alloc position.
                    _oldest_mispredict_pos[tid] = _b_an
                    _oldest_mispredict_tid = tid
                    import os as _os

                    if _os.environ.get("BGE_DBG", ""):
                        print(
                            f"[WB_PRESCAN] oldest mispredict: sn={b.seqnum}"
                            f" tid={tid} actual_target=0x{b.actual_target:x}"
                            f" taken={b.branch_taken}",
                            flush=True,
                        )
            # Mark all younger completions as squashed for each thread with
            # an oldest mispredict. ic_squash (called later by up_control)
            # would do this, but we need it NOW so the main loop sees it.
            if _oldest_mispredict_tid >= 0:
                for tid in range(s.cfg_max_threads):
                    if _oldest_mispredict_pos[tid] is None:
                        continue
                    for slot in range(s.cfg_max_width):
                        b = s.next_completion_buf[slot]
                        if not (b.valid and b.tid == tid):
                            continue
                        # P7: the seqnum mark was REMOVED by directive — a
                        # bundle without its alloc position is a hard error.
                        _b_an = getattr(b, "alloc_no", None)
                        if _b_an is None:
                            raise RuntimeError(
                                "P7: WB younger-mark bundle without an "
                                f"alloc position (seq={b.seqnum}) — the "
                                "seqnum fallback was removed by directive"
                            )
                        if _b_an > _oldest_mispredict_pos[tid]:
                            b.squashed = True

            # ==========================================================
            # ADR-0057 §3 Phase 1 — the dedicated per-thread branch
            # drain.  Oldest-first (state_blist is allocation-ordered),
            # width ResolveDrainWidth = IssueWidth_Branch per thread,
            # independent of the Phase-2 budgets.  A branch's resolve
            # and its corrective are emitted as ONE beat, gated on the
            # IEW per-source slots accepting both (§4 producer hold):
            # if the oldest unreported branch cannot emit, the thread's
            # drain stops — a younger branch may not overtake it.  The
            # drain only REPORTS; the bundle's data processing is
            # Phase 2's, in this same pass or a later one (D2: NO atomic
            # drain processing — a mispredicting JAL's report may be
            # emitted before its own link-write bundle is Phase-2
            # processed; pinned by T-P4).
            # ==========================================================
            for tid in range(s.cfg_max_threads):
                _drained = 0
                # Oldest-first: the branch list is walked in ALLOCATION
                # order (alloc_no; the sort is stable, so bundles without
                # a position keep placement order among themselves).
                for slot in sorted(
                    list(s.state_blist[tid]),
                    key=lambda _sl: getattr(
                        s.next_completion_buf[_sl], "alloc_no", -1
                    ),
                ):
                    if _drained >= s.cfg_resolve_drain_width:
                        break
                    bundle = s.next_completion_buf[slot]
                    if not bundle.valid:
                        continue
                    if (
                        s.state_completion_processed[slot]
                        or s.pending_completion_processed[slot]
                    ):
                        continue
                    if (
                        s.state_report_emitted[slot]
                        or s.pending_report_emitted[slot]
                    ):
                        continue
                    # Live squash test (never cached): the flag, or the
                    # committed position window.  A squashed branch owes
                    # no report; Phase 2 drains it free.
                    _sq = bundle.squashed
                    if not _sq and s.state_squash_boundary[tid] > 0:
                        if s.state_squash_pos[tid] is None:
                            raise RuntimeError(
                                "P7: WB Phase-1 active window without "
                                "its position twin — the seqnum fallback "
                                "was removed by directive"
                            )
                        if (
                            s.state_squash_pos[tid]
                            < getattr(bundle, "alloc_no", -1)
                            <= s.state_squash_max_pos[tid]
                        ):
                            _sq = True
                    if _sq:
                        continue
                    _need_resolve = (
                        bundle.is_branch and not bundle.fault_detect
                    )
                    _need_corr = bool(bundle.branch_mispredict)
                    if not _need_resolve and not _need_corr:
                        continue
                    if not s._report_gate(
                        tid, _need_resolve, _need_corr
                    ):
                        break
                    if _need_resolve:
                        _invoke_resolve_handler(
                            bundle.tid,
                            bundle.rob_idx,
                            bundle.branch_taken,
                            bundle.actual_target,
                            bundle.branch_mispredict,
                        )
                    if _need_corr:
                        s._next_probe_b_wb_reports += 1
                        import os as _os_p1

                        if _os_p1.environ.get("BGE_DBG", ""):
                            print(
                                f"[WB_MISPREDICT] sn={bundle.seqnum} tid={bundle.tid}"
                                f" actual_target=0x{bundle.actual_target:x}"
                                f" branch_taken={bundle.branch_taken}"
                                f" squashed={bundle.squashed}",
                                flush=True,
                            )
                        _invoke_mispredict_handler(
                            bundle.seqnum,
                            bundle.tid,
                            bundle.actual_target,
                            bundle.branch_taken,
                            bundle.rob_idx
                            if hasattr(bundle, "rob_idx")
                            else 0,
                            getattr(bundle, "sre_id", -1),
                        )
                    s.pending_report_emitted[slot] = True
                    _drained += 1

            # ==========================================================
            # ADR-0057 §3 Phase 2 — the per-class budgeted scan: ONE
            # walk of the candidate list in SLOT order.
            # ==========================================================
            for slot in sorted(s.state_cand_list):
                bundle = s.next_completion_buf[slot]
                if not bundle.valid:
                    continue
                # R15: check both committed + pending processed flags
                if (
                    s.state_completion_processed[slot]
                    or s.pending_completion_processed[slot]
                ):
                    continue

                # Squash check at completion (pop-time).
                # BUGFIX: Use `boundary < seqnum <= max_seqnum` to distinguish
                # pre-squash completions (drain as NOPs) from post-squash
                # completions (from redirect path, issue normally). The old
                # `seqnum > boundary` check incorrectly squashed post-squash
                # completions because fetch's seqnum counter is monotonic.
                # max_seqnum is snapshotted from IQ at ic_squash time.
                is_squashed = bundle.squashed
                if not is_squashed and s.state_squash_boundary[bundle.tid] > 0:
                    bnd = s.state_squash_boundary[bundle.tid]
                    max_sn = s.state_squash_max_seqnum[bundle.tid]
                    # P7: the seqnum window was REMOVED by directive — an
                    # active window without its position twin is a hard error.
                    if s.state_squash_pos[bundle.tid] is None:
                        raise RuntimeError(
                            "P7: WB main-loop active window without its "
                            f"position twin (bnd={bnd}) — the seqnum "
                            "fallback was removed by directive"
                        )
                    # P7: position-domain window.
                    if (
                        s.state_squash_pos[bundle.tid]
                        < getattr(bundle, "alloc_no", -1)
                        <= s.state_squash_max_pos[bundle.tid]
                    ):
                        is_squashed = True
                    if os.environ.get("BGE_DEBUG"):
                        print(
                            f"[WB_SQUASH_CHK] sn={bundle.seqnum} tid={bundle.tid} "
                            f"bnd={bnd} max_sn={max_sn} is_squashed={is_squashed} "
                            f"dest={bundle.wbinfo.dest_phys_reg[:bundle.dest_count]}",
                            flush=True,
                        )

                if is_squashed:
                    if os.environ.get("BGE_DEBUG"):
                        print(
                            (
                                f"[WB_SQUASHED] sn={bundle.seqnum} tid={bundle.tid} "
                                f"dest_count={bundle.dest_count} "
                                f"data0=0x{bundle.result_data[0].data:x}"
                                if bundle.dest_count > 0
                                else f"[WB_SQUASHED] sn={bundle.seqnum} tid={bundle.tid} "
                                f"dest_count=0"
                            ),
                            flush=True,
                        )
                    # ADR 0033 §10, §15: legacy wb_wake_destreg removed.
                    # Squashed completions do NOT fire wakeup — the IQ
                    # entry was already deallocated by fu_real_complete at
                    # issue time (Q12 squashed fast path in FUPool/LSQ).
                    # WriteBack just marks the slot processed so @update_ff
                    # can clear it and decrement in-flight count.
                    # ADR 0034 §2: Squashed ROB entries already have
                    # can_commit=True from the squash walk, so no wb_update
                    # is needed for squashed completions.
                    # ADR-0057 §3: squashed bundles process FREE — marked
                    # processed without spending any class/Control budget.
                    s.pending_completion_processed[slot] = True
                    continue
                # ADR-0057 §3 Phase-2 admission.  A resolve-eligible
                # branch whose report is not yet emitted is HELD
                # unprocessed (Phase 1 could not drain it this pass —
                # drain width spent or the IEW slots full), so report
                # order equals completion order.  A multi-class bundle
                # defers WHOLE unless every class it writes has width
                # (and a port) left; a no-write bundle (mask empty —
                # faulting or dest-less) spends the per-thread Control
                # width instead.
                _defer = False
                _reported = (
                    s.state_report_emitted[slot]
                    or s.pending_report_emitted[slot]
                )
                if (
                    bundle.is_branch
                    and not bundle.fault_detect
                    and not _reported
                ):
                    _defer = True
                elif (
                    bundle.branch_mispredict
                    and not _reported
                    and not s._report_gate(bundle.tid, False, True)
                ):
                    # A faulting mispredict branch: not resolve-eligible
                    # (so the hold above does not apply) and Phase 1
                    # could not emit its corrective because the IEW
                    # branch-squash slot is occupied.  Hold the whole
                    # bundle — the corrective must neither bypass the
                    # slot gate nor be dropped; the slot frees when
                    # Commit consumes the current message.
                    _defer = True
                _mask = s.state_bundle_class_mask[slot]
                _port_of = {}
                if not _defer:
                    if _mask == 0:
                        if (
                            _control_used[bundle.tid]
                            >= s.cfg_control_width
                        ):
                            _defer = True
                        else:
                            _control_used[bundle.tid] += 1
                    else:
                        for cls in range(s.cfg_num_reg_classes):
                            if _mask & (1 << cls):
                                if (
                                    port_alloc[cls]
                                    >= s.cfg_writeback_width_per_class[
                                        cls
                                    ]
                                    or port_alloc[cls]
                                    >= s.cfg_write_ports_per_class[cls]
                                ):
                                    _defer = True
                                    break
                        if not _defer:
                            for cls in range(s.cfg_num_reg_classes):
                                if _mask & (1 << cls):
                                    _port_of[cls] = port_alloc[cls]
                                    port_alloc[cls] += 1
                if not _defer:
                    # Normal: rf_write → CSR/branch/fault/ROB
                    # F2 (grill ruling Q3, 2026-11-18): "any fault is a
                    # fault" — the Phase-C writeback-filter fault predicate
                    # spans BOTH fault carriers: inst.fault != NoFault
                    # (LSQ/pre-exec-sourced, carried on bundle.fault_info)
                    # OR fault_detect (FU-compute-sourced). A faulting
                    # completion has ZERO architectural side effects (the
                    # trap-at-commit no-commit invariant): every
                    # state-writing Phase-C output — rf_write, fflags_write,
                    # wb_csr_write (incl. fcsr-family variants) — is
                    # write-enabled with `not _is_fault`. RETAINED unchanged
                    # on faulting completions: wb_rob_update (completed +
                    # fault → ROB shared fault slot), wb_fault/
                    # wb_fault_detect forwarding to Commit, wakeup/
                    # wbOutstanding accounting (processed-slot marking).
                    _fi_carrier = getattr(bundle, "fault_info", None)
                    _is_fault = bundle.fault_detect or (
                        _fi_carrier is not None and _fi_carrier.fault_valid
                    )
                    # ADR 0033 §10 Primary path: sb_setReg is NO LONGER
                    # fired by WriteBack. FU/LSQ fires sb_setReg directly
                    # at cycle N (the completion cycle). WriteBack only
                    # fires rf_write (PhysRegFile write, committed at N+1).
                    # The 1-cycle value-bypass hazard (sb_setReg ready at
                    # N, rf_write visible at N+2) is resolved by the
                    # bypass_query CalleeIfcCL (see construct).
                    # R_FV02: use cfg_max_dest_regs (compile-time constant)
                    for d in range(s.cfg_max_dest_regs):
                        if d >= bundle.dest_count:
                            break
                        phys_reg = bundle.wbinfo.dest_phys_reg[d]
                        cls = s._class_of_phys_reg(phys_reg)
                        # D9: the fflags class's physical SRAM lives in
                        # CSRFileCL (2R+2W), not PhysRegFileCL. Route class-7
                        # dest writes to the fflags_write ports instead of
                        # rf_write (which has no storage for this class).
                        # ADR-0057 §1/§3: the class budget was charged
                        # WHOLE-BUNDLE at Phase-2 admission (deferral
                        # replaces the old silent per-dest skip): every
                        # class this bundle writes has a pre-assigned
                        # port in _port_of.  A class absent from _port_of
                        # is one the classification did not count
                        # (cls == -1, outside the renameable ranges) and
                        # is skipped as before.
                        if not _is_fault and cls >= 0 and cls in _port_of:
                            w = _port_of[cls]
                            if cls == REG_CLASS_FFLAGS:
                                s.fflags_write[w](
                                    phys_reg, bundle.result_data[d].data
                                )
                            else:
                                s.rf_write[cls][w](
                                    phys_reg, bundle.result_data[d].data
                                )
                            if os.environ.get("BGE_DEBUG"):
                                print(
                                    f"[WB_RF_WRITE] sn={bundle.seqnum} "
                                    f"pr={phys_reg} cls={cls} "
                                    f"data=0x{bundle.result_data[d].data:x}",
                                    flush=True,
                                )
                    if not _is_fault and bundle.wbinfo.csr_write_valid:
                        # D9: fcsr-family CSR ops (csr_num ∈ {0x001, 0x002,
                        # 0x003}) SKIP wb_csr_write — their new value flows
                        # through the physical fflags chain (result_data[1] =
                        # new_csr_val → fflags_write port → fflags SRAM).
                        # ADR 0050: the committed value is exact at the
                        # arch-map-pointed phys reg (read via the mapped
                        # read); no CSRFile commit write exists. Non-fcsr
                        # CSR ops write the CSRFile directly as before
                        # (ADR 0011).
                        _is_fcsr_family = bundle.wbinfo.csr_num in (
                            0x001,
                            0x002,
                            0x003,
                        )
                        # Use new_csr_val (NEW CSR value = rs1) from WBInfo,
                        # NOT result_data[0].data (OLD CSR value for rd).
                        # FUPool populates wbinfo.new_csr_val from
                        # ExtractedResult.new_csr_val after CSR compute.
                        #
                        # ADR 0011 (2026-07-15): call signature extended
                        # from 2 args (csr_num, value) to 3 args (tid, csr_num,
                        # value) to support per-thread CSR state in CSRFileCL.
                        if not _is_fcsr_family:
                            # Defensive rdy guard (ADR 0011 extension,
                            # F2.1): never overwrite an occupied
                            # _pending_write slot. The single-slot ADR 0011
                            # rationale (CSR ops serialize, one in flight)
                            # makes this unreachable in the current
                            # MaxThreads=1 config; the guard hardens the
                            # call site so a slot race (e.g. cross-tid MT)
                            # degrades to a skipped write, not a silent
                            # overwrite of an already-buffered write.
                            if (
                                s.wb_csr_write.rdy.method is None
                                or s.wb_csr_write.rdy()
                            ):
                                s.wb_csr_write(
                                    bundle.tid,
                                    bundle.wbinfo.csr_num,
                                    bundle.wbinfo.new_csr_val,
                                )
                    # ADR-0057 §3: reports are Phase 1's job.  The body
                    # fires a bundle's handlers ONLY when Phase 1 has not
                    # emitted them (the report-emitted twins) — reachable
                    # for bundles Phase 1 never drains: non-branch
                    # mispredict carriers (no handler predicate fires for
                    # them anyway) and faulting mispredict branches whose
                    # corrective Phase 1 emitted are excluded by the flag;
                    # a faulting mispredict Phase 1 could not gate is
                    # impossible (the gate is checked before the mark).
                    # (_reported was computed at Phase-2 admission.)
                    if not _reported and bundle.branch_mispredict:
                        s._next_probe_b_wb_reports += 1
                        # R28+R29 (2026-07-13 fix): wb_mispredict CallerIfcCL
                        # removed — IEWCL (merged IEWControl) consumes via the
                        # G5 cfg_wb_mispredict_handler callable exclusively.
                        import os as _os

                        if _os.environ.get("BGE_DBG", ""):
                            print(
                                f"[WB_MISPREDICT] sn={bundle.seqnum} tid={bundle.tid}"
                                f" actual_target=0x{bundle.actual_target:x}"
                                f" branch_taken={bundle.branch_taken}"
                                f" squashed={bundle.squashed}",
                                flush=True,
                            )
                        _invoke_mispredict_handler(
                            bundle.seqnum,
                            bundle.tid,
                            bundle.actual_target,
                            bundle.branch_taken,
                            # P1: ROB slot identity for commit recovery.
                            bundle.rob_idx
                            if hasattr(bundle, "rob_idx")
                            else 0,
                            # SRE-cancel: epoch id for the commit cancel test.
                            getattr(bundle, "sre_id", -1),
                        )
                    # ADR-0048 P2.2: report EVERY resolved branch, correct
                    # included -- training is no longer a mispredict-only event.
                    # `not squashed` is the wrong-path filter the pre-scan above
                    # already computed (a completion younger than the oldest
                    # mispredict is marked squashed), so a flushed branch never
                    # becomes a resolve.  `not fault_detect` because a faulting
                    # branch never established its direction: FUPool deliberately
                    # leaves branch_mispredict clear for it and the trap owns the
                    # redirect (`fu_pool_cl.py:1330-1341`).
                    if not _reported and (
                        bundle.is_branch
                        and not bundle.squashed
                        and not bundle.fault_detect
                    ):
                        _invoke_resolve_handler(
                            bundle.tid,
                            bundle.rob_idx,
                            bundle.branch_taken,
                            bundle.actual_target,
                            bundle.branch_mispredict,
                        )
                    if bundle.fault_detect:
                        s.wb_fault(
                            bundle.seqnum,
                            bundle.tid,
                            bundle.fault_type,
                        )
                    # Populate batched ROB update slot. The ROB reads:
                    #   valid, seqnum, set_completed, set_can_commit, fault,
                    #   misc_reg_val. Other fields (dest_reg, result,
                    #   branch_*, effective_addr) are populated for
                    #   completeness but not currently consumed by ROB.
                    # Revision 6a-2 (2026-08-29, rv64ua lrsc): an SC's
                    # FU-result path sets NO can_commit. The executed-time
                    # store bypass for an SC (is_sc=True, dest_count=0,
                    # sc_bypass=True) is exactly that FU-result path — the
                    # ROB slot stays invalid so the entry keeps
                    # robhi_executed=False and the canonical non-spec
                    # release gate (A) at the head stays reachable. The
                    # SC's ROB completion comes from its SQ writeback ack
                    # (the dest-writing load vehicle, is_sc=True,
                    # dest_count=1), which passes this guard.
                    # CL-3 fix (2026-11-28): the skip keys on sc_bypass,
                    # not on dest_count alone — a dest-less SC completion
                    # vehicle (SQ ack or SC-failure fast-complete with
                    # dest_valid=False) also converts with dest_count=0
                    # but carries sc_bypass=False and MUST mark the ROB;
                    # keying on dest_count suppressed it and wedged the
                    # ROB head. Bundle processing (processed flags /
                    # in-flight counters) continues unchanged — only the
                    # ROB marking is suppressed, and only for the bypass.
                    if not (
                        bundle.is_sc and bundle.dest_count == 0 and bundle.sc_bypass
                    ):
                        _rob_update.wb_rob_update_valid[_wb_slot] = True
                        _rob_update.wb_rob_update_seqnum[_wb_slot] = (
                            bundle.seqnum
                        )
                        # P1 (plan-set 2026-09-05): the ROB matches this
                        # update on (tid, rob_idx); seqnum stays populated
                        # for traces.
                        _rob_update.wb_rob_update_rob_idx[_wb_slot] = (
                            bundle.rob_idx
                            if hasattr(bundle, "rob_idx")
                            else 0
                        )
                        _rob_update.wb_rob_update_tid[_wb_slot] = bundle.tid
                        _rob_update.wb_rob_update_set_completed[_wb_slot] = (
                            True
                        )
                        _rob_update.wb_rob_update_set_can_commit[_wb_slot] = (
                            True
                        )
                    if bundle.fault_detect:
                        # DECISION 1 (F3): memory translation faults carry a
                        # full FaultInfo descriptor (mcause/mtval/mtval2/
                        # mtinst) from the LSQ — use it so mtval is the
                        # faulting VA (no longer always 0).  FUPool faults
                        # (fault_info empty) fall back to the legacy behavior:
                        # actual_target in fault_addr so Commit can use it as
                        # redirect PC for return-from-trap instructions
                        # (mret/sret/mnret). For ecall/ebreak, actual_target
                        # is 0 (redirect uses mtvec instead).
                        _bundle_fi = getattr(bundle, "fault_info", None)
                        # G10-6 (2026-09-30): guard the FUPool fallback
                        # below. Contract: fault_detect with empty/invalid
                        # fault_info means an FU-sourced fault (ALU/CSR).
                        # An LSQ fire site that forgets fault_info would
                        # land in the fallback SILENTLY (fault_addr
                        # semantics wrong, no error) -- batch-11's
                        # lq_core:2939 lesson. Count always; print/raise
                        # under PYO3_LSQ_WBCHK.
                        if os.environ.get("PYO3_LSQ_WBCHK", "") and (
                            _bundle_fi is None or not _bundle_fi.fault_valid
                        ):
                            s._next_fu_fallback_hits += 1
                            _wbchk = os.environ["PYO3_LSQ_WBCHK"]
                            if _wbchk == "strict":
                                raise AssertionError(
                                    "WBCHK: FUPool-fallback fault "
                                    f"seqnum={bundle.seqnum} "
                                    f"fault_type={bundle.fault_type}"
                                )
                            print(
                                "[WBCHK] FUPool-fallback fault: "
                                f"seqnum={bundle.seqnum} "
                                f"fault_type={bundle.fault_type}",
                                flush=True,
                            )
                        # R32: write the pre-allocated per-slot FaultInfo
                        # (WBToROBUpdate's default_factory builds one fresh
                        # FaultInfo per slot for THIS cycle's batch) instead
                        # of constructing a new object. _wb_slot is unique
                        # per processed completion within the cycle and the
                        # slot is never re-written after the fire, so the
                        # ROB reference stored downstream stays frozen.
                        _fi = _rob_update.wb_rob_update_fault[_wb_slot]
                        _fi.fault_valid = True
                        if _bundle_fi is not None and _bundle_fi.fault_valid:
                            _fi.fault_code = _bundle_fi.fault_code
                            _fi.fault_addr = _bundle_fi.fault_addr
                            _fi.fault_addr2 = _bundle_fi.fault_addr2
                            _fi.fault_inst = _bundle_fi.fault_inst
                        else:
                            # FUPool-computed fault (no LSQ FaultInfo):
                            # fault_code = fault_type. fault_addr carries the
                            # ARCHITECTURAL tval.
                            # F1 (grill Q2, 2026-11-18): the 2026-08-24 "keep
                            # it 0 so the tests' mtvec handlers skip the mtval
                            # comparison" accommodation is OVERTURNED (ADR
                            # 0013 D9 Spike parity — Spike writes tval
                            # unconditionally). The execute-time fault
                            # producers (fu_pool_cl.py) stamp the per-class
                            # tval into bundle.fault_info.fault_addr at
                            # detection (illegal → insn encoding, breakpoint
                            # → PC/EA, misaligned fetch → target, ECALL /
                            # interrupts → 0) and it is forwarded VERBATIM
                            # here; Commit's head-time generator writes
                            # mtval/stval unconditionally.
                            # The fault_type==0 return-target overloading of
                            # fault_addr STAYS: mret/sret/mnret carry the
                            # mepc/sepc return target here and Commit
                            # redirects to it (untangling the overloading is
                            # out of scope — spec annotation at merge).
                            _fi.fault_code = bundle.fault_type
                            _fi.fault_addr = (
                                bundle.actual_target
                                if bundle.fault_type == 0
                                else getattr(_bundle_fi, "fault_addr", 0)
                            )
                    _rob_update.wb_rob_update_branch_taken[_wb_slot] = (
                        bundle.branch_taken
                    )
                    # D9: forward the fflags dest value (8-bit fcsr composite)
                    # so the ROB can carry it to Commit for the architectural
                    # CSRFile write. FUPool set the fflags dest's result_data
                    # to od[fflags_src] | flags (FPU) or new_csr_val (CSR).
                    # The fflags dest is located by its phys-reg class — it
                    # sits at dest[1] for FPU ops and at dest[0] for CSR ops
                    # whose rd==x0 was compacted by the decode injection.
                    # R_FV02: bound by cfg max dest regs, guard on
                    # bundle.dest_count (same idiom as lines 806-807).
                    for _fd in range(s.cfg_max_dest_regs):
                        if _fd >= bundle.dest_count:
                            break
                        _fdf = bundle.wbinfo.dest_phys_reg[_fd]
                        if (
                            P.FlatIndexBase_FFlags
                            <= _fdf
                            < P.FlatIndexBase_Misc
                        ):
                            _rob_update.wb_rob_update_fflags_val[_wb_slot] = (
                                bundle.result_data[_fd].data & 0xFF
                            )
                            break
                        import os as _os_ffw

                        if _os_ffw.environ.get("BGE_DEBUG"):
                            print(
                                f"[WB_FFLAGS_VAL] sn={bundle.seqnum} "
                                f"val=0x{bundle.result_data[1].data & 0xFF:x}",
                                flush=True,
                            )
                    _rob_update.wb_rob_update_branch_mispredict[_wb_slot] = (
                        bundle.branch_mispredict
                    )
                    _rob_update.wb_rob_update_effective_addr[_wb_slot] = (
                        bundle.eff_addr
                    )
                    # ADR 0040 §4 (FINAL DESIGN) + plan-set 2026-08-24
                    # (head-time trap generator): WB only FORWARDS the
                    # FUPool-computed per-CSR trap/return update dict
                    # (Mechanism 1 — returns mret/sret/mnret; the exception
                    # dict compute is deleted from FUPool) so the ROB can
                    # carry it to the head. Exceptions (fault_code>0) build
                    # their per-CSR dict AT THE ROB HEAD in Commit (from the
                    # recorded FaultInfo + fault PC + committed CSR state) —
                    # WB no longer builds a dict for LSQ-detected faults
                    # (the old `_bfi2` builder is deleted). Copied (not
                    # aliased) — the completion buffer entry may be reused.
                    _trap_d = (
                        dict(bundle.trap_updates)
                        if bundle.trap_updates
                        else None
                    )
                    _rob_update.wb_rob_update_trap_updates[_wb_slot] = _trap_d
                    # Populate dest_reg + result arrays for the slot
                    for d in range(s.cfg_max_dest_regs):
                        if d < bundle.dest_count:
                            flat = bundle.wbinfo.dest_phys_reg[d]
                            _rob_update.wb_rob_update_dest_reg[_wb_slot][d] = (
                                # cl_check: allow=R32
                                PhysRegId(flat_index=flat)
                            )
                            _rob_update.wb_rob_update_result[_wb_slot][d] = (
                                bundle.result_data[d].data
                            )
                    _wb_slot += 1
                    _non_squashed_count += 1
                    # R15: buffer to pending → committed by @update_ff
                    s.pending_completion_processed[slot] = True

            # Only fire when at least one non-squashed completion populated
            # a valid slot in the update (squashed-only cycles skip the call).
            if _non_squashed_count > 0:
                # ADR-0057 (Supersessions): wb_rob_update_size is restated
                # as the VALID-SLOT count (the compacted _wb_slot) — the
                # old processed count also counted squashed bundles,
                # which occupy no slot in the update.
                _rob_update.wb_rob_update_size = _wb_slot
                s.wb_rob_update(_rob_update)

            # D9 (2026-08-10): the D3 OR-accrual path (bundle.fp_flags →
            # WB _fp_flags_or → csr_read + wb_csr_write) is REMOVED. The
            # fflags OR-accrual now happens at the FUPool, writing the
            # renamed fflags phys dest (result_data[1]); ADR 0050: the
            # committed value is read via the arch-map mapped read (no
            # CSRFile commit write). The _fp_flags_or accumulator is gone.

        s.up_process = up_process

        # -------------------------------------------------------------------
        # @update_ff: apply inserts, clear processed, commit counters
        # WB-NEW-1: inserts applied here (sole writer of state_*).
        # -------------------------------------------------------------------
        @update_ff
        def up_clear():
            if s.reset:
                s.state_completion_buf = _make_completion_buf()
                s.next_completion_buf = _make_completion_buf()
                s.state_completion_processed = [False] * s.cfg_max_width
                s.pending_completion_processed = [False] * s.cfg_max_width
                s.state_next_slot = 0
                # R17: the ADR-0057 §3 classification/list state mirrors
                # its construct initializers exactly.
                s.state_bundle_class_mask = [0] * s.cfg_max_width
                s.state_bundle_is_branch = [False] * s.cfg_max_width
                s.state_report_emitted = [False] * s.cfg_max_width
                s.pending_report_emitted = [False] * s.cfg_max_width
                s.state_cand_list = []
                s.state_blist = []
                for _tid in range(s.cfg_max_threads):
                    s.state_blist.append([])
                s.state_class_cand_count = [0] * s.cfg_num_reg_classes
                s.state_free_slots = []
                for _sl in range(s.cfg_max_width - 1, -1, -1):
                    s.state_free_slots.append(_sl)
                s.state_insert_drop_count = 0
                s.state_in_flight_count = [0] * s.cfg_max_threads
                s.state_squash_boundary = [0] * s.cfg_max_threads
                s.state_squash_max_seqnum = [0] * s.cfg_max_threads
                s.state_squash_pos = [None] * s.cfg_max_threads
                s.state_squash_max_pos = [None] * s.cfg_max_threads
                # P2 (b): reset the walk-active hold level.
                s.state_rob_squash_hold = [False] * s.cfg_max_threads
                s.pending_rob_squash_hold_flag = [False] * s.cfg_max_threads
                # R17: reset value matches construct init ([None]*cfg_max_width).
                # .clear() empties the list so len() tracks the actual item
                # count at runtime (matches the construct .clear() pattern).
                s._state_pending_completion_inserts = [None] * s.cfg_max_width
                s._state_pending_completion_inserts.clear()
                s.pending_issued = [0] * s.cfg_max_threads
                s.pending_complete = [0] * s.cfg_max_threads
                s.pending_squash_boundary = [0] * s.cfg_max_threads
                s.pending_squash_max_seqnum = [0] * s.cfg_max_threads
                s.pending_squash_pos = [None] * s.cfg_max_threads
                s.pending_squash_max_pos = [None] * s.cfg_max_threads
                # R17: diag counters written by up_process (@update_once).
                s._next_probe_b_wb_reports = 0
                s._next_fu_fallback_hits = 0
            else:
                s.state_completion_buf = (
                    s.next_completion_buf
                )  # commit next_ -> state_
                # ---- 0. P2 (b): commit the walk-active level ----
                # Committed FIRST so step 5's auto-clear gate sees the level
                # latched from LAST cycle's bus delivery (the pending flag is
                # stable across the ff phase).
                for tid in range(s.cfg_max_threads):
                    s.state_rob_squash_hold[tid] = (
                        s.pending_rob_squash_hold_flag[tid]
                    )
                # ---- 1. Apply pending inserts → state_completion_buf ----
                # R_FV02: use cfg_max_width bound (compile-time constant), not len()
                #
                # BUGFIX (rv64ui-p-bge): If ic_squash fired THIS cycle
                # (pending_squash_boundary[tid] > 0), mark bundles in
                # pending_completion_inserts that are YOUNGER than the
                # boundary as squashed (P7: by allocation position,
                # `alloc_no > pending_squash_pos[tid]`; the pre-P7 spelling
                # was `seqnum > boundary`). These bundles were in the FUPool
                # pipeline BEFORE the squash — they are pre-squash
                # (wrong-path) completions. Without this, they arrive in
                # state_completion_buf with squashed=False in the next
                # cycle, and up_process fires their mispredict BEFORE
                # the ic_squash's boundary is committed. Post-squash
                # (redirect-path) bundles arrive in LATER cycles, when
                # pending_squash_boundary has been cleared (step 4),
                # so they are NOT affected.
                n_inserts = len(s._state_pending_completion_inserts)
                # R_FV04/R_FV08: removed BGE_DEBUG ListComps + print() calls
                # (comprehensions and print() are forbidden in @update_ff).
                for pi in range(s.cfg_max_width):
                    if pi >= n_inserts:
                        break
                    bundle = s._state_pending_completion_inserts[pi]
                    _btid = bundle.tid
                    if s.pending_squash_pos[_btid] is None:
                        # P7: an active seqnum window without its position
                        # twin is a hard error (idle windows skip harmlessly).
                        if s.pending_squash_boundary[_btid] > 0:
                            raise RuntimeError(
                                "P7: WB insert-mark active window without "
                                "its position twin — the seqnum fallback "
                                "was removed by directive"
                            )
                        # P2 (c): while the thread's walk is active the HELD
                        # state window spans the insert-mark too — a
                        # pre-squash bundle completing during the walk is
                        # marked here even after the 1-cycle pending window
                        # has passed.  The upper bound makes this safe:
                        # post-squash bundles have alloc > tail_pos
                        # (positions are monotone).
                        if (
                            s.state_rob_squash_hold[_btid]
                            and s.state_squash_pos[_btid] is not None
                            and s.state_squash_pos[_btid]
                            < getattr(bundle, "alloc_no", -1)
                            <= s.state_squash_max_pos[_btid]
                        ):
                            bundle.squashed = True
                    else:
                        # P7: position-domain insert mark.
                        if getattr(bundle, "alloc_no", -1) > (
                            s.pending_squash_pos[_btid]
                        ):
                            bundle.squashed = True
                    # ADR-0057 §3 + Supersessions: placement pops the
                    # free-slot stack (which holds exactly the invalid
                    # slots).  A full buffer is an explicit, COUNTED drop
                    # point (state_insert_drop_count — the zero-count
                    # diagnostic), replacing the old silent fall-through.
                    _placed = False
                    for _try in range(s.cfg_max_width):
                        if not s.state_free_slots:
                            break
                        idx = s.state_free_slots.pop()
                        if s.state_completion_buf[idx].valid:
                            # Stale stack entry (the stack invariant
                            # makes this unreachable); discard and retry.
                            continue
                        s.state_completion_buf[idx] = bundle
                        s.state_completion_processed[idx] = False
                        s.state_next_slot = (idx + 1) % s.cfg_max_width
                        # --- ADR-0057 §3: classification, once, here ---
                        # Effective class mask with the fault derivation
                        # folded in (faulting → empty mask → Control)
                        # and the dest-valid derivation folded in (only
                        # dests below dest_count, the producers'
                        # dest-valid-bit result, contribute).
                        _fi_c = getattr(bundle, "fault_info", None)
                        _fault_c = bundle.fault_detect or (
                            _fi_c is not None and _fi_c.fault_valid
                        )
                        _mask_c = 0
                        if not _fault_c:
                            for _d in range(s.cfg_max_dest_regs):
                                if _d >= bundle.dest_count:
                                    break
                                _cls_c = s._class_of_phys_reg(
                                    bundle.wbinfo.dest_phys_reg[_d]
                                )
                                if _cls_c >= 0:
                                    _mask_c |= 1 << _cls_c
                        s.state_bundle_class_mask[idx] = _mask_c
                        s.state_bundle_is_branch[idx] = bool(
                            bundle.is_branch
                        )
                        s.state_report_emitted[idx] = False
                        s.pending_report_emitted[idx] = False
                        # --- candidate lists (appended here; the
                        # phases sort their per-pass walks) ---
                        s.state_cand_list.append(idx)
                        if bundle.is_branch:
                            s.state_blist[bundle.tid].append(idx)
                        for _cls_c in range(s.cfg_num_reg_classes):
                            if _mask_c & (1 << _cls_c):
                                s.state_class_cand_count[_cls_c] += 1
                        _placed = True
                        break
                    if not _placed:
                        s.state_insert_drop_count += 1
                # Overflow inserts (n_inserts > cfg_max_width) are
                # discarded by the clear below; ADR-0057 counts them at
                # the same explicit drop point instead of silently.
                if n_inserts > s.cfg_max_width:
                    s.state_insert_drop_count += (
                        n_inserts - s.cfg_max_width
                    )
                s._state_pending_completion_inserts.clear()

                # ---- 2. Commit pending processed → state ----
                # Track just-committed slots so step 3 clears the buf but
                # keeps state_completion_processed observable for one tick.
                _just_committed = [False] * s.cfg_max_width
                for slot in range(s.cfg_max_width):
                    if s.pending_completion_processed[slot]:
                        s.state_completion_processed[slot] = True
                        s.pending_completion_processed[slot] = False
                        _just_committed[slot] = True
                    # ADR-0057 §3: commit the report-emitted twin pair
                    # with the same discipline as the processed pair.
                    if s.pending_report_emitted[slot]:
                        s.state_report_emitted[slot] = True
                        s.pending_report_emitted[slot] = False

                # ---- 3. Clear processed slots ----
                # Buf is always cleared; state_completion_processed is only
                # cleared for slots committed in a PREVIOUS tick (not just-committed).
                for slot in range(s.cfg_max_width):
                    if s.state_completion_processed[slot]:
                        if s.state_completion_buf[slot].valid:
                            # ADR-0057 §3: freeing a slot resets its
                            # classification, drops it from the candidate
                            # lists, and returns it to the free-slot
                            # stack.  Guarded on valid so the second
                            # step-3 pass over a just-committed slot
                            # (whose flag stays set one extra tick) does
                            # not free it twice.
                            _mask_x = s.state_bundle_class_mask[slot]
                            for _cls_x in range(s.cfg_num_reg_classes):
                                if _mask_x & (1 << _cls_x):
                                    s.state_class_cand_count[_cls_x] -= 1
                            s.state_bundle_class_mask[slot] = 0
                            _was_branch = s.state_bundle_is_branch[slot]
                            _btid_x = s.state_completion_buf[slot].tid
                            s.state_bundle_is_branch[slot] = False
                            s.state_report_emitted[slot] = False
                            s.pending_report_emitted[slot] = False
                            if slot in s.state_cand_list:
                                s.state_cand_list.remove(slot)
                            if _was_branch and slot in s.state_blist[_btid_x]:
                                s.state_blist[_btid_x].remove(slot)
                            s.state_free_slots.append(slot)
                        s.state_completion_buf[slot] = _empty_bundle()
                        if not _just_committed[slot]:
                            s.state_completion_processed[slot] = False

                # ---- 3. Apply counter deltas ----
                for tid in range(s.cfg_max_threads):
                    s.state_in_flight_count[tid] += (
                        s.pending_issued[tid] - s.pending_complete[tid]
                    )
                    s.pending_issued[tid] = 0
                    s.pending_complete[tid] = 0

                # ---- 4. Apply squash boundary ----
                for tid in range(s.cfg_max_threads):
                    if s.pending_squash_boundary[tid] > 0:
                        s.state_squash_boundary[tid] = (
                            s.pending_squash_boundary[tid]
                        )
                        s.state_squash_max_seqnum[tid] = (
                            s.pending_squash_max_seqnum[tid]
                        )
                        s.state_squash_pos[tid] = s.pending_squash_pos[tid]
                        s.state_squash_max_pos[tid] = (
                            s.pending_squash_max_pos[tid]
                        )
                        s.pending_squash_boundary[tid] = 0
                        s.pending_squash_max_seqnum[tid] = 0
                        s.pending_squash_pos[tid] = None
                        s.pending_squash_max_pos[tid] = None

                # ---- 5. Auto-clear squash boundary when drained ----
                # P2 (b): NOT while the thread's squash walk is active — the
                # window is HELD until the thread leaves ROBSquashing (no
                # auto-clear on in-flight drain).  Safe: positions are
                # monotone, so a post-squash completion (alloc > max_pos,
                # the ROB tail at squash time) never falls inside the window.
                for tid in range(s.cfg_max_threads):
                    if (
                        s.state_in_flight_count[tid] == 0
                        and not s.state_rob_squash_hold[tid]
                    ):
                        has_pending = False
                        for slot in range(s.cfg_max_width):
                            buf = s.state_completion_buf[slot]
                            if buf.valid and buf.tid == tid:
                                has_pending = True
                                break
                        if not has_pending:
                            s.state_squash_boundary[tid] = 0
                            s.state_squash_max_seqnum[tid] = 0
                            s.state_squash_pos[tid] = None
                            s.state_squash_max_pos[tid] = None

        s.up_clear = up_clear

        s.add_constraints(
            M(s.fu_complete) < U(up_process),
            M(s.fu_complete.rdy) < U(up_process),
            M(s.ro_inst_issued_int) < U(up_process),
            M(s.ro_inst_issued_int.rdy) < U(up_process),
            M(s.ic_squash) < U(up_process),
            M(s.ic_squash.rdy) < U(up_process),
            M(s.lsq_execute_resp) < U(up_process),
            M(s.lsq_execute_resp.rdy) < U(up_process),
            M(s.direct_complete) < U(up_process),
            M(s.direct_complete.rdy) < U(up_process),
            # bypass_query scans pending_completion_inserts (written by
            # fu_complete/lsq_execute_resp/direct_complete same-cycle) for
            # same-cycle value bypass. M<M is required: the producer's
            # completion method must run before the consumer's bypass_query.
            # The cycle with FUPool (U(RO) < U(up_fire) < U(RO)) is broken
            # by registering pending_fast_path_completes in FUPool via @update_ff.
            M(s.fu_complete) < M(s.bypass_query),
            M(s.fu_complete) < M(s.bypass_query_int),
            M(s.fu_complete) < M(s.bypass_query_float),
            M(s.fu_complete) < M(s.bypass_query_branch),
            M(s.fu_complete) < M(s.bypass_query_vector),
            M(s.fu_complete) < M(s.bypass_query_mem),
            M(s.lsq_execute_resp) < M(s.bypass_query),
            M(s.lsq_execute_resp) < M(s.bypass_query_int),
            M(s.lsq_execute_resp) < M(s.bypass_query_float),
            M(s.lsq_execute_resp) < M(s.bypass_query_branch),
            M(s.lsq_execute_resp) < M(s.bypass_query_vector),
            M(s.lsq_execute_resp) < M(s.bypass_query_mem),
            M(s.direct_complete) < M(s.bypass_query),
            M(s.direct_complete) < M(s.bypass_query_int),
            M(s.direct_complete) < M(s.bypass_query_float),
            M(s.direct_complete) < M(s.bypass_query_branch),
            M(s.direct_complete) < M(s.bypass_query_vector),
            M(s.direct_complete) < M(s.bypass_query_mem),
            # R3b: per-cluster direct_complete_<c> — the ONLY safe edges are
            # M < U(up_process) so WB's F3 scan sees the same-cycle insert.
            # M<M edges (e.g. M(dc_<c>) < M(bq_<c>)) are VERBOTEN: the five
            # bypass_query_<c> ports SHARE the _bypass_query_method object,
            # so an M<M edge from dc_<c> fans out through the shared method
            # to ALL clusters' up_process (method_blks[shared] = all 5 RO's),
            # closing a complete-digraph cycle → UpblkCyclicError.  The
            # same-cycle value-bypass ordering is not load-bearing for
            # direct_complete bundles (NoNeedFU / pre-exec-fault /
            # predicate-false carry no real dest data).
            *(
                c
                for _c in ("int", "float", "branch", "vector", "mem")
                for c in (
                    M(getattr(s, f"direct_complete_{_c}")) < U(up_process),
                    M(getattr(s, f"direct_complete_{_c}").rdy) < U(up_process),
                )
            ),
        )

    def _class_of_phys_reg(s, flat_index):
        # D9: the last renameable class (FFlags) is followed by Misc, so
        # its slice extends to P.FlatIndexBase_Misc. All other classes are
        # bounded by the next class's base (which now includes FFlags).
        for cls in range(s.cfg_num_reg_classes):
            base = s.cfg_flat_index_bases[cls]
            if cls + 1 < s.cfg_num_reg_classes:
                upper = s.cfg_flat_index_bases[cls + 1]
            else:
                upper = P.FlatIndexBase_Misc
            if base <= flat_index < upper:
                return cls
        return -1

    def line_trace(s):
        return "WriteBackCL"
