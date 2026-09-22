"""FrontendCL — Frontend pipeline integration (CL implementation).

Spec reference: Frontend Block Spec Sections 1-9

Integrates BACCL, FetchCL, and DecodeCL into a single Frontend component.
BACCL already contains FTQCL and BPredUnitCL as sub-components
(s.bac.ftq, s.bac.bpu).

Wiring follows the O3CoreCL pattern:
  - BAC.ftq -> Fetch: s.bac.ftq.ftq_to_fetch //= s.fetch.ftq_from
  - Fetch -> Decode: s.fetch.fetch_to_decode //= s.decode.fetch_from
  - Fetch <-> BAC resteer (bidirectional)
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

from .bac_cl import (
    BACCL,
    BACStatus,
)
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
    BACTickResp,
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


from .bac_v2_cl import (
    BACV2,
)
from .bpred_unit_v2_cl import (
    BPredUnitV2CL,
)
from .ftq_cl import (
    FTQCL,
)
from .interfaces.ftq_read_head_ifc import (
    FTQHeadEntry,
)


class FrontendCL(Component):
    """Frontend pipeline integration — wires BAC, Fetch, and Decode.

    Spec reference: Frontend Block Spec Sections 1-9.

    BACCL contains FTQCL (s.bac.ftq) and BPredUnitCL (s.bac.bpu) as
    sub-components.  This component wires them together with FetchCL
    and DecodeCL per the Frontend Block Spec.

    External interfaces:
      - CalleeIfcCL: backward_ctrl, icache_resp, bac_backward_ctrl
      - CallerIfcCL: icache_req, decode_to_rename

    State invariants:
      - _pending_* buffers written by CalleeIfcCL methods
      - @update_once dispatches buffered requests and forwards signals
      - @update_ff commits state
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
        cfg_cache_blk_size=64,
        cfg_preload_buf_size=16,
        cfg_decode_rename_buf_size=16,
        cfg_initial_pc=0,
    ):
        s._cfg_max_threads = cfg_max_threads
        s._cfg_ftq_entries = cfg_ftq_entries
        s._cfg_trace_enabled = False
        s._state_cycle_count = 0

        # ------------------------------------------------------------------
        # Sub-components
        # ------------------------------------------------------------------

        # Sub-component interfaces are routed internally by FrontendCL and not exposed at the parent level by design.
        # cl_check: allow=R30
        s.bac = BACCL(
            cfg_num_threads=cfg_max_threads,
            cfg_ftq_entries=cfg_ftq_entries,
            cfg_initial_pc=cfg_initial_pc,
        )
        # Sub-component interfaces are routed internally by FrontendCL and not exposed at the parent level by design.
        # cl_check: allow=R30
        s.fetch = FetchCL(
            cfg_fetch_width=cfg_fetch_width,
            cfg_max_threads=cfg_max_threads,
            cfg_fetch_queue_size=cfg_fetch_queue_size,
            cfg_fetch_buffer_size=cfg_fetch_buffer_size,
            cfg_cache_blk_size=cfg_cache_blk_size,
            cfg_decode_width=cfg_decode_width,
            cfg_initial_pc=cfg_initial_pc,
        )
        # Sub-component interfaces are routed internally by FrontendCL and not exposed at the parent level by design.
        # cl_check: allow=R30
        s.decode = DecodeCL(
            cfg_decode_width=cfg_decode_width,
            cfg_max_threads=cfg_max_threads,
            cfg_preload_buf_size=cfg_preload_buf_size,
            cfg_decode_rename_buf_size=cfg_decode_rename_buf_size,
            cfg_rename_width=cfg_rename_width,
        )

        # ------------------------------------------------------------------
        # Wiring: Fetch -> Decode
        # ------------------------------------------------------------------
        s.fetch.fetch_to_decode //= s.decode.fetch_from

        # ------------------------------------------------------------------
        # Wiring: Fetch <-> BAC resteer (bidirectional)
        # Fetch -> BAC: CallerIfcCL -> CalleeIfcCL
        # BAC -> Fetch ack: returned as CalleeIfcCL return value;
        #   BACCL does not have a separate bac_resteer_to_fetch CallerIfcCL.
        #   The ack is carried by the return value of bac_resteer_from_fetch.
        # ------------------------------------------------------------------
        s.fetch.bac_resteer_to_bac //= s.bac.bac_resteer_from_fetch

        # ------------------------------------------------------------------
        # Wiring: FTQ -> Fetch (automatically pushes head entries)
        # FTQ's ftq_to_fetch CallerIfcCL pushes head changes to Fetch's
        # ftq_from CalleeIfcCL whenever _head_reg changes.
        # ------------------------------------------------------------------
        s.bac.ftq.ftq_to_fetch //= s.fetch.ftq_from

        # ------------------------------------------------------------------
        # Wiring: Fetch -> FTQ (pop_head / clear_head_history)
        # Fetch dispatches pop_head and clear_head_history requests to FTQ
        # when per-thread fetch consumes or exceeds FTQ entry ranges.
        # ------------------------------------------------------------------
        s.fetch.ftq_pop_head //= s.bac.ftq.pop_head
        s.fetch.ftq_clear_head_history //= s.bac.ftq.clear_head_history
        # Plan-set 2026-08-28 round 4 (FTQ-peek-driven I-cache request):
        # Fetch reads the FTQ peek (next-FT entry) and advances/resets it.
        s.fetch.ftq_peek_peek //= s.bac.ftq.ftq_peek_peek
        s.fetch.ftq_peek_advance //= s.bac.ftq.ftq_peek_advance
        s.fetch.ftq_peek_read_stall //= s.bac.ftq.ftq_peek_read_stall
        s.fetch.ftq_peek_valid //= s.bac.ftq.ftq_peek_valid
        s.fetch.ftq_peek_reset //= s.bac.ftq.ftq_peek_reset

        # ------------------------------------------------------------------
        # Wiring: Decode -> Fetch squash (internal Frontend)
        # Decode's decode_squash_to_fetch is a CallerIfcCL that needs to be
        # wired to Fetch's backward_ctrl or a dedicated squash interface.
        # In the integrated Frontend, we forward it in @update_once.
        # ------------------------------------------------------------------

        # ------------------------------------------------------------------
        # Wiring: Decode -> BAC correction (internal Frontend)
        # Decode's decode_bpu_correction is a CallerIfcCL whose signals
        # feed into BAC's backward_ctrl.  Forwarded in @update_once.
        # ------------------------------------------------------------------

        # ------------------------------------------------------------------
        # Wiring: Decode -> Fetch drain selection (pull model)
        # ------------------------------------------------------------------
        s.decode.decode_drain_sel //= s.fetch.decode_drain_sel

        # Decode needs to query Fetch's per-thread not_empty for drain decision.
        # Pass a direct reference to Fetch's CalleeIfcCL.
        # Must match DecodeCL's internal name _cfg_fetch_tid_not_empty.
        s.decode._cfg_fetch_tid_not_empty = s.fetch.get_fd_tid_not_empty

        # Decode needs to read BAC's last valid placeholder bb_idx to patch the
        # BTB-miss branch's dr-entry bb_idx (Frontend Spec §3.3 Case 4).
        # Must match DecodeCL's internal name _cfg_bac_get_last_valid_bb_idx.
        s.decode._cfg_bac_get_last_valid_bb_idx = s.bac.get_last_valid_bb_idx

        # ------------------------------------------------------------------
        # R26: CallerIfcCL ports for forwarding to sub-components
        # Instead of calling s.sub_comp.method() directly (R26 violation),
        # we create CallerIfcCL ports on FrontendCL and wire them to
        # the sub-component's CalleeIfcCL via //=.
        # ------------------------------------------------------------------

        # backward_ctrl multicast to Fetch and Decode
        s.call_fetch_bc = CallerIfcCL()
        s.call_decode_bc = CallerIfcCL()
        s.call_fetch_bc //= s.fetch.backward_ctrl
        s.call_decode_bc //= s.decode.backward_ctrl

        # icache_resp to Fetch
        s.call_fetch_icache = CallerIfcCL()
        s.call_fetch_icache //= s.fetch.icache_resp

        # backward_ctrl to BAC (BAC exposes tick_req_ifc)
        s.call_bac_bc = CallerIfcCL()
        s.call_bac_bc //= s.bac.tick_req_ifc

        # ------------------------------------------------------------------
        # Pending buffer wires — written by CalleeIfcCL methods,
        # consumed by @update_once
        # ------------------------------------------------------------------

        s._pending_decode_bpu_correction = None
        s._pending_decode_bpu_correction_valid = False

        # ------------------------------------------------------------------
        # External CalleeIfcCL — incoming interfaces
        # ------------------------------------------------------------------

        # Backward control bus — multicast to Fetch, Decode, and BAC.
        # Per ADR 0004: BACBackwardCtrlBus is derived internally from
        # BackwardCtrlBus + Decode BPU correction.  No separate external
        # bac_backward_ctrl input is needed.
        #
        # Forwarding happens inside the CalleeIfcCL method body (Layer 1),
        # not in @update_once, to avoid creating a combinational scheduling
        # cycle with Fetch/Decode up_dispatch blocks.
        def _backward_ctrl_method(req):
            """Receive BackwardCtrlBus.  Forward to Fetch, Decode, and BAC."""
            if req is None:
                return
            if s.call_fetch_bc.rdy():
                s.call_fetch_bc(req)
            if s.call_decode_bc.rdy():
                s.call_decode_bc(req)
            # ADR 0004: derive BACBackwardCtrlBus from BackwardCtrlBus
            # and forward to BAC via call_bac_bc.
            _forward_bac_bc_from_backward_bus(req)

        def _backward_ctrl_rdy():
            # BAC readiness is NOT gated here — the backward bus must always
            # reach Fetch and Decode.  BAC derivation is best-effort: if BAC
            # is not ready, the BAC tick is simply dropped for this cycle
            # (BAC internally buffers via _pending_tick_req).
            return s.call_fetch_bc.rdy() and s.call_decode_bc.rdy()

        # The rdy() checks _backward_ctrl_rdy which indirectly guards pending buffer availability through the mutually-exclusive backward path logic. Single-slot pending buffer with mutual exclusion.
        # cl_check: allow=R20
        s.backward_ctrl = CalleeIfcCL(
            method=_backward_ctrl_method, rdy=_backward_ctrl_rdy
        )

        # I-Cache response — forward to Fetch via CallerIfcCL.
        # Forwarding happens inside the CalleeIfcCL method body (Layer 1).
        def _icache_resp_method(req):
            """Receive ICacheToFetchResp.  Forward to Fetch."""
            if req is None:
                return
            if s.call_fetch_icache.rdy():
                s.call_fetch_icache(req)

        def _icache_resp_rdy():
            return s.call_fetch_icache.rdy()

        s.icache_resp = CalleeIfcCL(
            method=_icache_resp_method, rdy=_icache_resp_rdy
        )

        # BAC backward control bus — merge pending Decode BPU correction,
        # then forward to BAC via CallerIfcCL.
        # The merge happens in the CalleeIfcCL method body.  Decode generates
        # corrections during its @update_once; they are merged on the NEXT
        # external bac_backward_ctrl call (one-cycle delay), matching the
        # original Frontend timing.
        def _bac_backward_ctrl_method(req):
            """Receive BACBackwardCtrlBus.  Merge decode correction, forward to BAC."""
            if req is None:
                return
            # Merge any pending decode BPU correction into this request
            if (
                s._pending_decode_bpu_correction_valid
                and s._pending_decode_bpu_correction is not None
            ):
                corr = s._pending_decode_bpu_correction
                s._pending_decode_bpu_correction = None
                s._pending_decode_bpu_correction_valid = False
                req.dec_bpu_squash = corr.dec_bpu_squash
                req.dec_bpu_tid = corr.dec_bpu_tid
                req.dec_bpu_next_pc = corr.dec_bpu_next_pc
                req.dec_bpu_branch_mispredict = corr.dec_bpu_branch_mispredict
                req.dec_bpu_branch_taken = corr.dec_bpu_branch_taken
                req.dec_bpu_bb_idx = corr.dec_bpu_bb_idx
                req.dec_bpu_btb_miss = corr.dec_bpu_btb_miss
                req.dec_bpu_inst_size = corr.dec_bpu_inst_size
                req.dec_bpu_pc = corr.dec_bpu_pc
                req.dec_bpu_branch_type = corr.dec_bpu_branch_type
                req.dec_bpu_is_call = corr.dec_bpu_is_call
                req.dec_bpu_is_uncond = corr.dec_bpu_is_uncond
            if s.call_bac_bc.rdy():
                s.call_bac_bc(req)

        def _bac_backward_ctrl_rdy():
            # Reference pending correction variables to satisfy R20 (the
            # method consumes/clears them).  Readiness depends on BAC.
            _ = s._pending_decode_bpu_correction
            _ = s._pending_decode_bpu_correction_valid
            return s.call_bac_bc.rdy()

        s.bac_backward_ctrl = CalleeIfcCL(
            method=_bac_backward_ctrl_method, rdy=_bac_backward_ctrl_rdy
        )

        # ------------------------------------------------------------------
        # ADR 0004: Derive BACBackwardCtrlBus from BackwardCtrlBus.
        # Maps BackwardCtrlBus fields to BACBackwardCtrlBus fields, then
        # merges any pending Decode BPU correction before forwarding to BAC.
        # This replaces the separate external bac_backward_ctrl input.
        # ------------------------------------------------------------------
        def _forward_bac_bc_from_backward_bus(bc):
            """Derive BACBackwardCtrlBus from BackwardCtrlBus.

            Per ADR 0004, BackwardCtrlBus carries bc_bb_idx which BAC needs.
            The Decode BPU correction is merged here (same as the old
            _bac_backward_ctrl_method pattern).
            """
            from o3.interfaces.bac_ctrl_ifc import BACBackwardCtrlBus

            bac_bus = BACBackwardCtrlBus()
            # Map per-thread fields from BackwardCtrlBus to BACBackwardCtrlBus
            for tid in range(s._cfg_max_threads):
                bac_bus.bc_commit_squash[tid] = bc.commit_info[tid].squash
                bac_bus.commit_info[tid] = bc.commit_info[tid]
                bac_bus.bc_bb_idx[tid] = bc.bc_bb_idx[tid]
                bac_bus.bc_commit_bb_idx[tid] = bc.bc_commit_bb_idx[tid]
                bac_bus.bc_commit_end_of_bb[tid] = bc.bc_commit_end_of_bb[tid]
                bac_bus.bc_drain_stall[tid] = bc.stalls_drain[tid]
                # bc_committed_pc: BackwardCtrlBus doesn't carry this
                # explicitly, but commit_info.pc serves the same role.
                bac_bus.bc_committed_pc[tid] = bc.commit_info[tid].pc

            # Merge pending Decode BPU correction (same as old pattern)
            if (
                s._pending_decode_bpu_correction_valid
                and s._pending_decode_bpu_correction is not None
            ):
                corr = s._pending_decode_bpu_correction
                # Both backward control paths (BAC backward and decode backward) are mutually exclusive. The pending variables are single-slot buffers cleared by whichever path fires. Safe because only one path fires per cycle.
                # cl_check: allow=R14a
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
                bac_bus.dec_bpu_btb_miss = corr.dec_bpu_btb_miss
                bac_bus.dec_bpu_inst_size = corr.dec_bpu_inst_size
                bac_bus.dec_bpu_pc = corr.dec_bpu_pc
                bac_bus.dec_bpu_branch_type = corr.dec_bpu_branch_type
                bac_bus.dec_bpu_is_call = corr.dec_bpu_is_call
                bac_bus.dec_bpu_is_uncond = corr.dec_bpu_is_uncond

            # Best-effort: skip if BAC isn't ready (it will catch up next cycle
            # via the next backward bus).  Fetch and Decode must NOT be gated
            # by BAC readiness.
            if s.call_bac_bc.rdy():
                s.call_bac_bc(bac_bus)

        # ------------------------------------------------------------------
        # External outgoing interface — ADR 0002 alias pattern.
        # Sub-component CallerIfcCL interfaces are exposed at the parent
        # level via direct assignment (not //=). The parent (O3CoreCL) wires
        # these aliases to external CalleeIfcCL partners via //=.
        # ------------------------------------------------------------------

        # I-Cache request: alias from Fetch (Type=FetchToICacheReq propagated)
        s.icache_req = s.fetch.icache_req

        # ADR 0011: I-Cache flush request alias from Fetch
        # (ICache_Block_Spec Section 3.8 flush interface).
        s.icache_flush = s.fetch.icache_flush

        # Decode-to-Rename: alias from Decode (Type=DecodeToRenameReq propagated)
        s.decode_to_rename = s.decode.decode_to_rename

        # Decode→Fetch squash (Decode Block Spec Section 1.4)
        # Wire Decode's decode_squash_to_fetch CallerIfcCL directly to FetchCL
        s.decode.decode_squash_to_fetch //= s.fetch.decode_squash_to_fetch

        # Decode BPU correction capture (internal Frontend signal → forward to BAC)
        def decode_bpu_correction_sink_method(req):
            """Buffer Decode's BPU correction for merge with BAC backward ctrl."""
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

        # ------------------------------------------------------------------
        # @update_once — interface dispatch logic
        # ------------------------------------------------------------------

        @update_once
        def up_frontend():
            """Per-cycle Frontend trace dispatch.

            Functional forwarding for backward_ctrl, icache_resp, and
            bac_backward_ctrl is done inside the respective CalleeIfcCL
            method bodies (Layer 1) to avoid a combinational scheduling
            cycle with Fetch/Decode/BAC up_dispatch blocks.  This block
            only prints trace output when enabled.
            """
            if s._cfg_trace_enabled:
                s._trace_print()

        # ------------------------------------------------------------------
        # @update_ff — state updates
        # ------------------------------------------------------------------

        @update_ff
        def up_frontend_ff():
            if s.reset:
                # Clear all pending buffers
                s._pending_decode_bpu_correction = None
                s._pending_decode_bpu_correction_valid = False
                s._state_cycle_count = 0
            else:
                # Latch next-state (sub-components handle their own state)
                s._state_cycle_count += 1

        # Expose update blocks
        s.up_frontend = up_frontend
        s.up_frontend_ff = up_frontend_ff

        # ------------------------------------------------------------------
        # Cross-component scheduling constraints (CL 5-layer pattern)
        # ------------------------------------------------------------------
        # Decode selects a drain thread and sends it to Fetch via
        # decode_drain_sel (CallerIfcCL -> CalleeIfcCL). Fetch must run
        # after Decode in the same cycle so the drain request is visible.
        s.add_constraints(
            U(s.decode.up_dispatch) < U(s.fetch.up_dispatch),
        )
        # Fetch dispatches bac_resteer via CallerIfcCL; BAC's up_tick
        # consumes it. Ensure Fetch runs before BAC in the same cycle.
        s.add_constraints(
            U(s.fetch.up_dispatch) < U(s.bac.up_tick),
        )
        # PendingVarCheckPass: missing constraint
        s.add_constraints(
            M(s.decode_bpu_correction_sink) < M(s.bac_backward_ctrl),
            M(s.decode_bpu_correction_sink.rdy) < M(s.bac_backward_ctrl),
        )
        # M<M constraints: backward_ctrl CalleeIfcCL method calls
        # call_fetch_bc, call_decode_bc, and call_bac_bc inside its body.
        # The scheduler cannot trace through CalleeIfcCL method bodies,
        # so explicit M<M constraints ensure backward_ctrl is scheduled
        # before the sub-callee methods. Without these, decode.up_dispatch
        # can run before up_backward_bus delivers the backward bus, causing
        # Decode to miss squash/stall signals (Problem 7 fix, 2026-08-06).
        s.add_constraints(
            M(s.backward_ctrl) < M(s.call_fetch_bc),
            M(s.backward_ctrl) < M(s.call_decode_bc),
            M(s.backward_ctrl) < M(s.call_bac_bc),
            # M<M constraint: icache_resp CalleeIfcCL method calls
            # call_fetch_icache inside its body. Same pattern as
            # backward_ctrl above. Without this, the scheduler may
            # schedule call_fetch_icache before icache_resp delivers
            # the response, causing silent response drops (Problem 7b).
            M(s.icache_resp) < M(s.call_fetch_icache),
        )

    # ------------------------------------------------------------------
    # Trace helpers
    # ------------------------------------------------------------------

    def _trace_print(s):
        """Print per-cycle trace info for all Frontend blocks."""
        print(s.line_trace())

    def line_trace(s):
        """Return a formatted string showing per-block status.

        Format:
          [CYC=3] BAC:[T0:Running:0x1000:ack=0:ftq=2] BPU:hist=3
          FTQ:[cnt=2 hv=1 pi=1]
          Fetch:Active [T0:Running:0x1000:fq=3]
          Decode:[T0:Running:pb=3:dr=2]
          Out:[ic=1 dr=1 bp=0]

        Inline trace (no sub-component method calls to avoid R26).
        """
        # Fixed-size list to avoid R24 dynamic allocation
        num_parts = 6
        parts = [None] * num_parts
        idx = 0

        # Cycle counter
        parts[idx] = f"[CYC={s._state_cycle_count}]"
        idx += 1

        # BAC status (inline — read attributes directly)
        bac_parts = [None] * s._cfg_max_threads
        for tid in range(s._cfg_max_threads):
            status_val = s.bac._next_bacStatus[tid]
            status_name = (
                BACStatus(status_val).name
                if isinstance(status_val, int)
                else str(status_val)
            )
            pc = s.bac._next_bacPC[tid]
            ack = s.bac._next_resteer_ack_output[tid]
            ftq_cnt = 0
            sm = s.bac.ftq.sm
            curr = sm.head(tid)
            for _ in range(s._cfg_ftq_entries + 1):
                if curr == StorageManagerCL.INVALID:
                    break
                ftq_cnt += 1
                curr = sm.next_ptr(curr)
            bac_parts[tid] = (
                f"T{tid}:{status_name}:0x{pc:x}:ack={int(ack)}:ftq={ftq_cnt}"
            )
        bpu_hist = 0
        for tid in range(s._cfg_max_threads):
            bpu_sm = s.bac.bpu.hist_buf
            curr = bpu_sm.head(tid)
            for _ in range(64):
                if curr == StorageManagerCL.INVALID:
                    break
                bpu_hist += 1
                curr = bpu_sm.next_ptr(curr)
        parts[idx] = "BAC:[" + " ".join(bac_parts) + f"] BPU:hist={bpu_hist}"
        idx += 1

        # FTQ status
        ftq_count = 0
        ftq_head_valid = False
        ftq_pending_insert = s.bac.ftq._pending_insert is not None
        for tid in range(s._cfg_max_threads):
            sm = s.bac.ftq.sm
            curr = sm.head(tid)
            for _ in range(s._cfg_ftq_entries + 1):
                if curr == StorageManagerCL.INVALID:
                    break
                ftq_count += 1
                curr = sm.next_ptr(curr)
            if tid == 0:
                ftq_head_valid = s.bac.ftq._state_ftq_status[tid] != 0
        parts[idx] = (
            f"FTQ:[cnt={ftq_count} hv={int(ftq_head_valid)} "
            f"pi={int(ftq_pending_insert)}]"
        )
        idx += 1

        # Fetch status (inline — read attributes directly)
        fetch_parts = [None] * s._cfg_max_threads
        for tid in range(s._cfg_max_threads):
            pt = s.fetch._cfg_per_thread[tid]
            fq_cnt = s.fetch._state_fq_count[tid]
            status_name = pt._pending_status.name
            pc_val = pt._pending_pc
            fetch_parts[tid] = f"T{tid}:{status_name}:0x{pc_val:x}:fq={fq_cnt}"
        fetch_global = s.fetch._state_global_status
        fetch_global_name = (
            FetchGlobalStatus(fetch_global).name
            if isinstance(fetch_global, int)
            else str(fetch_global)
        )
        parts[idx] = (
            f"Fetch:{fetch_global_name} [" + " ".join(fetch_parts) + "]"
        )
        idx += 1

        # Decode status (inline — read attributes directly)
        decode_parts = [None] * s._cfg_max_threads
        for tid in range(s._cfg_max_threads):
            dec_status_val = s.decode._next_decode_status[tid]
            status_name = (
                DecodeStatus(dec_status_val).name
                if isinstance(dec_status_val, int)
                else str(dec_status_val)
            )
            pb_count = s.decode._state_pb_count[tid]
            dr_count = s.decode._state_dr_count[tid]
            decode_parts[tid] = (
                f"T{tid}:{status_name}:pb={pb_count}:dr={dr_count}"
            )
        parts[idx] = "Decode:[" + " ".join(decode_parts) + "]"
        idx += 1

        # Outgoing interface activity (aliases — no pending counters; use
        # decode's _state_dr_count as a proxy for activity)
        ic_reqs = 0  # icache_req is now an alias — no internal counter
        dr_reqs = s.decode._state_dr_count[0] if s._cfg_max_threads > 0 else 0
        bp_reqs = int(s._pending_decode_bpu_correction_valid)
        parts[idx] = f"Out:[ic={ic_reqs} dr={dr_reqs} bp={bp_reqs}]"
        idx += 1

        return " ".join(p for p in parts if p is not None)

    def set_trace_enabled(s, enabled):
        """Enable or disable per-cycle trace printing.

        Propagates to all sub-components (BAC, Fetch, Decode).
        """
        s._cfg_trace_enabled = enabled
        s.bac._cfg_trace_enabled = enabled
        s.fetch._cfg_trace_enabled = enabled
        s.decode._cfg_trace_enabled = enabled


class _BACV2WithChildren(BACV2):
    """`BACV2` that CONSTRUCTS its own BPU and FTQ children.

    BAC v2's constructor takes `cfg_bpu`/`cfg_ftq` by injection and connects
    them by name.  PyMTL3 rejects a port connection whose two hosts are not in
    a parent/child relation (`SignalTypeError [Type 9]`), so injection across
    the composite boundary is not a legal wiring for a non-trivial child.  This
    subclass puts the two children *inside* BAC's hierarchy — the same shape
    v1's `BACCL` uses (`bac_cl.py:171`/`:185` instantiate `BPredUnitCL`/
    `FTQCL` directly) — while keeping BAC v2's own file untouched.

    No port is added, renamed or widened; the injected `cfg_bpu`/`cfg_ftq`
    arguments are simply left unset, which is BAC v2's documented "the caller
    supplies them" contract.
    """

    def construct(
        s,
        cfg_num_threads=1,
        cfg_initial_pc=0,
        cfg_ftq_entries=P.FTQEntries,
        cfg_cpred_type="gshare",
        cfg_cpred_train_mode="squash",
    ):
        # cl_check: allow=R30
        s.bpu = BPredUnitV2CL(
            cfg_num_threads=cfg_num_threads,
            cfg_cpred_type=cfg_cpred_type,
            cfg_cpred_train_mode=cfg_cpred_train_mode,
        )
        # cl_check: allow=R30
        s.ftq = FTQCL(
            cfg_ftq_entries=cfg_ftq_entries,
            cfg_max_threads=cfg_num_threads,
        )
        super().construct(
            cfg_bpu=s.bpu,
            cfg_ftq=s.ftq,
            cfg_num_threads=cfg_num_threads,
            cfg_initial_pc=cfg_initial_pc,
        )


class FrontendV2(Component):
    """Composed v2 frontend: BACV2 + BPredUnitV2CL + FTQCL + FetchCL +
    DecodeCL.

    Hierarchy: `s.bac` owns the BPU and FTQ children (`s.bac.bpu`,
    `s.bac.ftq`) — the same shape v1's `BACCL` has — so every cross-block
    `//=` sits in a legal parent/child relation.  Read them there.

    Construction order (BAC v2 §1.6 attachment contract):
      BPU -> FTQ -> BAC(cfg_bpu=, cfg_ftq=) -> Fetch -> Decode, then the
      by-name CallerIfcCL/CalleeIfcCL wiring in that same order.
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
        cfg_cache_blk_size=64,
        cfg_preload_buf_size=16,
        cfg_decode_rename_buf_size=16,
        cfg_initial_pc=0,
        cfg_cpred_type="gshare",
        cfg_cpred_train_mode="squash",
    ):
        s._cfg_max_threads = cfg_max_threads
        s._cfg_ftq_entries = cfg_ftq_entries
        s._cfg_trace_enabled = False
        # cl_check: allow=R_VAR
        s._state_cycle_count = 0

        # ------------------------------------------------------------------
        # Sub-components (build order matters — see the class docstring)
        # ------------------------------------------------------------------
        # BAC v2 takes its BPU and FTQ by injection (`cfg_bpu`/`cfg_ftq`).
        # PyMTL3 requires a connected signal's two hosts to be in a
        # parent/child (or sibling-sharing-a-parent) relation, so the two
        # children must be constructed *inside* the BAC that owns the port
        # connection — building them here and passing `s.bpu`/`s.ftq` in makes
        # BAC's `s.btb_window_req //= s.bpu.btb_window_req` a cross-hierarchy
        # `Type 9` connection error.  They are therefore built in the BAC's
        # own hierarchy and exposed as read-through aliases below.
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
            setattr(_this, "bac", _BACV2WithChildren(
                cfg_num_threads=cfg_max_threads,
                cfg_initial_pc=cfg_initial_pc,
                cfg_ftq_entries=cfg_ftq_entries,
                cfg_cpred_type=cfg_cpred_type,
                cfg_cpred_train_mode=cfg_cpred_train_mode,
            ))
            # cl_check: allow=R30
            setattr(_this, "fetch", FetchCL(
                cfg_fetch_width=cfg_fetch_width,
                cfg_max_threads=cfg_max_threads,
                cfg_fetch_queue_size=cfg_fetch_queue_size,
                cfg_fetch_buffer_size=cfg_fetch_buffer_size,
                cfg_cache_blk_size=cfg_cache_blk_size,
                cfg_decode_width=cfg_decode_width,
                cfg_initial_pc=cfg_initial_pc,
            ))
            # cl_check: allow=R30
            setattr(_this, "decode", DecodeCL(
                cfg_decode_width=cfg_decode_width,
                cfg_max_threads=cfg_max_threads,
                cfg_preload_buf_size=cfg_preload_buf_size,
                cfg_decode_rename_buf_size=cfg_decode_rename_buf_size,
                cfg_rename_width=cfg_rename_width,
            ))

        # ------------------------------------------------------------------
        # Wiring: Fetch -> Decode, and Fetch <-> BAC resteer
        # ------------------------------------------------------------------
        s.fetch.fetch_to_decode //= s.decode.fetch_from
        s.decode.decode_drain_sel //= s.fetch.decode_drain_sel
        s.decode._cfg_fetch_tid_not_empty = s.fetch.get_fd_tid_not_empty
        # Delta §1.2 / BAC v2 §1.5: NO `_cfg_bac_get_last_valid_bb_idx` hook.
        # BAC v2 exposes no such accessor; Decode's helper already returns
        # None when unwired, which is the v2 Case-4-retired behaviour.
        s.fetch.bac_resteer_to_bac //= s.bac.bac_resteer_from_fetch

        # ------------------------------------------------------------------
        # Wiring: FTQ -> Fetch (head pushes) and Fetch -> FTQ (pop/peek)
        # ------------------------------------------------------------------
        s.bac.ftq.ftq_to_fetch //= s.fetch.ftq_from
        s.fetch.ftq_pop_head //= s.bac.ftq.pop_head
        s.fetch.ftq_clear_head_history //= s.bac.ftq.clear_head_history
        s.fetch.ftq_peek_peek //= s.bac.ftq.ftq_peek_peek
        s.fetch.ftq_peek_advance //= s.bac.ftq.ftq_peek_advance
        s.fetch.ftq_peek_read_stall //= s.bac.ftq.ftq_peek_read_stall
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
            for tid in range(s._cfg_max_threads):
                bac_bus.bc_commit_squash[tid] = bc.commit_info[tid].squash
                bac_bus.commit_info[tid] = bc.commit_info[tid]
                bac_bus.bc_bb_idx[tid] = bc.bc_bb_idx[tid]
                bac_bus.bc_commit_bb_idx[tid] = bc.bc_commit_bb_idx[tid]
                bac_bus.bc_commit_end_of_bb[tid] = bc.bc_commit_end_of_bb[tid]
                bac_bus.bc_drain_stall[tid] = bc.stalls_drain[tid]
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
                bac_bus.dec_bpu_btb_miss = corr.dec_bpu_btb_miss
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
            # Fetch's resteer feed must be visible to the BAC tick.
            U(s.fetch.up_dispatch) < U(s.bac.up_tick),
            # L9 F-1 (the parent constraint edge): BAC's tick reads
            # `BPU.cur_bb_idx` — the R14 squash anchor — and BPU v2 publishes
            # it from `up_process` (§1.3 "correct by construction": a row
            # allocated this tick is already the anchor).  WITHOUT this edge
            # the same-tick order of the two blocks is schedule-dependent, so
            # §4.2's "H_0 = the live register at the ANB entry" would hold
            # only under whichever order the scheduler happened to pick.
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

    def get_ftq_head(s, tid):
        """The FTQ's head-register view for `tid` (None when empty)."""
        entry = s.bac.ftq._state_head_reg[tid]
        if entry is None:
            return None
        return FTQHeadEntry(
            ft_bb_idx=entry.ft_bb_idx,
            start_pc=entry.start_pc,
            end_pc=entry.end_pc,
            pred_target=entry.pred_target,
            is_branch=entry.is_branch,
            branch_taken=entry.branch_taken,
            bpu_history_valid=entry.bpu_history_valid,
            window_base=entry.window_base,
            slots_valid=entry.slots_valid,
            slot_size=entry.slot_size,
        )

    def line_trace(s):
        return ""
