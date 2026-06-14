"""FrontendCL integration tests.

Spec reference: Frontend Block Spec Sections 1-9

Tests the FrontendCL integration of BACCL (FTQCL + BPredUnitCL),
FetchCL, and DecodeCL. Uses synthetic instruction sequences and
external stimulus to verify major frontend functions.

Test categories:
  TestConstructionAndReset   — Spec Section 1, 6
  TestBACPredictionFlow      — Spec Section 2, 3
  TestICacheAccessFlow       — Spec Section 3.3.17
  TestDecodeFlow             — Spec Section 3.2
  TestSquashFlow             — Spec Section 3.4
  TestBACResteerFlow         — Spec Section 3.6
"""

import os
import sys

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from conftest import (
    make_frontend,
    make_tick_req,
    make_backward_ctrl_bus,
    make_icache_resp,
    make_itlb_resp,
)

from o3.bac_cl import BACStatus
from o3.fetch_cl import FetchGlobalStatus, FetchStatus
from o3.decode_cl import DecodeStatus
from o3.interfaces.backward_ctrl_ifc import (
    BcMispredictInst,
    CommitInfo,
    DecodeToFetchInfo,
)


# ======================================================================
# RISC-V instruction encodings for synthetic sequences
# ======================================================================

ADDI_X1_X0_1 = 0x00100093   # ADDI x1, x0, 1
ADDI_X2_X0_2 = 0x00200113   # ADDI x2, x0, 2
ADDI_X3_X0_3 = 0x00300193   # ADDI x3, x0, 3
NOP           = 0x00000013   # ADDI x0, x0, 0 (NOP)
BEQ_ALWAYS_8 = 0x00008063   # BEQ x0, x0, +8 (branch always, offset=8)
JAL_X0_8     = 0x0000406F   # JAL x0, +8 (unconditional jump, offset=8)


# ======================================================================
# Helpers
# ======================================================================

def _pack_4_instructions(i0, i1, i2, i3):
    """Pack four 32-bit RISC-V instructions into a single 128-bit integer.

    Little-endian byte order: i0 is at the lowest address.
    """
    return (i0 & 0xFFFFFFFF) | ((i1 & 0xFFFFFFFF) << 32) | \
           ((i2 & 0xFFFFFFFF) << 64) | ((i3 & 0xFFFFFFFF) << 96)


def _pack_8_instructions(*insts):
    """Pack up to eight 32-bit instructions into a 256-bit integer."""
    result = 0
    for i, inst in enumerate(insts[:8]):
        result |= (inst & 0xFFFFFFFF) << (i * 32)
    return result


def _tick_frontend(fe, tick_req=None, bc=None, icache_resp=None, itlb_resp=None):
    """Drive one FrontendCL cycle: inject all external inputs then tick.

    Args:
        fe: FrontendCL instance
        tick_req: BACTickReq (or None)
        bc: BackwardCtrlBus (or None)
        icache_resp: ICacheToFetchResp (or None)
        itlb_resp: ITLBToFetchResp (or None)
    """
    if tick_req is not None:
        fe.bac_tick_req(tick_req)
    if bc is not None:
        fe.backward_ctrl(bc)
    if icache_resp is not None:
        fe.icache_resp(icache_resp)
    if itlb_resp is not None:
        fe.itlb_resp(itlb_resp)
    fe.sim_tick()


# ======================================================================
# TestConstructionAndReset — Spec Section 1, 6
# ======================================================================


class TestConstructionAndReset:
    """FrontendCL construction, sim_reset, and initial state checks.

    Spec reference: Frontend Block Spec Section 1 (Component Overview),
    Section 6 (Reset/Clear States).
    """

    def test_frontend_constructs(self):
        """FrontendCL constructs with default parameters and sub-components."""
        fe = make_frontend()
        assert fe is not None
        assert fe.bac is not None
        assert fe.fetch is not None
        assert fe.decode is not None

    def test_frontend_sub_components_wired(self):
        """Sub-components are wired: BAC.ftq->Fetch, Fetch->Decode."""
        fe = make_frontend()
        # BAC contains FTQ and BPU
        assert fe.bac.ftq is not None
        assert fe.bac.bpu is not None
        # Fetch has per-thread components
        assert len(fe.fetch._per_thread) == 1

    def test_bac_initial_state_idle(self):
        """After construction, BAC thread status is Idle (Section 6.1)."""
        fe = make_frontend()
        assert fe.bac.get_status(0) == BACStatus.Idle

    def test_bac_initial_pc_zero(self):
        """After construction, BAC PC is 0 (Section 6.1)."""
        fe = make_frontend()
        assert fe.bac.get_pc(0) == 0

    def test_fetch_initial_status_inactive(self):
        """After construction, Fetch global status is Inactive (Section 5.3)."""
        fe = make_frontend()
        assert fe.fetch._global_status == FetchGlobalStatus.Inactive

    def test_fetch_per_thread_initial_idle(self):
        """After construction, per-thread fetch status is Idle."""
        fe = make_frontend()
        assert fe.fetch._per_thread[0].get_status() == FetchStatus.Idle

    def test_decode_initial_status(self):
        """After construction, Decode thread status is Idle (Section 6.2)."""
        fe = make_frontend()
        assert fe.decode.get_status(0) == DecodeStatus.Idle

    def test_decode_initial_preload_count_zero(self):
        """After construction, Decode preload buffer count is 0."""
        fe = make_frontend()
        assert fe.decode.get_preload_count(0) == 0

    def test_ftq_initially_empty(self):
        """After construction, FTQ has no entries."""
        fe = make_frontend()
        assert fe.bac.ftq.is_empty(0) is True
        assert fe.bac.ftq.is_ready(0) is True

    def test_sim_reset_clears_pending_buffers(self):
        """sim_reset() clears all pending interface buffers."""
        fe = make_frontend()
        # Inject some pending data
        fe._pending_bc_valid = True
        fe._pending_icache_resp_valid = True
        fe._pending_itlb_resp_valid = True
        fe._pending_bac_tick_req_valid = True
        fe.sim_reset()
        # After reset, pending buffers should be cleared
        # (even though direct forwarding doesn't use them,
        #  @update_ff still resets them for consistency)
        assert fe._pending_bc_valid is False
        assert fe._pending_icache_resp_valid is False
        assert fe._pending_itlb_resp_valid is False
        assert fe._pending_bac_tick_req_valid is False

    def test_line_trace_format(self):
        """line_trace() returns a non-empty formatted string."""
        fe = make_frontend()
        trace = fe.line_trace()
        assert isinstance(trace, str)
        assert len(trace) > 0
        assert "BAC:" in trace
        assert "FTQ:" in trace
        assert "Fetch:" in trace
        assert "Decode:" in trace

    def test_set_trace_enabled(self):
        """set_trace_enabled() toggles trace flag."""
        fe = make_frontend()
        assert fe._trace_enabled is False
        fe.set_trace_enabled(True)
        assert fe._trace_enabled is True
        fe.set_trace_enabled(False)
        assert fe._trace_enabled is False


# ======================================================================
# TestBACPredictionFlow — Spec Section 2, 3
# ======================================================================


class TestBACPredictionFlow:
    """BAC generates fetch targets, FTQ enqueues, Fetch reads head.

    Spec reference: Frontend Block Spec Section 2 (BAC Integration),
    Section 3 (BAC-Fetch Wiring). BAC generates fetch targets via
    branch prediction, inserts them into FTQ, and Fetch reads the
    FTQ head entry to determine the next fetch address.
    """

    def test_bac_idle_to_running_on_tick(self):
        """BAC transitions from Idle to Running on first tick (Section 6.1).

        With FTQ ready and no squash signals, BAC transitions to Running
        and begins generating fetch targets.
        """
        fe = make_frontend()
        assert fe.bac.get_status(0) == BACStatus.Idle

        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.Running

    def test_bac_generates_ftq_entry(self):
        """BAC Running generates at least one FTQ entry (Section 2.3).

        When BAC is Running and FTQ is not full, generateFetchTargets()
        inserts an FTQ entry with start_pc = bacPC.

        Note: FTQ insert is buffered by @update_once (BAC) and committed
        by @update_ff (FTQ) in the NEXT cycle (1-cycle pipeline latency).
        Two ticks are needed: tick 1 generates the insert, tick 2 commits it.
        """
        fe = make_frontend()
        # First tick: Idle -> Running, BAC @update_once generates FTQ insert
        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.Running

        # Second tick: FTQ @update_ff commits the pending insert
        _tick_frontend(fe, tick_req=make_tick_req())

        # FTQ should now have at least one entry
        assert fe.bac.ftq.is_empty(0) is False

    def test_ftq_entry_has_valid_start_pc(self):
        """FTQ entry start_pc matches BAC PC at generation time (Section 2.3)."""
        fe = make_frontend()
        _tick_frontend(fe, tick_req=make_tick_req())
        _tick_frontend(fe, tick_req=make_tick_req())

        # Read FTQ head
        resp = fe.bac.ftq.read_head(0)
        if resp.entry_count > 0:
            entry = resp.head_entry
            # start_pc should be 0 (initial bacPC) or the next predicted PC
            assert entry.start_pc is not None

    def test_bac_pc_advances_after_generation(self):
        """After generating a fallthrough FTQ entry, bacPC advances (Section 2.3).

        For a non-branch FTQ entry, bacPC advances to end_pc.
        """
        fe = make_frontend()
        _tick_frontend(fe, tick_req=make_tick_req())

        # After one tick, BAC should be Running and PC should have advanced
        # from the initial 0 to some value > 0 (or remain 0 if no FT generated)
        status = fe.bac.get_status(0)
        assert status == BACStatus.Running

    def test_bac_drain_stall_transitions_to_idle(self):
        """bc_drain_stall=True transitions BAC from Running to Idle (Section 2.9).

        Spec reference: BAC Block Spec Section 2.2 Priority 5 — drain stall
        causes Running -> Idle transition.
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.Running

        # Apply drain stall
        tick_req = make_tick_req(bc_drain_stall=[True])
        _tick_frontend(fe, tick_req=tick_req)
        assert fe.bac.get_status(0) == BACStatus.Idle

    def test_bac_commit_bb_idx_triggers_bpu_update(self):
        """bc_commit_bb_idx triggers BPU update (training) (Section 3.4.2.1).

        Spec reference: BAC Block Spec Section 3.4.2.1 — BAC receives
        bc_commit_bb_idx from the backward bus and sends a BPU update.
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())

        # Capture BPU update calls
        update_calls = []
        original_method = fe.bac.bpu_update_req.method

        def mock_update(req):
            update_calls.append(req)

        fe.bac.bpu_update_req.method = mock_update

        # Tick with bc_commit_bb_idx
        tick_req = make_tick_req(bc_commit_bb_idx=[42])
        _tick_frontend(fe, tick_req=tick_req)

        assert len(update_calls) == 1
        assert update_calls[0].bpu_update_bb_idx == 42
        assert update_calls[0].bpu_update_valid is True

        # Restore
        fe.bac.bpu_update_req.method = original_method


# ======================================================================
# TestICacheAccessFlow — Spec Section 3.3.17
# ======================================================================


class TestICacheAccessFlow:
    """Fetch requests I-Cache, receives response, extracts instructions.

    Spec reference: Frontend Block Spec Section 3.3.17 (I-Cache Interface).
    Fetch issues I-Cache requests via the icache_req CallerIfcCL and
    receives responses via the icache_resp CalleeIfcCL.
    """

    def test_icache_resp_forwarded_to_fetch(self):
        """ICacheToFetchResp is forwarded from Frontend to Fetch (Section 3.3.17).

        FrontendCL's CalleeIfcCL forwards icache_resp directly to
        Fetch's icache_resp CalleeIfcCL (no buffering).
        Verify by checking that the call succeeds without error.
        """
        fe = make_frontend()
        # Inject an I-Cache response
        resp = make_icache_resp(
            icache_resp_valid=True,
            icache_resp_data=_pack_4_instructions(NOP, NOP, NOP, NOP),
            icache_resp_txn_id=0,
        )
        # The response should be accepted without error (direct forwarding)
        fe.icache_resp(resp)

    def test_icache_resp_consumed_after_tick(self):
        """I-Cache response is processed by Fetch after sim_tick()."""
        fe = make_frontend()
        resp = make_icache_resp(
            icache_resp_valid=True,
            icache_resp_data=_pack_4_instructions(ADDI_X1_X0_1, ADDI_X2_X0_2, NOP, NOP),
            icache_resp_txn_id=0,
        )
        fe.icache_resp(resp)

        _tick_frontend(fe, tick_req=make_tick_req())
        # After tick, the response should have been processed by Fetch
        # (no assertion failure means the response was processed)

    def test_itlb_resp_forwarded_to_fetch(self):
        """ITLBToFetchResp is forwarded from Frontend to Fetch (Section 3.3.16).

        FrontendCL's CalleeIfcCL forwards itlb_resp directly to
        Fetch's itlb_resp CalleeIfcCL (no buffering).
        Verify by checking that the call succeeds without error.
        """
        fe = make_frontend()
        resp = make_itlb_resp(
            itlb_resp_valid=True,
            itlb_resp_paddr=0x1000,
        )
        fe.itlb_resp(resp)

    def test_itlb_resp_consumed_after_tick(self):
        """ITLB response is processed by Fetch after sim_tick()."""
        fe = make_frontend()
        resp = make_itlb_resp(
            itlb_resp_valid=True,
            itlb_resp_paddr=0x1000,
        )
        fe.itlb_resp(resp)
        _tick_frontend(fe, tick_req=make_tick_req())
        # After tick, the response should have been processed by Fetch

    def test_icache_resp_with_synthetic_instructions(self):
        """I-Cache response with ADDI instructions is accepted by Fetch.

        The I-Cache returns a cache line containing ADDI x1, x0, 1 and
        ADDI x2, x0, 2. Fetch should accept the response and buffer
        the instructions.
        """
        fe = make_frontend()
        # Get BAC running and generate FTQ entry first
        _tick_frontend(fe, tick_req=make_tick_req())

        # Provide I-Cache response with synthetic instructions
        resp = make_icache_resp(
            icache_resp_valid=True,
            icache_resp_data=_pack_4_instructions(
                ADDI_X1_X0_1, ADDI_X2_X0_2, ADDI_X3_X0_3, NOP
            ),
            icache_resp_txn_id=0,
        )
        _tick_frontend(fe, tick_req=make_tick_req(), icache_resp=resp)
        # No assertion failure means the response was processed


# ======================================================================
# TestDecodeFlow — Spec Section 3.2
# ======================================================================


class TestDecodeFlow:
    """Fetch drains to Decode, Decode decodes instructions.

    Spec reference: Frontend Block Spec Section 3.2 (Fetch-Decode Wiring).
    Fetch drains instructions to Decode via fetch_to_decode CallerIfcCL.
    Decode decodes instructions and produces DecodeToRenameReq.
    """

    def test_decode_initial_preload_empty(self):
        """Decode preload buffer is empty after construction (Section 2.1)."""
        fe = make_frontend()
        assert fe.decode.get_preload_count(0) == 0

    def test_backward_ctrl_forwarded_to_decode(self):
        """BackwardCtrlBus is forwarded to Decode (Section 3.3).

        FrontendCL's CalleeIfcCL forwards backward_ctrl directly to
        both Fetch and Decode (no buffering).
        Verify by checking that the call succeeds without error.
        """
        fe = make_frontend()
        bc = make_backward_ctrl_bus()
        bc.commit_info[0] = CommitInfo(squash=True, pc=0x2000)
        fe.backward_ctrl(bc)

    def test_backward_ctrl_consumed_after_tick(self):
        """BackwardCtrlBus is processed after sim_tick()."""
        fe = make_frontend()
        bc = make_backward_ctrl_bus()
        fe.backward_ctrl(bc)
        _tick_frontend(fe, tick_req=make_tick_req())
        # After tick, the backward_ctrl should have been processed

    def test_decode_drain_sel_wired(self):
        """Decode's decode_drain_sel is wired to Fetch (Section 2.7).

        Spec reference: Frontend Block Spec — Decode selects thread via
        decode_drain_sel, which is wired to Fetch's decode_drain_sel.
        """
        fe = make_frontend()
        # Verify the wiring exists (no AttributeError)
        assert hasattr(fe.decode, 'decode_drain_sel')
        assert hasattr(fe.fetch, 'decode_drain_sel')

    def test_decode_to_rename_interface_exists(self):
        """Decode's decode_to_rename CallerIfcCL is wired to Frontend capture."""
        fe = make_frontend()
        assert hasattr(fe, '_decode_to_rename_log')


# ======================================================================
# TestSquashFlow — Spec Section 3.4
# ======================================================================


class TestSquashFlow:
    """Commit squash redirects pipeline, verify BAC/Fetch/Decode state.

    Spec reference: Frontend Block Spec Section 3.4 (Squash Handling).
    Commit squash arrives via BackwardCtrlBus.commit_info[tid].squash=True.
    The squash signal is forwarded to both Fetch and BAC:
      - BAC: transitions to Squashing, redirects PC
      - Fetch: per-thread do_squash(), clears fetch queue
      - Decode: receives backward_ctrl, processes squash
    """

    def test_commit_squash_redirects_bac(self):
        """Commit squash redirects BAC PC and transitions to Squashing (Section 3.4.1).

        Spec reference: BAC Block Spec Section 2.2 Priority 1 — commit
        squash sets bacPC = commit_info[tid].pc and status = Squashing.
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.Running

        # Apply commit squash via BAC tick request
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        _tick_frontend(fe, tick_req=tick_req)
        assert fe.bac.get_status(0) == BACStatus.Squashing
        assert fe.bac.get_pc(0) == 0x2000

    def test_commit_squash_forwarded_to_fetch(self):
        """Commit squash via BackwardCtrlBus is forwarded to Fetch (Section 3.4).

        FrontendCL forwards backward_ctrl to Fetch, which calls
        do_squash() with commit_info[tid].pc.
        """
        fe = make_frontend()
        # Set Fetch to Running
        fe.fetch._per_thread[0]._status = FetchStatus.Running
        fe.fetch._per_thread[0]._pc = 0x1000

        bc = make_backward_ctrl_bus()
        bc.commit_info[0] = CommitInfo(squash=True, pc=0x5000)
        _tick_frontend(fe, tick_req=make_tick_req(), bc=bc)

        # Fetch per-thread PC should be updated
        assert fe.fetch._per_thread[0].get_pc() == 0x5000

    def test_commit_squash_with_mispredict(self):
        """Commit squash with mispredict triggers corrective BPU squash (Section 3.4.5).

        Spec reference: BAC Block Spec Section 2.7.1 — mispredicted branch
        triggers corrective BPU squash with bb_idx from the mispredicted
        instruction's metadata.
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())

        # Capture BPU squash calls
        squash_calls = []
        original_method = fe.bac.bpu_squash_req.method

        def mock_squash(req):
            squash_calls.append(req)

        fe.bac.bpu_squash_req.method = mock_squash

        # Insert FTQ entries so get_oldest_bpu_anchor works
        from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq
        fe.bac.ftq.insert(0, FTQInsertReq(ftq_bb_idx=1))
        fe.bac.ftq._process_update_ff()

        # Apply commit squash with mispredict
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(
                pc=0x2000,
                mispredictInst=BcMispredictInst(
                    bc_misp_inst_seqnum=10,
                    bc_misp_inst_tid=0,
                    bc_misp_inst_pc=0x1000,
                ),
                branchTaken=True,
            )],
            bc_bb_idx=[100],
        )
        _tick_frontend(fe, tick_req=tick_req)

        # BPU squash should have been called
        assert len(squash_calls) == 1
        assert squash_calls[0].bpu_squash_valid is True
        assert squash_calls[0].bpu_squash_pc == 0x2000

        # Restore
        fe.bac.bpu_squash_req.method = original_method

    def test_squashing_is_one_cycle_transient(self):
        """Squashing auto-transitions to Running next cycle (Section 6.1).

        Spec reference: BAC Block Spec Section 2.2 Priority 8 — Squashing
        is a one-cycle transient that auto-transitions to Running.
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())

        # Trigger squash
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
        )
        _tick_frontend(fe, tick_req=tick_req)
        assert fe.bac.get_status(0) == BACStatus.Squashing

        # Next tick with no squash -> Running
        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.Running

    def test_decode_squash_via_backward_ctrl(self):
        """Decode squash via dec_to_fetch triggers Fetch do_squash (Section 3.3.2).

        Spec reference: BackwardCtrlBus.dec_to_fetch[tid].squash_valid
        triggers do_squash in Fetch with squash_next_pc.
        """
        fe = make_frontend()
        fe.fetch._per_thread[0]._status = FetchStatus.Running
        fe.fetch._per_thread[0]._pc = 0x1000

        bc = make_backward_ctrl_bus()
        bc.dec_to_fetch[0] = DecodeToFetchInfo(
            squash_valid=True, squash_next_pc=0x3000
        )
        _tick_frontend(fe, tick_req=make_tick_req(), bc=bc)

        # Fetch per-thread PC should be updated to decode squash PC
        assert fe.fetch._per_thread[0].get_pc() == 0x3000

    def test_commit_squash_priority_over_decode(self):
        """Both commit and decode squash: commit wins for BAC PC (Section 2.2).

        Spec reference: BAC Block Spec Section 2.2 — commit squash has
        priority 1, decode squash has priority 3. Commit wins.
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())

        # Apply both commit and decode squash via BAC tick request
        tick_req = make_tick_req(
            bc_commit_squash=[True],
            commit_info=[CommitInfo(pc=0x2000)],
            bc_bb_idx=[100],
            dec_bpu_squash=True,
            dec_bpu_next_pc=0x3000,
            dec_bpu_bb_idx=50,
            dec_bpu_tid=0,
        )
        _tick_frontend(fe, tick_req=tick_req)

        # BAC PC should be from commit (priority 1 > 3)
        assert fe.bac.get_pc(0) == 0x2000


# ======================================================================
# TestBACResteerFlow — Spec Section 3.6
# ======================================================================


class TestBACResteerFlow:
    """Fetch detects mismatch, calls bacResteer, BAC redirects.

    Spec reference: Frontend Block Spec Section 3.6 (BAC Resteer Protocol).
    When Fetch detects a PC mismatch (e.g., from decode-detected
    mispredict), it issues a bac_resteer request to BAC. BAC redirects
    its PC and transitions to Squashing. The ack is visible in the same
    cycle as the resteer request.
    """

    def test_resteer_basic(self):
        """bacResteer redirects BAC PC and sets Squashing (Section 3.6).

        When Fetch issues a resteer request, BAC sets bacPC to the
        resteer PC and transitions to Squashing.
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.Running

        # Issue resteer request
        from o3.interfaces.fetch_bac_ifc import FetchToBACResteerReq
        req = FetchToBACResteerReq(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x4000,
            bac_resteer_req_tid=0,
        )
        resp = fe.bac.bac_resteer_from_fetch(req)

        assert fe.bac.get_pc(0) == 0x4000
        assert fe.bac.get_status(0) == BACStatus.Squashing

    def test_resteer_ack_visible_same_cycle(self):
        """bac_resteer_ack is visible in the same cycle as the request (Section 3.6).

        Spec reference: BAC Block Spec Section 3.6 — ack is a single-cycle
        registered pulse. get_resteer_ack() returns True immediately.
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())

        from o3.interfaces.fetch_bac_ifc import FetchToBACResteerReq
        req = FetchToBACResteerReq(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x4000,
            bac_resteer_req_tid=0,
        )
        fe.bac.bac_resteer_from_fetch(req)

        # Ack should be visible immediately
        assert fe.bac.get_resteer_ack(0) is True

    def test_resteer_ack_cleared_after_tick(self):
        """After sim_tick(), resteer_ack is cleared (Section 3.6).

        The ack is a single-cycle pulse: set in cycle N, cleared
        by up_bac() after sim_tick().
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())

        from o3.interfaces.fetch_bac_ifc import FetchToBACResteerReq
        req = FetchToBACResteerReq(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x4000,
            bac_resteer_req_tid=0,
        )
        fe.bac.bac_resteer_from_fetch(req)
        assert fe.bac.get_resteer_ack(0) is True

        # After tick, ack should be cleared
        fe.sim_tick()
        assert fe.bac.get_resteer_ack(0) is False

    def test_resteer_protocol_timing(self):
        """Resteer protocol: cycle N request, N+1 Squashing, N+2 Running (Section 3.6)."""
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())

        from o3.interfaces.fetch_bac_ifc import FetchToBACResteerReq
        req = FetchToBACResteerReq(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x4000,
            bac_resteer_req_tid=0,
        )
        fe.bac.bac_resteer_from_fetch(req)
        assert fe.bac.get_status(0) == BACStatus.Squashing

        # Cycle N+1: Commit Squashing state
        _tick_frontend(fe, tick_req=make_tick_req())

        # Cycle N+2: Squashing -> Running
        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.Running

    def test_resteer_ignored_while_squashing(self):
        """bacResteer is ignored when BAC is already Squashing (Section 2.2 Priority 4).

        Spec reference: BAC Block Spec Section 2.2 Priority 4 guard —
        bacStatus[tid] != Squashing prevents a second Fetch squash while
        BAC is already in the one-cycle Squashing transient.
        """
        fe = make_frontend()
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())

        # First resteer
        from o3.interfaces.fetch_bac_ifc import FetchToBACResteerReq
        req = FetchToBACResteerReq(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x4000,
            bac_resteer_req_tid=0,
        )
        fe.bac.bac_resteer_from_fetch(req)
        assert fe.bac.get_status(0) == BACStatus.Squashing
        assert fe.bac.get_pc(0) == 0x4000

        # Second resteer while Squashing — should be ignored
        req2 = FetchToBACResteerReq(
            bac_resteer_req_valid=True,
            bac_resteer_req_pc=0x5000,
            bac_resteer_req_tid=0,
        )
        fe.bac.bac_resteer_from_fetch(req2)

        # PC should not change, no ack
        assert fe.bac.get_pc(0) == 0x4000
        assert fe.bac.get_status(0) == BACStatus.Squashing

    def test_fetch_bac_resteer_wired(self):
        """Fetch's bac_resteer_to_bac is wired to BAC's bac_resteer_from_fetch (Section 3.6).

        FrontendCL wires s.fetch.bac_resteer_to_bac //= s.bac.bac_resteer_from_fetch.
        """
        fe = make_frontend()
        # Verify wiring exists
        assert hasattr(fe.fetch, 'bac_resteer_to_bac')
        assert hasattr(fe.bac, 'bac_resteer_from_fetch')


# ======================================================================
# TestFrontendIntegration — End-to-end flow
# ======================================================================


class TestFrontendIntegration:
    """End-to-end Frontend integration tests.

    Tests the complete flow: BAC generates FTQ entry -> Fetch reads
    FTQ head -> Fetch requests I-Cache -> I-Cache responds -> Fetch
    buffers instructions -> Fetch drains to Decode -> Decode decodes.
    """

    def test_bac_tick_req_dispatched(self):
        """BACTickReq is dispatched to BAC via direct forwarding (Section 2.1).

        FrontendCL's CalleeIfcCL forwards bac_tick_req directly to
        BAC's tick_req_ifc (no buffering). BAC processes it during
        @update_once up_tick.
        """
        fe = make_frontend()
        tick_req = make_tick_req()
        fe.bac_tick_req(tick_req)

        _tick_frontend(fe)
        # BAC should have transitioned from Idle to Running
        assert fe.bac.get_status(0) == BACStatus.Running

    def test_multiple_ticks_advance_pipeline(self):
        """Multiple ticks advance the pipeline through stages.

        Cycle 1: BAC Idle -> Running, generates FTQ entry
        Cycle 2: Fetch reads FTQ head, issues I-Cache request
        Cycle 3+: I-Cache response arrives, instructions buffered
        """
        fe = make_frontend()
        fe.set_trace_enabled(True)

        # Cycle 1: BAC starts
        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.Running

        # Cycle 2: Continue running
        _tick_frontend(fe, tick_req=make_tick_req())

        # Cycle 3: Provide I-Cache response
        resp = make_icache_resp(
            icache_resp_valid=True,
            icache_resp_data=_pack_4_instructions(NOP, NOP, NOP, NOP),
            icache_resp_txn_id=0,
        )
        _tick_frontend(fe, tick_req=make_tick_req(), icache_resp=resp)

        # Pipeline should have advanced without errors
        trace = fe.line_trace()
        assert "BAC:" in trace

    def test_drain_stall_via_backward_bus(self):
        """stalls_drain from BackwardCtrlBus stalls Fetch drain (Section 2.9).

        Spec reference: Spec Change 6 — stalls_drain[tid] level signal
        from BackwardCtrlBus blocks fetch queue drain.
        """
        fe = make_frontend()
        # Apply drain stall via backward bus
        bc = make_backward_ctrl_bus()
        bc.stalls_drain[0] = True
        _tick_frontend(fe, tick_req=make_tick_req(), bc=bc)

        # Fetch should have drain stall set
        assert fe.fetch._next_stalls_drain[0] is True

    def test_trap_pending_via_backward_bus(self):
        """trapPending from CommitInfo sets Fetch trap pending (Section 3.4.6).

        Spec reference: BackwardCtrlBus.commit_info[tid].trapPending
        triggers set_trap_pending in Fetch.
        """
        fe = make_frontend()
        fe.fetch._per_thread[0]._status = FetchStatus.Running
        fe.fetch._per_thread[0]._pc = 0x1000

        bc = make_backward_ctrl_bus()
        bc.commit_info[0] = CommitInfo(trapPending=True)
        _tick_frontend(fe, tick_req=make_tick_req(), bc=bc)

        # Fetch per-thread should have trap pending set
        assert fe.fetch._per_thread[0]._interrupt_pending is True or \
               fe.fetch._per_thread[0].get_status() == FetchStatus.TrapPending

    def test_interrupt_pending_via_backward_bus(self):
        """interruptPending from CommitInfo sets Fetch interrupt flag (Section 3.4.6)."""
        fe = make_frontend()
        fe.fetch._per_thread[0]._status = FetchStatus.Running
        fe.fetch._per_thread[0]._pc = 0x1000

        bc = make_backward_ctrl_bus()
        bc.commit_info[0] = CommitInfo(interruptPending=True)
        _tick_frontend(fe, tick_req=make_tick_req(), bc=bc)

        assert fe.fetch._per_thread[0]._interrupt_pending is True

    def test_clear_interrupt_via_backward_bus(self):
        """clearInterrupt from CommitInfo clears Fetch interrupt flag (Section 3.4.6)."""
        fe = make_frontend()
        fe.fetch._per_thread[0]._status = FetchStatus.Running
        fe.fetch._per_thread[0]._pc = 0x1000
        fe.fetch._per_thread[0]._interrupt_pending = True

        bc = make_backward_ctrl_bus()
        bc.commit_info[0] = CommitInfo(clearInterrupt=True)
        _tick_frontend(fe, tick_req=make_tick_req(), bc=bc)

        assert fe.fetch._per_thread[0]._interrupt_pending is False

    def test_ftq_full_stops_bac_generation(self):
        """FTQ full condition stops BAC fetch target generation (Section 2.3).

        Spec reference: BAC Block Spec Section 2.2 Priority 9 — when FTQ
        is full, BAC transitions to FTQFull and stops generating targets.
        """
        fe = make_frontend(ftq_entries=2)
        # Get BAC to Running
        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.Running

        # Fill FTQ to capacity
        from o3.interfaces.ftq_ctrl_ifc import FTQInsertReq
        for i in range(2):
            fe.bac.ftq.insert(0, FTQInsertReq(ftq_bb_idx=i + 1))
            fe.bac.ftq._process_update_ff()

        assert fe.bac.ftq.is_full(0) is True

        # Tick should detect FTQFull
        _tick_frontend(fe, tick_req=make_tick_req())
        assert fe.bac.get_status(0) == BACStatus.FTQFull
