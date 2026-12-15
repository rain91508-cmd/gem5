"""Shared test infrastructure for Commit CL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Import strategy:
  1. Import real pymtl3 FIRST (before any local path manipulation)
  2. Add local pymtl3/ directory to sys.path for o3.* imports
  3. Create dummy 'o3' package module to prevent o3/__init__.py
     from importing the full pipeline (O3CoreCL)
"""

import os
import sys
import types

import pymtl3

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules
# ---------------------------------------------------------------------------

_o3_path = os.path.join(_o3_dir, "o3")
if "o3" in sys.modules:
    _existing = sys.modules["o3"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_path]:
        _existing.__path__ = [_o3_path]
    if not hasattr(_existing, "__package__") or _existing.__package__ != "o3":
        _existing.__package__ = "o3"
else:
    _o3_module = types.ModuleType("o3")
    _o3_module.__path__ = [_o3_path]
    _o3_module.__package__ = "o3"
    sys.modules["o3"] = _o3_module

_o3_interfaces_path = os.path.join(_o3_dir, "o3", "interfaces")
if "o3.interfaces" in sys.modules:
    _existing = sys.modules["o3.interfaces"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_interfaces_path]:
        _existing.__path__ = [_o3_interfaces_path]
    if (
        not hasattr(_existing, "__package__")
        or _existing.__package__ != "o3.interfaces"
    ):
        _existing.__package__ = "o3.interfaces"
else:
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [_o3_interfaces_path]
    _o3_interfaces.__package__ = "o3.interfaces"
    sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import (
    CalleeIfcCL,
    Component,
    DefaultPassGroup,
)

# ---------------------------------------------------------------------------
# Prevent global state leakage between tests (Pitfall 5)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    """Reset PyMTL3 global state between tests.

    Uses PYMTL3_SEED env var for random seed control:
    - PYMTL3_SEED=N: random.seed(N) for deterministic schedule
    - PYMTL3_SEED not set: random.seed() for truly random schedule (default)
    """
    import os
    import random

    from pymtl3.dsl.Component import Component

    if hasattr(Component, "reset_test_state"):
        Component.reset_test_state()  # linecache + GC + random.seed(42)

    seed = os.environ.get("PYMTL3_SEED")
    if seed is not None and seed != "":
        random.seed(int(seed))
    else:
        random.seed()  # reseed from system entropy (truly random)


# ---------------------------------------------------------------------------
# Mock callee components for Commit's CallerIfcCL ports
# ---------------------------------------------------------------------------


class MockROB(Component):
    """Mock ROB callee that captures CommitToROBReq calls.

    Provides split CalleeIfcCL interfaces (rob_read_head, rob_retire,
    rob_squash, rob_clear_can_commit) matching CommitCL's split
    CallerIfcCL ports.  Also keeps the legacy rob_commit for backward
    compatibility with tests that push via commit.rob_resp().
    """

    def construct(s, max_threads=1):
        from o3.interfaces.commit_rob_ifc import (
            ROBClearCanCommitResp,
            ROBFindResp,
            ROBReadHeadResp,
            ROBRetireResp,
            ROBSquashResp,
            ROBToCommitResp,
        )

        s.captured_reqs = (
            []
        )  # Legacy CommitToROBReq captures (for test assertions)
        s.next_resp = None  # Pre-canned ROBToCommitResp for rob_read_head
        s.next_peek = None  # Pre-canned ROBFindResp for the resolve join
        # F3: optional N-wide head batch (lists of ROBHeadInst / bool) —
        # when set, rob_read_head returns them as head_batch_insts/valid so
        # tests can drive multi-entry batch walks (HD-1..HD-4).  Default
        # None keeps the pre-F3 behavior (empty batch → Commit's scalar
        # head_inst contract fallback).
        s.next_batch_insts = None
        s.next_batch_valid = None
        s._max_threads = max_threads

        def _rob_peek_method(req):
            """ADR-0048 P2.4: the resolve join's O(1) slot read."""
            if s.next_peek is not None:
                return s.next_peek
            return ROBFindResp()

        s.rob_peek = CalleeIfcCL(
            method=_rob_peek_method,
            rdy=lambda: True,
        )

        # --- rob_read_head: read-only, always ready ---
        def _rob_read_head_method(req):
            """Return the pre-canned ROBToCommitResp or a default empty one."""
            if s.next_resp is not None:
                resp_val = s.next_resp
            else:
                resp_val = _make_default_resp()
            # Build a ROBReadHeadResp from the legacy ROBToCommitResp fields
            from o3.interfaces.commit_rob_ifc import ROBReadHeadResp

            # P7/P8: the window exports are per-thread and Commit copies
            # them into its own per-thread arrays (taking the response's
            # length), so pad them to the configured thread count — the
            # interface defaults are sized P.MaxThreads (=1), which is
            # shorter than a multi-thread fixture's cfg_max_threads.
            def _pad(seq, fill):
                lst = list(seq)
                while len(lst) < s._max_threads:
                    lst.append(fill)
                return lst

            _hr = ROBReadHeadResp(
                head_inst=resp_val.rob_head_inst,
                head_valid=resp_val.rob_head_valid,
                head_ready=resp_val.rob_head_ready,
                head_valid_per_thread=list(resp_val.rob_head_valid_per_thread),
                head_ready_per_thread=list(resp_val.rob_head_ready_per_thread),
                free_entries_per_thread=list(
                    resp_val.rob_free_entries_per_thread
                ),
                is_empty_per_thread=list(resp_val.rob_is_empty_per_thread),
                entries_changed=list(resp_val.rob_entries_changed),
                youngest_seqnum=list(resp_val.rob_youngest_seqnum),
                # P8 window state (alloc pointer + window generation).
                alloc_ptr_per_thread=_pad(
                    resp_val.rob_alloc_ptr_per_thread, 0
                ),
                gen_per_thread=_pad(resp_val.rob_gen_per_thread, 0),
                # P7 position-domain window state.
                alloc_count_per_thread=_pad(
                    resp_val.rob_alloc_count_per_thread, 0
                ),
                max_entries_per_thread=_pad(
                    resp_val.rob_max_entries_per_thread, 0
                ),
                last_retired_alloc_no_per_thread=_pad(
                    resp_val.rob_last_retired_alloc_no_per_thread, -1
                ),
                can_commit=resp_val.rob_can_commit,
                free_entries=resp_val.rob_free_entries,
                find_inst=resp_val.rob_find_inst,
            )
            # F3: optional N-wide batch override (see construct comment).
            if s.next_batch_insts is not None:
                _hr.head_batch_insts = list(s.next_batch_insts)
            if s.next_batch_valid is not None:
                _hr.head_batch_valid = list(s.next_batch_valid)
            return _hr

        s.rob_read_head = CalleeIfcCL(
            method=_rob_read_head_method,
            rdy=lambda: True,
        )

        # --- rob_retire: captures retire requests ---
        def _rob_retire_method(req):
            """Capture retire request as a legacy CommitToROBReq for test assertions."""
            from o3.interfaces.commit_rob_ifc import CommitToROBReq

            creq = CommitToROBReq()
            creq.rob_retire_req = True
            creq.rob_retire_thread = req.tid
            creq.rob_retire_count = req.count
            creq.rob_retire_squashed_only = req.squashed_only
            s.captured_reqs.append(creq)
            return ROBRetireResp()

        s.rob_retire = CalleeIfcCL(
            method=_rob_retire_method,
            rdy=lambda: True,
        )

        # --- rob_squash: captures squash requests ---
        def _rob_squash_method(req):
            """Capture squash request as a legacy CommitToROBReq for test assertions."""
            from o3.interfaces.commit_rob_ifc import CommitToROBReq

            creq = CommitToROBReq()
            creq.rob_squash_req = True
            creq.rob_squash_thread = req.tid
            creq.rob_squash_seqnum = req.seqnum
            s.captured_reqs.append(creq)
            return ROBSquashResp()

        s.rob_squash = CalleeIfcCL(
            method=_rob_squash_method,
            rdy=lambda: True,
        )

        # --- rob_clear_can_commit: captures clear_can_commit requests ---
        def _rob_clear_can_commit_method(req):
            """Capture clear_can_commit request as a legacy CommitToROBReq for test assertions."""
            from o3.interfaces.commit_rob_ifc import CommitToROBReq

            creq = CommitToROBReq()
            creq.rob_clear_can_commit_req = True
            creq.rob_clear_can_commit_thread = req.tid
            creq.rob_clear_can_commit_seqnum = req.seqnum
            s.captured_reqs.append(creq)
            return ROBClearCanCommitResp()

        s.rob_clear_can_commit = CalleeIfcCL(
            method=_rob_clear_can_commit_method,
            rdy=lambda: True,
        )

        # --- Legacy rob_commit (for tests that push via commit.rob_resp) ---
        def _rob_commit_method(req):
            s.captured_reqs.append(req)
            if s.next_resp is not None:
                return s.next_resp
            return _make_default_resp()

        def _rob_commit_rdy():
            return True

        s.rob_commit = CalleeIfcCL(
            method=_rob_commit_method,
            rdy=_rob_commit_rdy,
        )

        def _make_default_resp():
            resp = ROBToCommitResp()
            nt = s._max_threads
            if nt > len(resp.rob_youngest_seqnum):
                resp.rob_head_valid_per_thread = [False] * nt
                resp.rob_head_ready_per_thread = [False] * nt
                resp.rob_free_entries_per_thread = [0] * nt
                resp.rob_is_empty_per_thread = [False] * nt
                resp.rob_youngest_seqnum = [0] * nt
                resp.rob_squash_done = [False] * nt
                resp.rob_entries_changed = [False] * nt
            return resp

    def line_trace(s):
        return "MockROB"


class MockRenameMap(Component):
    """Mock RenameMap callee that captures CommitRenameMapReq calls.

    M6 Option B (ADR 0005): supports ``next_old_phys_reg`` — a list of
    ``PhysRegId`` indexed by dest slot ``d``.  When set, each call returns
    a ``CommitRenameMapResp`` whose ``cmt_map_old_phys_reg[d]`` matches
    this list, simulating RenameMap returning the OLD phys reg that was
    at ``arch_reg`` before the write.  Tests configure this to drive the
    FreeList-reclamation path in Commit.
    """

    def construct(s):
        s.captured_reqs = []
        s.next_old_phys_reg = None

        def _commit_set_req_method(req):
            s.captured_reqs.append(req)
            from o3.interfaces.commit_renamemap_ifc import CommitRenameMapResp

            resp = CommitRenameMapResp()
            resp.cmt_map_set_ack = True
            # Bulk one-call-per-cycle protocol (user ruling 2026-09-28):
            # entry i of the request batch gets next_old_phys_reg[i]
            # (last element repeated if the configured list is shorter).
            if s.next_old_phys_reg is not None:
                for i in range(req.cmt_map_count):
                    j = min(i, len(s.next_old_phys_reg) - 1)
                    resp.cmt_map_old_phys_reg[i] = s.next_old_phys_reg[j]
            return resp

        def _commit_set_req_rdy():
            return True

        s.commit_set_req = CalleeIfcCL(
            method=_commit_set_req_method,
            rdy=_commit_set_req_rdy,
        )

    def line_trace(s):
        return "MockRenameMap"


class MockFreeList(Component):
    """Mock FreeList callee that captures CommitFreeListReq calls."""

    def construct(s):
        s.captured_reqs = []

        def _free_req_method(req):
            s.captured_reqs.append(req)

        def _free_req_rdy():
            return True

        s.free_req = CalleeIfcCL(
            method=_free_req_method,
            rdy=_free_req_rdy,
        )

    def line_trace(s):
        return "MockFreeList"


class MockCpuTrap(Component):
    """Mock CPU trap hook callee that captures trap calls.

    The model's cpu_trap CallerIfcCL is called with 2 args:
    (fault_info, faulting_pc). The pc is captured alongside the
    fault_info so tests can verify both. captured_reqs[-1] remains
    the FaultInfo (for backward compat with existing assertions).
    """

    def construct(s):
        s.captured_reqs = []
        s.captured_pcs = []

        def _cpu_trap_method(req, pc=0):
            s.captured_reqs.append(req)
            s.captured_pcs.append(pc)

        def _cpu_trap_rdy():
            return True

        s.cpu_trap = CalleeIfcCL(
            method=_cpu_trap_method,
            rdy=_cpu_trap_rdy,
        )

    def line_trace(s):
        return "MockCpuTrap"


class MockNonSpecReady(Component):
    """Mock callee that captures nonSpecInstReady(rob_idx) calls.

    Fix 11 (commit e55ce6a059) replaced rob_clear_can_commit with
    nonSpecInstReady as the release signal for non-speculative
    instructions at the ROB head. This mock lets tests verify the
    new release path.  P2: the payload is the head's rob_idx (the
    list keeps its historical name).
    """

    def construct(s):
        s.captured_seqnums = []

        def _non_spec_ready_method(rob_idx):
            s.captured_seqnums.append(rob_idx)

        def _non_spec_ready_rdy():
            return True

        s.non_spec_inst_ready = CalleeIfcCL(
            method=_non_spec_ready_method,
            rdy=_non_spec_ready_rdy,
        )

    def line_trace(s):
        return "MockNonSpecReady"


def project_trap_updates(updates):
    """F2: project a TrapUpdateSet record to the plain
    {csr_num: value} dict the assertions are written against
    (present slots only). None (no update) projects to {}."""
    if updates is None:
        return {}
    from o3.csr_file_cl import TRAP_WRITE_KEYS

    return {
        TRAP_WRITE_KEYS[i]: updates.values[i]
        for i in range(14)
        if updates.present[i]
    }


class MockTrapWrite(Component):
    """Mock callee that captures the per-CSR trap-update set applied via
    csr_file.trap_write (ADR 0040 head-time mechanism, plan-set 2026-08-25).
    Captures are projected to plain dicts (project_trap_updates).
    """

    def construct(s):
        s.captured_updates = []

        def _trap_write_method(tid=0, updates=None):
            s.captured_updates.append((tid, project_trap_updates(updates)))

        def _trap_write_rdy():
            return True

        s.trap_write = CalleeIfcCL(
            method=_trap_write_method,
            rdy=_trap_write_rdy,
        )

    def line_trace(s):
        return "MockTrapWrite"


class MockFpDirty(Component):
    """Mock callee for the Commit→CSRFile fp_dirty side-port (F3,
    plan-set 2026-11-18 P4, grill Q4).  Captures every fire — the
    mstatus.FS→Dirty request fired in the batch's own retire tick for a
    retiring instruction with a REG_CLASS_FLOAT/REG_CLASS_FFLAGS dest."""

    def construct(s):
        s.captured_tids = []

        def _fp_dirty_method(tid=0):
            s.captured_tids.append(tid)

        def _fp_dirty_rdy():
            return True

        s.fp_dirty = CalleeIfcCL(
            method=_fp_dirty_method,
            rdy=_fp_dirty_rdy,
        )

    def line_trace(s):
        return "MockFpDirty"


class MockCsrRead(Component):
    """Mock callee for the Commit→CSRFile combinational csr_read port
    (plan-set 2026-08-24/2026-08-25 head-time generator).  Returns
    configurable committed CSR values."""

    def construct(s):
        s.values = {}

        def _csr_read_method(tid=0, csr_num=0):
            return s.values.get(csr_num, 0)

        def _csr_read_rdy():
            return True

        s.csr_read = CalleeIfcCL(
            method=_csr_read_method,
            rdy=_csr_read_rdy,
        )

    def line_trace(s):
        return "MockCsrRead"


# ---------------------------------------------------------------------------
# Test Harness: parent component containing Commit + mocks
# ---------------------------------------------------------------------------


class MockSREQuery(Component):
    """Mock ROB callee for Commit's ``rob_sre_query`` CallerIfcCL.

    A1 (Design A'): Commit's IEW-squash guard indexes the requesting
    instruction's own SRE via this combinational query.  The mock returns
    all-IDLE SREs (state=1 = DISPATCHING, no boundary), so the SRE cancel
    test never rejects on its own — the block tests then still exercise the
    accept path.  A test can override ``sres_shadow[tid][sid]`` to advertise
    a SQUASHING epoch and drive the reject path.
    """

    def construct(s, max_threads=1, num_sres=4):
        from o3.rob_cl import SreQueryEntry, SreThreadShadow

        s._max_threads = max_threads
        s._num_sres = num_sres
        # Per-thread list of per-SRE SreQueryEntry.
        s.sres_shadow = [
            [
                SreQueryEntry(state=1, boundary_pos=0, boundary=0)
                for _ in range(num_sres)
            ]
            for _ in range(max_threads)
        ]

        def _rob_sre_query_method():
            return [
                SreThreadShadow(
                    sres=list(s.sres_shadow[t]),
                    alloc_count=0,
                    tail_ptr=0,
                    max_entries=0,
                )
                for t in range(s._max_threads)
            ]

        s.rob_sre_query = CalleeIfcCL(
            method=_rob_sre_query_method,
            rdy=lambda: True,
        )

    def line_trace(s):
        return "MockSREQuery"


class CommitTestHarness(Component):
    """Test harness that connects CommitCL to mock callees.

    Provides access to the CommitCL's CalleeIfcCL ports for injection
    and to the mocks' captured_reqs for verification.
    """

    def construct(s, **kwargs):
        from o3.commit_cl import CommitCL, CommitCfg

        s.commit = CommitCL(cfg=CommitCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in kwargs.items()}))
        s.rob_mock = MockROB(max_threads=kwargs.get("cfg_max_threads", 1))
        # Design A': Commit's IEW-squash guard reads the SRE shadow through
        # rob_sre_query.  Without this wire the CallerIfcCL is unconnected;
        # the mock makes every SRE IDLE so the accept path is exercised.
        s.sre_mock = MockSREQuery(max_threads=kwargs.get("cfg_max_threads", 1))
        s.rmap_mock = MockRenameMap()
        s.fl_mock = MockFreeList()
        s.trap_mock = MockCpuTrap()
        s.non_spec_mock = MockNonSpecReady()
        # Plan-set 2026-08-25: mocks for the core-owned head-time trap
        # mechanism (ADR 0040) — trap_write dict application + csr_read.
        s.trap_write_mock = MockTrapWrite()
        s.csr_read_mock = MockCsrRead()
        # F3 (plan-set 2026-11-18 P4): mock for the mstatus.FS→Dirty
        # side-port fired by the batch walk at FP-state-write retire.
        s.fp_dirty_mock = MockFpDirty()

        # Connect CallerIfcCL → CalleeIfcCL
        # Split ROB interfaces (ADR: rob_commit split into 4 separate interfaces)
        s.commit.rob_read_head //= s.rob_mock.rob_read_head
        s.commit.rob_retire //= s.rob_mock.rob_retire
        s.commit.rob_squash //= s.rob_mock.rob_squash
        s.commit.rob_clear_can_commit //= s.rob_mock.rob_clear_can_commit
        # ADR-0048 P2.4: the resolve join reads the branch's own ROB slot.
        s.commit.rob_peek //= s.rob_mock.rob_peek
        # Design A': the SRE shadow query consumed by the IEW-squash guard.
        s.commit.rob_sre_query //= s.sre_mock.rob_sre_query
        # Legacy rob_req (kept for backward compat; CommitCL no longer drives it)
        s.commit.rob_req //= s.rob_mock.rob_commit
        s.commit.cmt_rmap_req //= s.rmap_mock.commit_set_req
        s.commit.cmt_fl_req //= s.fl_mock.free_req
        s.commit.cpu_trap //= s.trap_mock.cpu_trap
        # Fix 11: nonSpecInstReady replaces rob_clear_can_commit as the
        # release signal for non-speculative instructions at the ROB head.
        s.commit.nonSpecInstReady //= s.non_spec_mock.non_spec_inst_ready
        # Plan-set 2026-08-25: wire the core-owned trap mechanism ports.
        s.commit.trap_write //= s.trap_write_mock.trap_write
        s.commit.csr_read //= s.csr_read_mock.csr_read
        # F3: wire the FS-Dirty side-port to its capture mock.
        s.commit.fp_dirty //= s.fp_dirty_mock.fp_dirty

    def line_trace(s):
        return "CommitTestHarness"


# ---------------------------------------------------------------------------
# Factory function
# ---------------------------------------------------------------------------


def make_commit(**kwargs):
    """Create a CommitTestHarness with real pymtl3 simulation setup.

    Returns (harness, commit, rob_mock, rmap_mock, fl_mock, trap_mock).
    The commit component is accessible via harness.commit.
    """
    from o3.commit_cl import CommitCL

    param_map = {
        "commit_width": "cfg_commit_width",
        "max_threads": "cfg_max_threads",
        "commit_policy": "cfg_commit_policy",
        "trap_latency": "cfg_trap_latency",
        "max_width": "cfg_max_width",
        "max_dest_regs": "cfg_max_dest_regs",
        "squash_width": "cfg_squash_width",
        "rob_size": "cfg_rob_size",
    }
    translated = {}
    for k, v in kwargs.items():
        translated[param_map.get(k, k)] = v

    defaults = {
        "cfg_commit_width": 8,
        "cfg_max_threads": 1,
        "cfg_commit_policy": "RoundRobin",
        "cfg_trap_latency": 1,
        "cfg_max_width": 8,
        "cfg_max_dest_regs": 2,
        "cfg_squash_width": 8,
        "cfg_rob_size": 16,
    }
    defaults.update(translated)

    harness = CommitTestHarness(**defaults)
    harness.apply(DefaultPassGroup())
    harness.sim_reset()
    return (
        harness,
        harness.commit,
        harness.rob_mock,
        harness.rmap_mock,
        harness.fl_mock,
        harness.trap_mock,
    )


# ---------------------------------------------------------------------------
# Request builder helpers
# ---------------------------------------------------------------------------


def make_iew_req(
    squash=False,
    tid=0,
    seqnum=0,
    next_pc=0,
    include_squash_inst=False,
    branch_taken=False,
    mispredict_inst=None,
    sre_id=0,
    resolve=None,
    squash_rob_idx=0,
):
    """Create an IEWToCommitReq for squash injection (ADR-0057 §4 slots).

    Mapping of the pre-ADR call shapes onto the per-source slots:
    - ``mispredict_inst`` given → the BRANCH slot (seqnum/rob_idx/sre_id
      from the payload; next_pc/branch_taken from the arguments).
    - ``include_squash_inst`` → the LSQ slot (kind="violation"; the
      slot's identity carries include=True).
    - bare ``squash`` → the BRANCH slot at ``squash_rob_idx`` (the
      pre-ADR bare carrier's include=False seqnum arithmetic is
      preserved; no violation_ack fires on this arm).
    - ``resolve`` → lane 0 of ``ic_resolve[resolve.bc_resolve_tid]``.

    ``sre_id`` is the slot's SRE id where the payload does not carry
    one.  The default 0 is a legal epoch; the guard hard-errors on the
    -1 sentinel.
    """
    from o3.interfaces.iew_commit_ifc import (
        IEWCommitBranchSquash,
        IEWCommitLsqSquash,
        IEWToCommitReq,
    )

    req = IEWToCommitReq()
    if squash:
        if mispredict_inst is not None:
            req.ic_squash_branch[tid] = IEWCommitBranchSquash(
                seqnum=mispredict_inst.ic_misp_inst_seqnum,
                tid=tid,
                next_pc=next_pc,
                branch_taken=branch_taken,
                rob_idx=mispredict_inst.ic_misp_rob_idx,
                sre_id=mispredict_inst.ic_misp_sre_id,
            )
        elif include_squash_inst:
            req.ic_squash_lsq[tid] = IEWCommitLsqSquash(
                seqnum=seqnum,
                tid=tid,
                next_pc=next_pc,
                rob_idx=squash_rob_idx,
                sre_id=sre_id,
                kind="violation",
            )
        else:
            req.ic_squash_branch[tid] = IEWCommitBranchSquash(
                seqnum=seqnum,
                tid=tid,
                next_pc=next_pc,
                branch_taken=branch_taken,
                rob_idx=squash_rob_idx,
                sre_id=sre_id,
            )
    if resolve is not None:
        req.ic_resolve[resolve.bc_resolve_tid][0] = resolve
    return req


def make_rob_resp(
    head_valid=False,
    head_ready=False,
    head_inst=None,
    squash_done=None,
    free_entries=None,
    is_empty=None,
    entries_changed=None,
    youngest_seqnum=None,
    tid=0,
    max_threads=1,
):
    """Create a ROBToCommitResp for injection via rob_resp."""
    from o3.interfaces.commit_rob_ifc import ROBToCommitResp

    resp = ROBToCommitResp()
    # Resize per-thread arrays for multi-thread tests
    if max_threads > len(resp.rob_head_valid_per_thread):
        resp.rob_head_valid_per_thread = [False] * max_threads
        resp.rob_head_ready_per_thread = [False] * max_threads
        resp.rob_squash_done = [False] * max_threads
        resp.rob_free_entries_per_thread = [0] * max_threads
        resp.rob_is_empty_per_thread = [False] * max_threads
        resp.rob_entries_changed = [False] * max_threads
        resp.rob_youngest_seqnum = [0] * max_threads
        # P7/P8: the ROB window exports Commit consumes (and, at Section 7,
        # copies into its own per-thread arrays — the copy takes the
        # response's list length, so the fixture must size them for the
        # configured thread count, exactly like the legacy per-thread
        # lists above).  Defaults mean "no window state": alloc_ptr/gen 0,
        # max_entries 0 (position derivation disabled → last-retired
        # fallback), last_retired -1.
        resp.rob_alloc_ptr_per_thread = [0] * max_threads
        resp.rob_gen_per_thread = [0] * max_threads
        resp.rob_alloc_count_per_thread = [0] * max_threads
        resp.rob_max_entries_per_thread = [0] * max_threads
        resp.rob_last_retired_alloc_no_per_thread = [-1] * max_threads
    resp.rob_head_valid = head_valid
    resp.rob_head_ready = head_ready
    if head_inst is not None:
        resp.rob_head_inst = head_inst
    if squash_done is not None:
        for t in range(max_threads):
            resp.rob_squash_done[t] = (
                squash_done[t] if t < len(squash_done) else False
            )
    if free_entries is not None:
        for t in range(max_threads):
            resp.rob_free_entries_per_thread[t] = (
                free_entries[t] if t < len(free_entries) else 0
            )
    if is_empty is not None:
        for t in range(max_threads):
            resp.rob_is_empty_per_thread[t] = (
                is_empty[t] if t < len(is_empty) else False
            )
    if entries_changed is not None:
        for t in range(max_threads):
            resp.rob_entries_changed[t] = (
                entries_changed[t] if t < len(entries_changed) else False
            )
    if youngest_seqnum is not None:
        for t in range(max_threads):
            resp.rob_youngest_seqnum[t] = (
                youngest_seqnum[t] if t < len(youngest_seqnum) else 0
            )
    return resp


def make_head_inst(
    seqnum=0,
    rob_idx=None,
    tid=0,
    pc=0,
    can_commit=True,
    executed=True,
    squashed=False,
    num_dests=0,
    flat_dest_reg=None,
    phys_dest_reg=None,
    allocated_new=None,
    is_store=False,
    fault=None,
    status=None,
    strictly_ordered=False,
    serialize_after=False,
    bb_idx=0,
):
    """Create an ROBHeadInst for test setup.

    `bb_idx` defaults to row 0 because Commit asserts that EVERY committing
    head names a BB row (commit_cl §3.4, 2026-09-25 ruling 5 — the BPU's commit
    release latch is armed from it).  A test that wants the should-never-fire
    case passes `bb_idx=None` explicitly.

    allocated_new: List[bool] indexed by dest slot d (M6 Option B,
    ADR 0005).  When allocated_new[d] is True, Commit will issue
    cmt_map_set_req for dest d and free the OLD phys reg returned by
    RenameMap.  When False, the dest reuses a pinned phys reg and no
    set_req / free is issued.

    COMMIT-S1/S3: strictly_ordered and serialize_after are dedicated
    flags on ROBHeadInst (not is_store proxies). Set them directly.
    """
    from o3.interfaces.commit_rob_ifc import ROBHeadInst
    from o3.interfaces.types import (
        FaultInfo,
        PhysRegId,
        RegId,
    )

    if status is None:
        status = 2 if squashed else (1 if can_commit else 0)
    if fault is None:
        fault = FaultInfo()
    head = ROBHeadInst(
        robhi_seqnum=seqnum,
        # P2 (plan-set 2026-09-05): the head carries its ROB slot index;
        # default it to the seqnum so tests asserting "the release payload
        # equals the head's identity" keep their expected values.
        robhi_rob_idx=seqnum if rob_idx is None else rob_idx,
        robhi_tid=tid,
        robhi_pc=pc,
        robhi_can_commit=can_commit,
        robhi_status=status,
        robhi_executed=executed,
        robhi_num_dests=num_dests,
        robhi_is_store=is_store,
        robhi_strictly_ordered=strictly_ordered,
        robhi_serialize_after=serialize_after,
        robhi_fault=fault,
    )
    head.robhi_bb_idx = bb_idx
    if flat_dest_reg is not None:
        for d in range(len(flat_dest_reg)):
            head.robhi_flat_dest_reg[d] = flat_dest_reg[d]
    if phys_dest_reg is not None:
        for d in range(len(phys_dest_reg)):
            head.robhi_phys_dest_reg[d] = phys_dest_reg[d]
    if allocated_new is not None:
        for d in range(len(allocated_new)):
            head.robhi_allocated_new[d] = allocated_new[d]
    return head


def make_fip_write(valid_list, phys_reg_list, thread=0):
    """Create a RenameCommitFIPWriteReq for FIP injection."""
    from o3.interfaces.rename_commit_fip_ifc import RenameCommitFIPWriteReq
    from o3.params import O3Params as P

    NFIP = P.SquashWidth * P.MaxDestRegs
    req = RenameCommitFIPWriteReq()
    req.cmt_fip_write_thread = thread
    for i in range(min(len(valid_list), NFIP)):
        req.cmt_fip_write_valid[i] = valid_list[i]
        if i < len(phys_reg_list):
            req.cmt_fip_write_phys_reg[i] = phys_reg_list[i]
    return req


def make_bc_in(iew_has_stores_to_wb=None, max_threads=1):
    """Create a BackwardCtrlBus for injection via backward_ctrl_in."""
    from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus

    bc = BackwardCtrlBus()
    if iew_has_stores_to_wb is not None:
        for t in range(max_threads):
            bc.bc_iew_has_stores_to_wb[t] = (
                iew_has_stores_to_wb[t]
                if t < len(iew_has_stores_to_wb)
                else False
            )
    return bc


def make_phys_reg(reg_class=0, index=0, flat_index=0):
    """Create a PhysRegId."""
    from o3.interfaces.types import PhysRegId

    return PhysRegId(reg_class=reg_class, index=index, flat_index=flat_index)


def make_reg_id(reg_class=0, index=0):
    """Create a RegId."""
    from o3.interfaces.types import RegId

    return RegId(reg_class=reg_class, index=index)


def make_fault(fault_valid=False, fault_code=0, fault_addr=0):
    """Create a FaultInfo."""
    from o3.interfaces.types import FaultInfo

    return FaultInfo(
        fault_valid=fault_valid, fault_code=fault_code, fault_addr=fault_addr
    )
