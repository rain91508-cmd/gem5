"""TlbiControllerCL — TLBI sync barrier controller (ADR 0013).

Sits between Commit and the LSQ. Receives tlbi_req from Commit, broadcasts
tlbi_inv to the LSQ, waits for tlbi_sync_comp, then signals tlbi_complete.

Spec reference: ADR 0013, LSQ_Block_Spec.md §1.9, §3.3

5-Layer Design Pattern:
  Layer 1: tlbi_req / lsq_tlbi_sync_comp CalleeIfcCL -> pending_*
  Layer 2-4: @update_once — send lsq_tlbi_inv, fire tlbi_complete
  Layer 5: @update_ff — commit pending_* -> state_*

4-step sync barrier flow (per ADR 0013):
  1. tlbi_req(tid) -> pending_tlbi_req[tid]=True           (Layer 1)
  2. @update_ff   -> state_tlbi_in_flight[tid]=True        (Layer 5 commit)
  3. @update_once -> lsq_tlbi_inv(tid), state_inv_sent=True (Layer 4 caller)
  4. @update_once -> tlbi_complete(tid), clear state        (Layer 4 caller)

Both pending_tlbi_req and pending_sync_comp are committed through @update_ff
to state_* before being read by @update_once. This breaks the cross-component
@update_once cycle: up_once_barrier calls lsq.tlbi_inv (Caller -> LSQ), and
lsq.up_process calls controller.lsq_tlbi_sync_comp (Caller -> controller).
Buffering sync_comp through @update_ff (which runs in a separate phase from
@update_once) breaks the cycle that would otherwise form:
  up_once_barrier -> lsq.up_process -> up_once_barrier.
"""

import os, sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL, CallerIfcCL, Component, M, U, update_ff, update_once,
)
from .params import O3Params as P


class TlbiControllerCL(Component):
    """TLBI sync barrier controller (ADR 0013).

    Full flush only — no addr-range filtering (per project constraint).
    """

    def construct(s, cfg_max_threads=P.MaxThreads):
        s.cfg_max_threads = cfg_max_threads

        # Per-tid pending buffers (Layer 1 callee -> Layer 5 commit)
        s.pending_tlbi_req = [False] * cfg_max_threads
        s.pending_sync_comp = [False] * cfg_max_threads
        # Per-tid persistent state (committed by @update_ff, acted on by @update_once)
        s.state_tlbi_in_flight = [False] * cfg_max_threads
        s.state_inv_sent = [False] * cfg_max_threads
        s.state_sync_comp = [False] * cfg_max_threads

        # --- Layer 1: tlbi_req CalleeIfcCL (Commit -> Controller) ---
        # Commit calls tlbi_req(tid) when SFENCE.VMA commits.
        def _tlbi_req_method():
            def method(tid):
                s.pending_tlbi_req[tid] = True
            return method
        s.tlbi_req = CalleeIfcCL(method=_tlbi_req_method(), rdy=lambda: True)

        # --- Layer 1: lsq_tlbi_sync_comp CalleeIfcCL (LSQ -> Controller) ---
        # LSQ calls this when all stale entries for tid are re-translated.
        def _sync_comp_method():
            def method(tid):
                s.pending_sync_comp[tid] = True
            return method
        s.lsq_tlbi_sync_comp = CalleeIfcCL(
            method=_sync_comp_method(), rdy=lambda: True,
        )

        # --- CallerIfcCL outputs ---
        s.tlbi_complete = CallerIfcCL()   # Controller -> Commit
        s.lsq_tlbi_inv = CallerIfcCL()    # Controller -> LSQ

        # --- Layer 5: @update_ff — commit pending_* -> state_* ---
        # Runs before @update_once (CL schedule), so committed state is
        # visible to up_once_barrier in the same tick. Buffering both
        # pending_tlbi_req and pending_sync_comp through @update_ff breaks
        # the cross-component @update_once cycle (see module docstring).
        @update_ff
        def up_ff_commit_req():
            if s.reset:
                for tid in range(s.cfg_max_threads):
                    s.pending_tlbi_req[tid] = False
                    s.pending_sync_comp[tid] = False
                    s.state_tlbi_in_flight[tid] = False
                    s.state_inv_sent[tid] = False
                    s.state_sync_comp[tid] = False
            else:
                for tid in range(s.cfg_max_threads):
                    if s.pending_tlbi_req[tid]:
                        s.state_tlbi_in_flight[tid] = True
                        s.pending_tlbi_req[tid] = False
                    if s.pending_sync_comp[tid]:
                        s.state_sync_comp[tid] = True
                        s.pending_sync_comp[tid] = False

        s.up_ff_commit_req = up_ff_commit_req

        # --- Layer 2-4: @update_once — send tlbi_inv + handle sync_comp ---
        # Reads state_* (committed by @update_ff), NOT pending_* directly.
        # This avoids a cross-component @update_once cycle: up_once_barrier
        # calls lsq.tlbi_inv (-> lsq.up_process), which calls
        # controller.lsq_tlbi_sync_comp (sets pending_sync_comp). Reading
        # state_sync_comp (committed next tick by @update_ff) breaks the
        # cycle because @update_ff runs in a separate phase from @update_once.
        @update_once
        def up_once_barrier():
            for tid in range(s.cfg_max_threads):
                # Step 3: send tlbi_inv to LSQ when in_flight and not yet sent
                if s.state_tlbi_in_flight[tid] and not s.state_inv_sent[tid]:
                    s.lsq_tlbi_inv(tid)
                    s.state_inv_sent[tid] = True
                # Step 4: sync_comp received -> signal tlbi_complete, clear state
                if s.state_inv_sent[tid] and s.state_sync_comp[tid]:
                    s.tlbi_complete(tid)
                    s.state_tlbi_in_flight[tid] = False
                    s.state_inv_sent[tid] = False
                    s.state_sync_comp[tid] = False

        s.up_once_barrier = up_once_barrier

    def line_trace(s):
        return "TlbiCtrl"
