"""MemIQCL — Memory cluster IQ with STA/STD/LDA splitting (ADR 0027/0028).

At dispatch, a store instruction creates STA + STD entries (same seqnum).
A load creates LDA entry. Each micro-op issues independently through the
N×N age matrix. STA/LDA route to AddressCalcFU for eff_addr computation.

MEMIQ-3 fix: @update_once reads state_* only, buffers issues in
pending_issues. All state mutations happen in @update_ff (Layer 5).
"""

import os, sys
_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL, CallerIfcCL, Component, M, U, update_ff, update_once,
)
from .interfaces.dispatch_iq_ifc import IQDispatchReq
from .interfaces.iq_issue_ifc import IQIssueReq, MemUopType
from .params import O3Params as P


class MemIQCL(Component):
    """Memory cluster IQ with STA/STD/LDA decomposition (ADR 0027/0028)."""

    def construct(
        s,
        cfg_iq_size=12,
        cfg_max_threads=P.MaxThreads,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
        cfg_num_phys_regs=P.NumPhysIntRegs,  # Int for addr calc dest
        cfg_issue_width=1,
    ):
        s.cfg_iq_size = cfg_iq_size
        s.cfg_max_threads = cfg_max_threads
        s.cfg_max_src_regs = cfg_max_src_regs
        s.cfg_max_dest_regs = cfg_max_dest_regs
        s.cfg_num_phys_regs = cfg_num_phys_regs
        s.cfg_issue_width = cfg_issue_width

        # Entry: {valid, inst, tid, uop_type, src_ready[], all_ready, seqnum,
        #         lq_idx, sq_idx}
        def _make_entry():
            return {
                "valid": False, "inst": None, "tid": 0,
                "uop_type": None,  # 'STA', 'STD', 'LDA'
                "src_ready": [False] * s.cfg_max_src_regs,
                "all_srcs_ready": False, "seqnum": 0,
                "lq_idx": -1, "sq_idx": -1,
            }

        # -------------------------------------------------------------------
        # Persistent state (MEMIQ-3 fix: only @update_ff writes these).
        # R_FV12/R_FV04: const_func helpers for init.
        # -------------------------------------------------------------------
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
        # Layer 1 pending (set by CalleeIfcCL, consumed by @update_ff)
        # -------------------------------------------------------------------
        s.pending_inserts = []  # list of IQDispatchReq (multi-insert per cycle)
        s.pending_wakeup_dests = []
        s.pending_squash = [0] * s.cfg_max_threads

        # -------------------------------------------------------------------
        # Pending ops: @update_once → @update_ff
        # -------------------------------------------------------------------
        s.pending_issues = []  # list of issue-op dicts: {"idx": int, "inst": ref}

        s.iq_issue = CallerIfcCL(Type=object)

        # --- iq_dispatch CalleeIfcCL ---
        def _dispatch_method(req):
            s.pending_inserts += [req]

        def _dispatch_rdy():
            # R20: guard checks pending_inserts capacity
            if len(s.pending_inserts) >= P.MaxWidth:
                return False
            # MEMIQ-1: Require at least 2 free entries — stores split into
            # STA+STD (2 entries). Loads only need 1, but we can't know the
            # next request type at rdy() time. Conservative but safe.
            # Account for pending_inserts (each may need 1-2 slots).
            free = sum(1 for i in range(s.cfg_iq_size)
                       if not s.state_entries[i]["valid"])
            free -= len(s.pending_inserts)  # each pending takes at least 1 slot
            return free >= 2

        s.iq_dispatch = CalleeIfcCL(method=_dispatch_method, rdy=_dispatch_rdy)

        # --- wb_wake_destreg CalleeIfcCL ---
        def _wake_method(dest_regs, decr_wb_outstanding):
            s.pending_wakeup_dests += [(list(dest_regs), decr_wb_outstanding)]  # R24

        def _wake_rdy():
            # R20
            return len(s.pending_wakeup_dests) < s.cfg_iq_size

        s.wb_wake_destreg = CalleeIfcCL(method=_wake_method, rdy=_wake_rdy)

        # --- ic_squash CalleeIfcCL ---
        def _squash_method(seqnum, tid):
            s.pending_squash[tid] = seqnum

        def _squash_rdy():
            # R20
            for tid in range(s.cfg_max_threads):
                if s.pending_squash[tid] > 0:
                    return False
            return True

        s.ic_squash = CalleeIfcCL(method=_squash_method, rdy=_squash_rdy)

        # --- scheduleNonSpec CalleeIfcCL (Commit → IQ, broadcast to all clusters) ---
        def _non_spec_method(seqnum):
            # MemIQ: non-spec instructions don't route here; stub is a no-op.
            pass

        def _non_spec_rdy():
            return True

        s.scheduleNonSpec = CalleeIfcCL(
            method=_non_spec_method, rdy=_non_spec_rdy,
        )

        # R32: local helpers (defined in construct, not module-level)
        def _select_oldest_ready(claimed):
            """N×N age matrix: return index of oldest ready entry, or -1."""
            for i in range(s.cfg_iq_size):
                if claimed[i]:
                    continue
                e = s.state_entries[i]
                if not e["valid"] or not e["all_srcs_ready"]:
                    continue
                oldest = True
                for j in range(s.cfg_iq_size):
                    if j != i and not claimed[j]:
                        ej = s.state_entries[j]
                        if ej["valid"] and ej["all_srcs_ready"]:
                            if s.state_age_matrix[j][i]:
                                oldest = False
                                break
                if oldest:
                    return i
            return -1

        def _check_squash(entry):
            """Lazy squash: check seqnum against squash_boundary[tid]."""
            tid = entry["tid"]
            inst = entry["inst"]
            if inst and s.state_squash_boundary[tid] > 0:
                return inst.seqnum > s.state_squash_boundary[tid]
            return False

        def _make_iq_issue_req(inst, squashed, uop_type, lq_idx, sq_idx):
            return IQIssueReq(
                inst=inst, fu_idx=0,
                squashed=squashed, uop_type=uop_type,
                lq_idx=lq_idx, sq_idx=sq_idx,
            )

        # -------------------------------------------------------------------
        # @update_once: select + issue (reads state_* only, MEMIQ-3 fix)
        # -------------------------------------------------------------------
        @update_once
        def up_process():
            # Select + Issue (N×N age matrix, per-cluster)
            # R24: pre-allocated claimed array instead of set()
            claimed = [False] * s.cfg_iq_size
            for _ in range(s.cfg_issue_width):
                best = _select_oldest_ready(claimed)
                if best < 0:
                    break
                # Backpressure: ReadOperand's fromIQ has 1 slot. If occupied,
                # defer issue to next cycle to prevent overwrite.
                if not s.iq_issue.rdy():
                    break
                claimed[best] = True
                entry = s.state_entries[best]
                squashed = _check_squash(entry)
                uop_str = entry.get("uop_type")
                uop = MemUopType.NONE
                if uop_str == "STA":
                    uop = MemUopType.STA
                elif uop_str == "STD":
                    uop = MemUopType.STD
                elif uop_str == "LDA":
                    uop = MemUopType.LDA
                inst = entry["inst"]
                s.iq_issue(_make_iq_issue_req(
                    inst, squashed, uop,
                    entry.get("lq_idx", -1),
                    entry.get("sq_idx", -1),
                ))
                # Buffer deallocation for @update_ff (R24: += instead of .append)
                s.pending_issues += [{
                    "idx": best,
                    "inst": inst,
                }]

        s.up_process = up_process

        # -------------------------------------------------------------------
        # @update_ff: apply deferred state mutations (MEMIQ-3 fix)
        #
        # Order: dealloc → wakeups → insert → squash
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
            else:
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
                    # R_FV08: direct access instead of hasattr/getattr
                    if inst is not None:
                        srcs = inst.phys_src_reg if inst.phys_src_reg else []
                        ns = len(srcs)
                        for sri in range(s.cfg_max_src_regs):
                            if sri >= ns:
                                break
                            flat = srcs[sri].flat_index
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
                # R23: use range(N); R_FV08: inline _apply_wakeup logic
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
                            for dgi in range(s.cfg_iq_size):
                                if dgi >= ndg:
                                    break
                                dep_idx = dg[dgi]
                                if s.state_entries[dep_idx]["valid"]:
                                    e = s.state_entries[dep_idx]
                                    inst = e["inst"]
                                    if inst:
                                        srcs = inst.phys_src_reg
                                        ns = len(srcs)
                                        for s_idx in range(s.cfg_max_src_regs):
                                            if s_idx >= ns:
                                                break
                                            if srcs[s_idx].flat_index == flat_idx:
                                                e["src_ready"][s_idx] = True
                                                break
                                    # R_FV08: explicit loop instead of all()
                                    _all_ready = True
                                    ns2 = len(inst.phys_src_reg) if inst else 0
                                    for sri2 in range(s.cfg_max_src_regs):
                                        if sri2 >= ns2:
                                            break
                                        if not e["src_ready"][sri2]:
                                            _all_ready = False
                                            break
                                    e["all_srcs_ready"] = _all_ready if ns2 > 0 else True
                s.pending_wakeup_dests.clear()

                # --- 3. Apply dispatch inserts (multi-insert, STA/STD/LDA splitting) ---
                # R_FV08: fully inlined — no helper functions
                # Failed inserts (not enough slots) are retained for retry.
                remaining = []
                for _ins_idx in range(len(s.pending_inserts)):
                    req = s.pending_inserts[_ins_idx]
                    _inserted = False
                    is_store = req.is_store
                    is_load = req.is_load
                    seqnum = req.inst.seqnum if req.inst else 0
                    # Lost-wakeup fix: check scoreboard at insert time.
                    # ready_src_idx from rename may be stale. Update it with
                    # current scoreboard state to catch missed wakeups.
                    # _sb_ref is set by IEWCL via object.__setattr__.
                    _sb = getattr(s, '_sb_ref', None)
                    if _sb is not None:
                        _nps = len(req.phys_src_reg) if req.phys_src_reg else 0
                        for _si in range(s.cfg_max_src_regs):
                            if _si >= req.num_src_regs:
                                break
                            if _si < len(req.ready_src_idx) and not req.ready_src_idx[_si]:
                                if _si < _nps:
                                    _flat = req.phys_src_reg[_si].flat_index
                                    if 0 <= _flat < s.cfg_num_phys_regs:
                                        # Check state AND pending_unset bypass
                                        # (same logic as Scoreboard.getReg)
                                        if _sb.state_reg_scoreboard[_flat]:
                                            unset_pending = False
                                            for pu in _sb.pending_unset:
                                                if pu.valid and pu.phys_reg.flat_index == _flat:
                                                    unset_pending = True
                                                    break
                                            if not unset_pending:
                                                req.ready_src_idx[_si] = 1

                    if is_store:
                        idx1 = -1
                        for i in range(s.cfg_iq_size):
                            if not s.state_entries[i]["valid"]:
                                idx1 = i
                                _e = s.state_entries[i]
                                _e["valid"] = True; _e["inst"] = req.inst
                                _e["tid"] = req.inst.tid if req.inst else 0
                                _e["uop_type"] = "STA"; _e["seqnum"] = seqnum
                                _e["lq_idx"] = req.lq_idx; _e["sq_idx"] = req.sq_idx
                                _ns = min(req.num_src_regs, len(req.ready_src_idx))
                                for si in range(s.cfg_max_src_regs):
                                    if si >= _ns: break
                                    _e["src_ready"][si] = req.ready_src_idx[si]
                                _ar = True
                                for si in range(s.cfg_max_src_regs):
                                    if si >= _ns: break
                                    if not _e["src_ready"][si]: _ar = False; break
                                _e["all_srcs_ready"] = _ar if _ns > 0 else True
                                for si in range(s.cfg_max_src_regs):
                                    if si >= _ns: break
                                    if not req.ready_src_idx[si] and si < len(req.phys_src_reg):
                                        src = req.phys_src_reg[si]
                                        if 0 <= src.flat_index < s.cfg_num_phys_regs:
                                            s.state_depend_graph[src.flat_index] += [i]
                                for j in range(s.cfg_iq_size):
                                    if s.state_entries[j]["valid"] and j != i:
                                        s.state_age_matrix[j][i] = True
                                break
                        if idx1 >= 0:
                            idx2 = -1
                            for i in range(s.cfg_iq_size):
                                if not s.state_entries[i]["valid"]:
                                    idx2 = i
                                    _e = s.state_entries[i]
                                    _e["valid"] = True; _e["inst"] = req.inst
                                    _e["tid"] = req.inst.tid if req.inst else 0
                                    _e["uop_type"] = "STD"; _e["seqnum"] = seqnum
                                    _e["lq_idx"] = req.lq_idx; _e["sq_idx"] = req.sq_idx
                                    _ns = min(req.num_src_regs, len(req.ready_src_idx))
                                    for si in range(s.cfg_max_src_regs):
                                        if si >= _ns: break
                                        _e["src_ready"][si] = req.ready_src_idx[si]
                                    _ar = True
                                    for si in range(s.cfg_max_src_regs):
                                        if si >= _ns: break
                                        if not _e["src_ready"][si]: _ar = False; break
                                    _e["all_srcs_ready"] = _ar if _ns > 0 else True
                                    for si in range(s.cfg_max_src_regs):
                                        if si >= _ns: break
                                        if not req.ready_src_idx[si] and si < len(req.phys_src_reg):
                                            src = req.phys_src_reg[si]
                                            if 0 <= src.flat_index < s.cfg_num_phys_regs:
                                                s.state_depend_graph[src.flat_index] += [i]
                                    for j in range(s.cfg_iq_size):
                                        if s.state_entries[j]["valid"] and j != i:
                                            s.state_age_matrix[j][i] = True
                                    break
                            if idx2 < 0:
                                e = s.state_entries[idx1]
                                e["valid"] = False
                                e["inst"] = None
                                e["uop_type"] = None
                            else:
                                _inserted = True
                    elif is_load:
                        for i in range(s.cfg_iq_size):
                            if not s.state_entries[i]["valid"]:
                                _e = s.state_entries[i]
                                _e["valid"] = True; _e["inst"] = req.inst
                                _e["tid"] = req.inst.tid if req.inst else 0
                                _e["uop_type"] = "LDA"; _e["seqnum"] = seqnum
                                _e["lq_idx"] = req.lq_idx; _e["sq_idx"] = req.sq_idx
                                _ns = min(req.num_src_regs, len(req.ready_src_idx))
                                for si in range(s.cfg_max_src_regs):
                                    if si >= _ns: break
                                    _e["src_ready"][si] = req.ready_src_idx[si]
                                _ar = True
                                for si in range(s.cfg_max_src_regs):
                                    if si >= _ns: break
                                    if not _e["src_ready"][si]: _ar = False; break
                                _e["all_srcs_ready"] = _ar if _ns > 0 else True
                                for si in range(s.cfg_max_src_regs):
                                    if si >= _ns: break
                                    if not req.ready_src_idx[si] and si < len(req.phys_src_reg):
                                        src = req.phys_src_reg[si]
                                        if 0 <= src.flat_index < s.cfg_num_phys_regs:
                                            s.state_depend_graph[src.flat_index] += [i]
                                for j in range(s.cfg_iq_size):
                                    if s.state_entries[j]["valid"] and j != i:
                                        s.state_age_matrix[j][i] = True
                                _inserted = True
                                break
                    else:
                        for i in range(s.cfg_iq_size):
                            if not s.state_entries[i]["valid"]:
                                _e = s.state_entries[i]
                                _e["valid"] = True; _e["inst"] = req.inst
                                _e["tid"] = req.inst.tid if req.inst else 0
                                _e["uop_type"] = None; _e["seqnum"] = seqnum
                                _e["lq_idx"] = req.lq_idx; _e["sq_idx"] = req.sq_idx
                                _ns = min(req.num_src_regs, len(req.ready_src_idx))
                                for si in range(s.cfg_max_src_regs):
                                    if si >= _ns: break
                                    _e["src_ready"][si] = req.ready_src_idx[si]
                                _ar = True
                                for si in range(s.cfg_max_src_regs):
                                    if si >= _ns: break
                                    if not _e["src_ready"][si]: _ar = False; break
                                _e["all_srcs_ready"] = _ar if _ns > 0 else True
                                for si in range(s.cfg_max_src_regs):
                                    if si >= _ns: break
                                    if not req.ready_src_idx[si] and si < len(req.phys_src_reg):
                                        src = req.phys_src_reg[si]
                                        if 0 <= src.flat_index < s.cfg_num_phys_regs:
                                            s.state_depend_graph[src.flat_index] += [i]
                                for j in range(s.cfg_iq_size):
                                    if s.state_entries[j]["valid"] and j != i:
                                        s.state_age_matrix[j][i] = True
                                _inserted = True
                                break
                    if not _inserted:
                        remaining += [req]
                s.pending_inserts = remaining

                # --- 4. Apply squash: set boundary AND invalidate squashed entries ---
                # Squashed entries (seqnum > boundary) must be immediately
                # invalidated, not just lazily marked at issue time. Otherwise
                # not-ready squashed entries would stay in the IQ forever.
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
                                for j in range(s.cfg_iq_size):
                                    s.state_age_matrix[i][j] = False
                                    s.state_age_matrix[j][i] = False
                                entry["valid"] = False
                                entry["inst"] = None

                # --- 5. Auto-clear squash boundary when no squashed entries remain ---
                # Skip auto-clear in the same cycle as the squash to allow the
                # boundary to persist for at least one cycle.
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

        s.add_constraints(
            M(s.iq_dispatch) < U(up_process),
            M(s.iq_dispatch.rdy) < U(up_process),
            M(s.wb_wake_destreg) < U(up_process),
            M(s.wb_wake_destreg.rdy) < U(up_process),
            M(s.ic_squash) < U(up_process),
            M(s.ic_squash.rdy) < U(up_process),
        )


# =========================================================================
# Internal helpers — state mutators (called from @update_ff only)
# =========================================================================

def _alloc_entry(s, req, uop_type, seqnum):
    """Allocate one IQ entry from dispatch request.

    Returns the allocated index, or -1 if no free entry (MEMIQ-1: graceful
    failure instead of RuntimeError — rdy() should prevent this, but
    defensive handling avoids simulation crashes on caller bugs).

    Called ONLY from @update_ff. Mutates state_*.
    """
    for i in range(s.cfg_iq_size):
        if not s.state_entries[i]["valid"]:
            e = s.state_entries[i]
            e["valid"] = True
            e["inst"] = req.inst
            e["tid"] = req.inst.tid if req.inst else 0
            e["uop_type"] = uop_type
            e["seqnum"] = seqnum
            e["lq_idx"] = req.lq_idx
            e["sq_idx"] = req.sq_idx
            n_src = min(req.num_src_regs, len(req.ready_src_idx))
            for s_idx in range(n_src):
                e["src_ready"][s_idx] = req.ready_src_idx[s_idx]
            e["all_srcs_ready"] = all(
                e["src_ready"][s_idx] for s_idx in range(n_src)
            ) if n_src > 0 else True
            # Register dependents
            for s_idx in range(n_src):
                if not req.ready_src_idx[s_idx] and s_idx < len(req.phys_src_reg):
                    src = req.phys_src_reg[s_idx]
                    if 0 <= src.flat_index < s.cfg_num_phys_regs:
                        s.state_depend_graph[src.flat_index].append(i)
            # Update age matrix
            for j in range(s.cfg_iq_size):
                if s.state_entries[j]["valid"] and j != i:
                    s.state_age_matrix[j][i] = True
            return i
    return -1  # MEMIQ-1: no free entry — graceful failure


def _apply_wakeup(s, dep_idx, producer_flat_idx):
    """Mark the source operand that depends on producer_flat_idx as ready.

    Called ONLY from @update_ff. Mutates state_*.
    """
    e = s.state_entries[dep_idx]
    inst = e["inst"]
    if inst and hasattr(inst, 'phys_src_reg'):
        for s_idx in range(len(inst.phys_src_reg)):
            if inst.phys_src_reg[s_idx].flat_index == producer_flat_idx:
                e["src_ready"][s_idx] = True
                break
    # Re-evaluate all_srcs_ready (check only actual source count)
    num_src = len(inst.phys_src_reg) if (inst and hasattr(inst, 'phys_src_reg')) else 0
    e["all_srcs_ready"] = all(
        e["src_ready"][s] for s in range(num_src)
    ) if num_src > 0 else True
