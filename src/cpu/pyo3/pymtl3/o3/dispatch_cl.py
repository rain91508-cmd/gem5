"""DispatchCL — IEW Dispatch block (Round 9, 2026-07-09 grilling).

Receives renamed instructions from Rename via rename_to_iew CalleeIfcCL,
buffers into per-thread FIFOs, round-robin selects up to dispatchWidth
instructions, and performs check-before-insert into IQ + LSQ.

DISPATCH-2 fix: pending-ops pattern for pops; rename push is immediate
(same-cycle visibility is required for dispatch correctness — the rename
is the "input" to the dispatch pipeline, not internal state).
DISPATCH-3 fix: Full per-thread FSM (Running/Blocked/Squashing/Idle).
  - Running → Blocked when head instruction's downstream is not ready.
  - Blocked → Running when blocking condition clears.
  - Any → Squashing then → Running when ic_squash filters the FIFO.
  - Correctly switches to next thread when current one is blocked.

No skid buffer — Rename backpressure via rdy().
"""

import os, sys, types
_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL, CallerIfcCL, Component, M, U, update_ff, update_once,
)
from .interfaces.dispatch_iq_ifc import IQDispatchReq
from .interfaces.types import PhysRegId
from .params import O3Params as P


# FSM states
(FSM_IDLE, FSM_RUNNING, FSM_BLOCKED, FSM_SQUASHING) = range(4)


class DispatchCL(Component):
    """IEW Dispatch — receives from Rename, routes to IQ+LSQ."""

    def construct(
        s,
        cfg_max_threads=P.MaxThreads,
        cfg_rename_width=P.MaxWidth,
        cfg_dispatch_width=P.MaxWidth,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
    ):
        s.cfg_max_threads = cfg_max_threads
        s.cfg_rename_width = cfg_rename_width
        s.cfg_dispatch_width = cfg_dispatch_width
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs

        # -------------------------------------------------------------------
        # Persistent state — @update_ff commits pops, filters, FSM.
        # Rename->FIFO push is immediate (@update_once) for same-cycle
        # dispatch visibility (the rename bundle is the "input" to the
        # dispatch pipeline, not internal state).
        # -------------------------------------------------------------------
        s.state_fifos = [[] for _ in range(s.cfg_max_threads)]
        s.state_fsm = [FSM_RUNNING] * s.cfg_max_threads
        s.state_squash_boundary = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Pending buffers — Layer 1 (CalleeIfcCL)
        # -------------------------------------------------------------------
        s.pending_rename_req = None
        s.pending_squash_seqnum = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Pending ops — @update_once → @update_ff (DISPATCH-2 fix: pops)
        # -------------------------------------------------------------------
        s.pending_fifo_pops = [0] * s.cfg_max_threads
        s.pending_fifo_filter = [0] * s.cfg_max_threads
        s.pending_fsm_next = [None] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # CallerIfcCL outputs — wired by IEWCL
        # -------------------------------------------------------------------
        s.iq_dispatch = CallerIfcCL(Type=object)
        s.lsq_insert_load = CallerIfcCL(Type=object)
        s.lsq_insert_store = CallerIfcCL(Type=object)

        # Round-robin start tid (DISPATCH-1: renamed to state_rr_tid).
        s.state_rr_tid = 0

        # -------------------------------------------------------------------
        # Layer 1: rename_to_iew CalleeIfcCL
        # -------------------------------------------------------------------
        def _rename_method(req):
            s.pending_rename_req = req

        def _rename_rdy():
            for tid in range(s.cfg_max_threads):
                if len(s.state_fifos[tid]) < s.cfg_rename_width:
                    return True
            return False

        s.rename_to_iew = CalleeIfcCL(
            method=_rename_method, rdy=_rename_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL
        # -------------------------------------------------------------------
        def _squash_method(tid, seqnum):
            s.pending_squash_seqnum[tid] = seqnum

        def _squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method, rdy=_squash_rdy,
        )

        # -------------------------------------------------------------------
        # @update_once: rename push, squash filter, dispatch, buffer pops
        # DISPATCH-2: push is immediate; pops are deferred to @update_ff.
        # DISPATCH-3: FSM transitions detected here, committed in @update_ff.
        # -------------------------------------------------------------------
        @update_once
        def up_process():
            # ---- 1. Push rename into state_fifos (immediate — input arrival) ----
            if s.pending_rename_req is not None:
                req = s.pending_rename_req
                for i in range(req.ri_size):
                    if not req.ri_valid[i]:
                        continue
                    inst_dict = req.ri_insts[i]
                    if inst_dict is None:
                        continue
                    tid = inst_dict.get("tid", 0)
                    if len(s.state_fifos[tid]) < s.cfg_rename_width:
                        s.state_fifos[tid].append(inst_dict)
                s.pending_rename_req = None

            # ---- 2. Process squash: filter state_fifos immediately ----
            # Must run BEFORE dispatch so squashed entries are invisible.
            # Data filtering is immediate; boundary committed in @update_ff.
            for tid in range(s.cfg_max_threads):
                if s.pending_squash_seqnum[tid] > 0:
                    boundary = s.pending_squash_seqnum[tid]
                    s.state_fifos[tid] = [
                        entry for entry in s.state_fifos[tid]
                        if entry.get("seqnum", 0) <= boundary
                    ]
                    s.pending_fifo_filter[tid] = max(
                        s.pending_fifo_filter[tid], boundary
                    )
                    s.pending_fsm_next[tid] = FSM_RUNNING
                    s.pending_squash_seqnum[tid] = 0

            # ---- 3. Round-robin dispatch with FSM awareness ----
            dispatched_count = 0
            start_tid = s.state_rr_tid

            for offset in range(s.cfg_max_threads):
                if dispatched_count >= s.cfg_dispatch_width:
                    break
                tid = (start_tid + offset) % s.cfg_max_threads

                cur_fsm = s.state_fsm[tid]
                # Idle/Squashing threads never dispatch.
                if cur_fsm == FSM_IDLE or cur_fsm == FSM_SQUASHING:
                    continue

                fifo = s.state_fifos[tid]
                if not fifo:
                    continue

                head_inst = fifo[0]
                is_load = head_inst.get("IsLoad", False)
                is_store = head_inst.get("IsStore", False)

                # Detect blocking conditions.
                load_blocked = is_load and not s.lsq_insert_load.rdy()
                store_blocked = is_store and not s.lsq_insert_store.rdy()
                iq_blocked = not s.iq_dispatch.rdy()

                if load_blocked or store_blocked or iq_blocked:
                    # Head blocked → if Running, transition to Blocked.
                    if cur_fsm == FSM_RUNNING:
                        s.pending_fsm_next[tid] = FSM_BLOCKED
                    continue  # skip to next thread

                # DISPATCH-3: Blocked thread — blocking condition just cleared.
                # Transition to Running AND dispatch immediately (no pipeline
                # bubble — the head instruction was waiting on the downstream
                # resource, which is now available).
                if cur_fsm == FSM_BLOCKED:
                    s.pending_fsm_next[tid] = FSM_RUNNING
                    # fall through to dispatch below

                # ---- Dispatch head instruction ----
                dispatched_count += 1
                iq_req = _build_iq_req(head_inst, s)
                if is_load:
                    lq_idx = s.lsq_insert_load(
                        head_inst.get("seqnum", 0), tid,
                        head_inst.get("pc", 0),
                        head_inst.get("mem_size", 0),
                        head_inst.get("IsLR", False),
                        False,
                    )
                    iq_req.lq_idx = lq_idx
                elif is_store:
                    sq_idx = s.lsq_insert_store(
                        head_inst.get("seqnum", 0), tid,
                        head_inst.get("pc", 0),
                        head_inst.get("IsAtomic", False),
                        head_inst.get("IsSC", False),
                        head_inst.get("mem_size", 0),
                    )
                    iq_req.sq_idx = sq_idx
                s.iq_dispatch(iq_req)

                # Buffer pop for @update_ff.
                s.pending_fifo_pops[tid] += 1

            s.state_rr_tid = (start_tid + 1) % s.cfg_max_threads

        s.up_process = up_process

        # -------------------------------------------------------------------
        # @update_ff: apply pops, filter, FSM → state_*
        # DISPATCH-2: pops deferred here (removes from state_fifos head).
        # DISPATCH-3: FSM transitions committed here.
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                s.state_fifos = [[] for _ in range(s.cfg_max_threads)]
                s.state_fsm = [FSM_RUNNING] * s.cfg_max_threads
                s.state_squash_boundary = [0] * s.cfg_max_threads
                s.pending_rename_req = None
                s.pending_squash_seqnum = [0] * s.cfg_max_threads
                s.pending_fifo_pops = [0] * s.cfg_max_threads
                s.pending_fifo_filter = [0] * s.cfg_max_threads
                s.pending_fsm_next = [None] * s.cfg_max_threads
                s.state_rr_tid = 0
            else:
                for tid in range(s.cfg_max_threads):
                    # ---- 1. Apply pops ----
                    pop_count = s.pending_fifo_pops[tid]
                    if pop_count > 0:
                        s.state_fifos[tid] = s.state_fifos[tid][pop_count:]
                        s.pending_fifo_pops[tid] = 0

                    # ---- 2. Commit filter boundary ----
                    boundary = s.pending_fifo_filter[tid]
                    if boundary > 0:
                        s.state_squash_boundary[tid] = boundary
                        s.pending_fifo_filter[tid] = 0

                    # ---- 3. Commit FSM transitions ----
                    next_fsm = s.pending_fsm_next[tid]
                    if next_fsm is not None:
                        s.state_fsm[tid] = next_fsm
                        s.pending_fsm_next[tid] = None

        s.up_commit = up_commit

        s.add_constraints(
            M(s.rename_to_iew) < U(up_process),
            M(s.rename_to_iew.rdy) < U(up_process),
            M(s.ic_squash) < U(up_process),
            M(s.ic_squash.rdy) < U(up_process),
            M(s.iq_dispatch) < U(up_process),
            M(s.iq_dispatch.rdy) < U(up_process),
            M(s.lsq_insert_load) < U(up_process),
            M(s.lsq_insert_load.rdy) < U(up_process),
            M(s.lsq_insert_store) < U(up_process),
            M(s.lsq_insert_store.rdy) < U(up_process),
        )


def _build_iq_req(inst_dict, s):
    """Build IQDispatchReq from rename_to_iew dict."""
    phys_src = []
    if "phys_src_reg" in inst_dict:
        phys_src = [
            PhysRegId.from_dict(r) if isinstance(r, dict) else PhysRegId()
            for r in inst_dict["phys_src_reg"]
        ]
    phys_dest = []
    if "phys_dest_reg" in inst_dict:
        phys_dest = [
            PhysRegId.from_dict(r) if isinstance(r, dict) else PhysRegId()
            for r in inst_dict["phys_dest_reg"]
        ]
    ready_src = inst_dict.get("readySrcIdx", [True] * s.cfg_max_src_regs)

    inst = types.SimpleNamespace(
        seqnum=inst_dict.get("seqnum", 0),
        tid=inst_dict.get("tid", 0),
        op_class=inst_dict.get("op_class", ""),
        phys_src_reg=phys_src,
        phys_dest_reg=phys_dest,
        numSrcRegs=len(phys_src),
        numDestRegs=len(phys_dest),
    )

    return IQDispatchReq(
        inst=inst,
        num_src_regs=len(phys_src),
        num_dest_regs=len(phys_dest),
        phys_src_reg=phys_src,
        phys_dest_reg=phys_dest,
        ready_src_idx=ready_src,
        is_load=inst_dict.get("IsLoad", False),
        is_store=inst_dict.get("IsStore", False),
    )
