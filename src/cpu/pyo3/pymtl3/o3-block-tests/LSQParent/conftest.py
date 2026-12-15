import os
import sys
import types

import pymtl3

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)
_o3_module = types.ModuleType("o3")
_o3_module.__path__ = [os.path.join(_o3_dir, "o3")]
_o3_module.__package__ = "o3"
sys.modules["o3"] = _o3_module
_o3_interfaces = types.ModuleType("o3.interfaces")
_o3_interfaces.__path__ = [os.path.join(_o3_dir, "o3", "interfaces")]
_o3_interfaces.__package__ = "o3.interfaces"
sys.modules["o3.interfaces"] = _o3_interfaces
import pytest
from pymtl3 import DefaultPassGroup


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


def make_lsq_parent(**kwargs):
    from o3.lsq_parent_cl import LSQParentCL, LSQParentCfg

    defaults = {}
    defaults.update(kwargs)
    dut = LSQParentCL(cfg=LSQParentCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    dut.apply(DefaultPassGroup())
    # W4: bc_contribution fires every cycle - mock before sim_reset.
    dut.bc_contribution.method = lambda *a, **kw: None
    dut.sim_reset()
    # C8: Default no-op mocks for external CallerIfcCLs that are not yet
    # wired to the parent's external ports. These are sub-block outputs
    # going to external DTLB/D-Cache/IEWControl. Tests that verify specific
    # outputs override these mocks.
    dut.dcache_load_pa_req.method = lambda *a, **k: None
    dut.dcache_store_pa_req.method = lambda *a, **k: None
    # M5 (ADR 0024 Decision 4): SQStore's up_once_writeback_stores now calls
    # dcache_store_pa_req.rdy() before sending.  Default rdy=True so existing
    # tests that don't test backpressure still fire normally.
    dut.dcache_store_pa_req.rdy = lambda: True
    # Use parent-level aliases for sub-block external outputs (lines 178-196
    # of lsq_parent_cl.py).  This keeps the gray-box criterion: tests interact
    # only with parent-level CallerIfcCL ports.
    dut.dtlb_req.method = lambda *a, **k: None
    dut.dcache_va_probe_req.method = lambda *a, **k: None
    dut.dcache_va_probe_pa.method = lambda *a, **k: None
    dut.dcache_va_probe_cancel.method = lambda *a, **k: None
    # forward_query is internal cross-component wiring (lq_core //= sq_store).
    # Do NOT mock — let the real CAM run. Empty SQ naturally returns miss;
    # tests with real stores in SQ get forwarding hits. E2E tests must use
    # real HW behavior without sub-block mock overrides.
    # translate_req is internal cross-component wiring (lq_core/sq_store //=
    # dtlb_probe.translate_req, lines 126/129 of lsq_parent_cl.py).  Do NOT
    # mock — let re-translation flow to DTLBProbe → dtlb_req (parent alias).
    # TLBI E2E tests depend on this internal wire being intact.
    # violation_check is internal cross-component wiring (sq_store //= lq_core).
    # Do NOT mock — E2E tests need real violation detection flow.
    # Parent-driven external CallerIfcCLs (fired by parent's up_process)
    dut.violation_signal.method = lambda *a, **k: None
    # squash_complete mock removed 2026-10-01 (port deleted, dead-interface sweep).
    # Store execute resp: fired by up_once_store_execute_resp when a store
    # reaches fsm='executed'. Default no-op mock; tests that verify store
    # completion override this.
    dut.lsq_execute_resp.method = lambda *a, **k: None
    # ADR 0033 §9 Q13 + §10: LSQ-owned fu_real_complete for LDA completion.
    # Default no-op mock; tests that verify LDA completion override this.
    dut.fu_real_complete.method = lambda *a, **k: None
    # ADR 0033 §10 Primary path: LSQ-owned sb_setReg for LDA dest reg writes.
    # Default no-op mock; tests that verify sb_setReg firing override this.
    dut.sb_setReg.method = lambda phys_reg: None
    # ADR 0033 §12 Speculative Wakeup: LSQ-owned fu_early_complete (L1 hit)
    # and fu_nack (L1 miss) for LDA. Default no-op mocks; tests that verify
    # speculation firing override these.
    dut.fu_early_complete.method = lambda *a, **k: None
    dut.fu_nack.method = lambda *a, **k: None
    # ADR 0028: fu_or_lsq_done_idx removed (IQ entry freed at issue time).
    # ADR 0025: ro_inst_executed removed (completion arrival IS executed signal).
    # G6: dcache_resp is now a parent-level CalleeIfcCL (ADR 0023).  Its
    # method dispatches to lq_core.dcache_resp or sq_store.store_complete,
    # both of which are real sub-block methods (no mock needed here).
    # store_complete_notify is internal cross-component wiring (sq_store //=
    # lq_core.store_complete_notify, line 102 of lsq_parent_cl.py).  Do NOT
    # mock — let the real CalleeIfcCL on lq_core handle it (buffers to
    # pending state, consumed by up_once_unstall_partial_forward).
    _p7_identity_positions(dut)
    return dut


def fabricate_unscanned_older_store(dut, idx):
    """White-box fixture precondition for a SYNTHETIC store->load violation.

    These tests call ``violation_check`` directly with a fabricated older store
    that has no real SQ entry.  With no real store the SQ watermark
    ``state_sq_oldest_unscanned`` stays -1, so up_process materialises the
    load's load-side ``older_stores_scanned`` bit as True and the scan would
    (correctly) skip the candidate.  Clearing the bit expresses the fabricated
    store's un-scanned presence exactly as the real SQ state would, so the
    age-key path under test is actually exercised.
    """
    dut.lq_core.state_lq[idx].older_stores_scanned = False


def load_sq_hold(dut, lq_idx, tid=0):
    """Design B (2026-09-26, plan §14): the DERIVED commit hold for an LQ entry.

    Replaces the retired per-entry `youngest_older_store_sq_idx` pointer.  A
    load may not pop from the LQ head while the SQ's per-thread
    `sq_oldest_unscanned` (the allocation index of the OLDEST live store whose
    translate-time violation scan has not run yet; -1 = none) is older than
    the load's own dispatch-time SQ allocation snapshot (`sq_snap`).

    This computes the same predicate the LQ's materialised
    `older_stores_scanned` bit encodes (its complement), freshly from the
    committed watermark — i.e. it is the bit's oracle, immune to the bit's
    one-cycle materialisation lag.
    """
    le = dut.lq_core.state_lq[lq_idx]
    oldest = dut.lq_core.state_sq_oldest_unscanned[tid]
    return oldest >= 0 and oldest < le.sq_snap


def _p7_identity_positions(dut):
    """P7 fixture convention: allocation position ≡ seqnum.

    P7 re-keyed every functional squash/age RANGE predicate from fetch
    seqnums onto allocation positions (ADR 0010).  These fixtures were
    written against the retired seqnum convention, so the entry points that
    now carry a position alongside the seqnum are wrapped to supply the
    identity position when the test does not pass one explicitly:

      insert_load / insert_store    alloc_no     = seqnum
      commit_stores / commit_loads  retire_pos   = youngest_seqnum
      ic_squash                     boundary_pos = squashed_num

    An explicitly supplied position always wins, so a test that needs a
    divergent mapping can still pass one.  All callers in this suite use
    keyword arguments.
    """

    def _wrap(port, keyword, source_keyword):
        orig = port.method

        def wrapper(*args, **kwargs):
            if keyword not in kwargs:
                kwargs[keyword] = kwargs.get(source_keyword, 0)
            return orig(*args, **kwargs)

        port.method = wrapper

    _wrap(dut.insert_load, "alloc_no", "seqnum")
    _wrap(dut.insert_store, "alloc_no", "seqnum")
    _wrap(dut.commit_stores, "retire_pos", "youngest_seqnum")
    _wrap(dut.commit_loads, "retire_pos", "youngest_seqnum")
    _wrap(dut.ic_squash, "boundary_pos", "squashed_num")

    # Design C fixture convention: the CALL ORDER of insert_store /
    # insert_load within a test is the within-bundle dispatch order, so the
    # slot supplied is a per-DUT monotone counter.  It is deliberately
    # INDEPENDENT of seqnum, so the seqnum shadow checker remains a real
    # cross-check.  A test can still pass dispatch_slot= explicitly.
    _slot = [0]

    def _wrap_slot(port):
        orig = port.method

        def wrapper(*args, **kwargs):
            if kwargs.get("dispatch_slot", -1) < 0:
                kwargs["dispatch_slot"] = _slot[0]
            _slot[0] += 1
            return orig(*args, **kwargs)

        port.method = wrapper

    _wrap_slot(dut.insert_load)
    _wrap_slot(dut.insert_store)
    return dut

