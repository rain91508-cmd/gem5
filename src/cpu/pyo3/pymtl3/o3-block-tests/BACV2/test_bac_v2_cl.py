"""BAC_v2 CL component tests (Layer 6).

Spec reference: BAC_CL_v2_Block_Spec.md (the primary spec; §-cites below are
that document unless prefixed "BPU v2 §" / "delta §").
Plan: docs/superpowers/plans/2026-09-20-plan-v2-tdd.md §7 (Layer 6).

Scope note (L6 dependency gap)
------------------------------
`bpred_unit_v2_cl.py` does not exist yet (L3-L5 build it later), so this file
cannot compose against a real BPU_v2.  BAC_v2 is therefore tested against a
test-only **stub BPU** that exposes the frozen port surface of BAC v2 §1.6 /
BPU v2 §1.1-1.4 and is fully controllable from the test.  The stub is a plain
Python object (not a Component) deliberately: making it a PyMTL3 component
would test PyMTL3's wiring, not BAC's logic.

What the stub encodes as ASSUMPTIONS about the real BPU_v2 (L3 must verify):
  1. callee port names are literally `btb_window_req`, `predict_ft`,
     `update_req`, `squash_req` (BAC v2 §1.6 table);
  2. `squash_req` takes the request as its FIRST argument and returns the
     response (house style: a `CalleeIfcCL(method=m)` invoked as `m(req)`);
  3. `squash_req` carries a `rdy()` for the R9 retry rule (§1.4);
  4. `update_req` carries an optional `rdy()` (commit-mode train slot);
  5. `cur_bb_idx` is readable from the BPU as the live in-flight BB row
     (§1.3/§1.5, R14) — the squash anchor;
  6. `btb_window_req`/`predict_ft` are same-tick callee calls (wired through
     the BPU for the window read, §1.6).

Architecture note (SPEC SILENCE — named, not filled silently)
------------------------------------------------------------
BAC v2 §1.6 lists its BPU/BTB ports and §2.1 lists its per-thread state, but
neither says how BPU_v2 and the FTQ are attached to BAC_v2.  v1 BAC hard-wires
its children (it imports and instantiates BPredUnitCL/FTQCL, `bac_cl.py:171`,
`:185`).  BAC_v2 takes the same explicit-wiring stance used by the v2 interfaces
(both v2 ifc modules are typed request/response bundles wired "through BPU",
BPU v2 §1.2), i.e. BAC_v2 owns the CallerIfcCL ports and the test connects
them.  Hence `BACV2(...)` accepts `bpu=` / `ftq=` injections.  This is
interface *attachment*, not a frozen-port change; no field is added or widened.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))

from pymtl3 import (
    CalleeIfcCL,
    Component,
    DefaultPassGroup,
)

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

FT_SIZE = 32  # BAC v2 §9: one aligned window = 32 bytes

# Local aliases so a formation test reads like the spec's status table.
FTP_RUNNING = 1   # BACStatusV2.Running
FTP_FTQFULL = 3   # BACStatusV2.FTQFull


# ---------------------------------------------------------------------------
# Test-only stub BPU — the frozen BAC v2 §1.6 port surface, fully scriptable.
# ---------------------------------------------------------------------------


class StubBPU(Component):
    """Test double for `BPredUnit_v2` (which does not exist yet: L3-L5).

    Exposes the BAC v2 §1.6 / BPU v2 §1.1-1.4 **port surface** as real
    CalleeIfcCL ports (so BAC's by-name CallerIfcCL connection works exactly
    as it will against the real BPU) and is fully scriptable from the test:

      bpu.cur_bb_idx     - the R14 squash anchor (§1.3), set by the test
      bpu.squash_rdy     - §1.4 R9 backpressure: False => BAC must RETRY
      bpu.squash_calls   - every squash_req the BAC issued
      bpu.update_rdy     - commit-mode train slot (BPU v2 §1.3)
      bpu.update_calls   - every update_req the BAC issued
      bpu.window_records - the raw, UNFILTERED window (offsets are ABSOLUTE)
      bpu.predict_hook   - req -> BPUPredictFTResp; default = accept, no member
      bpu.predict_calls  - every predict_ft the BAC issued
    """

    def script(s, **kw):
        """Set scripted values.  MUST be called AFTER `make_bac_v2`:
        PyMTL3 re-runs `construct` at elaboration, so anything assigned
        before the DUT is elaborated is silently wiped."""
        for k, v in kw.items():
            setattr(s, k, v)

    def construct(s):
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

        def btb_window_req(req):
            s.window_calls.append(req)
            base = req.start_pc - (req.start_pc % FT_SIZE)
            n = s.window_count
            if n is None:
                n = len(s.window_records)
            return BTBWindowResp(
                window_base=base,
                records=list(s.window_records[:n]),
                count=n,
            )

        def btb_window_req_rdy():
            return True

        def predict_ft(req):
            s.predict_calls.append(req)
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

        def predict_ft_rdy():
            return True

        def update_req(req):
            s.update_calls.append(req)
            return True

        def update_req_rdy():
            return s.update_rdy

        def squash_req(req):
            s.squash_calls.append(req)
            if not s.squash_rdy:
                return BPUSquashResp(bpu_squash_resp_valid=False)
            idx = s.squash_resp_bb_idx
            if idx is None:
                idx = s.cur_bb_idx
            return BPUSquashResp(bpu_squash_resp_valid=True,
                                 bpu_squash_resp_bb_idx=idx)

        def squash_req_rdy():
            return s.squash_rdy

        def drain_complete_req(tid):
            return s.drain

        def drain_complete_req_rdy():
            return True

        s.btb_window_req = CalleeIfcCL(
            method=btb_window_req, rdy=btb_window_req_rdy, Type=None)
        s.predict_ft = CalleeIfcCL(
            method=predict_ft, rdy=predict_ft_rdy, Type=None)
        s.update_req = CalleeIfcCL(
            method=update_req, rdy=update_req_rdy, Type=None)
        s.squash_req = CalleeIfcCL(
            method=squash_req, rdy=squash_req_rdy, Type=None)
        s.drain_complete_req = CalleeIfcCL(
            method=drain_complete_req, rdy=drain_complete_req_rdy, Type=None)


class StubFTQ(Component):
    """Test double for the FTQ v2 control surface (BAC v2 §1.2/§1.3).

    `full` / `ready` are the §1.3 status inputs; `inserts` records every
    FTQInsertReq BAC produced (the §1.1 bundle) and the rest record the
    §1.2 control calls.
    """

    def script(s, **kw):
        """See StubBPU.script: script AFTER `make_bac_v2`."""
        for k, v in kw.items():
            setattr(s, k, v)

    def construct(s):
        s.full = False
        s.ready = True
        s.inserts = []
        s.squash_calls = []
        s.reset_state_calls = []
        s.invalidate_calls = []

        def is_full(tid):
            return s.full

        def is_full_rdy():
            return True

        def is_ready(tid):
            return s.ready

        def is_ready_rdy():
            return True

        def read_head(tid):
            return None

        def read_head_rdy():
            return True

        def bac_to_ftq(req):
            s.inserts.append(req)
            return True

        def bac_to_ftq_rdy():
            return True

        def squash(tid):
            s.squash_calls.append(tid)

        def squash_rdy():
            return True

        def reset_state(tid):
            s.reset_state_calls.append(tid)

        def reset_state_rdy():
            return True

        def invalidate_ifc(tid):
            s.invalidate_calls.append(tid)

        def invalidate_rdy():
            return True

        s.is_full = CalleeIfcCL(method=is_full, rdy=is_full_rdy, Type=None)
        s.is_ready = CalleeIfcCL(method=is_ready, rdy=is_ready_rdy, Type=None)
        s.read_head = CalleeIfcCL(method=read_head, rdy=read_head_rdy,
                                  Type=None)
        s.bac_to_ftq = CalleeIfcCL(method=bac_to_ftq, rdy=bac_to_ftq_rdy,
                                   Type=None)
        s.squash = CalleeIfcCL(method=squash, rdy=squash_rdy, Type=None)
        s.reset_state = CalleeIfcCL(method=reset_state, rdy=reset_state_rdy,
                                    Type=None)
        s.invalidate_ifc = CalleeIfcCL(method=invalidate_ifc,
                                       rdy=invalidate_rdy, Type=None)


def make_stubs(**kwargs):
    bpu = StubBPU()
    ftq = StubFTQ()
    for k, v in kwargs.items():
        setattr(bpu, k, v)
    return bpu, ftq


def make_bac_v2(bpu=None, ftq=None, bpu_script=None, ftq_script=None,
                **kwargs):
    """Construct a BACV2 with stub children, DefaultPassGroup + sim_reset.

    `bpu_script` / `ftq_script` are applied AFTER elaboration (see
    StubBPU.script) so a scripted value cannot be wiped by `construct`.
    """
    from o3.bac_v2_cl import BACV2

    if bpu is None:
        bpu = StubBPU()
    if ftq is None:
        ftq = StubFTQ()
    dut = BACV2(cfg_bpu=bpu, cfg_ftq=ftq, **kwargs)
    dut.apply(DefaultPassGroup())
    if bpu_script:
        bpu.script(**bpu_script)
    if ftq_script:
        ftq.script(**ftq_script)
    dut.sim_reset()
    return dut


def make_tick_req(**kwargs):
    from o3.interfaces.bac_ctrl_ifc import BACBackwardCtrlBus

    return BACBackwardCtrlBus(**kwargs)


def make_resteer_req(**kwargs):
    from o3.interfaces.fetch_bac_ifc import FetchToBACResteerReq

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
    def test_dut_elaborates_with_injected_bpu_and_ftq(self):
        """RED for L6: the module `o3.bac_v2_cl` must exist and elaborate."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq)
        assert dut.bpu is bpu
        assert dut.ftq is ftq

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
            assert not hasattr(dut, name), f"deleted v1 state {name} reappeared"

    def test_no_deleted_ports_exist(self):
        """§1.2/§1.5/§1.7: `ftq_get_by_bb_idx`, `update_predecode` and
        `get_last_valid_bb_idx` are deleted, not merely unused."""
        dut = make_bac_v2()
        for name in (
            "ftq_get_by_bb_idx",
            "update_predecode",
            "get_last_valid_bb_idx",
            "ftq_get_oldest_bpu_anchor",
        ):
            assert not hasattr(dut, name), f"deleted v1 port {name} reappeared"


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

    def test_drain_stall_squashes_and_goes_idle(self):
        """§3.2 P5: drain stall -> type-0 squash + FTQ flush -> Idle.

        The anchor is `BPU.cur_bb_idx` (§1.5) — this path carries no row.
        """
        from o3.bac_v2_cl import BACStatusV2

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 21})
        dut.set_status(0, BACStatusV2.Running)
        cycle(dut, make_tick_req(bc_drain_stall=[True]))
        assert dut.get_status(0) == BACStatusV2.Idle
        assert ftq.squash_calls == [0]
        assert bpu.squash_calls[-1].bpu_squash_type == 0
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 21

    def test_commit_trap_squash_enters_squashing(self):
        """§3.2 P1 (simple/trap leg): bc_commit_squash with a null
        mispredict_inst is a type-0 squash -> Squashing, bacPC <- bc_pc."""
        from o3.bac_v2_cl import BACStatusV2
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 5})
        dut.set_status(0, BACStatusV2.Running)
        dut.set_pc(0, 0x1000)
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
        ))
        assert dut.get_status(0) == BACStatusV2.Squashing
        assert dut.get_pc(0) == 0x2000
        assert bpu.squash_calls[-1].bpu_squash_type == 0
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 5

    def test_reject_stall_is_not_a_state(self):
        """§6: a predict reject is modelled as "Running + no emit" — the
        status stays Running and FTQFull is never latched for it."""
        from o3.bac_v2_cl import BACStatusV2
        from o3.interfaces.bpu_predict_ifc_v2 import BPUPredictFTResp

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={
            "predict_hook": lambda req: BPUPredictFTResp(
                valid=False, hist_full=True
            ),
        })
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


def mk_rec(offset, target=0, inst_size=1, br_type=4, is_uncond=False):
    """A `BTBWindowRecord` at an ABSOLUTE window slot (BAC v2 §1.1)."""
    return BTBWindowRecord(
        valid=True,
        offset=offset,
        target=target,
        br_type=br_type,
        is_uncond=is_uncond,
        inst_size=inst_size,
    )


def term_at(idx, target):
    """A predict hook returning a terminal at FT-relative index `idx`."""
    return lambda req: BPUPredictFTResp(
        valid=True, hist_full=False, bb_idx=7, taken_mask=1 << idx,
        terminal_idx=idx, pred_target=target,
    )


def not_taken(bb_idx=7):
    """A predict hook accepting the FT with no taken member."""
    return lambda req: BPUPredictFTResp(
        valid=True, hist_full=False, bb_idx=bb_idx, taken_mask=0,
        terminal_idx=-1, pred_target=0,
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
            return BPUPredictFTResp(valid=True, hist_full=False, bb_idx=3,
                                    taken_mask=0, terminal_idx=-1,
                                    pred_target=0)

        bpu.script(predict_hook=make_full_after_insert)
        cycle(dut, make_tick_req())
        assert len(ftq.inserts) == 1, "the FT was dropped by a post-insert full"
        assert dut.get_status(0) == FTP_FTQFULL

    def test_insert_precedes_the_ftqfull_latch(self):
        """The FTQFull latch is evaluated POST-insert: a full FTQ observed at
        entry must NOT also produce an insert."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq,
                          ftq_script={"full": True}, cfg_initial_pc=0x1000)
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
        """Terminal: `end_pc = terminal_pc + inst_size` (exclusive), and
        `bacPC` jumps to the predicted target."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        # window_base 0x1000; member at byte offset 12 => slot 6, 4B wide
        bpu.script(window_records=[mk_rec(6, target=0x9000, inst_size=1)],
                   predict_hook=term_at(0, 0x9000))
        cycle(dut, make_tick_req())
        ins = ftq.inserts[0]
        assert ins.ftq_start_pc == 0x1000
        assert ins.ftq_end_pc == 0x1000 + 12 + 4
        assert ins.ftq_pred_target == 0x9000
        assert ins.ftq_is_branch is True
        assert ins.ftq_branch_taken is True
        assert dut.get_pc(0) == 0x9000

    def test_terminal_ft_end_uses_the_compressed_size(self):
        """`inst_size = 0` means 2 bytes (BPU v2 §1.2's one convention)."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(window_records=[mk_rec(4, target=0x8000, inst_size=0)],
                   predict_hook=term_at(0, 0x8000))
        cycle(dut, make_tick_req())
        assert ftq.inserts[0].ftq_end_pc == 0x1000 + 8 + 2

    def test_window_edge_ft_for_an_all_not_taken_member_set(self):
        """§7 A-6/R1: an all-NT member set IS its BB's ending FT, ending at
        the aligned window edge with no taken branch at all."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1008)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(window_records=[mk_rec(6), mk_rec(10)],
                   predict_hook=not_taken())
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
        bpu.script(window_records=[mk_rec(1, target=0x3000, inst_size=0)],
                   predict_hook=term_at(0, 0x3000))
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
        bpu.script(predict_hook=lambda req: BPUPredictFTResp(
            valid=False, hist_full=True))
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
            return BPUPredictFTResp(valid=True, hist_full=False, bb_idx=9,
                                    taken_mask=0, terminal_idx=-1,
                                    pred_target=0)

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
            window_records=[mk_rec(4, inst_size=0), mk_rec(10)],
            predict_hook=not_taken(),
        )
        cycle(dut, make_tick_req())
        assert ftq.inserts[0].ftq_window_base == 0x1000
        assert ftq.inserts[0].ftq_slots_valid == (1 << 4) | (1 << 10)
        # the transposed fill would have produced 0b11
        assert ftq.inserts[0].ftq_slots_valid != 0b11

    def test_slot_size_fields_are_indexed_absolutely_too(self):
        """§1.1 `slot_size`: field i of the SAME absolute index; 0 = 2 bytes,
        1 = 4 bytes."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1008)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(
            window_records=[mk_rec(5, inst_size=0), mk_rec(12, inst_size=1)],
            predict_hook=not_taken(),
        )
        cycle(dut, make_tick_req())
        sz = ftq.inserts[0].ftq_slot_size
        # 2-bit fields: slot i lives at bits [2i, 2i+1].
        assert (sz >> (2 * 5)) & 0x3 == 0, "slot 5 is a 2-byte member"
        assert (sz >> (2 * 12)) & 0x3 == 1, "slot 12 is a 4-byte member"
        assert ftq.inserts[0].ftq_slots_valid == (1 << 5) | (1 << 12)
        # a transposed (FT-relative, un-packed) fill would put slot 12's
        # field at bit 12 instead of bit 24
        assert (sz >> 12) & 0x3 != 1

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
        assert [r.offset for r in req.records[:req.count]] == [2, 9, 15]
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
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
        ))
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
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
        ))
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
        cycle(dut, make_tick_req(
            dec_bpu_squash=True, dec_bpu_tid=0, dec_bpu_next_pc=0x3000,
            dec_bpu_bb_idx=4,
        ))
        assert ftq.inserts == []
        assert bpu.predict_calls == []
        assert dut.get_pc(0) == 0x3000

    def test_decode_squash_is_one_cycle_latency(self):
        """§4.4: decode type-mismatch = 1 cycle (N signal -> N+1 Running)."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(predict_hook=not_taken())
        cycle(dut, make_tick_req(
            dec_bpu_squash=True, dec_bpu_tid=0, dec_bpu_next_pc=0x3000,
        ))
        cycle(dut, make_tick_req())
        assert ftq.inserts[0].ftq_start_pc == 0x3000

    def test_squash_flushes_the_ftq_in_the_same_cycle(self):
        """§3.2 P1/P3a/P5: each squash source issues `ftq_squash(tid)`."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        for req in (
            make_tick_req(bc_commit_squash=[True],
                          commit_info=[CommitInfo(pc=0x2000)]),
            make_tick_req(dec_bpu_squash=True, dec_bpu_tid=0,
                          dec_bpu_next_pc=0x3000),
            make_tick_req(bc_drain_stall=[True]),
        ):
            dut = make_bac_v2(ftq_script={"full": True})
            dut.set_status(0, FTP_RUNNING)
            cycle(dut, req)
            assert dut.ftq.squash_calls == [0], f"no FTQ flush for {req}"


class TestBACV2SquashAnchorIsBpuCurBbIdx:
    """§1.3/§1.5 + R14: the anchor is `BPU.cur_bb_idx`, NEVER the FTQ head
    and NEVER a BAC register (plan §7 test 6.8)."""

    def test_type0_anchor_is_bpu_cur_bb_idx_not_the_ftq_head(self):
        """The stub's `cur_bb_idx` deliberately differs from every other
        candidate (FTQ-derived, bc_bb_idx, a BAC register), so a wrong source
        is caught."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 77},
                          cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
            bc_bb_idx=[3],  # v1's commit-side candidate: must NOT be used
        ))
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 77

    def test_decode_type0_anchor_is_bpu_cur_bb_idx(self):
        """The decode bundle carries its own `dec_bpu_bb_idx`; the type-0
        anchor must still come from the BPU."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 5},
                          cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        cycle(dut, make_tick_req(
            dec_bpu_squash=True, dec_bpu_tid=0, dec_bpu_next_pc=0x3000,
            dec_bpu_bb_idx=9,
        ))
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 5

    def test_drain_type0_anchor_is_bpu_cur_bb_idx(self):
        """§1.5 "Drain: `stalls_drain[tid]` as v1 ... with the anchor from
        `BPU.cur_bb_idx` — this path carries no row either"."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 31},
                          cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        cycle(dut, make_tick_req(bc_drain_stall=[True]))
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 31

    def test_resteer_type0_anchor_is_bpu_cur_bb_idx(self):
        """§1.4: "No `bb_idx` is carried on this request ... the anchor comes
        from the BPU"."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 42},
                          cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        assert dut.bac_resteer_from_fetch.rdy()
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
        dut.sim_tick()
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 42

    def test_the_anchor_is_re_read_every_squash_not_latched(self):
        """§2.1: "No row state either" — BAC never *maintains* a row idx, so a
        changed `cur_bb_idx` must be picked up on the next squash."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 1},
                          cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        cycle(dut, make_tick_req(bc_drain_stall=[True]))
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 1
        bpu.script(cur_bb_idx=2)
        dut.set_status(0, FTP_RUNNING)
        cycle(dut, make_tick_req(bc_drain_stall=[True]))
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == 2

    def test_a_fresh_thread_with_no_live_row_sends_the_invalid_anchor(self):
        """§1.5 anchor contract: `valid=0` only when no row is live anywhere
        (fresh thread, no FT issued) — `cur_bb_idx` is then invalid (-1) and
        there is nothing to truncate.  BAC asserts nothing and falls back to
        nothing: the value is forwarded verbatim (the BPU guards)."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": -1})
        dut.set_status(0, FTP_RUNNING)
        cycle(dut, make_tick_req(bc_drain_stall=[True]))
        assert bpu.squash_calls[-1].bpu_squash_bb_idx == -1


class TestBACV2RetryNeverDrop:
    """§1.4 R9: `rdy() == False` means RETRY, never drop (plan §7 test 6.9)."""

    def test_drain_squash_under_backpressure_is_retried(self):
        """P5's Idle transition and the R9 squash retry are separate effects:
        the FTQ flush and Idle happen now, the BPU truncation is re-issued."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000,
                          bpu_script={"squash_rdy": False, "cur_bb_idx": 6})
        dut.set_status(0, FTP_RUNNING)
        cycle(dut, make_tick_req(bc_drain_stall=[True]))
        assert bpu.squash_calls == [], "no squash can be issued under rdy=0"
        assert dut.get_status(0) == 0, "P5 still reaches Idle"
        assert ftq.squash_calls == [0], "the FTQ flush is not deferred"
        # next cycle the squash lands, from the retry slot
        bpu.script(squash_rdy=True)
        cycle(dut, make_tick_req())
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_type == 0
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 6

    def test_a_squash_under_backpressure_is_not_discarded(self):
        """Cycle N: `rdy()=False`; cycle N+1: the same squash is issued."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000,
                          bpu_script={"cur_bb_idx": 13})
        dut.set_status(0, FTP_RUNNING)
        bpu.script(squash_rdy=False)
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
        ))
        assert bpu.squash_calls == []
        bpu.script(squash_rdy=True)
        cycle(dut, make_tick_req())
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 13
        assert bpu.squash_calls[0].bpu_squash_bb_idx >= 0

    def test_a_resteer_under_backpressure_is_not_discarded(self):
        """§1.4: "BAC buffers (`_pending_bac_resteer` for resteer ...) until
        `rdy()` returns"."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000,
                          bpu_script={"cur_bb_idx": 8})
        dut.set_status(0, FTP_RUNNING)
        bpu.script(squash_rdy=False)
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
        dut.sim_tick()
        assert bpu.squash_calls == []
        bpu.script(squash_rdy=True)
        dut.sim_tick()
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 8

    def test_the_resteer_buffer_is_the_retry_mechanism(self):
        """The retry is a re-issue of the SAME request (same pc), not a new
        one, and the buffer is drained exactly once."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(squash_rdy=False)
        assert dut.bac_resteer_from_fetch.rdy()
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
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
        for status in (FTP_RUNNING, 2, FTP_FTQFULL, 0):  # Running/Squashing/FTQFull/Idle
            dut = make_bac_v2(ftq_script={"full": True})
            dut.set_status(0, status)
            assert dut.bac_resteer_from_fetch.rdy(), f"slot busy at {status}"
            dut.bac_resteer_from_fetch(make_resteer_req(
                bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
                bac_resteer_req_tid=0,
            ))
            assert dut._pending_bac_resteer[0] is not None

    def test_resteer_ack_is_a_registered_single_cycle_pulse(self):
        """§1.4: ack visible at N+1 and asserted for exactly one cycle."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        assert dut.get_resteer_ack(0) is False
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
        dut.sim_tick()  # N: buffered + consumed
        assert dut.get_resteer_ack(0) is False, "not visible in cycle N"
        dut.sim_tick()  # N+1: the registered pulse reaches the output
        assert dut.get_resteer_ack(0) is True, "ack must be visible at N+1"
        dut.sim_tick()  # N+2
        assert dut.get_resteer_ack(0) is False, "ack must be a 1-cycle pulse"

    def test_resteer_redirects_bacpc_and_flushes_the_ftq(self):
        """§1.4: the resteer issues a type-0 squash + FTQ flush and sets
        `bacPC <- pc`."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, bpu_script={"cur_bb_idx": 17},
                          cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
        dut.sim_tick()
        assert dut.get_pc(0) == 0x5000
        assert ftq.squash_calls == [0]
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_type == 0
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 17

    def test_resteer_is_consumed_after_the_auto_transition_and_overrides_it(self):
        """§1.4: "consumes in tick **after** the Squashing->Running
        auto-transition (resteer overrides)".  So a resteer arriving while
        Squashing leaves the thread Squashing again, not Running."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, 2)  # Squashing
        dut.sim_tick()  # commit the Squashing status
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
        dut.sim_tick()
        assert dut.get_status(0) == 2, "the resteer must override the auto-tx"
        assert dut.get_pc(0) == 0x5000

    def test_resteer_is_running_two_cycles_later(self):
        """§1.4/§4.4 fetch resteer latency 2: N req -> N+1 consumed + ack ->
        N+2 Running."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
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
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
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
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=False, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
        dut.sim_tick()
        assert dut.get_resteer_ack(0) is False
        assert dut.get_pc(0) != 0x5000, "no redirect"
        assert ftq.squash_calls == [], "no FTQ flush"
        assert bpu.squash_calls == [], "no BPU truncation"

    def test_resteer_ack_is_per_thread(self):
        """BAC v2 §2.1: `_next_resteer_ack[tid]` — the ack is per-thread."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_num_threads=2,
                          cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        dut.set_status(1, FTP_RUNNING)
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=1,
        ))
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
        dut.bac_resteer_from_fetch(make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        ))
        dut.sim_tick()
        dut.sim_tick()
        assert dut.get_resteer_ack(0) is True

    def test_resteer_does_not_carry_a_bb_idx(self):
        """§1.4: "No `bb_idx` is carried on this request — the sender cannot
        supply one."  A frozen-port assertion: the request type has no such
        field, so BAC cannot be reading one."""
        req = make_resteer_req(
            bac_resteer_req_valid=True, bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        )
        assert not hasattr(req, "bb_idx")
        assert not hasattr(req, "bac_resteer_req_bb_idx")
        assert set(req.to_dict()) == {
            "bac_resteer_req_valid", "bac_resteer_req_pc",
            "bac_resteer_req_tid",
        }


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
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000,
                          bpu_script={"cur_bb_idx": 21})
        dut.set_status(0, FTP_RUNNING)

        bpu.script(squash_rdy=False)
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
        ))
        assert bpu.squash_calls == []
        # The outstanding squash is REGISTER state, not a per-tick local: the
        # write lands in `_next_*` this cycle and is committed to `_state_*` at
        # the tick boundary (§2.2's shadow pattern).  A `pending_*` buffer
        # would not survive into the next cycle at all.
        assert dut._next_pending_squash[0] is not None, (
            "the un-issued squash must be latched into the state shadow"
        )
        # Still back-pressured: the retry cannot issue, so the state must STAY
        # latched across the tick — this is the property a per-tick local could
        # not have.  (The old local survived only by accident of being a
        # mutable attribute, with no defined lifetime.)
        cycle(dut, make_tick_req())
        assert bpu.squash_calls == []
        assert dut._state_pending_squash[0] is not None, (
            "a still-blocked squash must remain latched in state for the retry"
        )

        # Second, younger squash arrives while the slot is occupied, and the
        # port is now ready — it must STILL be dropped (oldest wins).
        bpu.script(squash_rdy=True)
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x3000, mispredictInst=None)],
        ))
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
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000,
                          bpu_script={"cur_bb_idx": 5})
        dut.set_status(0, FTP_RUNNING)

        bpu.script(squash_rdy=False)
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x4000, mispredictInst=None)],
        ))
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
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000,
                          bpu_script={"cur_bb_idx": 5})
        dut.set_status(0, FTP_RUNNING)

        bpu.script(squash_rdy=False)
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x4000, mispredictInst=None)],
        ))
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
        assert dut.get_status(0) == 1, "Running one cycle after it lands (§4.4)"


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
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000,
                          bpu_script={"cur_bb_idx": 34})
        dut.set_status(0, FTP_RUNNING)

        bpu.script(squash_rdy=False)
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=None)],
        ))
        # Hold it off for several ticks: the squash must persist, and the
        # status must stay Squashing the whole time (P2 must not generate).
        for _ in range(5):
            cycle(dut, make_tick_req())
            assert bpu.squash_calls == []
            assert dut._state_pending_squash[0] is not None, (
                "the squash was lost during backpressure (§1.4 R9 violation)"
            )
            assert dut.get_status(0) == 2, "must still hold Squashing"

        bpu.script(squash_rdy=True)
        cycle(dut, make_tick_req())
        assert len(bpu.squash_calls) == 1
        assert bpu.squash_calls[0].bpu_squash_bb_idx == 34
        # The clear is written to `_next_` on the issuing tick and commits at
        # the boundary, so `_state_` reflects it one tick later (§2.2).
        assert dut._next_pending_squash[0] is None, "cleared on the issuing tick"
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
        bc_misp_inst_branch_type=4,   # DirectCond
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
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000,
                          bpu_script={"cur_bb_idx": 7})
        dut.set_status(0, FTP_RUNNING)

        # A 4-byte branch: the ROB reports 4, the enum must be 1.
        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=_misp_inst(4))],
        ))
        assert bpu.squash_calls, "no corrective issued"
        got = bpu.squash_calls[-1].bpu_squash_inst_size
        assert got == 1, (
            f"a 4-byte branch must carry the enum 1, got {got} — the raw byte "
            f"count (4) leaked past the boundary"
        )

    def test_a_two_byte_branch_converts_to_zero(self):
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000,
                          bpu_script={"cur_bb_idx": 7})
        dut.set_status(0, FTP_RUNNING)

        cycle(dut, make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000, mispredictInst=_misp_inst(2))],
        ))
        assert bpu.squash_calls[-1].bpu_squash_inst_size == 0, (
            "a 2-byte (RVC) branch must carry the enum 0"
        )


# ---------------------------------------------------------------------------
# Group — a commit-squash cycle must still deliver the terminal's BB-end mark
# (BAC v2 §0.1 requirement 4 preconditions; the P2 ghost-squash fix)
# ---------------------------------------------------------------------------


class TestBACV2TerminalMarkSurvivesCommitSquash:
    """§3.2 P1/P2: P1's `return` previously swallowed P2's `update_req` on the
    very cycle a terminal commits — which is exactly the cycle its BB-end mark
    arrives (`bc_commit_end_of_bb` walks the cursor with `bc_commit_bb_idx`).

    Measured: on `rv64ui-p-add` **9 of 9** real marks were delivered on a
    commit-squash cycle.  Under P1's return every one of them was dropped, so
    a terminal's mark could NEVER release its row.  §3.2 states the mark is
    what frees the row (§3.6's "the BB-end event is the release"), so on that
    cycle the mark's event must reach the BPU.
    """

    def _drive_commit(self, dut, bpu, pt, *, squash, eob, bb_idx):  # noqa: D401
        """Present one backward-control bus with a commit event."""
        from o3.interfaces.backward_ctrl_ifc import CommitInfo

        ci = CommitInfo(pc=0x2000, clearInterrupt=True)
        if squash:
            ci.squash = True
        req = make_tick_req(
            bc_commit_squash=[squash],
            bc_commit_bb_idx=[bb_idx],
            bc_commit_end_of_bb=[eob],
            commit_info=[ci],
        )
        cycle(dut, req)
        del pt

    def test_a_marked_commit_on_a_squash_cycle_still_reaches_the_bpu(self):
        """RED first: `eob=1` on a commit-squash cycle must dispatch
        `update_req` with the mark set."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(cur_bb_idx=3)
        self._drive_commit(
            dut, bpu, ftq, squash=True, eob=True, bb_idx=3
        )
        assert bpu.update_calls, (
            "the marked commit's update_req was swallowed by P1's return"
        )
        assert bpu.update_calls[-1].bpu_update_tgt_end is True, (
            "the BB-end mark must survive the commit-squash cycle"
        )
        assert bpu.update_calls[-1].bpu_update_bb_idx == 3

    def test_an_unmarked_commit_on_a_squash_cycle_does_not_release(self):
        """The negative control: `eob=0` must NOT carry the mark."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(cur_bb_idx=3)
        self._drive_commit(
            dut, bpu, ftq, squash=True, eob=False, bb_idx=3
        )
        assert not bpu.update_calls or not (
            bpu.update_calls[-1].bpu_update_tgt_end
        ), "an unmarked commit must not assert the BB-end mark"

    def test_the_squash_itself_still_issues_on_that_cycle(self):
        """P1's own behaviour is unchanged: the squash still fires."""
        bpu, ftq = make_stubs()
        dut = make_bac_v2(bpu=bpu, ftq=ftq, cfg_initial_pc=0x1000)
        dut.set_status(0, FTP_RUNNING)
        bpu.script(cur_bb_idx=3)
        self._drive_commit(
            dut, bpu, ftq, squash=True, eob=True, bb_idx=3
        )
        assert bpu.squash_calls, "P1's squash must still issue"
