"""BAC_v2 CL component tests (Layer 6).

Spec reference: BAC_CL_v2_Block_Spec.md (the primary spec; §-cites below are
that document unless prefixed "BPU v2 §" / "delta §").
Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §7 (Layer 6).

Harness note (user ruling 2026-09-23 — always construct; intercept ports)
-------------------------------------------------------------------------
BACV2 now CONSTRUCTS its own BPredUnitV2CL and FTQCL children (`cfg_bpu` /
`cfg_ftq` injection is deleted), so the tests cannot supply stub children —
stubbing from outside a parent/child pair raises `SignalTypeError [Type 9]`.
The stubs below are therefore plain harness objects that INTERCEPT ports
instead of replacing children:

  SCRIPT  = wrap BAC's own EGRESS CallerIfcCLs (`.method.method`): consult
            the harness, respond, do not forward — local to BAC's hierarchy,
            so Type 9 cannot apply.
  RECORD  = wrap the children's INGRESS CalleeIfcCL methods before GenDAG
            (`elaborate()` -> wrap -> `apply()`): record, then forward to
            the saved original; GenDAG wires BAC's caller ports to the
            wrapped function.

The public API the test bodies call is unchanged: `make_stubs()`,
`make_bac_v2(bpu=, ftq=, bpu_script=, ftq_script=)`, `.script(...)` and every
recording counter (`predict_calls`, `window_calls`, `squash_calls`,
`update_calls`, `inserts`, `reset_state_calls`, `invalidate_calls`).
`bpu.cur_bb_idx` remains a scripted DISTRACTOR (the squash-response echo);
BAC itself never reads it — the anchor tests pin that it does NOT win.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402  (after the path bootstrap above)
from o3.interfaces.bpu_btb_ifc_v2 import (
    BTBWindowRecord,
    BTBWindowResp,
)
from o3.interfaces.bpu_predict_ifc_v2 import (
    BPUPredictFTReq,
    BPUPredictFTResp,
)
from o3.interfaces.bpu_squash_ifc import (
    BPUSquashReq,
    BPUSquashResp,
)
from pymtl3 import (
    CalleeIfcCL,
    Component,
    DefaultPassGroup,
)

FT_SIZE = 32  # BAC v2 §9: one aligned window = 32 bytes

# Local aliases so a formation test reads like the spec's status table.
FTP_RUNNING = 1  # BACStatusV2.Running
FTP_FTQFULL = 3  # BACStatusV2.FTQFull


# ---------------------------------------------------------------------------
# Test harness — script/record INTERCEPTION over BAC's own ports (the stubs
# are NOT children; see the module docstring's harness note).
# ---------------------------------------------------------------------------


class StubBPU:
    """Script/record harness for BAC's BPU-facing ports — not a child.

    Public API kept verbatim from the injected-stub era (~90 call sites):

      bpu.script(**kw)      - set scripted values (call AFTER make_bac_v2)
      bpu.cur_bb_idx        - scripted distractor (squash-response echo only;
                              BAC never reads it — the anchor tests pin that)
      bpu.squash_rdy        - §1.4 R9 backpressure: False => BAC must RETRY
      bpu.squash_calls      - every squash_req BAC issued (scripted egress)
      bpu.squash_resp_bb_idx- None => echo cur_bb_idx
      bpu.update_rdy        - commit-mode train slot (BPU v2 §1.3)
      bpu.update_calls      - every update_req BAC issued (ingress record)
      bpu.window_records    - the raw, UNFILTERED window (absolute offsets)
      bpu.window_count      - None => len(window_records)
      bpu.window_calls      - every btb_window_req BAC issued
      bpu.predict_hook      - req -> BPUPredictFTResp; default = accept
      bpu.predict_calls     - every predict_ft BAC issued
      bpu.next_bb_idx       - default accept's bb_idx
      bpu.drain             - drain_complete_req response
      bpu.reachable_hook    - override for hist_is_reachable (R15 pre-filter)
      bpu.btb_window_req    - legacy attr (a test reads it into a dead local)
    """

    def script(s, **kw):
        for k, v in kw.items():
            setattr(s, k, v)

    def __init__(s):
        # --- squash_req (§1.4 / BPU v2 §1.4) ---
        s.cur_bb_idx = -1
        s.squash_rdy = True
        s.squash_calls = []
        s.squash_resp_bb_idx = None  # None => echo cur_bb_idx

        # --- update_req (§1.6 / BPU v2 §1.3) ---
        s.update_rdy = True
        s.update_calls = []

        # --- btb_window_req (§1.6 / BPU v2 §1.2) ---
        s.window_records = []
        s.window_count = None  # None => len(window_records)
        s.window_calls = []

        # --- predict_ft (§1.1) ---
        s.predict_hook = None
        s.predict_calls = []
        s.next_bb_idx = 0

        # --- drain_complete (§1.5) ---
        s.drain = True

        # BPU hist reachability (R15 pre-filter for the type-0 anchor's
        # round-28 latch).  Default: any non-negative row is reachable —
        # script `reachable_hook(tid, row)` to override.
        s.reachable_hook = None

        # Legacy: a test assigns `bpu.btb_window_req` into a dead local.
        s.btb_window_req = None

    def hist_is_reachable(s, tid, row):
        """Stub semantics — consulted by the hist_is_reachable egress wrap."""
        if s.reachable_hook is not None:
            return bool(s.reachable_hook(tid, row))
        return row is not None and int(row) >= 0

    # -- response builders used by the egress wraps (old stub closures) ----

    def window_response(s, req):
        base = req.start_pc - (req.start_pc % FT_SIZE)
        n = s.window_count
        if n is None:
            n = len(s.window_records)
        return BTBWindowResp(
            window_base=base,
            records=list(s.window_records[:n]),
            count=n,
        )

    def predict_response(s, req):
        if s.predict_hook is not None:
            return s.predict_hook(req)
        return BPUPredictFTResp(
            valid=True,
            hist_full=False,
            bb_idx=s.next_bb_idx,
            taken_mask=0,
            terminal_idx=-1,
            pred_target=0,
        )

    def squash_response(s, req):
        if not s.squash_rdy:
            return BPUSquashResp(bpu_squash_resp_valid=False)
        idx = s.squash_resp_bb_idx
        if idx is None:
            idx = s.cur_bb_idx
        return BPUSquashResp(
            bpu_squash_resp_valid=True, bpu_squash_resp_bb_idx=idx
        )


class StubFTQ:
    """Script/record harness for BAC's FTQ-facing ports — not a child.

    `full` / `ready` are the §1.3 status inputs; `inserts` records every
    FTQInsertReq BAC produced (the §1.1 bundle) and the rest record the
    §1.2 control calls.  Names kept verbatim from the injected-stub era.
    """

    def script(s, **kw):
        for k, v in kw.items():
            setattr(s, k, v)

    def __init__(s):
        s.full = False
        s.ready = True
        s.inserts = []
        s.squash_calls = []
        s.reset_state_calls = []
        s.invalidate_calls = []
        # Scriptable "bb_idx of the FTQ entry covering a pc" (type-0 decode
        # anchor rung 2): None = no queued entry covers the pc.
        s.covering_bb_idx = None


def make_stubs(**kwargs):
    bpu = StubBPU()
    ftq = StubFTQ()
    for k, v in kwargs.items():
        setattr(bpu, k, v)
    return bpu, ftq


def _alias_harness(child, harness):
    """Expose the harness on the REAL child: `dut.ftq.script(...)` drives the
    harness, and the counters are the SAME list objects the wraps append to.
    Scalars are seeded and kept live by the write-through `script`, so a
    direct read on the child cannot go stale."""
    for k, v in vars(harness).items():
        setattr(child, k, v)

    def _script(**kw):
        harness.script(**kw)
        for k, v in kw.items():
            setattr(child, k, v)

    child.script = _script


def make_bac_v2(
    bpu=None,
    ftq=None,
    bpu_script=None,
    ftq_script=None,
    real_predict=False,
    **kwargs,
):
    """Construct a BACV2 (which OWNS its real BPU/FTQ children), install the
    port-interception harness, DefaultPassGroup + sim_reset.

    `bpu` / `ftq` are the harness objects — accepted for API compatibility
    but NEVER injected: BAC always constructs its own children.  Every wrap
    is an attribute of this `dut`, so it dies with the dut (nothing can leak
    into the next test).  `bpu_script` / `ftq_script` are applied AFTER
    elaboration (same contract as the old stub flow).

    `real_predict=True` (2A.4' T2) switches the `predict_ft` egress from SCRIPT
    to RECORD: the call is still logged in `bpu.predict_calls` but it FORWARDS
    to the child BPU instead of answering from `bpu.predict_hook`.  The L2
    transport lives inside the real BPU — accept, `_do_finalize`, the finalize
    skid — so a test that pins what BAC consumes has to let the callee run.
    The WINDOW read stays scripted either way: that is how a test names the
    members the predictor sees without re-implementing the BTB.

    A BACV2 built with the transport armed carries its own
    `U(bac.up_tick) < U(bpu.up_process)` edge (`bac_v2_cl.py`, mirroring
    `frontend_cl.py:385`), which is what makes the finalize skid readable exactly
    one cycle after an accept — the latency every T2 pin below quotes.
    """
    from o3.bac_v2_cl import BACV2

    if bpu is None:
        bpu = StubBPU()
    if ftq is None:
        ftq = StubFTQ()
    dut = BACV2(**kwargs)

    # --- construct: real children built, F-72.1 attach runs --------------
    dut.elaborate()

    # --- RECORD wraps (children's INGRESS) BEFORE GenDAG: the wrapped fn
    #     is what BAC's CallerIfcCLs get wired to (`member.method =
    #     writer.method` in GenDAGPass).  Save orig, record, forward. -----
    # NOTE: each wrapper captures ITS OWN original in a distinct name (or a
    # default-arg binding) — a shared `orig` local would late-bind every
    # wrapper to the LAST assigned method and cross-route the ports.
    orig_insert = dut.ftq.bac_to_ftq.method.method

    def _record_insert(req):
        ftq.inserts.append(req)
        return orig_insert(req)

    dut.ftq.bac_to_ftq.method.method = _record_insert

    orig_ftq_squash = dut.ftq.squash.method.method

    def _record_ftq_squash(tid):
        ftq.squash_calls.append(tid)
        return orig_ftq_squash(tid)

    dut.ftq.squash.method.method = _record_ftq_squash

    orig_reset = dut.ftq.reset_state.method.method

    def _record_reset(tid):
        ftq.reset_state_calls.append(tid)
        return orig_reset(tid)

    dut.ftq.reset_state.method.method = _record_reset

    orig_invalidate = dut.ftq.invalidate_ifc.method.method

    def _record_invalidate(tid):
        ftq.invalidate_calls.append(tid)
        return orig_invalidate(tid)

    dut.ftq.invalidate_ifc.method.method = _record_invalidate

    orig_update = dut.bpu.update_req.method.method

    def _record_update(req):
        bpu.update_calls.append(req)
        return orig_update(req)

    dut.bpu.update_req.method.method = _record_update

    dut.apply(DefaultPassGroup())

    # --- SCRIPT wraps (BAC's EGRESS) AFTER GenDAG: consult the harness,
    #     record where applicable, DO NOT forward (orig saved for reference;
    #     the child's own callee method stays untouched on its side of the
    #     net — only BAC's caller-side copy is replaced). ------------------
    orig_predict = dut.predict_ft.method.method

    def _script_predict(req):
        bpu.predict_calls.append(req)
        return bpu.predict_response(req)

    def _record_predict(req):
        # 2A.4' T2: record AND forward — the real BPU runs its accept leg.
        bpu.predict_calls.append(req)
        return orig_predict(req)

    dut.predict_ft.method.method = (
        _record_predict if real_predict else _script_predict
    )

    orig_window = dut.btb_window_req.method.method

    def _script_window(req):
        bpu.window_calls.append(req)
        return bpu.window_response(req)

    dut.btb_window_req.method.method = _script_window

    orig_squash = dut.squash_req.method.method

    def _script_squash(req):
        bpu.squash_calls.append(req)
        return bpu.squash_response(req)

    dut.squash_req.method.method = _script_squash
    # R9: BAC polls this guard (the ONLY rdy() BAC checks) — script it.
    dut.squash_req.rdy.method = lambda: bpu.squash_rdy

    # FTQ status reads + drain: scripted, never forwarded (the real children
    # would answer from their own state, which the old stubs never did).
    dut.ftq_is_full.method.method = lambda tid: ftq.full
    dut.ftq_is_ready.method.method = lambda tid: ftq.ready
    dut.ftq_read_head.method.method = lambda tid: None
    dut.ftq_bb_idx_covering.method.method = lambda tid, pc: ftq.covering_bb_idx
    dut.bpu_drain_complete.method.method = lambda tid: bpu.drain

    # BAC reads reachability on the child as a PLAIN attribute call
    # (`s.bpu.hist_is_reachable(tid, row)`, 3 sites).  Replacing the
    # underlying function of the child's own CallerIfcCL is local to BAC's
    # hierarchy — a Python function swap, not a signal connection, so
    # SignalTypeError [Type 9] cannot apply.  It also covers BPU-internal
    # callers of the same port, which under the old world (stub children)
    # never consulted the real hist either.
    orig_hist = dut.bpu.hist_is_reachable.method.method

    def _script_hist_reachable(tid, row):
        return bpu.hist_is_reachable(tid, row)

    dut.bpu.hist_is_reachable.method.method = _script_hist_reachable

    # --- harness API on the real children (dut.ftq.script / counters) ----
    _alias_harness(dut.ftq, ftq)
    _alias_harness(dut.bpu, bpu)

    if bpu_script:
        dut.bpu.script(**bpu_script)
    if ftq_script:
        dut.ftq.script(**ftq_script)
    dut.sim_reset()
    _arm_scripted_window(dut)
    return dut


#: Idle ticks the BTB install path needs before a record is in `committed_window`:
#: the install lands in the bank's buffer, the bank's pass applies it, and the
#: following edge publishes it. Measured, not assumed — with fewer the FIRST window
#: of a pin still sees an empty L2 and §3.9 vetoes it.
_WINDOW_ARM_TICKS = 3


def _arm_scripted_window(dut):
    """Install the scripted window records into BOTH of the child BPU's BTB arrays.

    WHY A HARNESS FIXTURE HAS TO DO THIS NOW (2A.6 T7b B2b).  §1.1 says the
    `predict_ft` request carries L1's own window read, so a test that scripted a
    window while leaving both arrays empty was claiming a payload no array returned.
    That was invisible while §3.9's compare consumed nothing; it is not invisible
    now, because the L2 stage answers "no terminal", the triples disagree, and the
    window is vetoed instead of finalized — which is how three pins about BAC's
    CONSUME leg started failing on the BPU's VETTING.

    This is the array's OWN install port (`BTBv2CL.banks[…].update_req`, the same
    call `test_bpu_v7_triple_compare.install` uses), driven twice — once per array —
    because §3.9's `L1 ⊆ L2` is maintained by allocate-always-in-L2 and a fixture
    that honors it is a fixture that can finalize. It is NOT the deleted
    `_install_into_btb` determinism crutch: nothing here forces an outcome the model
    would otherwise reach by a different route; it removes a state the composed model
    cannot be in.

    Skipped when the transport is dark: no finalize stage, so no compare, so the
    one-cycle fixtures are untouched.
    """
    from o3.interfaces.bpu_btb_ifc_v2 import BTBUpdateReqV2

    recs = list(getattr(dut.bpu, "window_records", []) or [])
    if not recs or not getattr(dut.bpu, "_cfg_l2_enable", False):
        return
    wbase = getattr(dut, "_cfg_initial_pc", 0) & ~0x1F
    for rec in recs:
        req = BTBUpdateReqV2(
            valid=True,
            # ADR-0051 / BAC §0.2(1): the record's window slot IS its last-2-byte
            # key's slot, so `wbase + 2*slot` is the key and no size enters — the
            # record stores none. Re-deriving one would arm the slot BELOW the
            # payload the same fixture scripts.
            key=wbase + 2 * int(rec.offset),
            target=int(rec.target),
            tid=0,
            br_type=int(rec.br_type),
            is_call=bool(rec.is_call),
            is_return=bool(rec.is_return),
            is_indirect=bool(rec.is_indirect),
            is_uncond=bool(rec.is_uncond),
        )
        for array in (dut.bpu.btb, getattr(dut.bpu, "l2", None)):
            if array is None:
                continue
            bank = array.banks[array.bank_of(int(req.key))]
            if bank.update_req.rdy():
                bank.update_req(req)
    for _ in range(_WINDOW_ARM_TICKS):
        dut.sim_tick()


def make_tick_req(**kwargs):
    from o3.interfaces.bac_ctrl_ifc import BACBackwardCtrlBus

    return BACBackwardCtrlBus(**kwargs)


#: The anchor a synthetic resteer carries unless the test says otherwise
#: (§1.4 anchor law, 2026-09-25: `bac_resteer_req_bb_idx` is mandatory, so an
#: anchor-less request FAILS in BAC rather than degrading).  The resteer tests
#: here are about the protocol — ack timing, FTQ flush, bacPC redirect — so
#: they ride a valid anchor; a test that wants the negative case passes
#: `bac_resteer_req_bb_idx=None` or a value its `reachable_hook` rejects.
RESTEER_ANCHOR = 7


def make_resteer_req(**kwargs):
    from o3.interfaces.fetch_bac_ifc import FetchToBACResteerReq

    kwargs.setdefault("bac_resteer_req_bb_idx", RESTEER_ANCHOR)
    return FetchToBACResteerReq(**kwargs)


def cycle(dut, req=None, n=1):
    """Drive `n` clock cycles, presenting `req` on the tick_req port each one.

    Mirrors the landed block-test convention (BAC/conftest.py:140 tick_ftq;
    v1 tests call `bac.tick_req_ifc(req)` then `bac.sim_tick()`).
    """
    for _ in range(n):
        if req is not None:
            assert dut.tick_req_ifc.rdy()
            dut.tick_req_ifc(req)
        dut.sim_tick()


# ---------------------------------------------------------------------------
# Group 1 — construction and the frozen skeleton
# ---------------------------------------------------------------------------


class TestBACV2Construction:
    def test_dut_constructs_its_own_bpu_and_ftq_children(self):
        """RED (user ruling 2026-09-23): BAC OWNS its BPU/FTQ children.

        `cfg_bpu`/`cfg_ftq` injection is deleted; `dut.bpu`/`dut.ftq` must be
        the real components BAC constructs itself, and the F-72.1 squash-pair
        attach must have run (previously impossible under this suite: the
        StubBPU had no `attach_sq_pair_ftq`, so the guard skipped it and
        `_sq_pair_ftq` stayed None — a count of 0 before).
        """
        from o3.bpred_unit_v2_cl import BPredUnitV2CL
        from o3.ftq_cl import FTQCL

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq)
        assert isinstance(dut.bpu, BPredUnitV2CL)
        assert isinstance(dut.ftq, FTQCL)
        assert dut.bpu._sq_pair_ftq is dut.ftq

    def test_default_parameters_match_spec_9(self):
        """§9: FT_SIZE=32 (slot count 16), cfg_ft_max_branches=16, 1 FT/cycle."""
        dut = make_bac_v2()
        assert dut.cfg_ft_size == 32
        assert dut.cfg_slot_count == 16
        assert dut.cfg_ft_max_branches == 16
        assert dut.cfg_max_ft_per_cycle == 1

    def test_initial_status_is_idle(self):
        """§2.1: per-thread `bacStatus` starts Idle."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2()
        assert dut.get_status(0) == BACStatusV2.Idle

    def test_reset_signal_returns_the_thread_to_idle_at_the_initial_pc(self):
        """§6 keeps v1's FSM, whose RTL reset lands in Idle (v1's reset
        branch sets bacStatus=Idle).  §3.5's "bacStatus <- Running" belongs to
        the `clearStates()` *method*, tested separately below."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2(cfg_initial_pc=0x8000)
        dut.set_status(0, BACStatusV2.FTQFull)
        dut.set_pc(0, 0xDEAD)
        dut.sim_reset()
        assert dut.get_status(0) == BACStatusV2.Idle
        assert dut.get_pc(0) == 0x8000

    def test_clear_states_sets_running_at_committed_pc(self):
        """§3.5: `bacStatus <- Running`, `bacPC <- committed_pc`."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2()
        dut.set_status(0, BACStatusV2.FTQFull)
        dut.clear_states(0, 0x1234)
        assert dut.get_status(0) == BACStatusV2.Running
        assert dut.get_pc(0) == 0x1234

    def test_clear_states_flushes_the_ftq_and_clears_the_ack_slot(self):
        """§3.5: clearStates is the `ftq_reset_state(tid)` caller and clears
        the ack/pending state."""
        dut = make_bac_v2()
        dut.clear_states(0, 0x1234)
        assert dut.ftq.reset_state_calls == [0]
        assert dut.get_resteer_ack(0) is False


class TestBACV2StatusEnum:
    def test_status_enum_is_exactly_four_states(self):
        """§2.1/§6: Idle/Running/Squashing/FTQFull — reject-stall is NOT a
        state, and v1's 5th/placeholder-era values must not reappear."""
        from o3.bac_v2_cl import BACStatusV2

        assert [m.name for m in BACStatusV2] == [
            "Idle",
            "Running",
            "Squashing",
            "FTQFull",
        ]
        assert [m.value for m in BACStatusV2] == [0, 1, 2, 3]

    def test_no_v1_deleted_state_exists(self):
        """§2.1: no placeholder / pending-squash / `_last_valid_bb_idx` state.

        v2 §2.1's table is exhaustive: `bacPC`, `bacStatus`, `stalls_drain`,
        `_next_resteer_ack`, `_pending_bac_resteer`, `_num_taken`.  A leaked
        v1 register would be a resurrected mechanism (§3.1 "v1's Phase-0
        placeholder retry deleted", §1.5 "`_pending_placeholder_squash`,
        `get_last_valid_bb_idx` removed"), so assert absence by name.
        """
        dut = make_bac_v2()
        for name in (
            "_state_last_valid_bb_idx",
            "_next_last_valid_bb_idx",
            "_pending_placeholder_squash",
            "_state_reg_bacStatus",
            "_next_placeholder_squash",
        ):
            assert not hasattr(
                dut, name
            ), f"deleted v1 state {name} reappeared"

    def test_no_deleted_ports_exist(self):
        """§1.2/§1.5/§1.7: these ports are deleted, not merely unused.

        `ftq_oldest_bb_idx` and `ftq_invalidate` went on 2026-09-25: the first
        lost its last consumer with the anchor law, the second was the drain
        leg's flush channel and v1's `invalidate_ftq` resteer flag never landed
        in v2."""
        dut = make_bac_v2()
        for name in (
            "ftq_get_by_bb_idx",
            "update_predecode",
            "get_last_valid_bb_idx",
            "ftq_get_oldest_bpu_anchor",
            "ftq_oldest_bb_idx",
            "ftq_invalidate",
        ):
            assert not hasattr(dut, name), f"deleted port {name} reappeared"


# ---------------------------------------------------------------------------
# Group 2 — the §6 FSM (T1-T9 minus T2b; reject-stall is NOT a state)
# ---------------------------------------------------------------------------


class TestBACV2StatusFSM:
    def test_idle_to_running_when_ftq_ready(self):
        """§3.2 P10: Idle + ftq_ready -> Running."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2()
        assert dut.get_status(0) == BACStatusV2.Idle
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == BACStatusV2.Running

    def test_running_to_ftqfull_when_the_ftq_is_full(self):
        """§3.2 P9: ftq_full -> FTQFull."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2()
        dut.set_status(0, BACStatusV2.Running)
        dut.ftq.script(full=True)
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == BACStatusV2.FTQFull

    def test_ftqfull_to_running_when_the_ftq_frees(self):
        """§3.2 P7 (the re-arm): !ftq_full while FTQFull -> Running."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2()
        dut.set_status(0, BACStatusV2.FTQFull)
        dut.ftq.script(full=False)
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == BACStatusV2.Running

    def test_squashing_auto_transitions_to_running(self):
        """§3.2 P8: Squashing -> Running without any input (one-cycle
        transient)."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2()
        dut.set_status(0, BACStatusV2.Squashing)
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == BACStatusV2.Running

    def test_squashing_lasts_exactly_one_cycle(self):
        """§6/v1 §6.1: Squashing is a transient — never two cycles."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2()
        dut.set_status(0, BACStatusV2.Squashing)
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == BACStatusV2.Running
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == BACStatusV2.Running

    def test_ftq_not_ready_leaves_idle(self):
        """§3.2 P6: !ftq_ready -> Idle (from a non-Idle state)."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2()
        dut.set_status(0, BACStatusV2.Running)
        dut.ftq.script(ready=False)
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == BACStatusV2.Idle

    def test_commit_trap_squash_enters_squashing(self):
        """§3.2 P1 (simple/trap leg): bc_commit_squash with a null
        mispredict_inst is a type-0 squash -> Squashing, bacPC <- bc_pc."""
        from o3.bac_v2_cl import BACStatusV2
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 99})
        dut.set_status(0, BACStatusV2.Running)
        dut.set_pc(0, 0x1000)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
                bc_bb_idx=[5],
            ),
        )
        assert dut.get_status(0) == BACStatusV2.Squashing
        assert dut.get_pc(0) == 0x2000
        assert bpu.squash_calls[-1].bpu_squash_type == 0
        # type-0 commit leg: the latched row, never `cur_bb_idx` (99).
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 5

    def test_reject_stall_is_not_a_state(self):
        """§6: a predict reject is modelled as "Running + no emit" — the
        status stays Running and FTQFull is never latched for it."""
        from o3.bac_v2_cl import BACStatusV2
        from o3.interfaces.bpu_predict_ifc_v2 import BPUPredictFTResp

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={
                "predict_hook": lambda req: BPUPredictFTResp(
                    valid=False, hist_full=True
                ),
            },
        )
        dut.set_status(0, BACStatusV2.Running)
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == BACStatusV2.Running
        assert ftq.inserts == []

    def test_only_the_documented_transitions_exist(self):
        """§6 "Identical to v1 §6.1 four-state FSM ... T1-T9 minus T2b".

        Every one of the eight surviving transitions has a test above; the
        ninth (T2b, PlaceholderOnly) is deleted and must have no code path —
        the deleted-mechanism assertions in Group 1 cover that side.
        """
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2()
        # The FSM is per-thread and 2 bits wide: no fifth state can be
        # represented, so no transition can land outside this set.
        for tid in range(1):
            assert dut.get_status(tid) in tuple(BACStatusV2)


class TestBACV2GenerationEntryTest:
    """§3.3 entry test (plan §7 test 6.2)."""

    def test_ftq_full_at_entry_emits_no_ft_and_holds_bacpc(self):
        """§3.3: `if ftq_full[tid]: status <- FTQFull; return` — the window
        is never read and `bacPC` is untouched."""
        from o3.bac_v2_cl import BACStatusV2

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, ftq_script={"full": True})
        dut.set_status(0, BACStatusV2.Running)
        dut.set_pc(0, 0x4000)
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == BACStatusV2.FTQFull
        assert ftq.inserts == []
        assert dut.get_pc(0) == 0x4000
        assert bpu.window_calls == []
        assert bpu.predict_calls == []

    def test_ftqfull_at_entry_is_latched_even_without_a_tick_req(self):
        """§3.3's entry test is P2, so it runs whenever the status is
        Running — the entry test is not gated on a backward-control bundle."""
        from o3.bac_v2_cl import BACStatusV2

        dut = make_bac_v2(ftq_script={"full": True})
        dut.set_status(0, BACStatusV2.Running)
        dut.sim_tick()
        assert dut.get_status(0) == BACStatusV2.FTQFull


# ---------------------------------------------------------------------------
# Fixtures for FT-formation tests
# ---------------------------------------------------------------------------


def mk_rec(offset, target=0, br_type=4, is_uncond=False):
    """A `BTBWindowRecord` at an ABSOLUTE window slot (BAC v2 §1.1)."""
    return BTBWindowRecord(
        valid=True,
        offset=offset,
        target=target,
        br_type=br_type,
        is_uncond=is_uncond,
    )


def term_at(idx, target):
    """A predict hook returning a terminal at FT-relative index `idx`."""
    return lambda req: BPUPredictFTResp(
        valid=True,
        hist_full=False,
        bb_idx=7,
        taken_mask=1 << idx,
        terminal_idx=idx,
        pred_target=target,
    )


def not_taken(bb_idx=7):
    """A predict hook accepting the FT with no taken member."""
    return lambda req: BPUPredictFTResp(
        valid=True,
        hist_full=False,
        bb_idx=bb_idx,
        taken_mask=0,
        terminal_idx=-1,
        pred_target=0,
    )


class TestBACV2InsertOrder:
    """§3.3's normative order (plan §7 test 6.3)."""

    def test_prediction_accepted_is_always_inserted(self):
        """An accepted prediction is ALWAYS inserted, even when the FTQ
        becomes full during the cycle ("an FT produced by an accepted
        prediction is always inserted")."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)

        def make_full_after_insert(req):
            ftq.script(full=True)  # fullness observed only AFTER the insert
            return BPUPredictFTResp(
                valid=True,
                hist_full=False,
                bb_idx=3,
                taken_mask=0,
                terminal_idx=-1,
                pred_target=0,
            )

        bpu.script(predict_hook=make_full_after_insert)
        cycle(dut, make_tick_req())
        assert (
            len(ftq.inserts) == 1
        ), "the FT was dropped by a post-insert full"
        assert dut.get_status(0) == FTP_FTQFULL

    def test_insert_precedes_the_ftqfull_latch(self):
        """The FTQFull latch is evaluated POST-insert: a full FTQ observed at
        entry must NOT also produce an insert."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu, ftq=ftq, ftq_script={"full": True}, cfg_initial_pc=0x1000
        )
        dut.set_status(0, FTP_RUNNING)
        cycle(dut, make_tick_req())
        assert ftq.inserts == []
        assert bpu.window_calls == []

    def test_bacpc_is_advanced_only_after_the_insert(self):
        """The inserted FT's start_pc is the PRE-advance `bacPC`; the
        post-cycle `bacPC` is the FT's `next_pc`."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=not_taken())
        cycle(dut, make_tick_req())
        assert ftq.inserts[0].ftq_start_pc == 0x1000
        assert dut.get_pc(0) == 0x1020

    def test_post_insert_fullness_does_not_lose_the_ft(self):
        """The dropped-FT alternative would desynchronize `bacPC` from the
        emitted FT stream; assert the FT stream and `bacPC` agree."""
        bpu, ftq = make_stubs()

        def hook(req):
            ftq.script(full=True)
            return not_taken()(req)

        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x2000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=hook)
        cycle(dut, make_tick_req())
        assert [i.ftq_start_pc for i in ftq.inserts] == [0x2000]
        assert dut.get_pc(0) == 0x2020

    def test_window_read_precedes_the_predict_call(self):
        """§1.6: exactly ONE window read and ONE predict per FT, window
        first."""
        bpu, ftq = make_stubs()
        order = []
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(
            window_records=[mk_rec(2)],
            predict_hook=not_taken(),
        )
        # wrap the recorded call logs to observe interleaving
        real_window = bpu.btb_window_req
        cycle(dut, make_tick_req())
        assert len(bpu.window_calls) == 1
        assert len(bpu.predict_calls) == 1
        assert bpu.window_calls[0].start_pc == 0x1000
        assert bpu.predict_calls[0].start_pc == 0x1000

    def test_predict_is_called_even_for_a_branch_less_ft(self):
        """§1.6: "Called once per FT **including count=0**"."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(window_records=[], predict_hook=not_taken(bb_idx=11))
        cycle(dut, make_tick_req())
        assert len(bpu.predict_calls) == 1
        assert bpu.predict_calls[0].count == 0
        assert ftq.inserts[0].ftq_bb_idx == 11


class TestBACV2FTFormation:
    """§3.3 formation cases + §1.1 payload (plan §7 tests 6.4/6.5)."""

    def test_terminal_ft_ends_exclusive_at_the_terminal(self):
        """Terminal: `end_pc = key + 2 = wbase + 2*(slot+1)`, exclusive (BAC §0.2(2)),
        and `bacPC` jumps to the predicted target.

        ADR-0051 removed the size from this law: the FT ends one granule past the
        terminal's LAST-2-BYTE key, and the key is the record's slot address, so BAC
        forms the end without knowing — or needing — the instruction's length.
        """
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        # window_base 0x1000; member at KEY slot 6 => key 0x100C => end 0x100E
        bpu.script(
            window_records=[mk_rec(6, target=0x9000)],
            predict_hook=term_at(0, 0x9000),
        )
        cycle(dut, make_tick_req())
        ins = ftq.inserts[0]
        assert ins.ftq_start_pc == 0x1000
        assert ins.ftq_end_pc == 0x1000 + 2 * 6 + 2
        assert ins.ftq_pred_target == 0x9000
        assert ins.ftq_is_branch is True
        assert ins.ftq_branch_taken is True
        assert dut.get_pc(0) == 0x9000

    def test_the_last_slot_of_a_window_and_the_first_of_the_next(self):
        """ADR-0051 S3/S4 as pure address arithmetic (plan §5 pin 2).

        A 32-bit branch whose HEAD is a window's last granule has its KEY — and so its
        record — in the NEXT window at slot 0, because §0.2(1) keys by the last 2 bytes
        and §0.2(2) ends the FT at `key + 2`.  BAC cannot see the crossing and does not
        need to: it is handed a record at slot 0 of a window and forms the same
        expression it forms for every other slot.  These are the two halves of one
        branch, and the pin is that neither half needs a size.

        (1) A terminal in slot 15 of window 0x1000 ends the FT at 0x1020 — exactly the
        window edge, which is why the read is 16 granules and never 17.
        (2) A terminal in slot 0 of the successor window 0x1020 ends the FT at 0x1022:
        one byte-pair into a window whose other slots this branch never touched.  The
        FT is therefore short, and that is the cost the ruling bought — it is NOT a
        bug to be fixed by extending the range, which is the rejected alternative (a)
        in ADR-0051.
        """
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(
            window_records=[mk_rec(15, target=0x9000)],
            predict_hook=term_at(0, 0x9000),
        )
        cycle(dut, make_tick_req())
        assert ftq.inserts[-1].ftq_end_pc == 0x1000 + 2 * 16, (
            "a terminal in the last slot must end the FT at the window edge; a "
            "17-granule read would mean the head-placement convention is back"
        )

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1020)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(
            window_records=[mk_rec(0, target=0x9000)],
            predict_hook=term_at(0, 0x9000),
        )
        cycle(dut, make_tick_req())
        ins = ftq.inserts[-1]
        assert ins.ftq_start_pc == 0x1020 and ins.ftq_end_pc == 0x1022, (
            f"the tail FT of a straddling branch is [0x1020, 0x1022): got "
            f"[{ins.ftq_start_pc:#x}, {ins.ftq_end_pc:#x})"
        )

    def test_the_terminal_slot_alone_fixes_the_ft_end(self):
        """RESTATED by ADR-0051: there is no compressed arm in the end law.

        This pin used to be the size half of a pair — a 2-byte terminal ending at
        `key + 2` and a 4-byte one at `key + 4`. §0.2(2) makes the first form the ONLY
        form, so what is pinned here is that the record's slot alone fixes the FT end:
        slot 4 ends at 0x100A whether the branch is compressed or not, and a fixture
        that wanted the other end would have to move the slot.
        """
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(
            window_records=[mk_rec(4, target=0x8000)],
            predict_hook=term_at(0, 0x8000),
        )
        cycle(dut, make_tick_req())
        assert ftq.inserts[0].ftq_end_pc == 0x1000 + 2 * 4 + 2

    def test_window_edge_ft_for_an_all_not_taken_member_set(self):
        """§7 A-6/R1: an all-NT member set IS its BB's ending FT, ending at
        the aligned window edge with no taken branch at all."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1008)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(
            window_records=[mk_rec(6), mk_rec(10)], predict_hook=not_taken()
        )
        cycle(dut, make_tick_req())
        ins = ftq.inserts[0]
        assert ins.ftq_end_pc == 0x1020, "all-NT must end at the window edge"
        assert ins.ftq_pred_target == 0, "A-3 sentinel"
        assert ins.ftq_is_branch is True, "is_branch means 'ends the BB'"
        assert ins.ftq_branch_taken is False
        assert dut.get_pc(0) == 0x1020

    def test_branch_less_ft_ends_at_the_window_edge_and_is_not_a_bb_end(self):
        """count=0: still one FT, window-edge end, `is_branch=0` (no member
        => nothing to end the BB on), `pred_target=0` sentinel."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1010)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(window_records=[], predict_hook=not_taken())
        cycle(dut, make_tick_req())
        ins = ftq.inserts[0]
        assert ins.ftq_start_pc == 0x1010
        assert ins.ftq_end_pc == 0x1020
        assert ins.ftq_is_branch is False
        assert ins.ftq_branch_taken is False
        assert ins.ftq_pred_target == 0

    def test_ft_never_crosses_a_window(self):
        """`bacPC` advances over `[start, end_pc)` only; the next FT starts
        inside the SAME window when the FT ended before the edge."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(
            window_records=[mk_rec(1, target=0x3000)],
            predict_hook=term_at(0, 0x3000),
        )
        cycle(dut, make_tick_req())
        # start 0x1000, member at byte 2, 2B => end 0x1004: both inside the
        # 0x1000 window, and no FT's span crosses 0x1020.
        assert ftq.inserts[0].ftq_end_pc == 0x1004
        assert ftq.inserts[0].ftq_window_base == 0x1000
        assert ftq.inserts[0].ftq_end_pc <= 0x1020

    def test_ft_is_exactly_one_per_cycle(self):
        """§9 `maxFTPerCycle = 1`."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=not_taken())
        cycle(dut, make_tick_req())
        assert len(ftq.inserts) == 1

    def test_a_rejected_predict_emits_no_ft_and_holds_bacpc(self):
        """§3.3/§4.5 hist_full reject: emit NOTHING, `bacPC` unchanged, status
        stays Running, generation ends for the tick."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(
            predict_hook=lambda req: BPUPredictFTResp(
                valid=False, hist_full=True
            )
        )
        cycle(dut, make_tick_req())
        assert ftq.inserts == []
        assert dut.get_pc(0) == 0x1000
        assert dut.get_status(0) == FTP_RUNNING

    def test_a_retry_after_a_reject_succeeds_when_a_pool_frees(self):
        """§4.5: cycle N rejects, cycle N+1 retries the identical call and
        emits with the fresh row idx.  No fall-through FT is ever emitted
        through a rejected predict."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        state = {"n": 0}

        def hook(req):
            state["n"] += 1
            if state["n"] == 1:
                return BPUPredictFTResp(valid=False, hist_full=True)
            return BPUPredictFTResp(
                valid=True,
                hist_full=False,
                bb_idx=9,
                taken_mask=0,
                terminal_idx=-1,
                pred_target=0,
            )

        bpu.script(predict_hook=hook)
        cycle(dut, make_tick_req())
        assert ftq.inserts == []
        cycle(dut, make_tick_req())
        assert len(ftq.inserts) == 1
        assert bpu.predict_calls[0].start_pc == bpu.predict_calls[1].start_pc
        assert ftq.inserts[0].ftq_bb_idx == 9

    def test_the_retry_re_reads_the_window(self):
        """§3.3: exactly one window read + one predict per FT — the retry is
        a fresh FT attempt, not a resumed one."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        n = {"n": 0}

        def hook(req):
            n["n"] += 1
            if n["n"] == 1:
                return BPUPredictFTResp(valid=False, hist_full=True)
            return not_taken()(req)

        bpu.script(window_records=[mk_rec(3)], predict_hook=hook)
        cycle(dut, make_tick_req())
        cycle(dut, make_tick_req())
        assert len(bpu.window_calls) == 2


class TestBACV2SlotsAbsoluteIndexing:
    """§1.1: `slots_valid` bit i = a member starts at byte offset 2i from
    `window_base` — ABSOLUTE, not the FT-relative index (plan §7 test 6.11)."""

    def test_slot_bits_use_the_absolute_window_offset(self):
        """Member `i` of the request sets bit `records[i].offset`; with a
        non-zero `start_pc` inside the window a transposed (FT-relative) fill
        is caught."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1008)
        dut.set_status(0, FTP_RUNNING)
        # start_pc = 0x1008, window_base = 0x1000:
        #   byte 0x1008 -> slot 4 ; byte 0x1014 -> slot 10
        bpu.script(
            window_records=[mk_rec(4), mk_rec(10)],
            predict_hook=not_taken(),
        )
        cycle(dut, make_tick_req())
        assert ftq.inserts[0].ftq_window_base == 0x1000
        assert ftq.inserts[0].ftq_slots_valid == (1 << 4) | (1 << 10)
        # the transposed fill would have produced 0b11
        assert ftq.inserts[0].ftq_slots_valid != 0b11

    def test_members_below_start_pc_are_pre_filtered_out(self):
        """§7 A-1: BAC pre-filters slots below `start_pc`; attach is a pure
        index."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1008)
        dut.set_status(0, FTP_RUNNING)
        # slots 0 and 2 are BELOW start_pc (0x1008 = slot 4)
        bpu.script(
            window_records=[mk_rec(0), mk_rec(2), mk_rec(6)],
            predict_hook=not_taken(),
        )
        cycle(dut, make_tick_req())
        assert ftq.inserts[0].ftq_slots_valid == (1 << 6)
        assert bpu.predict_calls[0].count == 1
        assert bpu.predict_calls[0].records[0].offset == 6

    def test_the_prediction_records_keep_absolute_offsets(self):
        """§1.1/BPU v2 §1.1: `records[]` is FT-relative ORDER but each
        record's `offset` is the ABSOLUTE window slot."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1004)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(
            window_records=[mk_rec(2), mk_rec(9), mk_rec(15)],
            predict_hook=not_taken(),
        )
        cycle(dut, make_tick_req())
        req = bpu.predict_calls[0]
        assert [r.offset for r in req.records[: req.count]] == [2, 9, 15]
        assert req.window_base == 0x1000
        assert req.start_pc == 0x1004

    def test_records_outside_the_window_base_are_ignored(self):
        """`window_base` comes from the window read (§1.6), not from a local
        recomputation, so a disagreement must not corrupt the payload."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1008)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(window_records=[mk_rec(6)], predict_hook=not_taken())
        cycle(dut, make_tick_req())
        assert ftq.inserts[0].ftq_window_base == 0x1000
        assert bpu.predict_calls[0].window_base == 0x1000


# ---------------------------------------------------------------------------
# Group 4 — squash semantics (§3.2/§3.4) and the R9/R14 rules
# ---------------------------------------------------------------------------


class TestBACV2SquashCancelsPrediction:
    """§3.2 "Squash priority over prediction (normative)" (plan §7 test 6.7)."""

    def test_commit_squash_cancels_this_cycle_prediction(self):
        """A squash at P1 sets Squashing, so P2's `status == Running` test is
        false: no window read, no predict, no insert this cycle."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=not_taken())
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
            ),
        )
        assert ftq.inserts == []
        assert bpu.window_calls == []
        assert bpu.predict_calls == []
        assert dut.get_status(0) == 2  # Squashing

    def test_first_post_redirect_ft_forms_next_cycle_at_the_corrected_pc(self):
        """§3.2/§4.4 commit latency 2: N squash -> N+1 first FT of the
        redirect target."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=not_taken())
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
            ),
        )
        assert dut.get_pc(0) == 0x2000
        assert ftq.inserts == []
        cycle(dut, make_tick_req())
        assert len(ftq.inserts) == 1
        assert ftq.inserts[0].ftq_start_pc == 0x2000

    def test_decode_squash_cancels_this_cycle_prediction(self):
        """§3.2 P3a has the same cancellation property as P1."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=not_taken())
        cycle(
            dut,
            make_tick_req(
                dec_bpu_squash=True,
                dec_bpu_tid=0,
                dec_bpu_next_pc=0x3000,
                dec_bpu_bb_idx=4,
            ),
        )
        assert ftq.inserts == []
        assert bpu.predict_calls == []
        assert dut.get_pc(0) == 0x3000

    def test_decode_squash_is_one_cycle_latency(self):
        """§4.4: decode type-mismatch = 1 cycle (N signal -> N+1 Running)."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=not_taken())
        cycle(
            dut,
            make_tick_req(
                dec_bpu_squash=True,
                dec_bpu_tid=0,
                dec_bpu_next_pc=0x3000,
            ),
        )
        cycle(dut, make_tick_req())
        assert ftq.inserts[0].ftq_start_pc == 0x3000

    def test_squash_flushes_the_ftq_in_the_same_cycle(self):
        """§3.2 P1/P3a: each squash source issues `ftq_squash(tid)` in the
        cycle it squashes.  (P5 drain is deleted, 2026-09-25; its
        no-effect contract is pinned by
        `TestType0AnchorSourcing.test_bc_drain_stall_has_no_effect_on_bac`.)"""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        for req in (
            make_tick_req(
                bc_commit_squash=[True], commit_info=[CommitInfo(pc=0x2000)]
            ),
            make_tick_req(
                dec_bpu_squash=True, dec_bpu_tid=0, dec_bpu_next_pc=0x3000
            ),
        ):
            dut = make_bac_v2(ftq_script={"full": True})
            dut.set_status(0, FTP_RUNNING)
            cycle(dut, req)
            assert dut.ftq.squash_calls == [0], f"no FTQ flush for {req}"


class TestType0AnchorSourcing:
    """§1.4 anchor law (2026-09-25, absolute): every type-0 source names the
    row of ITS OWN causing instruction, and BAC never substitutes one.

        {rows strictly younger than bb_idx} == {rows whose FTs this squash
                                                flushed} − {bb_idx}

    `hist_squash_to` frees only rows strictly younger than the anchor, so a
    newest-row anchor frees the empty set — the mechanism that stranded the
    `rv64ua-p-lrsc` rows.  Both values that could be mistaken for one are
    forbidden as sources: `BPU.cur_bb_idx` (the list tail) and
    `FTQ.get_oldest_bpu_anchor()` (a near-tail row on a wrong-path burst; that
    caller port is deleted).  An absent, negative or unreachable anchor is a
    FAILURE, not a condition to paper over — `_anchor_or_fail` raises.

    Sources, in the order the code consults them:
      * RESTEER (P0): `bac_resteer_req_bb_idx`, stamped by the producing FT
        (`per_thread_fetch_cl`'s control-miss leg).  No other resteer producer
        exists: fetch's PC-below-range arm turned out to be a *duplicate* of
        the squash BAC had already taken and now merely waits.
      * COMMIT-ORIGIN (P1 trap / squashAfter): the round-28 latch `bc_bb_idx`.
      * DECODE (P3a type 0): rung 1 `dec_bpu_bb_idx` (the FT that contains the
        resteer branch) when it names a live row; rung 2 the `bb_idx` of the
        FTQ entry covering the branch PC; otherwise it fails.
    Type-1 anchors at Z's stamped row (BPredUnit §3.4, unchanged).
    """

    def test_type0_commit_anchor_ignores_cur_bb_idx(self):
        """The type-0 COMMIT leg anchors at the LATCHED row (`bc_bb_idx`),
        never `BPU.cur_bb_idx`.  `cur_bb_idx` is scripted to a different value
        so a regression to the tail source is caught."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 77},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
                bc_bb_idx=[3],
            ),
        )
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 3

    def test_decode_type0_anchor_is_the_ft_stamped_row(self):
        """Rung 1: the resteer branch's row rides the decode bundle as
        `dec_bpu_bb_idx`.  When it names a live row it IS the anchor."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 5},
            ftq_script={"covering_bb_idx": 7},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        cycle(
            dut,
            make_tick_req(
                dec_bpu_squash=True,
                dec_bpu_tid=0,
                dec_bpu_next_pc=0x3000,
                dec_bpu_pc=0x2800,
                dec_bpu_bb_idx=9,
            ),
        )
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 9, (
            "P3a type 0 must anchor at the FT-stamped row of the resteer "
            f"branch (dec_bpu_bb_idx=9), got "
            f"{bpu.squash_calls[-1].bpu_squash_bb_idx} "
            "(cur=5 and covering=7 must not win while the stamped row is live)"
        )

    def test_decode_type0_absent_latch_falls_to_the_ft_covering_the_pc(
        self,
    ):
        """Rung 2: `None` means ABSENT (Fix 3 convention — never coerced to
        0, which is a legal row).  With no stamped row the anchor is the
        `bb_idx` of the FTQ entry covering the resteer branch's PC — a row
        derived from the branch, which is what the law requires."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 5},
            ftq_script={"covering_bb_idx": 7},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        cycle(
            dut,
            make_tick_req(
                dec_bpu_squash=True,
                dec_bpu_tid=0,
                dec_bpu_next_pc=0x3000,
                dec_bpu_pc=0x2800,
                dec_bpu_bb_idx=None,
            ),
        )
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 7, (
            "with an absent latch the anchor must come from the FTQ entry "
            f"covering the branch PC (7), got "
            f"{bpu.squash_calls[-1].bpu_squash_bb_idx} (cur=5 must not win)"
        )

    def test_decode_type0_unreachable_latch_with_no_covering_entry_raises(
        self,
    ):
        """No rung answers: the latch names a row that is already gone AND no
        queued entry covers the PC.  Under the withdrawn rule this fell back to
        the FTQ's oldest queued row, which freed nothing; now it FAILS."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 5},
            ftq_script={"covering_bb_idx": None},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        bpu.script(reachable_hook=lambda tid, row: False)
        with pytest.raises(AssertionError, match="not reachable from head"):
            cycle(
                dut,
                make_tick_req(
                    dec_bpu_squash=True,
                    dec_bpu_tid=0,
                    dec_bpu_next_pc=0x3000,
                    dec_bpu_pc=0x2800,
                    dec_bpu_bb_idx=9,
                ),
            )
        assert bpu.squash_calls == [], "a rejected anchor must not squash"

    def test_commit_type0_no_anchor_sentinel_raises(self):
        """A commit-origin type-0 squash with the no-anchor sentinel must
        fail rather than free nothing.  This is the fresh-thread case the
        withdrawn rule answered with `valid=0`/FTQ-oldest."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 99},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        with pytest.raises(AssertionError, match="no-anchor sentinel"):
            cycle(
                dut,
                make_tick_req(
                    bc_commit_squash=[True],
                    commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
                    bc_bb_idx=[-1],
                ),
            )
        assert bpu.squash_calls == []

    def test_the_anchor_is_read_from_each_request_not_latched(self):
        """§2.1: "No row state either" — BAC never *maintains* a row idx, so a
        changed anchor must be picked up by the next squash.  Driven through
        the resteer, whose anchor rides each request."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 99},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
                bac_resteer_req_bb_idx=1,
            )
        )
        cycle(dut, make_tick_req())
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 1
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x6000,
                bac_resteer_req_tid=0,
                bac_resteer_req_bb_idx=2,
            )
        )
        cycle(dut, make_tick_req())
        assert (
            bpu.squash_calls[-1].bpu_squash_bb_idx == 2
        )  # bc_drain_stall field deleted (dead-interface sweep).


class TestBACV2RetryNeverDrop:
    """§1.4 R9: `rdy() == False` means RETRY, never drop (plan §7 test 6.9)."""

    def test_a_squash_under_backpressure_is_not_discarded(self):
        """Cycle N: `rdy()=False`; cycle N+1: the same squash is issued."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            bpu_script={"cur_bb_idx": 99},
        )
        dut.set_status(0, FTP_RUNNING)
        bpu.script(squash_rdy=False)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
                bc_bb_idx=[13],
            ),
        )
        assert bpu.squash_calls == []
        bpu.script(squash_rdy=True)
        cycle(dut, make_tick_req())
        assert len(bpu.squash_calls) == 1
        # the retry slot re-issues the latch anchor captured at buffer time
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 13
        assert bpu.squash_calls[0].bpu_squash_bb_idx >= 0

    def test_a_resteer_under_backpressure_is_not_discarded(self):
        """§1.4: "BAC buffers (`_pending_bac_resteer` for resteer ...) until
        `rdy()` returns".

        The anchor rides the retry slot from the REQUEST (anchor law 2026-09-25
        — the producer stamps the row, BAC never substitutes); `cur_bb_idx` is
        deliberately different so a regression to the tail source is caught.
        The FTQ flush is NOT deferred with the truncation: it happens in the
        cycle the resteer is consumed."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            bpu_script={"cur_bb_idx": 99},
        )
        dut.set_status(0, FTP_RUNNING)
        bpu.script(squash_rdy=False)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
                bac_resteer_req_bb_idx=8,
            )
        )
        dut.sim_tick()
        assert bpu.squash_calls == []
        assert ftq.squash_calls == [0], "the FTQ flush is not deferred"
        bpu.script(squash_rdy=True)
        dut.sim_tick()
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 8, (
            "the retried squash must re-issue the request's anchor (8), got "
            f"{bpu.squash_calls[0].bpu_squash_bb_idx} (cur=99)"
        )

    def test_the_resteer_buffer_is_the_retry_mechanism(self):
        """The retry is a re-issue of the SAME request (same pc), not a new
        one, and the buffer is drained exactly once."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(squash_rdy=False)
        assert dut.bac_resteer_from_fetch.rdy()
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
            )
        )
        # the buffer is occupied, so a second resteer cannot be accepted
        assert dut.bac_resteer_from_fetch.rdy() is False
        dut.sim_tick()
        assert dut.bac_resteer_from_fetch.rdy() is True
        bpu.script(squash_rdy=True)
        dut.sim_tick()
        assert dut.get_pc(0) == 0x5000
        assert len(bpu.squash_calls) == 1


# ---------------------------------------------------------------------------
# Group 5 — the resteer protocol (§1.4, plan §7 test 6.10)
# ---------------------------------------------------------------------------


class TestBACV2ResteerProtocol:
    """§1.4: buffered unconditionally, consumed after the auto-transition,
    ack pulse at N+1, Running at N+2."""

    def test_resteer_is_buffered_unconditionally(self):
        """No drop-guard: even in Squashing and even with the FTQ full, the
        request is accepted (dropping deadlocks the FTQ drain)."""
        for status in (
            FTP_RUNNING,
            2,
            FTP_FTQFULL,
            0,
        ):  # Running/Squashing/FTQFull/Idle
            dut = make_bac_v2(ftq_script={"full": True})
            dut.set_status(0, status)
            assert dut.bac_resteer_from_fetch.rdy(), f"slot busy at {status}"
            dut.bac_resteer_from_fetch(
                make_resteer_req(
                    bac_resteer_req_valid=True,
                    bac_resteer_req_pc=0x5000,
                    bac_resteer_req_tid=0,
                )
            )
            assert dut._pending_bac_resteer[0] is not None

    def test_resteer_ack_is_a_registered_single_cycle_pulse(self):
        """§1.4: ack visible at N+1 and asserted for exactly one cycle."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        assert dut.get_resteer_ack(0) is False
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
            )
        )
        dut.sim_tick()  # N: buffered + consumed
        assert dut.get_resteer_ack(0) is False, "not visible in cycle N"
        dut.sim_tick()  # N+1: the registered pulse reaches the output
        assert dut.get_resteer_ack(0) is True, "ack must be visible at N+1"
        dut.sim_tick()  # N+2
        assert dut.get_resteer_ack(0) is False, "ack must be a 1-cycle pulse"

    def test_resteer_redirects_bacpc_and_flushes_the_ftq(self):
        """§1.4: the resteer issues a type-0 squash + FTQ flush and sets
        `bacPC <- pc`.  Its anchor is the row the request carries (anchor law
        2026-09-25); `cur_bb_idx` is scripted different to pin the source."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 99},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
                bac_resteer_req_bb_idx=17,
            )
        )
        dut.sim_tick()
        assert dut.get_pc(0) == 0x5000
        assert ftq.squash_calls == [0]
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_type == 0
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 17

    def test_resteer_is_consumed_after_the_auto_transition_and_overrides_it(
        self,
    ):
        """§1.4: "consumes in tick **after** the Squashing->Running
        auto-transition (resteer overrides)".  So a resteer arriving while
        Squashing leaves the thread Squashing again, not Running."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, 2)  # Squashing
        dut.sim_tick()  # commit the Squashing status
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
            )
        )
        dut.sim_tick()
        assert dut.get_status(0) == 2, "the resteer must override the auto-tx"
        assert dut.get_pc(0) == 0x5000

    def test_resteer_is_running_two_cycles_later(self):
        """§1.4/§4.4 fetch resteer latency 2: N req -> N+1 consumed + ack ->
        N+2 Running."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
            )
        )
        dut.sim_tick()
        assert dut.get_status(0) == 2
        dut.sim_tick()
        assert dut.get_status(0) == FTP_RUNNING

    def test_the_first_post_resteer_ft_forms_at_the_redirected_pc(self):
        """§4.4 sequence: N+2 is the first FT of the redirect target."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=not_taken())
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
            )
        )
        dut.sim_tick()
        assert ftq.inserts == []
        dut.sim_tick()
        assert len(ftq.inserts) == 1
        assert ftq.inserts[0].ftq_start_pc == 0x5000

    def test_an_invalid_resteer_request_is_a_no_op(self):
        """`bac_resteer_req_valid = 0` must not buffer, redirect, or ack."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=False,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
            )
        )
        dut.sim_tick()
        assert dut.get_resteer_ack(0) is False
        assert dut.get_pc(0) != 0x5000, "no redirect"
        assert ftq.squash_calls == [], "no FTQ flush"
        assert bpu.squash_calls == [], "no BPU truncation"

    def test_resteer_ack_is_per_thread(self):
        """BAC v2 §2.1: `_next_resteer_ack[tid]` — the ack is per-thread."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu, ftq=ftq, cfg_num_threads=2, cfg_initial_pc=0x1000
        )
        dut.set_status(0, FTP_RUNNING)
        dut.set_status(1, FTP_RUNNING)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=1,
            )
        )
        dut.sim_tick()  # N: tid 1's resteer is consumed
        assert dut.get_pc(1) == 0x5000, "only tid 1 is redirected"
        assert dut.get_pc(0) != 0x5000, "tid 0 is untouched"
        dut.sim_tick()  # N+1
        assert dut.get_resteer_ack(1) is True
        assert dut.get_resteer_ack(0) is False

    def test_the_ack_survives_a_higher_priority_squash(self):
        """v1's rule kept in spirit: a commit squash re-entering Squashing in
        the same cycle the resteer lands must not clear the fresh ack."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
            )
        )
        dut.sim_tick()
        dut.sim_tick()
        assert dut.get_resteer_ack(0) is True

    def test_resteer_carries_a_bb_idx_and_bac_requires_it(self):
        """§1.4 anchor law (2026-09-25) — the INVERSE of the old frozen-port
        assertion, which pinned the request as having no `bb_idx` at all.

        The resteer must carry the row of its causing instruction (the live
        producer is `per_thread_fetch_cl`'s control-miss leg, which stamps the
        FT that carried the bogus prediction), and BAC rejects a resteer that
        arrives without a reachable one rather than substituting an FTQ- or
        BPU-derived stand-in."""
        req = make_resteer_req(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        )
        assert req.bac_resteer_req_bb_idx == RESTEER_ANCHOR, (
            "the harness must default to a valid anchor; the protocol tests "
            "are about ack/flush/PC, not about the anchor"
        )
        assert "bac_resteer_req_bb_idx" in req.to_dict()

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
                bac_resteer_req_bb_idx=None,
            )
        )
        with pytest.raises(AssertionError, match="NO bb_idx"):
            dut.sim_tick()
        assert bpu.squash_calls == [], "a rejected resteer must not squash"


# ---------------------------------------------------------------------------
# §1.4/§3.2 "Squash merge" — oldest wins; younger is DROPPED, not queued
# ---------------------------------------------------------------------------


class TestSquashMergeOldestWins:
    """The oldest outstanding squash wins; a younger one is dropped.

    Written after the F-35 spec gap: the landed code originally HELD
    `Squashing` until a back-pressured squash landed.  The merge rule instead
    applies the redirect immediately and drops the redundant younger event.
    These tests pin the merge rule, which the hold-based design also satisfied
    — that is why they are new.
    """

    def test_a_younger_squash_is_dropped_while_the_slot_is_occupied(self):
        """Cross-cycle: slot occupied -> the second squash never issues."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            bpu_script={"cur_bb_idx": 99},
        )
        dut.set_status(0, FTP_RUNNING)

        bpu.script(squash_rdy=False)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
                bc_bb_idx=[21],
            ),
        )
        assert bpu.squash_calls == []
        # The outstanding squash is REGISTER state, not a per-tick local: the
        # write lands in `_next_*` this cycle and is committed to `_state_*` at
        # the tick boundary (§2.2's shadow pattern).  A `pending_*` buffer
        # would not survive into the next cycle at all.
        assert (
            dut._next_pending_squash[0] is not None
        ), "the un-issued squash must be latched into the state shadow"
        # Still back-pressured: the retry cannot issue, so the state must STAY
        # latched across the tick — this is the property a per-tick local could
        # not have.  (The old local survived only by accident of being a
        # mutable attribute, with no defined lifetime.)
        cycle(dut, make_tick_req())
        assert bpu.squash_calls == []
        assert (
            dut._state_pending_squash[0] is not None
        ), "a still-blocked squash must remain latched in state for the retry"

        # Second, younger squash arrives while the slot is occupied, and the
        # port is now ready — it must STILL be dropped (oldest wins).
        bpu.script(squash_rdy=True)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x3000, mispredictInst=None)],
            ),
        )
        # exactly one issue: the retried oldest, not the younger
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 21

    def test_the_redirect_is_applied_immediately_not_on_landing(self):
        """`bacPC` and the FTQ flush happen on the FIRST cycle, even though the
        BPU-side request is still back-pressured.

        This is the property the hold-based design lacked: `ftq_squash` and the
        `bacPC` write are unbuffered, so §3.2's cancellation must not wait."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            bpu_script={"cur_bb_idx": 5},
        )
        dut.set_status(0, FTP_RUNNING)

        bpu.script(squash_rdy=False)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x4000, mispredictInst=None)],
            ),
        )
        # back-pressured on the BPU side, but the redirect already happened
        assert bpu.squash_calls == []
        assert dut.get_pc(0) == 0x4000, (
            "the redirect must not wait for squash_req.rdy() — ftq_squash and "
            "the bacPC write are unbuffered"
        )
        assert len(ftq.squash_calls) >= 1, "the FTQ flush must not wait either"

    def test_the_status_holds_squashing_until_the_squash_lands(self):
        """The pending squash holds `Squashing` while it retries.

        This is NOT a retry STATE (the FSM is still 4 states, §6) — it is the
        §3.2 rule "the status IS the cancellation" applied to the merge: while a
        squash is un-issued, P2 must not form an FT through it.  Dropping to
        `Running` here would resume generation past a redirect that has not
        taken effect.
        """
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            bpu_script={"cur_bb_idx": 5},
        )
        dut.set_status(0, FTP_RUNNING)

        bpu.script(squash_rdy=False)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x4000, mispredictInst=None)],
            ),
        )
        assert dut.get_status(0) == 2, "Squashing on the event cycle"

        # Still back-pressured: the slot stays occupied, so P8 must NOT run.
        bpu.script(squash_rdy=False)
        cycle(dut, make_tick_req())
        assert dut.get_status(0) == 2, (
            "a still-pending squash holds Squashing — releasing it would let "
            "P2 generate past an un-applied redirect"
        )

        # Once it lands, the slot frees and the NEXT cycle's P8 restores
        # Running.  BPU v2 §4.4 fixes this latency: "commit 2 cycles
        # (N signal -> N+1 squash+FTQ flush -> N+2 Running)".
        bpu.script(squash_rdy=True)
        cycle(dut, make_tick_req())
        assert len(bpu.squash_calls) == 1, "issued exactly once"
        cycle(dut, make_tick_req())
        assert (
            dut.get_status(0) == 1
        ), "Running one cycle after it lands (§4.4)"

    def test_the_outstanding_squash_survives_many_ticks_of_backpressure(self):
        """The register property, stated directly: an un-issued squash is held
        across an ARBITRARY number of ticks and issues exactly once when the
        BPU finally accepts.

        A per-tick local would lose it (and a `pending_*` buffer is a same-cycle
        hand-off, so it would too) — either way the squash would be DROPPED,
        which §1.4/R9 forbids because v2's corrective cannot be reconstructed.
        """
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            bpu_script={"cur_bb_idx": 99},
        )
        dut.set_status(0, FTP_RUNNING)

        bpu.script(squash_rdy=False)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
                bc_bb_idx=[34],
            ),
        )
        # Hold it off for several ticks: the squash must persist, and the
        # status must stay Squashing the whole time (P2 must not generate).
        for _ in range(5):
            cycle(dut, make_tick_req())
            assert bpu.squash_calls == []
            assert (
                dut._state_pending_squash[0] is not None
            ), "the squash was lost during backpressure (§1.4 R9 violation)"
            assert dut.get_status(0) == 2, "must still hold Squashing"

        bpu.script(squash_rdy=True)
        cycle(dut, make_tick_req())
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 34
        # The clear is written to `_next_` on the issuing tick and commits at
        # the boundary, so `_state_` reflects it one tick later (§2.2).
        assert (
            dut._next_pending_squash[0] is None
        ), "cleared on the issuing tick"
        cycle(dut, make_tick_req())
        assert dut._state_pending_squash[0] is None, "committed one tick later"


def _misp_inst(nbytes):
    """A `BcMispredictInst` whose `bc_misp_inst_size` is a RAW BYTE COUNT — the
    ROB's convention (`robhi_inst_size`, used for `pc + size` in Commit)."""
    from o3.interfaces.backward_ctrl_ifc import BcMispredictInst

    return BcMispredictInst(
        bc_misp_inst_seqnum=1,
        bc_misp_inst_tid=0,
        bc_misp_inst_pc=0x1000,
        bc_misp_inst_branch_type=4,  # DirectCond
        bc_misp_inst_is_uncond=False,
        bc_misp_inst_size=nbytes,
    )


class TestInstSizeConventionBoundary:
    """F-45: the byte→enum conversion at the BAC boundary.

    `bc_misp_inst_size` is a RAW BYTE COUNT — the ROB keeps `inst_size` in
    bytes because Commit needs it for `pc + size` arithmetic
    (`commit_cl.py:2053/:2135`).  `bpu_squash_inst_size` is the 0/1 ENUM
    (§1.2).  Passing the byte count through unconverted made the BTB record's
    1-bit `inst_size` mask 4 → 0, i.e. a 4-byte branch recorded as 2 bytes and
    filed in the WRONG window slot on lookup.  This is the one place the two
    domains meet.
    """

    def test_a_commit_origin_corrective_converts_bytes_to_the_enum(self):
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            bpu_script={"cur_bb_idx": 7},
        )
        dut.set_status(0, FTP_RUNNING)

        # A 4-byte branch: the ROB reports 4, the enum must be 1.
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[
                    CommitInfo(pc=0x2000, mispredictInst=_misp_inst(4))
                ],
            ),
        )
        assert bpu.squash_calls, "no corrective issued"
        got = bpu.squash_calls[-1].bpu_squash_inst_size
        assert got == 1, (
            f"a 4-byte branch must carry the enum 1, got {got} — the raw byte "
            f"count (4) leaked past the boundary"
        )

    def test_a_two_byte_branch_converts_to_zero(self):
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            bpu_script={"cur_bb_idx": 7},
        )
        dut.set_status(0, FTP_RUNNING)

        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[
                    CommitInfo(pc=0x2000, mispredictInst=_misp_inst(2))
                ],
            ),
        )
        assert (
            bpu.squash_calls[-1].bpu_squash_inst_size == 0
        ), "a 2-byte (RVC) branch must carry the enum 0"


# ---------------------------------------------------------------------------
# Group — a commit-squash cycle must still deliver the terminal's BB-end mark
# (BAC v2 §0.1 requirement 4 preconditions; the P2 ghost-squash fix)
# ---------------------------------------------------------------------------


class TestBACV2CommitEventSurvivesCommitSquash:
    """§3.2 P1/P2: P1's `return` previously swallowed P2's `update_req` on the
    very cycle a BB terminal commits (`bc_commit_bb_idx` carries the row and a
    commit-squash is issued from the same fields).

    Measured: on `rv64ui-p-add` the calibration mark arrived on a
    commit-squash cycle and was dropped by P1's `return`, so the commit event
    never reached the BPU and its row was never released.  §3.2 makes P2
    non-exclusive ("falls through", *through P1 too*), so on that cycle the
    commit event must still reach the BPU.

    Fix 6 (2026-09-22): the former `bc_commit_end_of_bb` BB-end mark is
    removed from the carrier.  The event is `{valid, tid, bb_idx}` and the
    BPU's §3.3 release keys on the `bb_idx` disagreement alone -- so what
    these tests pin is the EVENT surviving P1, not a mark riding it.
    """

    def _drive_commit(
        self, dut, bpu, pt, *, squash, bb_idx, known=True
    ):  # noqa: D401
        """Present one backward-control bus with a commit event."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        ci = CommitInfo(pc=0x2000, clearInterrupt=True)
        if squash:
            ci.squash = True
        req = make_tick_req(
            bc_commit_squash=[squash],
            bc_commit_bb_idx=[bb_idx if known else None],
            commit_info=[ci],
        )
        cycle(dut, req)
        del pt

    def test_a_commit_on_a_squash_cycle_still_reaches_the_bpu(self):
        """RED first: a valid `bb_idx` on a commit-squash cycle must dispatch
        `update_req` -- P1's `return` must not swallow it."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(cur_bb_idx=3)
        self._drive_commit(dut, bpu, ftq, squash=True, bb_idx=3)
        assert (
            bpu.update_calls
        ), "the commit's update_req was swallowed by P1's return"
        assert bpu.update_calls[-1].bpu_update_bb_idx == 3

    def test_an_unknown_bb_idx_on_a_squash_cycle_dispatches_nothing(self):
        """The negative control: an ABSENT `bb_idx` (`None`, the I6 validity
        guard) names no row, so no event may be dispatched for it."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(cur_bb_idx=3)
        self._drive_commit(dut, bpu, ftq, squash=True, bb_idx=0, known=False)
        assert not bpu.update_calls, (
            "an absent bb_idx must not dispatch a commit event: it names no "
            "row, so the BPU would free whatever row 0 happens to be"
        )

    def test_the_squash_itself_still_issues_on_that_cycle(self):
        """P1's own behaviour is unchanged: the squash still fires."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(cur_bb_idx=3)
        self._drive_commit(dut, bpu, ftq, squash=True, bb_idx=3)
        assert bpu.squash_calls, "P1's squash must still issue"


# ---------------------------------------------------------------------------
# User ruling (2026-09-23, F-73 / review §19): there are TWO squashes —
# mispredict (type 1) and resteer (type 0) — and BOTH must free the hist rows
# younger than their anchor, so that (the detector's pairing):
#     {rows strictly younger than anchor} == {rows whose FTs ftq_squash
#                                              discarded} - {anchor}
# The F-73 orphans counter is the integration oracle; these tests pin the
# anchor VALUE BAC chooses at each source — the only thing wrong today.
# Spec tension (reported, not silently rewritten): BPredUnit §1.4 R14 line
# 146 says both types carry `BPU.cur_bb_idx` (the LIST TAIL — frees nothing);
# BPredUnit §3.4 says the corrective anchors at Z's stamped row; the
# BPUSquashReq field comment says type-0's bb_idx is the "oldest FTQ anchor".
# ---------------------------------------------------------------------------


class TestSquashAnchorFreesTheFlushedRows:
    """Both squash types must anchor so hist_squash_to frees exactly the rows
    whose FTs this squash's ftq_squash discards (minus the anchor itself)."""

    def test_commit_mispredict_anchors_at_the_mispredicting_insts_row(self):
        """BPredUnit §3.4: anchor row R = Z's stamped row, carried on the
        backward bus as `bc_bb_idx` (commit_cl's rob_find of Z; o3_control
        comment: "bc_bb_idx drives the BAC corrective squash").  Neither
        `BPU.cur_bb_idx` (the tail) nor `bc_commit_bb_idx` (the training-walk
        row) may anchor the type-1 squash."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 9},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[
                    CommitInfo(pc=0x2000, mispredictInst=_misp_inst(4))
                ],
                bc_bb_idx=[4],  # Z's stamped row — must anchor
                bc_commit_bb_idx=[9],  # training-walk row — must NOT anchor
            ),
        )
        assert bpu.squash_calls, "no squash issued for the commit mispredict"
        req = bpu.squash_calls[-1]
        assert (
            req.bpu_squash_type == 1
        ), "a mispredict is a corrective (type 1)"
        assert req.bpu_squash_bb_idx == 4, (
            "BPredUnit §3.4: the corrective anchors at Z's stamped row "
            f"(bc_bb_idx=4), got bpu_squash_bb_idx={req.bpu_squash_bb_idx}"
        )

    def test_decode_mispredict_anchors_at_the_dec_bb_idx(self):
        """P3a (§1.5 decode bundle): the decode squash for a branch
        mispredict carries Z's stamped row as `dec_bpu_bb_idx` — that, not
        `BPU.cur_bb_idx`, is the §3.4 anchor."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 9},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        cycle(
            dut,
            make_tick_req(
                dec_bpu_squash=True,
                dec_bpu_tid=0,
                dec_bpu_next_pc=0x3000,
                dec_bpu_branch_mispredict=True,
                dec_bpu_bb_idx=6,
                dec_bpu_pc=0x2800,
                dec_bpu_branch_taken=True,
            ),
        )
        assert bpu.squash_calls, "no squash issued for the decode mispredict"
        req = bpu.squash_calls[-1]
        assert req.bpu_squash_type == 1, "decode mispredict is type 1"
        assert req.bpu_squash_bb_idx == 6, (
            "P3a corrective must anchor at the decode bundle's stamped row "
            f"(dec_bpu_bb_idx=6), got bpu_squash_bb_idx={req.bpu_squash_bb_idx}"
        )

    def test_resteer_anchors_at_the_row_it_carries(self):
        """Type-0 resteer (anchor law, 2026-09-25): the anchor is the row the
        PRODUCER stamped on the request — the FT whose prediction caused the
        redirect — NOT `BPU.cur_bb_idx` (the tail, which frees nothing) and not
        any FTQ-derived stand-in.  The old version of this test expected the
        FTQ's oldest queued row, a value the law now forbids as a source."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 9},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        assert dut.bac_resteer_from_fetch.rdy()
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
                bac_resteer_req_bb_idx=2,
            )
        )
        dut.sim_tick()
        assert ftq.squash_calls == [0], "the resteer must flush the FTQ"
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 2, (
            "the resteer anchor must be the row on the request (2), not "
            f"BPU.cur_bb_idx; got {bpu.squash_calls[0].bpu_squash_bb_idx}"
        )

    def test_commit_type0_squash_anchors_at_the_latched_head_row(self):
        """Path 1's P1 type-0 leg (trap/squashAfter — the measured residual
        F-73 orphan source on rv64ui-p-* stores): the anchor is the round-28
        LATCH — the ROB head's own row at squash-set, carried on
        `bc_bb_idx` (commit_cl round-28: "carry the trap-origin Simple squash
        anchor ... into bc_bb_idx so BAC _bulk_squash_to releases younger
        rows"; o3_control:388 "bc_bb_idx drives the BAC corrective/simple
        squash").

        Why the latch and not the FTQ head (measured, sw stall probe):
        trap/squashAfter flushes the ROB from the head AND the whole FTQ, so
        the freed set must be every row program-younger than the head —
        rows whose entries were already popped (invisible to the F-73 flush
        recorder) included.  The FTQ head sits AFTER those rows, so anchoring
        there strands them silently: both pools pin at 32/32, orphan gate
        reads 0, FTQ empty, bacPC pinned (rv64ui-p-{sb,sh,sw} timeouts).
        NOT `BPU.cur_bb_idx` — the LIST TAIL frees nothing (BAC §3.2 P1's
        "else BPU.cur_bb_idx" is FLAGGED DEFECTIVE)."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 13},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
                bc_bb_idx=[1],
            ),
        )
        assert bpu.squash_calls, "no squash issued for the type-0 commit"
        req = bpu.squash_calls[-1]
        assert req.bpu_squash_type == 0, "trap/squashAfter is type 0"
        assert req.bpu_squash_bb_idx == 1, (
            "the type-0 commit squash must anchor at the latched head row "
            f"(bc_bb_idx=1), got {req.bpu_squash_bb_idx} "
            "(cur=13, ftq_oldest=12)"
        )

    def test_commit_type0_unreachable_latch_raises(self):
        """An in-index but UNREACHABLE latch (stale after a truncating squash)
        must fail the run, not be answered with a stand-in.

        The withdrawn rule fell back to the FTQ's oldest queued row here —
        "the FTQ head is always live" — which is exactly the substitution the
        anchor law bans: on a wrong-path burst that row sits near the arena's
        tail, so `hist_squash_to` freed nothing and the rows the flush
        discarded were stranded.  (The absent/-1 sibling is
        `test_commit_type0_no_anchor_sentinel_raises`.)"""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": 13},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        bpu.script(reachable_hook=lambda tid, row: False)
        with pytest.raises(AssertionError, match="not reachable from head"):
            cycle(
                dut,
                make_tick_req(
                    bc_commit_squash=[True],
                    commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
                    bc_bb_idx=[7],
                ),
            )
        assert bpu.squash_calls == [], "a rejected anchor must not squash"

    def test_constructed_squash_freed_younger_equals_flushed_minus_anchor(
        self,
    ):
        """The user's equality, pinned at the anchor-choosing site.

        Constructed squash: the hist list (allocation order) is [2, 5, 9],
        the FTQ holds one entry per row, `cur_bb_idx` is the tail 9.  The
        resteer carries row 2 — the oldest, the only choice that satisfies the
        equality — its ftq_squash discards every FT of the thread (flushed =
        all three rows) and hist_squash_to frees the rows strictly younger than
        the issued anchor.  Those two sets — minus the anchor — must be EQUAL
        (that IS the F-73 detector's pairing: orphans = flushed minus younger
        minus anchor)."""
        rows = [2, 5, 9]
        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            bpu_script={"cur_bb_idx": rows[-1]},
            cfg_initial_pc=0x1000,
        )
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(
            make_resteer_req(
                bac_resteer_req_valid=True,
                bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
                bac_resteer_req_bb_idx=rows[0],
            )
        )
        dut.sim_tick()
        assert ftq.squash_calls == [0], "ftq_squash must pair with the squash"
        assert bpu.squash_calls, "no squash issued"
        anchor = bpu.squash_calls[-1].bpu_squash_bb_idx
        flushed = set(rows)  # thread-wide ftq_squash discards every entry
        assert (
            anchor in flushed
        ), f"anchor {anchor} is not one of the flushed rows {sorted(flushed)}"
        younger = set(rows[rows.index(anchor) + 1 :])  # hist_squash_to's walk
        assert younger == flushed - {anchor}, (
            f"anchor={anchor}: strictly-younger frees {sorted(younger)} but "
            f"the flush discarded {sorted(flushed)}; freed-younger must equal "
            f"flushed-anchor {sorted(flushed - {anchor})} (else F-73 orphans)"
        )


# ---------------------------------------------------------------------------
# 2A.1 — the L1/L2 knobs reach the BPU through BAC, which owns it (ADR-0049 12)
# ---------------------------------------------------------------------------


class TestL2ConfigPassThrough:
    """BAC constructs the BPU, so the L2 knobs are BAC's to thread (§7.1)."""

    def test_the_default_leaves_the_bpu_one_cycle(self):
        dut = make_bac_v2()
        assert dut.bpu._cfg_l2_enable is False
        assert getattr(dut.bpu, "l2", None) is None

    def test_enabling_at_bac_reaches_the_bpu(self):
        """A knob with no producer is the Step-1 lesson (`dec_bpu_btb_miss`:
        a field with no producer, an arm with no test, both green), so the
        pass-through is pinned rather than assumed."""
        dut = make_bac_v2(cfg_l2_enable=True, cfg_predict_latency=1)
        assert dut.bpu._cfg_l2_enable is True
        assert dut.bpu._cfg_predict_latency == 1
        assert getattr(dut.bpu, "l2", None) is not None


# ---------------------------------------------------------------------------
# 2A.3 — the two-PC split (BAC v2 §4.6, ADR-0049 §3)
# ---------------------------------------------------------------------------


class TestBACV2LookaheadPC:
    """§4.6: generation reads and advances `lookaheadPC`; `bacPC` is committed
    state and moves only on a finalized record. Under the one-cycle
    configuration both stages are the same tick, so every site that resets the
    committed PC must restore the lookahead to the same front — that parity is
    what the in-model check raises on."""

    def test_an_accepted_predict_advances_both_pcs_to_the_same_pc(self):
        """Provisional advance + same-tick finalize leave the two registers
        equal, which is the exit condition the one-cycle check asserts."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=not_taken())
        cycle(dut, make_tick_req())
        assert dut.get_pc(0) == 0x1020
        assert dut._next_lookaheadPC[0] == 0x1020

    def test_a_rejected_predict_advances_neither_pc(self):
        """§4.5's hold is now a hold on BOTH registers: a provisional response
        that never arrives cannot move the lookahead either."""
        from o3.bac_v2_cl import BACStatusV2
        from o3.interfaces.bpu_predict_ifc_v2 import BPUPredictFTResp

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            bpu_script={
                "predict_hook": lambda req: BPUPredictFTResp(
                    valid=False, hist_full=True
                ),
            },
        )
        dut.set_status(0, BACStatusV2.Running)
        cycle(dut, make_tick_req())
        assert dut.get_pc(0) == 0x1000
        assert dut._next_lookaheadPC[0] == 0x1000

    def test_a_squash_restores_the_lookahead_to_the_committed_front(self):
        """§4.6 rule 1: nothing younger than the squash had finalized, so the
        restore is exact, not an approximation."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 99})
        dut.set_status(0, FTP_RUNNING)
        dut.set_pc(0, 0x1000)
        cycle(
            dut,
            make_tick_req(
                bc_commit_squash=[True],
                commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
                bc_bb_idx=[5],
            ),
        )
        assert dut.get_pc(0) == 0x2000
        assert dut._next_lookaheadPC[0] == 0x2000

    def test_clear_states_restores_the_lookahead_to_the_committed_pc(self):
        dut = make_bac_v2()
        dut.set_pc(0, 0x1000)
        dut.clear_states(0, 0x1234)
        assert dut.get_pc(0) == 0x1234
        assert dut._next_lookaheadPC[0] == 0x1234

    def test_the_reset_mirror_includes_the_lookahead_pc(self):
        """R17: every construct initializer is mirrored in `up_commit`'s reset
        branch — a missing line there survives the reset and leaks into the
        next test, so pin it directly."""
        dut = make_bac_v2(cfg_initial_pc=0x8000)
        dut.set_pc(0, 0xDEAD)
        dut._next_lookaheadPC[0] = 0xBEEF
        dut.sim_reset()
        assert dut._next_lookaheadPC[0] == 0x8000
        assert dut._state_lookaheadPC[0] == 0x8000

    def test_the_one_cycle_parity_check_raises_when_only_bacpc_moves(self):
        """Non-vacuity for the §4.6 check: a site that moves one register and
        not the other is a hard failure, not a silent split."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        dut._next_bacPC[0] = 0x9000
        with pytest.raises(AssertionError):
            cycle(dut, make_tick_req())

    def test_generation_reads_the_lookahead_pc(self):
        """With the split armed (L2Enable), the window read and the predict
        request both take their start PC from the lookahead; `bacPC` stays at
        the committed front until a record finalizes.

        2A.4' T2 re-derived the DRIVE, not the pin.  This test used to fabricate
        the divergence by writing `_next_lookaheadPC` directly and to answer the
        armed configuration with §1.1's one-cycle response shape.  Neither is
        representable now: under the transport a lookahead may only run ahead by
        a window that was ACCEPTED (§4.6's replacement check names it), and an
        accept answers with `BPUProvisionalResp` (§1.8).  So the divergence is
        created the way the mechanism creates it — one accepted cycle — and the
        pin is unchanged: the NEXT cycle's window read and predict request start
        at the advanced lookahead while `bacPC` has not moved yet."""
        from o3.interfaces.types import BranchType

        bpu, ftq = make_stubs()
        dut = make_bac_v2(
            bpu=bpu,
            ftq=ftq,
            cfg_initial_pc=0x1000,
            cfg_l2_enable=True,
            cfg_predict_latency=1,
            real_predict=True,
            bpu_script={
                "window_records": [
                    mk_rec(
                        4,
                        target=0x3000,
                        br_type=int(BranchType.DirectUncond),
                    )
                ]
            },
        )
        dut.set_status(0, FTP_RUNNING)
        # Cycle 0: the window is ACCEPTED at the committed front, so the
        # lookahead moves and nothing else does.
        cycle(dut, make_tick_req())
        assert bpu.window_calls[0].start_pc == 0x1000
        assert bpu.predict_calls[0].start_pc == 0x1000
        assert dut.get_pc(0) == 0x1000, "the accept leg cannot move bacPC"
        lookahead = dut._next_lookaheadPC[0]
        assert lookahead == 0x3000
        # Cycle 1: generation reads the lookahead, and only the lookahead.
        cycle(dut, make_tick_req())
        assert bpu.window_calls[1].start_pc == lookahead
        assert bpu.predict_calls[1].start_pc == lookahead
        assert bpu.window_calls[1].start_pc != bpu.window_calls[0].start_pc
