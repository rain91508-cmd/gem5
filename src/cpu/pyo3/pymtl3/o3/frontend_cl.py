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
  - s.itlb_resp      — receives ITLBToFetchResp
  - s.bac_backward_ctrl   — receives BACBackwardCtrlBus
  - s.icache_req     — sends FetchToICacheReq
  - s.itlb_req       — sends FetchToITLBReq
  - s.decode_to_rename — sends DecodeToRenameReq

State Invariants:
  - _pending_* buffers written by CalleeIfcCL methods, consumed by @update_once
  - @update_once dispatches interface logic
  - @update_ff commits state
"""

from pymtl3 import *

from .bac_cl import BACCL
from .decode_cl import DecodeCL
from .fetch_cl import FetchCL
from .interfaces.backward_ctrl_ifc import BackwardCtrlBus
from .interfaces.bac_ctrl_ifc import BACBackwardCtrlBus, BACTickResp
from .interfaces.fetch_icache_ifc import FetchToICacheReq, ICacheToFetchResp
from .interfaces.fetch_itlb_ifc import FetchToITLBReq, ITLBToFetchResp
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
      - CalleeIfcCL: backward_ctrl, icache_resp, itlb_resp, bac_backward_ctrl
      - CallerIfcCL: icache_req, itlb_req, decode_to_rename

    State invariants:
      - _pending_* buffers written by CalleeIfcCL methods
      - @update_once dispatches buffered requests and forwards signals
      - @update_ff commits state
    """

    def construct(
        s,
        max_threads=P.MaxThreads,
        fetch_width=P.MaxWidth,
        decode_width=P.MaxWidth,
        rename_width=P.RenameWidth,
        ftq_entries=P.FTQEntries,
        fetch_queue_size=P.FetchQueueDepth,
        fetch_buffer_size=16,
        cache_blk_size=64,
        preload_buf_size=16,
        decode_rename_buf_size=16,
    ):
        s._max_threads = max_threads
        s._trace_enabled = False
        s._cycle_count = 0

        # ------------------------------------------------------------------
        # Sub-components
        # ------------------------------------------------------------------

        s.bac = BACCL(
            num_threads=max_threads,
            ftq_entries=ftq_entries,
        )
        s.fetch = FetchCL(
            fetch_width=fetch_width,
            max_threads=max_threads,
            fetch_queue_size=fetch_queue_size,
            fetch_buffer_size=fetch_buffer_size,
            cache_blk_size=cache_blk_size,
            decode_width=decode_width,
        )
        s.decode = DecodeCL(
            decode_width=decode_width,
            max_threads=max_threads,
            preload_buf_size=preload_buf_size,
            decode_rename_buf_size=decode_rename_buf_size,
            rename_width=rename_width,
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

        # ------------------------------------------------------------------
        # Pending buffer wires — written by CalleeIfcCL methods,
        # consumed by @update_once
        # ------------------------------------------------------------------

        s._pending_bc = None
        s._pending_bc_valid = False
        s._pending_icache_resp = None
        s._pending_icache_resp_valid = False
        s._pending_itlb_resp = None
        s._pending_itlb_resp_valid = False
        s._pending_decode_bpu_correction = None
        s._pending_decode_bpu_correction_valid = False

        # ------------------------------------------------------------------
        # External CalleeIfcCL — incoming interfaces
        # ------------------------------------------------------------------

        # Backward control bus — forward directly to both Fetch and Decode
        # (no buffering: sub-component @update_once blocks need the signal
        # in the same cycle)
        def _backward_ctrl_method(req):
            """Receive BackwardCtrlBus.  Forward directly to Fetch and Decode."""
            if req is None:
                return
            if s.fetch.backward_ctrl.rdy():
                s.fetch.backward_ctrl(req)
            if s.decode.backward_ctrl.rdy():
                s.decode.backward_ctrl(req)

        s.backward_ctrl = CalleeIfcCL(
            method=_backward_ctrl_method, rdy=lambda: True
        )

        # I-Cache response — forward directly to Fetch
        def _icache_resp_method(req):
            """Receive ICacheToFetchResp.  Forward directly to Fetch."""
            if req is None:
                return
            if s.fetch.icache_resp.rdy():
                s.fetch.icache_resp(req)

        s.icache_resp = CalleeIfcCL(
            method=_icache_resp_method, rdy=lambda: True
        )

        # ITLB response — forward directly to Fetch
        def _itlb_resp_method(req):
            """Receive ITLBToFetchResp.  Forward directly to Fetch."""
            if req is None:
                return
            if s.fetch.itlb_resp.rdy():
                s.fetch.itlb_resp(req)

        s.itlb_resp = CalleeIfcCL(
            method=_itlb_resp_method, rdy=lambda: True
        )

        # BAC backward control bus — forward directly, but merge with decode correction first
        def _bac_backward_ctrl_method(req):
            """Receive BACBackwardCtrlBus.  Merge with decode correction, forward to BAC."""
            if req is None:
                return
            # Merge any pending decode BPU correction into this request
            if s._pending_decode_bpu_correction_valid and s._pending_decode_bpu_correction is not None:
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
            if s.bac.backward_ctrl.rdy():
                s.bac.backward_ctrl(req)

        s.bac_backward_ctrl = CalleeIfcCL(
            method=_bac_backward_ctrl_method, rdy=lambda: True
        )

        # ------------------------------------------------------------------
        # External outgoing interface stubs
        # Sub-component CallerIfcCL interfaces need CalleeIfcCL partners
        # on the parent to capture their calls.  We create CalleeIfcCL
        # as named attributes (no _ prefix) for PyMTL3 elaboration,
        # then wire sub-component CallerIfcCL to them via //=.
        # ------------------------------------------------------------------

        # I-Cache request capture
        s._icache_req_log = []

        def icache_req_sink_method(req):
            s._icache_req_log.append(req)

        def icache_req_sink_rdy():
            return True

        s.icache_req_sink = CalleeIfcCL(
            method=icache_req_sink_method, rdy=icache_req_sink_rdy
        )
        s.fetch.icache_req //= s.icache_req_sink

        # ITLB request capture
        s._itlb_req_log = []

        def itlb_req_sink_method(req):
            s._itlb_req_log.append(req)

        def itlb_req_sink_rdy():
            return True

        s.itlb_req_sink = CalleeIfcCL(
            method=itlb_req_sink_method, rdy=itlb_req_sink_rdy
        )
        s.fetch.itlb_req //= s.itlb_req_sink

        # Decode-to-Rename capture
        s._decode_to_rename_log = []

        def decode_to_rename_sink_method(req):
            s._decode_to_rename_log.append(req)

        def decode_to_rename_sink_rdy():
            return True

        s.decode_to_rename_sink = CalleeIfcCL(
            method=decode_to_rename_sink_method, rdy=decode_to_rename_sink_rdy
        )
        s.decode.decode_to_rename //= s.decode_to_rename_sink

        # Decode squash-to-fetch capture (internal Frontend signal)
        s._decode_squash_log = []

        def decode_squash_sink_method(req):
            s._decode_squash_log.append(req)

        def decode_squash_sink_rdy():
            return True

        s.decode_squash_sink = CalleeIfcCL(
            method=decode_squash_sink_method, rdy=decode_squash_sink_rdy
        )
        s.decode.decode_squash_to_fetch //= s.decode_squash_sink

        # Decode BPU correction capture (internal Frontend signal → forward to BAC)
        def decode_bpu_correction_sink_method(req):
            """Buffer Decode's BPU correction for merge with BAC backward ctrl."""
            s._pending_decode_bpu_correction = req
            s._pending_decode_bpu_correction_valid = True

        def decode_bpu_correction_sink_rdy():
            return True

        s.decode_bpu_correction_sink = CalleeIfcCL(
            method=decode_bpu_correction_sink_method, rdy=decode_bpu_correction_sink_rdy
        )
        s.decode.decode_bpu_correction //= s.decode_bpu_correction_sink

        # ------------------------------------------------------------------
        # @update_once — interface dispatch logic
        # ------------------------------------------------------------------

        @update_once
        def up_frontend():
            """Per-cycle Frontend dispatch.

            1. Merge Decode BPU correction and external BAC backward
               control bus → forward to BAC
            2. Forward backward_ctrl to Fetch and Decode
            3. Forward icache_resp and itlb_resp to Fetch
            4. Forward decode_squash_to_fetch (internal Frontend)
            5. Print trace if enabled
            """

            # --- 1. Decode BPU correction is merged by _bac_backward_ctrl_method ---
            # in the next cycle when bac_backward_ctrl is called externally.
            # Do NOT forward here — BAC's up_tick has already run (it runs
            # before Decode's up_dispatch in @update_once ordering), so
            # calling bac.backward_ctrl() here would store the correction
            # for the next cycle, where _bac_backward_ctrl_method would
            # overwrite it with the next external tick_req.
            # Instead, _pending_decode_bpu_correction persists and is
            # merged by _bac_backward_ctrl_method next cycle.

            # --- 2. Forward backward_ctrl to Fetch and Decode ---
            if s._pending_bc_valid:
                bc = s._pending_bc
                s._pending_bc = None
                s._pending_bc_valid = False

                if s.fetch.backward_ctrl.rdy():
                    s.fetch.backward_ctrl(bc)
                if s.decode.backward_ctrl.rdy():
                    s.decode.backward_ctrl(bc)

            # --- 3. Forward icache_resp and itlb_resp to Fetch ---
            if s._pending_icache_resp_valid:
                resp = s._pending_icache_resp
                s._pending_icache_resp = None
                s._pending_icache_resp_valid = False

                if s.fetch.icache_resp.rdy():
                    s.fetch.icache_resp(resp)

            if s._pending_itlb_resp_valid:
                resp = s._pending_itlb_resp
                s._pending_itlb_resp = None
                s._pending_itlb_resp_valid = False

                if s.fetch.itlb_resp.rdy():
                    s.fetch.itlb_resp(resp)

            # --- 4. Forward decode_squash_to_fetch (internal Frontend) ---
            # decode_bpu_correction is handled in step 1 above (merged into
            # BAC backward control bus).
            #

            # --- 5. Print trace if enabled ---
            if s._trace_enabled:
                s._trace_print()

        # ------------------------------------------------------------------
        # @update_ff — state updates
        # ------------------------------------------------------------------

        @update_ff
        def up_frontend_ff():
            if s.reset:
                # Clear all pending buffers
                s._pending_bc = None
                s._pending_bc_valid = False
                s._pending_icache_resp = None
                s._pending_icache_resp_valid = False
                s._pending_itlb_resp = None
                s._pending_itlb_resp_valid = False
                s._pending_decode_bpu_correction = None
                s._pending_decode_bpu_correction_valid = False
                s._cycle_count = 0
            else:
                # Latch next-state (sub-components handle their own state)
                s._cycle_count += 1

        # Expose update blocks
        s.up_frontend = up_frontend
        s.up_frontend_ff = up_frontend_ff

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
          Out:[ic=1 it=0 dr=2 sq=0 bp=0]
        """
        parts = []

        # Cycle counter
        parts.append(f"[CYC={s._cycle_count}]")

        # BAC status (delegates to BACCL.line_trace)
        parts.append(s.bac.line_trace())

        # FTQ status
        ftq_count = 0
        ftq_head_valid = False
        ftq_pending_insert = s.bac.ftq._pending_insert is not None
        for tid in range(s._max_threads):
            ftq_count += s.bac.ftq._sm.count[tid]
            if tid == 0:
                ftq_head_valid = s.bac.ftq.is_ready(tid)
        parts.append(f"FTQ:[cnt={ftq_count} hv={int(ftq_head_valid)} pi={int(ftq_pending_insert)}]")

        # Fetch status (delegates to FetchCL.line_trace)
        parts.append(s.fetch.line_trace())

        # Decode status (delegates to DecodeCL.line_trace)
        parts.append(s.decode.line_trace())

        # Outgoing interface activity
        ic_reqs = len(s._icache_req_log)
        it_reqs = len(s._itlb_req_log)
        dr_reqs = len(s._decode_to_rename_log)
        sq_reqs = len(s._decode_squash_log)
        bp_reqs = int(s._pending_decode_bpu_correction_valid)
        parts.append(
            f"Out:[ic={ic_reqs} it={it_reqs} dr={dr_reqs} sq={sq_reqs} bp={bp_reqs}]"
        )

        return " ".join(parts)

    def set_trace_enabled(s, enabled):
        """Enable or disable per-cycle trace printing.

        Propagates to all sub-components (BAC, Fetch, Decode).
        """
        s._trace_enabled = enabled
        s.bac._trace_enabled = enabled
        s.fetch._trace_enabled = enabled
        s.decode._trace_enabled = enabled
