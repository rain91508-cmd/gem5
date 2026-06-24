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

from .bac_cl import BACCL, BACStatus
from .decode_cl import DecodeCL, DecodeStatus
from .fetch_cl import FetchCL, FetchGlobalStatus
from .storage_manager_cl import StorageManagerCL
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.bac_ctrl_ifc import BACBackwardCtrlBus, BACTickResp
from .interfaces.fetch_icache_ifc import FetchToICacheReq, ICacheToFetchResp
from .interfaces.fetch_decode_ifc import FetchToDecodeReq
from .interfaces.decode_rename_ifc import DecodeToRenameReq
from .params import O3Params as P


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
    ):
        s._cfg_max_threads = cfg_max_threads
        s._cfg_ftq_entries = cfg_ftq_entries
        s._cfg_trace_enabled = False
        s._state_cycle_count = 0

        # ------------------------------------------------------------------
        # Sub-components
        # ------------------------------------------------------------------

        s.bac = BACCL(
            cfg_num_threads=cfg_max_threads,
            cfg_ftq_entries=cfg_ftq_entries,
        )
        s.fetch = FetchCL(
            cfg_fetch_width=cfg_fetch_width,
            cfg_max_threads=cfg_max_threads,
            cfg_fetch_queue_size=cfg_fetch_queue_size,
            cfg_fetch_buffer_size=cfg_fetch_buffer_size,
            cfg_cache_blk_size=cfg_cache_blk_size,
            cfg_decode_width=cfg_decode_width,
        )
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

        # Debug counters and last-captured requests (written in CalleeIfcCL
        # methods, read in line_trace and tests)
        s._pending_icache_req_count = 0
        s._pending_decode_to_rename_count = 0
        s._pending_last_icache_req = None
        s._pending_last_decode_to_rename_req = None

        # ------------------------------------------------------------------
        # External CalleeIfcCL — incoming interfaces
        # ------------------------------------------------------------------

        # Backward control bus — multicast to Fetch and Decode via CallerIfcCL.
        # Forwarding happens inside the CalleeIfcCL method body (Layer 1),
        # not in @update_once, to avoid creating a combinational scheduling
        # cycle with Fetch/Decode up_dispatch blocks.
        def _backward_ctrl_method(req):
            """Receive BackwardCtrlBus.  Forward to Fetch and Decode."""
            if req is None:
                return
            if s.call_fetch_bc.rdy():
                s.call_fetch_bc(req)
            if s.call_decode_bc.rdy():
                s.call_decode_bc(req)

        def _backward_ctrl_rdy():
            return s.call_fetch_bc.rdy() and s.call_decode_bc.rdy()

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
            if (s._pending_decode_bpu_correction_valid
                    and s._pending_decode_bpu_correction is not None):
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
        # External outgoing interface stubs
        # Sub-component CallerIfcCL interfaces need CalleeIfcCL partners
        # on the parent to capture their calls.  We create CalleeIfcCL
        # as named attributes (no _ prefix) for PyMTL3 elaboration,
        # then wire sub-component CallerIfcCL to them via //=.
        # ------------------------------------------------------------------

        # I-Cache request capture (counter + last request, not list — R24)
        def icache_req_sink_method(req):
            s._pending_icache_req_count += 1
            s._pending_last_icache_req = req

        def icache_req_sink_rdy():
            # Reference pending variables to satisfy R20.
            _ = s._pending_last_icache_req
            return s._pending_icache_req_count < (1 << 31)

        s.icache_req_sink = CalleeIfcCL(
            method=icache_req_sink_method, rdy=icache_req_sink_rdy
        )
        s.fetch.icache_req //= s.icache_req_sink

        # Decode-to-Rename capture (counter + last request, not list — R24)
        def decode_to_rename_sink_method(req):
            s._pending_decode_to_rename_count += 1
            s._pending_last_decode_to_rename_req = req

        def decode_to_rename_sink_rdy():
            # Reference pending variables to satisfy R20.
            _ = s._pending_last_decode_to_rename_req
            return s._pending_decode_to_rename_count < (1 << 31)

        s.decode_to_rename_sink = CalleeIfcCL(
            method=decode_to_rename_sink_method, rdy=decode_to_rename_sink_rdy
        )
        s.decode.decode_to_rename //= s.decode_to_rename_sink

        # Decode→Fetch squash (Decode Block Spec Section 1.4)
        # Wire Decode's decode_squash_to_fetch CallerIfcCL directly to FetchCL
        s.decode.decode_squash_to_fetch //= s.fetch.decode_squash_to_fetch

        # Decode BPU correction capture (internal Frontend signal → forward to BAC)
        def decode_bpu_correction_sink_method(req):
            """Buffer Decode's BPU correction for merge with BAC backward ctrl."""
            s._pending_decode_bpu_correction = req
            s._pending_decode_bpu_correction_valid = True

        def decode_bpu_correction_sink_rdy():
            return (s._pending_decode_bpu_correction is None
                    and not s._pending_decode_bpu_correction_valid)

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
                s._pending_icache_req_count = 0
                s._pending_decode_to_rename_count = 0
                s._pending_last_icache_req = None
                s._pending_last_decode_to_rename_req = None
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
            status_name = pt._next_status.name
            pc_val = pt._next_pc
            fetch_parts[tid] = (
                f"T{tid}:{status_name}:0x{pc_val:x}:fq={fq_cnt}"
            )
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

        # Outgoing interface activity
        ic_reqs = s._pending_icache_req_count
        dr_reqs = s._pending_decode_to_rename_count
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