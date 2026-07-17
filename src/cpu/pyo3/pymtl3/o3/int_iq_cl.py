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
from .interfaces.iq_issue_ifc import IQIssueReq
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
        # R_FV12/R_FV04: const_func helpers for init (no comprehension).
        # -------------------------------------------------------------------
        def _make_entry():
            return {
                "valid": False,
                "inst": None,
                "tid": 0,
                "src_ready": [False] * s.cfg_max_src_regs,
                "all_srcs_ready": False,
                "is_non_spec": False,     # Non-speculative: wait for commit head
                "seqnum": 0,              # For scheduleNonSpec CAM lookup
            }

        # cl_check: const_func
        def _make_state_entries():
            result = [None] * s.cfg_iq_size
            for i in range(s.cfg_iq_size):
                result[i] = _make_entry()
            return result

        # cl_check: const_func
        def _make_depend_graph():
            result = [None] * s.cfg_num_phys_regs
            for i in range(s.cfg_num_phys_regs):
                result[i] = []
            return result

        # cl_check: const_func
        def _make_age_matrix():
            result = [None] * s.cfg_iq_size
            for i in range(s.cfg_iq_size):
                result[i] = [False] * s.cfg_iq_size
            return result

        s.state_entries = _make_state_entries()
        s.state_depend_graph = _make_depend_graph()
        s.state_age_matrix = _make_age_matrix()
        s.state_squash_boundary = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Layer 1 pending: dispatch insert, wakeup deltas, squash delta
        # (set by CalleeIfcCL methods, consumed by @update_ff)
        # -------------------------------------------------------------------
        s.pending_inserts = []  # list of IQDispatchReq (multi-insert per cycle)
        s.pending_wakeup_dests = []  # list of (flat_indices, decr_wb_outstanding)
        s.pending_squash = [0] * s.cfg_max_threads
        s.pending_non_spec_release = 0  # seqnum to unblock (from Commit)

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

        # R32: Local helper wrapping external constructor.
        # cl_check: const_func
        def _make_iq_issue_req(inst, fu_idx, squashed):
            return IQIssueReq(
                inst=inst,
                fu_idx=fu_idx,
                squashed=squashed,
            )

        # -------------------------------------------------------------------
        # Layer 1: iq_dispatch CalleeIfcCL
        # -------------------------------------------------------------------
        def _dispatch_method(req):
            s.pending_inserts += [req]

        def _dispatch_rdy():
            # R20: guard checks pending_inserts capacity
            # Allow up to MaxWidth inserts per cycle (dispatch width).
            if len(s.pending_inserts) >= P.MaxWidth:
                return False
            # Check free slots: count both valid entries AND pending inserts
            # (pending_inserts will consume slots in @update_ff this cycle).
            used = 0
            for i in range(s.cfg_iq_size):
                if s.state_entries[i]["valid"]:
                    used += 1
            free = s.cfg_iq_size - used - len(s.pending_inserts)
            return free > 0

        s.iq_dispatch = CalleeIfcCL(
            method=_dispatch_method, rdy=_dispatch_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: wb_wake_destreg CalleeIfcCL (ADR 0028)
        # -------------------------------------------------------------------
        def _wake_method(dest_regs, decr_wb_outstanding):
            print(f"DBG IQ-WAKE dests={list(dest_regs)} decr={decr_wb_outstanding}")
            s.pending_wakeup_dests += [(list(dest_regs), decr_wb_outstanding)]  # R24: += instead of .append

        def _wake_rdy():
            # R20: guard checks pending_wakeup_dests capacity
            return len(s.pending_wakeup_dests) < s.cfg_iq_size

        s.wb_wake_destreg = CalleeIfcCL(
            method=_wake_method, rdy=_wake_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: ic_squash CalleeIfcCL
        # -------------------------------------------------------------------
        def _squash_method(seqnum, tid):
            s.pending_squash[tid] = seqnum

        def _squash_rdy():
            # R20: guard checks pending_squash availability
            for tid in range(s.cfg_max_threads):
                if s.pending_squash[tid] > 0:
                    return False
            return True

        s.ic_squash = CalleeIfcCL(
            method=_squash_method, rdy=_squash_rdy,
        )

        # -------------------------------------------------------------------
        # Layer 1: scheduleNonSpec CalleeIfcCL (Commit → IQ)
        # -------------------------------------------------------------------
        def _non_spec_method(seqnum):
            s.pending_non_spec_release = seqnum

        def _non_spec_rdy():
            return s.pending_non_spec_release == 0

        s.scheduleNonSpec = CalleeIfcCL(
            method=_non_spec_method, rdy=_non_spec_rdy,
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
            # R24: pre-allocated claimed array instead of set()
            claimed = [False] * s.cfg_iq_size
            for _ in range(s.cfg_issue_width):
                best_idx = -1
                for i in range(s.cfg_iq_size):
                    if claimed[i]:
                        continue
                    entry = s.state_entries[i]
                    if not entry["valid"] or not entry["all_srcs_ready"]:
                        continue
                    # Non-speculative entries: skip until released by Commit
                    if entry["is_non_spec"]:
                        continue
                    is_oldest = True
                    for j in range(s.cfg_iq_size):
                        if j != i and s.state_entries[j]["valid"] and s.state_entries[j]["all_srcs_ready"]:
                            if not claimed[j] and s.state_age_matrix[j][i]:
                                is_oldest = False
                                break
                    if is_oldest:
                        best_idx = i
                        break
                if best_idx < 0:
                    break
                # Backpressure: ReadOperand's fromIQ has 1 slot. If occupied,
                # defer issue to next cycle to prevent overwrite.
                if not s.iq_issue.rdy():
                    break
                claimed[best_idx] = True
                entry = s.state_entries[best_idx]
                # Squash check at issue time (reads state_squash_boundary)
                tid = entry["tid"]
                squashed = False
                if entry["inst"] and s.state_squash_boundary[tid] > 0:
                    if entry["inst"].seqnum > s.state_squash_boundary[tid]:
                        squashed = True
                # Issue via CallerIfcCL (combinational — same cycle).
                # ReadOperand buffers into pending_fromiq in fromIQ(),
                # committed to state_fromiq by @update_ff, processed
                # in the NEXT tick's @update_once (1-tick buffered path).
                s.iq_issue(_make_iq_issue_req(
                    inst=entry["inst"],
                    fu_idx=0,  # FU allocation deferred
                    squashed=squashed,
                ))
                # Buffer deallocation op for @update_ff (R24: += instead of .append)
                s.pending_issues += [{
                    "idx": best_idx,
                    "inst": entry["inst"],
                }]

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
                s.state_entries = _make_state_entries()
                s.state_depend_graph = _make_depend_graph()
                s.state_age_matrix = _make_age_matrix()
                s.state_squash_boundary = [0] * s.cfg_max_threads
                s.pending_inserts = []
                s.pending_wakeup_dests = []
                s.pending_squash = [0] * s.cfg_max_threads
                s.pending_issues = []
                s.pending_free_indices = []  # R17
                s.pending_non_spec_release = 0
            else:
                print(f"DBG IQ-UPCOMMIT id={id(s)} pend_ins={len(s.pending_inserts)} pend_wake={len(s.pending_wakeup_dests)}")
                # --- 1. Deallocate issued entries ---
                # R23: use range(N) instead of iterating list
                for pi in range(s.cfg_iq_size):
                    if pi >= len(s.pending_issues):
                        break
                    issue_op = s.pending_issues[pi]
                    idx = issue_op["idx"]
                    inst = issue_op["inst"]
                    s.state_entries[idx]["valid"] = False
                    s.state_entries[idx]["inst"] = None
                    # INTIQ-2: Remove from depend_graph (R_FV08: direct access, no hasattr)
                    if inst is not None:
                        # R_FV02: use cfg_max_src_regs
                        srcs = inst.phys_src_reg if inst.phys_src_reg else []
                        n_srcs = len(srcs)
                        for sri in range(s.cfg_max_src_regs):
                            if sri >= n_srcs:
                                break
                            src_reg = srcs[sri]
                            flat = src_reg.flat_index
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
                # R23: use range(N) instead of iterating list
                for wi in range(s.cfg_iq_size):
                    if wi >= len(s.pending_wakeup_dests):
                        break
                    dest_regs, _decr_wb = s.pending_wakeup_dests[wi]
                    ndr = len(dest_regs)
                    for dri in range(s.cfg_max_dest_regs):
                        if dri >= ndr:
                            break
                        flat_idx = dest_regs[dri]
                        if 0 <= flat_idx < s.cfg_num_phys_regs:
                            dg = s.state_depend_graph[flat_idx]
                            ndg = len(dg)
                            print(f"DBG IQ-APPLY-WAKE flat_idx={flat_idx} dg_len={ndg} entries={[dg[i] for i in range(min(ndg, s.cfg_iq_size))]}")
                            for dgi in range(s.cfg_iq_size):
                                if dgi >= ndg:
                                    break
                                dep_idx = dg[dgi]
                                if s.state_entries[dep_idx]["valid"]:
                                    dep_inst = s.state_entries[dep_idx]["inst"]
                                    if dep_inst:
                                        srcs = dep_inst.phys_src_reg
                                        ns = len(srcs)
                                        for s_idx in range(s.cfg_max_src_regs):
                                            if s_idx >= ns:
                                                break
                                            if srcs[s_idx].flat_index == flat_idx:
                                                s.state_entries[dep_idx]["src_ready"][s_idx] = True
                                                print(f"DBG IQ-WOKE entry={dep_idx} seqnum={dep_inst.seqnum} src_idx={s_idx} flat={flat_idx}")
                                                break
                                        # R_FV08: explicit loop instead of all()
                                        # Bug fix: bound by ns (actual src reg count),
                                        # not cfg_max_src_regs — unused slots default
                                        # to False and would block wakeup forever.
                                        _all_ready = True
                                        for s_idx in range(s.cfg_max_src_regs):
                                            if s_idx >= ns:
                                                break
                                            if not s.state_entries[dep_idx]["src_ready"][s_idx]:
                                                _all_ready = False
                                                break
                                        s.state_entries[dep_idx]["all_srcs_ready"] = _all_ready
                                        print(f"DBG IQ-READY entry={dep_idx} seqnum={dep_inst.seqnum} all_ready={_all_ready}")
                s.pending_wakeup_dests.clear()

                # --- 3. Apply dispatch inserts (multi-insert per cycle) ---
                for _ins_idx in range(len(s.pending_inserts)):
                    req = s.pending_inserts[_ins_idx]
                    for i in range(s.cfg_iq_size):
                        if not s.state_entries[i]["valid"]:
                            entry = s.state_entries[i]
                            entry["valid"] = True
                            entry["inst"] = req.inst
                            entry["tid"] = req.inst.tid if req.inst else 0
                            entry["seqnum"] = req.inst.seqnum if req.inst else 0
                            # Non-speculative: set flag, mark all srcs ready
                            # (no real data dependencies), block issue until
                            # scheduleNonSpec from Commit.
                            entry["is_non_spec"] = getattr(req, "is_non_speculative", False)
                            # Lost-wakeup fix: check scoreboard at insert time.
                            # ready_src_idx from rename may be stale (producer
                            # completed between rename and dispatch). Query the
                            # current scoreboard state to catch missed wakeups.
                            # Requires constraint: Scoreboard.up_commit < up_commit.
                            # _sb_ref is set by IEWCL via object.__setattr__.
                            _sb = getattr(s, '_sb_ref', None)
                            nps = len(req.phys_src_reg) if req.phys_src_reg else 0
                            for s_idx in range(s.cfg_max_src_regs):
                                if s_idx >= req.num_src_regs:
                                    break
                                src_ready = bool(req.ready_src_idx[s_idx]) if s_idx < len(req.ready_src_idx) else True
                                if not src_ready and _sb is not None:
                                    if s_idx < nps:
                                        flat = req.phys_src_reg[s_idx].flat_index
                                        if 0 <= flat < s.cfg_num_phys_regs:
                                            # Check state_reg_scoreboard AND
                                            # pending_unset bypass (same logic as
                                            # Scoreboard.getReg). A phys reg is
                                            # ready only if state=1 AND no
                                            # pending_unset. Without the bypass
                                            # check, the IQ would incorrectly
                                            # mark a just-unset reg as ready.
                                            sb_val = _sb.state_reg_scoreboard[flat]
                                            if sb_val:
                                                unset_pending = False
                                                for pu in _sb.pending_unset:
                                                    if pu.valid and pu.phys_reg.flat_index == flat:
                                                        unset_pending = True
                                                        break
                                                if not unset_pending:
                                                    src_ready = True
                                entry["src_ready"][s_idx] = src_ready
                            # R_FV08: explicit loop instead of all()
                            _all_ready = True
                            for s_idx in range(s.cfg_max_src_regs):
                                if s_idx >= req.num_src_regs:
                                    break
                                if not entry["src_ready"][s_idx]:
                                    _all_ready = False
                                    break
                            entry["all_srcs_ready"] = _all_ready
                            # Non-spec: no dependGraph registration (no real deps)
                            if not entry["is_non_spec"]:
                                # Register as dependent of not-ready producers
                                for s_idx in range(s.cfg_max_src_regs):
                                    if s_idx >= nps:
                                        break
                                    if not entry["src_ready"][s_idx]:
                                        src_reg = req.phys_src_reg[s_idx]
                                        if 0 <= src_reg.flat_index < s.cfg_num_phys_regs:
                                            s.state_depend_graph[src_reg.flat_index] += [i]
                            # Update age matrix: new entry is youngest
                            for j in range(s.cfg_iq_size):
                                if s.state_entries[j]["valid"] and j != i:
                                    s.state_age_matrix[j][i] = True
                            break
                s.pending_inserts.clear()

                # --- 4. Apply non-spec release (Commit → IQ) ---
                if s.pending_non_spec_release > 0:
                    target_seq = s.pending_non_spec_release
                    for i in range(s.cfg_iq_size):
                        entry = s.state_entries[i]
                        if entry["valid"] and entry["is_non_spec"] and entry["seqnum"] == target_seq:
                            entry["is_non_spec"] = False
                            break
                    s.pending_non_spec_release = 0

                # --- 5. Apply squash: set boundary AND invalidate squashed entries ---
                # Squashed entries (seqnum > boundary) must be immediately
                # invalidated, not just lazily marked at issue time. Otherwise
                # not-ready squashed entries would stay in the IQ forever,
                # blocking dispatch and wasting entries.
                _squash_this_cycle = [False] * s.cfg_max_threads
                for tid in range(s.cfg_max_threads):
                    if s.pending_squash[tid] > 0:
                        s.state_squash_boundary[tid] = s.pending_squash[tid]
                        s.pending_squash[tid] = 0
                        _squash_this_cycle[tid] = True
                        # Invalidate all entries with seqnum > boundary
                        for i in range(s.cfg_iq_size):
                            entry = s.state_entries[i]
                            if (entry["valid"] and entry["inst"] is not None
                                    and entry["tid"] == tid
                                    and entry["inst"].seqnum > s.state_squash_boundary[tid]):
                                # Clean up depend_graph: remove this entry from
                                # all source registers' dependent lists
                                inst = entry["inst"]
                                if inst is not None:
                                    srcs = inst.phys_src_reg if inst.phys_src_reg else []
                                    n_srcs = len(srcs)
                                    for sri in range(s.cfg_max_src_regs):
                                        if sri >= n_srcs:
                                            break
                                        flat = srcs[sri].flat_index
                                        if 0 <= flat < s.cfg_num_phys_regs:
                                            dg = s.state_depend_graph[flat]
                                            if i in dg:
                                                dg.remove(i)
                                # Clean up age_matrix
                                for j in range(s.cfg_iq_size):
                                    s.state_age_matrix[i][j] = False
                                    s.state_age_matrix[j][i] = False
                                # Invalidate entry
                                entry["valid"] = False
                                entry["inst"] = None

                # --- 6. Auto-clear squash boundary when no squashed entries remain ---
                # Once all entries with seqnum > boundary have been invalidated
                # (above) or issued, clear the boundary so new instructions
                # from the correct path (post-redirect) are not marked as squashed.
                # Skip auto-clear in the same cycle as the squash to allow the
                # boundary to persist for at least one cycle (correct behavior:
                # new entries from the wrong path may still arrive this cycle).
                for tid in range(s.cfg_max_threads):
                    if s.state_squash_boundary[tid] > 0 and not _squash_this_cycle[tid]:
                        has_squashed = False
                        for i in range(s.cfg_iq_size):
                            entry_i = s.state_entries[i]
                            if (entry_i["valid"] and entry_i["inst"] is not None
                                    and entry_i["tid"] == tid
                                    and entry_i["inst"].seqnum > s.state_squash_boundary[tid]):
                                has_squashed = True
                                break
                        if not has_squashed:
                            s.state_squash_boundary[tid] = 0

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
            M(s.scheduleNonSpec) < U(up_process),
            M(s.scheduleNonSpec.rdy) < U(up_process),
        )
