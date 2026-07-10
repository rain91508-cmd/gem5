"""IntIQCL — Integer cluster IQ (2026-07-09 grilling, ADR 0028).

Per-cluster IQ for integer ops. Tracks operand readiness via dependGraph +
regScoreboard shadow. N×N age matrix selects oldest ready entry each cycle.
Combined IQ entry (= instList) — freed at issue.

ADR 0028: wb_wake_destreg carries dest_reg_flat_indices for direct-indexed
dependGraph lookup (no seqnum CAM). No fu_or_lsq_done_idx callback.

5-Layer Design Pattern:
  Layer 1: CalleeIfcCL methods → pending_*
  Layer 2-4: @update_once → process wakeups, select, issue
  Layer 5: @update_ff → commit state_*, clear consumed slots
"""

import os, sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL, CallerIfcCL, Component, M, U, update_ff, update_once,
)
from .interfaces.dispatch_iq_ifc import IQDispatchReq
from .interfaces.types import PhysRegId
from .params import O3Params as P


class IntIQCL(Component):
    """Integer cluster Issue Queue (ADR 0028)."""

    def construct(
        s,
        cfg_iq_size=24,
        cfg_max_threads=P.MaxThreads,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_num_phys_regs=P.NumPhysIntRegs,
        cfg_issue_width=1,
    ):
        s.cfg_iq_size = cfg_iq_size
        s.cfg_max_threads = cfg_max_threads
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_num_phys_regs = cfg_num_phys_regs
        s.cfg_issue_width = cfg_issue_width

        # -------------------------------------------------------------------
        # Persistent state (INTIQ-1 fix: only @update_ff writes these).
        # 5-layer pattern: state_* variables are persistent cross-cycle
        # state, committed exclusively by @update_ff (Layer 5).
        # @update_once reads state_* but never mutates it.
        # -------------------------------------------------------------------
        def _make_entry():
            return {
                "valid": False,
                "inst": None,
                "tid": 0,
                "src_ready": [False] * s.cfg_max_src_regs,
                "all_srcs_ready": False,
            }

        s.state_entries = [_make_entry() for _ in range(s.cfg_iq_size)]
        # dependGraph[phys_reg_flat_index] = list of IQ entry indices
        s.state_depend_graph = [[] for _ in range(s.cfg_num_phys_regs)]
        # N×N age matrix: age[i][j]=True means i is older than j
        s.state_age_matrix = [
            [False] * s.cfg_iq_size for _ in range(s.cfg_iq_size)
        ]
        s.state_squash_boundary = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Layer 1 pending: dispatch insert, wakeup deltas, squash delta
        # (set by CalleeIfcCL methods, consumed by @update_ff)
        # -------------------------------------------------------------------
        s.pending_insert = None  # IQDispatchReq or None
        s.pending_wakeup_dests = []  # list of (flat_indices, decr_wb_outstanding)
        s.pending_squash = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Pending ops: @update_once → @update_ff
        # @update_once reads state_*, computes what to issue, buffers here.
        # @update_ff applies the deferred state mutations.
        # -------------------------------------------------------------------
        s.pending_issues = []  # list of issue-op dicts: {"idx": int, "inst": ref}
        s.pending_free_indices = []  # entry indices to deallocate this cycle

        # -------------------------------------------------------------------
        # CallerIfcCL outputs
        # -------------------------------------------------------------------
        s.iq_issue = CallerIfcCL(Type=object)  # IQIssueReq

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL
        # -------------------------------------------------------------------
        def _dispatch_method(req):
            s.pending_insert = req

        def _dispatch_rdy():
            # Ready if any slot is free (reads committed state_*)
            for i in range(s.cfg_iq_size):
                if not s.state_entries[i]["valid"]:
                    return True
            return False

        s.iq_dispatch = CalleeIfcCL(
            method=_dispatch_method, rdy=_dispatch_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: wb_wake_destreg CalleeIfcCL (ADR 0028)
        # -------------------------------------------------------------------
        def _wake_method(dest_regs, decr_wb_outstanding):
            s.pending_wakeup_dests.append((list(dest_regs), decr_wb_outstanding))

        def _wake_rdy():
            return True

        s.wb_wake_destreg = CalleeIfcCL(
            method=_wake_method, rdy=_wake_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL
        # -------------------------------------------------------------------
        def _squash_method(seqnum, tid):
            s.pending_squash[tid] = seqnum

        def _squash_rdy():
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method, rdy=_squash_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 2-4: @update_once — select + issue (reads state_* only)
        #
        # INTIQ-1 fix: @update_once does NOT mutate state_*.
        # It reads committed state_* to select up to cfg_issue_width
        # oldest-ready instructions, buffers issue ops in pending_issues.
        # Actual deallocation, wakeup application, and insert happen in
        # @update_ff (Layer 5).
        # -------------------------------------------------------------------
        @update_once
        def up_process():
            # --- Select + Issue (N×N age matrix, read state_* only) ---
            # Track locally-claimed indices within this cycle's loop so
            # multiple issues per cycle don't re-select the same slot.
            claimed = set()
            for _ in range(s.cfg_issue_width):
                best_idx = -1
                for i in range(s.cfg_iq_size):
                    if i in claimed:
                        continue
                    entry = s.state_entries[i]
                    if not entry["valid"] or not entry["all_srcs_ready"]:
                        continue
                    is_oldest = True
                    for j in range(s.cfg_iq_size):
                        if j != i and s.state_entries[j]["valid"] and s.state_entries[j]["all_srcs_ready"]:
                            if j not in claimed and s.state_age_matrix[j][i]:
                                is_oldest = False
                                break
                    if is_oldest:
                        best_idx = i
                        break
                if best_idx < 0:
                    break
                claimed.add(best_idx)
                entry = s.state_entries[best_idx]
                # Squash check at issue time (reads state_squash_boundary)
                tid = entry["tid"]
                squashed = False
                if entry["inst"] and s.state_squash_boundary[tid] > 0:
                    if entry["inst"].seqnum > s.state_squash_boundary[tid]:
                        squashed = True
                # Issue via CallerIfcCL (combinational — same cycle)
                from .interfaces.iq_issue_ifc import IQIssueReq
                s.iq_issue(IQIssueReq(
                    inst=entry["inst"],
                    fu_idx=0,  # FU allocation deferred
                    squashed=squashed,
                ))
                # Buffer deallocation op for @update_ff
                s.pending_issues.append({
                    "idx": best_idx,
                    "inst": entry["inst"],
                })

        s.up_process = up_process

        # -------------------------------------------------------------------
        # Layer 5: @update_ff — apply all deferred state mutations
        #
        # Order: dealloc issued entries → apply wakeups → apply insert →
        #        apply squash. This ensures freed slots are reusable by
        #        the insert in the same cycle.
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                s.state_entries = [_make_entry() for _ in range(s.cfg_iq_size)]
                s.state_depend_graph = [[] for _ in range(s.cfg_num_phys_regs)]
                s.state_age_matrix = [
                    [False] * s.cfg_iq_size for _ in range(s.cfg_iq_size)
                ]
                s.state_squash_boundary = [0] * s.cfg_max_threads
                s.pending_insert = None
                s.pending_wakeup_dests = []
                s.pending_squash = [0] * s.cfg_max_threads
                s.pending_issues = []
            else:
                # --- 1. Deallocate issued entries ---
                for issue_op in s.pending_issues:
                    idx = issue_op["idx"]
                    inst = issue_op["inst"]
                    s.state_entries[idx]["valid"] = False
                    s.state_entries[idx]["inst"] = None
                    # INTIQ-2: Remove from depend_graph producer lists
                    if inst is not None and hasattr(inst, 'phys_src_reg'):
                        for src_reg in inst.phys_src_reg:
                            flat = getattr(src_reg, 'flat_index', -1)
                            if 0 <= flat < s.cfg_num_phys_regs:
                                dg = s.state_depend_graph[flat]
                                if idx in dg:
                                    dg.remove(idx)
                    # INTIQ-3: Clear age_matrix row and col
                    for j in range(s.cfg_iq_size):
                        s.state_age_matrix[idx][j] = False
                        s.state_age_matrix[j][idx] = False
                s.pending_issues.clear()

                # --- 2. Apply wakeups ---
                for dest_regs, _decr_wb in s.pending_wakeup_dests:
                    for flat_idx in dest_regs:
                        if 0 <= flat_idx < s.cfg_num_phys_regs:
                            for dep_idx in s.state_depend_graph[flat_idx]:
                                if s.state_entries[dep_idx]["valid"]:
                                    dep_inst = s.state_entries[dep_idx]["inst"]
                                    if dep_inst:
                                        for s_idx in range(s.cfg_max_src_regs):
                                            if hasattr(dep_inst, 'phys_src_reg'):
                                                srcs = dep_inst.phys_src_reg
                                                if s_idx < len(srcs) and srcs[s_idx].flat_index == flat_idx:
                                                    s.state_entries[dep_idx]["src_ready"][s_idx] = True
                                                    break
                                    # Re-evaluate all_srcs_ready
                                    s.state_entries[dep_idx]["all_srcs_ready"] = all(
                                        s.state_entries[dep_idx]["src_ready"][s_idx]
                                        for s_idx in range(s.cfg_max_src_regs)
                                    )
                s.pending_wakeup_dests.clear()

                # --- 3. Apply dispatch insert ---
                if s.pending_insert is not None:
                    req = s.pending_insert
                    for i in range(s.cfg_iq_size):
                        if not s.state_entries[i]["valid"]:
                            entry = s.state_entries[i]
                            entry["valid"] = True
                            entry["inst"] = req.inst
                            entry["tid"] = req.inst.tid if req.inst else 0
                            for s_idx in range(req.num_src_regs):
                                entry["src_ready"][s_idx] = req.ready_src_idx[s_idx]
                            entry["all_srcs_ready"] = all(
                                entry["src_ready"][s_idx]
                                for s_idx in range(req.num_src_regs)
                            )
                            # Register as dependent of not-ready producers
                            for s_idx in range(len(req.phys_src_reg)):
                                if s_idx < len(req.ready_src_idx) and not req.ready_src_idx[s_idx]:
                                    src_reg = req.phys_src_reg[s_idx]
                                    if 0 <= src_reg.flat_index < s.cfg_num_phys_regs:
                                        s.state_depend_graph[src_reg.flat_index].append(i)
                            # Update age matrix: new entry is youngest
                            for j in range(s.cfg_iq_size):
                                if s.state_entries[j]["valid"] and j != i:
                                    s.state_age_matrix[j][i] = True
                            break
                    s.pending_insert = None

                # --- 4. Apply squash ---
                for tid in range(s.cfg_max_threads):
                    if s.pending_squash[tid] > 0:
                        s.state_squash_boundary[tid] = s.pending_squash[tid]
                        s.pending_squash[tid] = 0

        s.up_commit = up_commit

        # -------------------------------------------------------------------
        # Constraints (Pitfall 1)
        # -------------------------------------------------------------------
        s.add_constraints(
            M(s.iq_dispatch) < U(up_process),
            M(s.iq_dispatch.rdy) < U(up_process),
            M(s.wb_wake_destreg) < U(up_process),
            M(s.wb_wake_destreg.rdy) < U(up_process),
            M(s.ic_squash) < U(up_process),
            M(s.ic_squash.rdy) < U(up_process),
        )
