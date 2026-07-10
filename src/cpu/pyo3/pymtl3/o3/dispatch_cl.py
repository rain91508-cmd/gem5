"""DispatchCL — IEW Dispatch block (Round 9, 2026-07-09 grilling).

Receives renamed instructions from Rename via rename_to_iew CalleeIfcCL,
buffers into per-thread FIFOs, round-robin selects up to dispatchWidth
instructions, and performs check-before-insert into IQ + LSQ.

Per-thread FSM: Running / Blocked / Squashing / Idle.
No skid buffer — Rename backpressure via rdy().

Interleaves multi-thread dispatch within one cycle (Rename sends one
thread per cycle; Dispatch accumulates across threads).
"""

import os, sys, types
from collections import deque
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

        # --- Per-thread FIFOs + FSM ---
        # DISPATCH-2: Renamed state_fifos → pending_fifos and
        # state_squash_boundary → pending_squash_boundary.
        # These are written by @update_once (up_process), not @update_ff,
        # so they are pending_* buffers, not state_* (per 5-layer pattern).
        # state_fsm is a true state_* (only written by @update_ff reset
        # and by external FSM transition logic).
        s.pending_fifos = [
            deque(maxlen=cfg_rename_width) for _ in range(cfg_max_threads)
        ]
        s.state_fsm = [FSM_RUNNING] * cfg_max_threads
        s.pending_squash_boundary = [0] * cfg_max_threads

        # --- Pending buffers ---
        s.pending_rename_req = None
        s.pending_squashes = [0] * cfg_max_threads
        s._rr_tid = 0  # round-robin thread selector

        # --- CallerIfcCL outputs ---
        # DISPATCH-5-6-7: All downstream ports are CallerIfcCL with .rdy()
        # backpressure. lsq_insert_load/store were previously declared but
        # unused (dead code) — now wired in the dispatch loop below.
        s.iq_dispatch = CallerIfcCL(Type=object)
        s.lsq_insert_load = CallerIfcCL(Type=object)
        s.lsq_insert_store = CallerIfcCL(Type=object)

        # --- CalleeIfcCL: rename_to_iew ---
        def _rename_method(req):
            s.pending_rename_req = req

        def _rename_rdy():
            # Ready if any thread FIFO has space (buffer regardless of FSM)
            for tid in range(s.cfg_max_threads):
                if len(s.pending_fifos[tid]) < s.pending_fifos[tid].maxlen:
                    return True
            return False

        s.rename_to_iew = CalleeIfcCL(
            method=_rename_method, rdy=_rename_rdy,
        )

        # --- CalleeIfcCL: ic_squash ---
        def _squash_method(tid, seqnum):
            s.pending_squashes[tid] = seqnum

        def _squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(method=_squash_method, rdy=_squash_rdy)

        # --- @update_once: buffer rename, process squash, dispatch ---
        @update_once
        def up_process():
            # Buffer incoming rename bundle into per-thread FIFOs
            if s.pending_rename_req is not None:
                req = s.pending_rename_req
                for i in range(req.ri_size):
                    if not req.ri_valid[i]:
                        continue
                    inst_dict = req.ri_insts[i]
                    if inst_dict is None:
                        continue
                    tid = inst_dict.get("tid", 0)
                    fifo = s.pending_fifos[tid]
                    if len(fifo) < fifo.maxlen:
                        fifo.append(inst_dict)
                s.pending_rename_req = None

            # DISPATCH-3: Process pending squashes BEFORE dispatch.
            # Filter each thread's FIFO to discard entries younger than
            # the squash boundary. This runs after buffering so newly
            # buffered entries are also filtered, and before dispatch so
            # squashed entries are never dispatched.
            for tid in range(s.cfg_max_threads):
                if s.pending_squashes[tid] > 0:
                    boundary = s.pending_squashes[tid]
                    s.pending_squash_boundary[tid] = boundary
                    fifo = s.pending_fifos[tid]
                    kept = deque(maxlen=fifo.maxlen)
                    while fifo:
                        entry = fifo.popleft()
                        if entry.get("seqnum", 0) <= boundary:
                            kept.append(entry)
                    s.pending_fifos[tid] = kept
                    s.pending_squashes[tid] = 0

            # Round-robin dispatch across threads
            dispatched = 0
            start_tid = s._rr_tid
            for offset in range(s.cfg_max_threads):
                tid = (start_tid + offset) % s.cfg_max_threads
                # Skip dispatch if FSM is not Running (e.g., Blocked)
                if s.state_fsm[tid] != FSM_RUNNING:
                    continue
                fifo = s.pending_fifos[tid]
                while dispatched < s.cfg_dispatch_width and len(fifo) > 0:
                    inst_dict = fifo[0]

                    # DISPATCH-5: Check LSQ backpressure before insert.
                    # If LSQ is full, stall this thread (break, not
                    # continue — the head instruction can't be skipped).
                    is_load = inst_dict.get("IsLoad", False)
                    is_store = inst_dict.get("IsStore", False)
                    if is_load and not s.lsq_insert_load.rdy():
                        break
                    if is_store and not s.lsq_insert_store.rdy():
                        break

                    # DISPATCH-6: Check IQ backpressure before dispatch.
                    if not s.iq_dispatch.rdy():
                        break

                    # All downstream ports ready — dispatch.
                    iq_req = _build_iq_req(inst_dict, s)
                    # G5: capture lq_idx/sq_idx from LSQ insert, pass to MemIQ
                    if is_load:
                        lq_idx = s.lsq_insert_load(
                            inst_dict.get("seqnum", 0), tid,
                            inst_dict.get("pc", 0),
                            inst_dict.get("mem_size", 0),
                            inst_dict.get("IsLR", False), False,
                        )
                        iq_req.lq_idx = lq_idx
                    elif is_store:
                        sq_idx = s.lsq_insert_store(
                            inst_dict.get("seqnum", 0), tid,
                            inst_dict.get("pc", 0),
                            inst_dict.get("IsAtomic", False),
                            inst_dict.get("IsSC", False),
                            inst_dict.get("mem_size", 0),
                        )
                        iq_req.sq_idx = sq_idx
                    s.iq_dispatch(iq_req)
                    fifo.popleft()
                    dispatched += 1
                if dispatched >= s.cfg_dispatch_width:
                    break
            s._rr_tid = (start_tid + 1) % s.cfg_max_threads

        s.up_process = up_process

        # --- @update_ff: reset only (squash handled in up_process) ---
        @update_ff
        def up_commit():
            if s.reset:
                s.pending_fifos = [
                    deque(maxlen=cfg_rename_width) for _ in range(cfg_max_threads)
                ]
                s.state_fsm = [FSM_RUNNING] * cfg_max_threads
                s.pending_squash_boundary = [0] * cfg_max_threads
                s.pending_rename_req = None
                s.pending_squashes = [0] * cfg_max_threads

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

    # DISPATCH-4: Build inst object so IQ parent can route by op_class
    # and IQ entries can do squash checks (inst.seqnum) and wakeup
    # matching (inst.phys_src_reg[s_idx].flat_index).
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
