"""Shared test infrastructure for IEWCL parent-block tests.

Constructs the full IEWCL parent (Dispatch + IQ + 5xReadOperand +
FUPool + WriteBack + LSQ + PhysRegFile) and mocks exported CallerIfcCL
outputs so stimulus can be driven through CalleeIfcCL inputs.
"""

import os
import sys
import types

import pymtl3

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# pyisa paths for real Instruction object construction (FUPool compute)
_pyisa_dir = os.path.join(_o3_dir, "pyisa")
_pyisa_out_dir = os.path.join(_pyisa_dir, "out")
if _pyisa_dir not in sys.path:
    sys.path.insert(0, _pyisa_dir)
if _pyisa_out_dir not in sys.path:
    sys.path.insert(0, _pyisa_out_dir)

_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module

_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import DefaultPassGroup, b1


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


def make_iew(**kwargs):
    """Construct an IEWCL instance with mocked exported CallerIfcCL outputs.

    Returns the IEWCL instance with all sub-components wired internally.
    External CallerIfcCL outputs have no-op .method callables attached.
    """
    from o3.iew_cl import IEWCL, IEWCfg

    dut = IEWCL(cfg=IEWCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in kwargs.items()}))
    dut.apply(DefaultPassGroup())

    # ADR 0045 (PSQ §3.5 amendment): the L1D §1.17 Sbuffer fence-gate term
    # enters on stores_pending_ext.  IEW is top here, so it is a top-level
    # InPort driven with @= (check_top_level_inports requirement): tie-off 0
    # = nothing buffered — default IEW behavior is unchanged.
    dut.stores_pending_ext @= b1(0)

    # W4: backward_ctrl_out is an exported CallerIfcCL that fires every
    # cycle (no guard) with the merged backward bus. Must mock BEFORE
    # sim_reset() because up_aggregate_bc fires during reset.
    dut.backward_ctrl_out.method = lambda *a, **kw: None

    dut.sim_reset()

    # Mock exported CallerIfcCL outputs (no-op) so sub-component
    # @update_once blocks that fire these ports don't error.
    # rf_write is a list-of-lists: rf_write[cls][w] is a CallerIfcCL.
    # ADR 0010: wb_rf_write external port was dropped — PhysRegFile is now
    # a peer inside IEW, so WriteBack→PhysRegFile rf_write is internal //=
    # wiring. Mock the CallerIfcCL side (write_back.rf_write) to no-op so
    # tests don't need real PhysRegId objects — the IEW tests are testing
    # the IEW pipeline, not the PhysRegFile (which has its own standalone
    # tests). The spy in _capture_wb_outputs wraps this mock.
    for cls_ports in dut.write_back.rf_write:
        for port in cls_ports:
            port.method = lambda *a, **kw: None
    # ADR 0033 §10 Primary path: sb_setReg is now owned by FU/LSQ (fired
    # at cycle N, not WriteBack at N+1). WriteBack.sb_setReg CallerIfcCL
    # is REMOVED. FUPool.sb_setReg //= s.scoreboard.wb_set_req and
    # LSQ.sb_setReg //= s.scoreboard.wb_set_req_from_lsq are internal //=
    # wiring. DO NOT mock these — let //= propagate to Scoreboard so
    # tests that check Scoreboard state work correctly. The spy in
    # _capture_wb_outputs wraps the //= connected method to capture calls.
    dut.wb_rob_update.method = lambda *a, **kw: None
    # R28+R29 (2026-07-13 fix): wb_mispredict CallerIfcCL was REMOVED from
    # WriteBackCL - IEWCL intercepts mispredicts via the G5
    # cfg_wb_mispredict_handler callable (set in IEWCL.construct). No stub
    # needed (port no longer exists on WriteBack).
    dut.wb_fault.method = lambda *a, **kw: None
    # ADR 0011 (2026-07-15): wb_csr_write no longer an external CallerIfcCL.
    # WriteBack.wb_csr_write is //= wired internally to csr_file.write
    # (CSRFileCL now lives inside IEW). Tests that need to assert CSR write
    # behavior should inspect dut.csr_file state directly or spy on
    # dut.csr_file.write method.
    dut.iew_to_commit.method = lambda *a, **kw: None

    # ADR 0028: fu_or_lsq_done_idx removed from FUPool.
    # ADR 0028/0025: fu_or_lsq_done_idx and ro_inst_executed removed from LSQ.

    # LSQ CallerIfcCL outputs (not exported by IEWCL but exist on LSQ)
    # squash_complete stub removed 2026-10-01 (port deleted, dead-interface sweep).
    dut.lsq.tlbi_sync_comp.method = lambda *a, **kw: None
    # IEW Spec §2.5: violation_signal is //= wired by IEWCL to a functional
    # _ViolationSink (push → sink.pending → up_violation → pending_mem_violation
    # → up_mispredict → iew_to_commit). Do NOT mock it to no-op here: two E2E
    # tests (test_mem_violation_fires_iew_to_commit,
    # test_violation_beats_mispredict_same_cycle) drive a violation through
    # LQCoreCL and assert iew_to_commit fires via the push path. Mocking would
    # defeat the sink and silently break the functional delivery path. Tests
    # that don't trigger a violation are unaffected (sink.pending stays None).

    # LSQ D-Cache/DTLB CallerIfcCL outputs (exported by IEWCL as aliases)
    dut.lsq_dcache_load_pa_req.method = lambda *a, **kw: None
    dut.lsq_dcache_store_pa_req.method = lambda *a, **kw: None
    dut.lsq_dcache_store_pa_req.rdy = lambda: True
    dut.lsq_dtlb_req.method = lambda *a, **kw: None
    dut.lsq_dcache_va_probe_req.method = lambda req: None
    dut.lsq_dcache_va_probe_pa.method = lambda req: None
    dut.lsq_dcache_va_probe_cancel.method = lambda req: None
    # lsq_execute_resp is internal (LSQ //= WriteBack) - do NOT mock.

    return dut


# ---------------------------------------------------------------------------
# ADR 0005/0006: Helpers for driving the new single backward_ctrl_in bus
# input on IEWCL. These replace the prior per-signal CalleeIfcCL inputs
# (bc_iew_squash, stalls_drain, scheduleNonSpec).
# ---------------------------------------------------------------------------


def drive_bc_iew_squash(dut, tid, seqnum):
    """Drive a squash via the new backward_ctrl_in bus input.

    Replaces the prior dut.bc_iew_squash(tid, seqnum) call. Builds a
    BackwardCtrlBus with bc_iew_squash[tid]=True and
    bc_rename_squash_seqnum[tid]=seqnum, then fires backward_ctrl_in.

    P7: the downstream range checks are keyed on the boundary's ALLOCATION
    POSITION, so the bus also carries the raw (instruction slot, prev) form
    and the computed position.  Fixture convention: identity mapping
    (position ≡ seqnum) — the boundary instruction's own slot is the
    boundary seqnum with prev=False, hence bc_rename_squash_pos == seqnum.
    """
    from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus

    bus = BackwardCtrlBus()
    nt = dut.cfg_max_threads
    bus.bc_iew_squash = [False] * nt
    bus.bc_iew_squash[tid] = True
    bus.bc_rename_squash_seqnum = [0] * nt
    bus.bc_rename_squash_seqnum[tid] = seqnum
    # P7 position payload (identity mapping: pos ≡ seqnum).
    bus.bc_rename_squash_instr_rob_idx = [-1] * nt
    bus.bc_rename_squash_instr_rob_idx[tid] = seqnum
    bus.bc_rename_squash_boundary_prev = [False] * nt
    bus.bc_rename_squash_pos = [-1] * nt
    bus.bc_rename_squash_pos[tid] = seqnum
    dut.backward_ctrl_in(bus)


def mock_sre_squash(dut, tid, boundary):
    """Mock rob_sre_query to advertise an SRE squash for one thread.

    ADR 0034 replaced per-cluster ``state_squash_boundary`` with the
    SRE (Squash Range Entry) state machine owned by the ROB.  The IQ
    parent queries the ROB each cycle via ``rob_sre_query`` and
    distributes a read-only shadow to cluster IQs via ``set_sre_shadow``.

    In standalone IEW block tests there is no ROB, so ``rob_sre_query``
    is unwired and ``up_distribute_sre_shadow`` silently returns (the
    call is wrapped in ``try/except``).  Cluster IQs therefore never
    observe a squash, and entries with ``seqnum > boundary`` issue with
    ``squashed=False``.

    This helper installs a ``rob_sre_query.method`` that returns the
    per-thread position meta structure expected by
    ``up_distribute_sre_shadow`` (P7: the query returns a
    ``SreThreadShadow`` per thread so clusters can derive an entry's
    allocation position locally):

        shadow_all[tid] = SreThreadShadow(
            sres=[SreQueryEntry(state=2, boundary=boundary,
                                boundary_pos=boundary)],
            alloc_count=2048, tail_ptr=2048, max_entries=4096,
        )

    ``state == 2`` is the SQUASHING state (see ``int_iq_cl.py``
    ``up_process``).  One SRE per thread is sufficient because the test
    harness dispatches with the default ``sre_id=0`` (``dispatch_cl.py``
    reads ``ri_inst_sre_id`` defaulting to 0).  Threads other than
    ``tid`` get ``state=0`` (IDLE) so they are not squashed.

    The identity mapping (position ≡ seqnum) is realized by
    alloc_count == tail_ptr == 2048 with max_entries=4096: for an entry
    at slot r (the harness stamps ri_inst_rob_idx = ri_inst_alloc_no =
    seqnum), the derived position is 2048 − ((2048 − r) mod 4096) == r
    for every r in [0, 2048] — the tests use small seqnums, well inside
    the half-modulus window.

    Call this BEFORE the squash tick so the shadow is distributed in the
    same cycle as ``drive_bc_iew_squash``.
    """
    from o3.rob_cl import SreQueryEntry, SreThreadShadow

    nt = dut.cfg_max_threads
    shadow_all = []
    for t in range(nt):
        if t == tid:
            shadow_all.append(
                SreThreadShadow(
                    sres=[
                        SreQueryEntry(
                            state=2,
                            boundary=boundary,
                            boundary_pos=boundary,
                        )
                    ],
                    alloc_count=2048,
                    tail_ptr=2048,
                    max_entries=4096,
                )
            )
        else:
            shadow_all.append(
                SreThreadShadow(
                    sres=[SreQueryEntry(state=0, boundary=0)],
                    alloc_count=0,
                    tail_ptr=0,
                    max_entries=0,
                )
            )
    dut.rob_sre_query.method = lambda: shadow_all
