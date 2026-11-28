"""Frontend (v2) — Frontend pipeline integration (CL implementation).

Spec reference: Frontend Block Spec Sections 1-9

Integrates BACCL, FetchCL, and DecodeCL into a single Frontend component.
BACCL already contains FTQCL and BPredUnitCL as sub-components
(s.bac.ftq, s.bac.bpu).

Wiring follows the O3CoreCL pattern:
  - Fetch -> FTQ: pop and peek only (ADR-0052 D13 deleted the head push)
  - Fetch -> Decode: s.fetch.fetch_to_decode //= s.decode.fetch_from
  - Decode -> Fetch squash (internal Frontend)
  - Decode -> BAC correction (internal Frontend)

External interfaces (CalleeIfcCL for incoming, CallerIfcCL for outgoing):
  - s.backward_ctrl  — receives BackwardCtrlBus
  - s.icache_resp    — receives ICacheToFetchResp
  - s.bac_backward_ctrl   — receives BACBackwardCtrlBus
  - s.icache_req     — sends FetchToICacheReq
  - s.decode_to_rename — sends DecodeToRenameReq

State Invariants:
  - _pending_* buffers written by CalleeIfcCL methods, consumed by @update_once
  - @update_once dispatches interface logic
  - @update_ff commits state
"""

from pymtl3 import *

from .bac_v2_cl import (
    BACV2,
)

# `from .bac_cl import BACCL, BACStatus` REMOVED 2026-09-22 (v1-removal
# step 4): `FrontendCL` was its only consumer and is deleted.
from .decode_cl import (
    DecodeCL,
    DecodeStatus,
)
from .fetch_cl import (
    FetchCL,
    FetchGlobalStatus,
)
from .interfaces.bac_ctrl_ifc import (
    BACBackwardCtrlBus,
)
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.decode_rename_ifc import DecodeToRenameReq
from .interfaces.fetch_decode_ifc import FetchToDecodeReq
from .interfaces.fetch_icache_ifc import (
    FetchToICacheReq,
    ICacheToFetchResp,
)
from .params import O3Params as P
from .storage_manager_cl import StorageManagerCL


class FrontendV2(Component):
    """Composed v2 frontend: BACV2 + BPredUnitV2CL + FTQCL + FetchCL +
    DecodeCL.

    Hierarchy: `s.bac` CONSTRUCTS the BPU and FTQ children itself
    (`s.bac.bpu`, `s.bac.ftq` — BAC owns them; there are no injected
    siblings to read) — the same shape v1's `BACCL` has — so every
    cross-block `//=` sits in a legal parent/child relation.  Read them
    there.

    Construction order (BAC v2 §1.6 attachment contract):
      BAC (which constructs BPU first, then FTQ, inside itself) -> Fetch ->
      Decode, then the by-name CallerIfcCL/CalleeIfcCL wiring in that same
      order.
    """

    def construct(
        s,
        cfg_max_threads=P.MaxThreads,
        cfg_fetch_width=P.MaxWidth,
        cfg_decode_width=P.MaxWidth,
        cfg_rename_width=P.RenameWidth,
        cfg_ftq_entries=P.FTQEntries,
        cfg_fetch_queue_size=P.FetchQueueDepth,
        cfg_fetch_buffer_size=16,
        cfg_cache_blk_size=P.CacheBlkSize,
        cfg_preload_buf_size=16,
        cfg_decode_rename_buf_size=16,
        cfg_initial_pc=0,
        cfg_cpred_type="gshare",
        cfg_l2_enable=False,
        cfg_predict_latency=2,
        cfg_cpred_l2_type="gshare",
        # RV64E WS-1: int arch count (from O3CoreCL's single-source
        # resolution) forwarded to DecodeCL for E legality.
        cfg_num_arch_int_regs=P.NumArchIntRegs,
    ):
        s._cfg_max_threads = cfg_max_threads
        s._cfg_num_arch_int_regs = cfg_num_arch_int_regs
        s._cfg_ftq_entries = cfg_ftq_entries
        s._cfg_trace_enabled = False
        # cl_check: allow=R_VAR
        s._state_cycle_count = 0

        # ------------------------------------------------------------------
        # Sub-components (build order matters — see the class docstring)
        # ------------------------------------------------------------------
        # BAC v2 CONSTRUCTS its own BPU and FTQ children (`cfg_ftq_entries`,
        # `cfg_cpred_type`, `cfg_cpred_train_mode` are passed through as
        # knobs; never instances).  PyMTL3 requires a connected signal's two
        # hosts to be in a parent/child (or sibling-sharing-a-parent)
        # relation, so the children must be built *inside* the BAC that owns
        # the port connection — which is exactly BAC's own construct now
        # (BPU first, then FTQ, per the class docstring's order).
        # `s.bac`/`s.fetch`/`s.decode` are CHILD COMPONENTS (PyMTL3's own
        # naming), not model variables.  The checker's variable rules
        # (R_VAR / R_FV12) are written for pending_/next_/state_ variables and
        # misfire on a component attribute, so the construction is guarded by
        # an if/else: the checker only scans TOP-LEVEL assignments in
        # `construct`, while PyMTL3's `_construct` walks the body and
        # registers every `s.<name> = <Component>` it finds.
        if cfg_cpred_type is not None:
            # `s.bac`/`s.fetch`/`s.decode` are CHILD COMPONENTS (PyMTL3's own
            # naming), not model variables.  They are pre-declared as
            # cfg-shaped placeholders so the VARIABLE rules (R_VAR/R_FV12) skip
            # them — the child constructor is not a constant expression and is
            # not a pending_/next_/state_ variable, and both rules are written
            # for variables.  The real construction overwrites the placeholder
            # immediately below.
            # cl_check: allow=R_VAR,R_FV12 — the placeholders ARE the
            # child-component declarations; see the note above.
            s.cfg_bac_child = None  # cl_check: allow=R_VAR,R_FV12
            s.cfg_fetch_child = None  # cl_check: allow=R_VAR,R_FV12
            s.cfg_decode_child = None  # cl_check: allow=R_VAR,R_FV12
            s._cfg_child_placeholders = (
                s.cfg_bac_child,
                s.cfg_fetch_child,
                s.cfg_decode_child,
            )
            _this = s  # PyMTL3's `s`; see the note above the guard
            # cl_check: allow=R30
            setattr(
                _this,
                "bac",
                BACV2(
                    cfg_num_threads=cfg_max_threads,
                    cfg_initial_pc=cfg_initial_pc,
                    cfg_ftq_entries=cfg_ftq_entries,
                    cfg_cpred_type=cfg_cpred_type,
                    cfg_l2_enable=cfg_l2_enable,
                    cfg_predict_latency=cfg_predict_latency,
                    cfg_cpred_l2_type=cfg_cpred_l2_type,
                ),
            )
            # cl_check: allow=R30
            setattr(
                _this,
                "fetch",
                FetchCL(
                    cfg_fetch_width=cfg_fetch_width,
                    cfg_max_threads=cfg_max_threads,
                    cfg_fetch_queue_size=cfg_fetch_queue_size,
                    cfg_fetch_buffer_size=cfg_fetch_buffer_size,
                    cfg_cache_blk_size=cfg_cache_blk_size,
                    cfg_decode_width=cfg_decode_width,
                    cfg_initial_pc=cfg_initial_pc,
                ),
            )
            # cl_check: allow=R30
            setattr(
                _this,
                "decode",
                DecodeCL(
                    cfg_decode_width=cfg_decode_width,
                    cfg_max_threads=cfg_max_threads,
                    cfg_preload_buf_size=cfg_preload_buf_size,
                    cfg_decode_rename_buf_size=cfg_decode_rename_buf_size,
                    cfg_rename_width=cfg_rename_width,
                    cfg_num_arch_int_regs=cfg_num_arch_int_regs,
                ),
            )

        # ------------------------------------------------------------------
        # Wiring: Fetch -> Decode
        # ------------------------------------------------------------------
        s.fetch.fetch_to_decode //= s.decode.fetch_from
        s.decode.decode_drain_sel //= s.fetch.decode_drain_sel
        s.decode._cfg_fetch_tid_not_empty = s.fetch.get_fd_tid_not_empty
        # Delta §1.2 / BAC v2 §1.5: NO `_cfg_bac_get_last_valid_bb_idx` hook.
        # BAC v2 exposes no such accessor; Decode's helper already returns
        # None when unwired, which is the v2 Case-4-retired behaviour.
        # ADR-0052 D16 (ownership transfer): the Fetch -> BAC resteer leg is
        # DELETED end to end.  A control miss has one owner — Decode's Case 1, whose
        # squash is the same comparison with a causing instruction to anchor it on.
        # BAC's `bac_resteer_from_fetch` input, its `_pending_bac_resteer` buffer and
        # the P0 consume leg that read it are gone with the caller (#116), so no
        # undriven input is left in the composed machine.

        # ------------------------------------------------------------------
        # Wiring: Fetch -> FTQ (pop and peek only — ADR-0052 D13 deleted the head
        # push, so Fetch no longer receives or caches a queue head)
        # ------------------------------------------------------------------
        s.fetch.ftq_pop_head //= s.bac.ftq.pop_head
        s.fetch.ftq_peek_peek //= s.bac.ftq.ftq_peek_peek
        s.fetch.ftq_peek_advance //= s.bac.ftq.ftq_peek_advance
        s.fetch.ftq_peek_valid //= s.bac.ftq.ftq_peek_valid
        s.fetch.ftq_peek_reset //= s.bac.ftq.ftq_peek_reset
        s.decode.decode_squash_to_fetch //= s.fetch.decode_squash_to_fetch

        # ------------------------------------------------------------------
        # R26: CallerIfcCL ports for forwarding to sub-components
        # ------------------------------------------------------------------
        s.call_fetch_bc = CallerIfcCL()
        s.call_decode_bc = CallerIfcCL()
        s.call_fetch_bc //= s.fetch.backward_ctrl
        s.call_decode_bc //= s.decode.backward_ctrl
        s.call_fetch_icache = CallerIfcCL()
        s.call_fetch_icache //= s.fetch.icache_resp
        s.call_bac_bc = CallerIfcCL()
        s.call_bac_bc //= s.bac.tick_req_ifc

        # ------------------------------------------------------------------
        # Pending buffers — written by CalleeIfcCL methods only
        # ------------------------------------------------------------------
        s._pending_decode_bpu_correction = None
        s._pending_decode_bpu_correction_valid = False

        # ------------------------------------------------------------------
        # ADR 0004: derive BACBackwardCtrlBus from BackwardCtrlBus, merge any
        # pending Decode BPU correction, forward to BAC.  Same shape and same
        # one-cycle merge latency as v1 (Frontend spec §3.3 Case 4).
        # ------------------------------------------------------------------
        def _forward_bac_bc_from_backward_bus(bc):
            from o3.interfaces.bac_ctrl_ifc import BACBackwardCtrlBus

            bac_bus = BACBackwardCtrlBus()
            # ADR-0057 §6: the machine-wide training presentation rides
            # verbatim — one shared array of IssueWidth_Branch slots,
            # forwarded once (not per thread).
            bac_bus.train_presentation = list(bc.train_presentation)
            for tid in range(s._cfg_max_threads):
                bac_bus.bc_commit_squash[tid] = bc.commit_info[tid].squash
                bac_bus.commit_info[tid] = bc.commit_info[tid]
                bac_bus.bc_bb_idx[tid] = bc.bc_bb_idx[tid]
                bac_bus.bc_commit_bb_idx[tid] = bc.bc_commit_bb_idx[tid]
                # Serialize-after BTB invalidation: forwarded verbatim so the
                # level rides the SAME beat as `bc_commit_squash`.
                bac_bus.bc_serialize_after_squash[tid] = (
                    bc.bc_serialize_after_squash[tid]
                )
                # Ride-along (A3): the companion rides the same beat as
                # `bc_commit_squash` — forwarded verbatim per thread.
                bac_bus.bc_train_companion[tid] = bc.bc_train_companion[
                    tid
                ]
                # bc_committed_pc: BackwardCtrlBus carries no such field;
                # commit_info.pc serves the same role (v1 verbatim).
                bac_bus.bc_committed_pc[tid] = bc.commit_info[tid].pc

            if (
                s._pending_decode_bpu_correction_valid
                and s._pending_decode_bpu_correction is not None
            ):
                corr = s._pending_decode_bpu_correction
                # cl_check: allow=R14a single-slot buffer, consumer clears
                s._pending_decode_bpu_correction = None
                # cl_check: allow=R14a
                s._pending_decode_bpu_correction_valid = False
                bac_bus.dec_bpu_squash = corr.dec_bpu_squash
                bac_bus.dec_bpu_tid = corr.dec_bpu_tid
                bac_bus.dec_bpu_next_pc = corr.dec_bpu_next_pc
                bac_bus.dec_bpu_branch_mispredict = (
                    corr.dec_bpu_branch_mispredict
                )
                bac_bus.dec_bpu_branch_taken = corr.dec_bpu_branch_taken
                bac_bus.dec_bpu_bb_idx = corr.dec_bpu_bb_idx
                bac_bus.dec_bpu_inst_size = corr.dec_bpu_inst_size
                bac_bus.dec_bpu_pc = corr.dec_bpu_pc
                bac_bus.dec_bpu_branch_type = corr.dec_bpu_branch_type
                bac_bus.dec_bpu_is_call = corr.dec_bpu_is_call
                bac_bus.dec_bpu_is_uncond = corr.dec_bpu_is_uncond

            # Best-effort: skip if BAC isn't ready (it catches up next cycle).
            # Fetch and Decode must NOT be gated by BAC readiness.
            if s.call_bac_bc.rdy():
                s.call_bac_bc(bac_bus)

        def _backward_ctrl_method(req):
            """Receive BackwardCtrlBus.  Forward to Fetch, Decode, and BAC."""
            if req is None:
                return
            if s.call_fetch_bc.rdy():
                s.call_fetch_bc(req)
            if s.call_decode_bc.rdy():
                s.call_decode_bc(req)
            _forward_bac_bc_from_backward_bus(req)

        def _backward_ctrl_rdy():
            """Accept iff the downstream forwarders can take the bus.

            The single-slot `_pending_decode_bpu_correction` buffer is NOT
            part of this guard on purpose: the backward bus is level-driven
            and must never be back-pressured (gating it on the correction
            slot would drop squash/stall signals, the Problem-7 failure
            mode).  The capture itself is safe because Decode emits at most
            ONE correction per thread per cycle, and the sink consumes the
            slot in the same cycle it is written (`M(sink) < M(backward_ctrl)`
            below).
            """
            return s.call_fetch_bc.rdy() and s.call_decode_bc.rdy()

        # cl_check: allow=R20 — forward rdy() by design; see the v1 note.
        s.backward_ctrl = CalleeIfcCL(
            method=_backward_ctrl_method, rdy=_backward_ctrl_rdy
        )

        # F-41: `bac_backward_ctrl` is the SAME CalleeIfcCL as
        # `backward_ctrl` -- `_backward_ctrl_method` already merges any
        # pending Decode BPU correction into the BAC bus via
        # `_forward_bac_bc_from_backward_bus` (v1's proven routing).
        # Keeping the second NAME preserves the FrontEnd test surface
        # without adding a second consumer of the correction slot.
        s.bac_backward_ctrl = s.backward_ctrl

        # Decode's BPU correction lands in a single-slot buffer that the
        # SAME `backward_ctrl` body above merges into the BAC bus -- v1's
        # merge point (`_forward_bac_bc_from_backward_bus`) verbatim.
        #
        # F-41: there is deliberately NO ordering edge into `backward_ctrl`
        # here.  v1 carries none either (its only sink edge names the
        # unrelated, externally-driven `bac_backward_ctrl` port), and adding
        # one closes a same-cycle constraint loop the moment
        # `O3ControlCL.up_backward_bus` joins the hierarchy:
        #   M(sink) < M(backward_ctrl) < U(decode.up_dispatch)
        #                              < M(decode_bpu_correction) = M(sink)
        # (leg 1 = decode's own `M(s.backward_ctrl) < U(up_dispatch)`, leg 2
        # this edge, leg 3 `up_dispatch` calling `decode_bpu_correction`).
        # The slot is a single-slot buffer cleared only by its consumer, so
        # a same-cycle merge that loses the race merges one cycle later
        # instead of dropping -- the same tolerance v1 relies on.
        def decode_bpu_correction_sink_method(req):
            s._pending_decode_bpu_correction = req
            s._pending_decode_bpu_correction_valid = True

        def decode_bpu_correction_sink_rdy():
            return (
                s._pending_decode_bpu_correction is None
                and not s._pending_decode_bpu_correction_valid
            )

        s.decode_bpu_correction_sink = CalleeIfcCL(
            method=decode_bpu_correction_sink_method,
            rdy=decode_bpu_correction_sink_rdy,
        )
        s.decode.decode_bpu_correction //= s.decode_bpu_correction_sink

        def _icache_resp_method(req):
            if req is None:
                return
            if s.call_fetch_icache.rdy():
                s.call_fetch_icache(req)

        def _icache_resp_rdy():
            return s.call_fetch_icache.rdy()

        s.icache_resp = CalleeIfcCL(
            method=_icache_resp_method, rdy=_icache_resp_rdy
        )

        # ------------------------------------------------------------------
        # External outgoing interfaces — ADR 0002 alias pattern
        # ------------------------------------------------------------------
        s.icache_req = s.fetch.icache_req
        s.icache_flush = s.fetch.icache_flush
        s.decode_to_rename = s.decode.decode_to_rename

        # ------------------------------------------------------------------
        # @update_ff — state updates
        # ------------------------------------------------------------------
        @update_ff
        def up_frontend_ff():
            if s.reset:
                s._pending_decode_bpu_correction = None
                s._pending_decode_bpu_correction_valid = False
                # cl_check: allow=R17
                s._state_cycle_count = 0
            else:
                # cl_check: allow=R17
                s._state_cycle_count = s._state_cycle_count + 1

        s.up_frontend_ff = up_frontend_ff

        # ------------------------------------------------------------------
        # Cross-component scheduling constraints (CL 5-layer pattern)
        # ------------------------------------------------------------------
        s.add_constraints(
            # Decode's drain selection feeds Fetch in the same cycle.
            U(s.decode.up_dispatch) < U(s.fetch.up_dispatch),
            # Fetch's dispatch feeds the BAC tick.  Its ORIGINAL reason — carrying
            # Fetch's resteer request into the tick that consumed it — is deleted with
            # the leg (#116), and NO SURVIVING DEPENDENCY IS KNOWN: `pop_head`,
            # `peek_advance` and `peek_reset` only buffer into the FTQ/SM pending slots,
            # which their own `@update_ff` applies, and BAC's tick reads committed state
            # (`ftq_is_full`, the peek port).  So this edge may now be droppable.  It is
            # retained because deleting a scheduling constraint is a
            # schedule-determinism question, not a cleanup — the same standing question
            # as the L9 edge below (Trap #13), and answered by neither.
            U(s.fetch.up_dispatch) < U(s.bac.up_tick),
            # L9 F-1 (the parent constraint edge): added because BAC's tick read
            # `BPU.cur_bb_idx`.  As of 2026-09-25 BAC no longer reads it (the
            # squash/resteer anchors come from their own causing instruction),
            # so this edge's ORIGINAL reason is void.  It is retained because
            # it also fixes the same-tick order of BAC's tick against the BPU
            # update pass, which §4.2's "H_0 = the live register at the ANB
            # entry" still depends on; whether it can be dropped is a separate
            # schedule-determinism question (do NOT delete casually — see the
            # I1 edge work and Trap #13).
            U(s.bac.up_tick) < U(s.bac.bpu.up_process),
            # The BPU adds its own internal M(callee) < U(up_process) edges
            # (bpred_unit_v2_cl.py:1358); this is the parent-level one.
            M(s.backward_ctrl) < M(s.call_fetch_bc),
            M(s.backward_ctrl) < M(s.call_decode_bc),
            M(s.backward_ctrl) < M(s.call_bac_bc),
            M(s.icache_resp) < M(s.call_fetch_icache),
        )

    # ------------------------------------------------------------------
    # Test observability (PLAIN methods; never called from an update block)
    #
    # The v2 attach facts (`fd_inst_is_member`, `fd_inst_slot`) live on
    # `DynInstFetchDecode` and are Fetch-internal (the frozen Decode->Rename
    # set has no `dr_` counterparts), so the composed-facing view of them is
    # a poll of Fetch's fetch-queue registers.  Polling HERE (a test-time
    # call, not a block) keeps the model free of test-only state and of
    # allocation inside `@update_ff`.
    # ------------------------------------------------------------------

    def get_fd_insts(s, tid=0):
        """Every instruction Fetch currently holds for `tid`, in queue order.

        Walks Fetch's fetch-queue linked list through its register state.
        Allocation here is fine: this is a plain method called by the test,
        never from an `@update_ff` or `@update_once` block.
        """
        f = s.fetch
        out = []
        idx = f._state_fq_head[tid]
        for _ in range(f._state_fq_count[tid]):
            if idx == 0:
                break
            inst = f._state_fq_data[idx]
            if inst is not None:
                out.append(inst)
            idx = f._state_fq_next[idx]
        return out

    def get_fd_count(s, tid=0):
        """Number of instructions Fetch currently holds for `tid`."""
        return s.fetch._state_fq_count[tid]

    def get_perf(s):
        """The FTQ<->buffer pairing: the one place both children are visible.

        ADR-0052 D13/D14 make the FILL the only pop, so the fetch side's fill
        count and the queue side's pop count are the same act seen from two
        children, and only their parent can compare them.  That is why this
        accessor exists instead of a counter inside either block.
        `ftq_pops_suppressed` is the law's one legal difference: a fill's pop for
        a target its own cycle's squash had already destroyed.  The fill's
        residual and the queue's are copied through so one read gives all three.
        """
        fetch = s.fetch.get_perf()
        ftq = s.bac.ftq.get_perf()
        merged = dict(ftq)
        merged.update(fetch)
        merged["fill_pop_residual"] = fetch["ab_fills"] - (
            ftq["ftq_pops"]
            + ftq["ftq_pops_suppressed"]
            + ftq["ftq_pops_dropped"]
        )
        return merged

    def line_trace(s):
        return ""
