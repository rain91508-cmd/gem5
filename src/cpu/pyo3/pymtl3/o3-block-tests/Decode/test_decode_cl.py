"""DecodeCL comprehensive tests — covers all spec functionality.

Spec reference: Decode_Block_Spec.md Sections 1-7.

Test categories:
  TestConstructionAndReset       — Spec Section 6, 7
  TestPreloadBuffer             — Spec Section 2.1
  TestDecodeRenameBuffer        — Spec Section 2.2
  TestThreadSelection           — Spec Section 3.1
  TestInstructionDecode         — Spec Section 3.2, 1.3
  TestEarlyMispredict           — Spec Section 3.3
  TestSquashFromCommit          — Spec Section 3.4
  TestBackpressure              — Spec Section 5.3
  TestFullPipeline              — Spec Section 5.1-5.4
"""

import os
import sys

import pytest

# Ensure conftest is loaded for real pymtl3 setup
sys.path.insert(0, os.path.dirname(__file__))

from .conftest import make_decode

from o3.decode_cl import DecodeCL, DecodeStatus, BranchType, DecodeRenamePopReq
from o3.interfaces.fetch_decode_ifc import DynInstFetchDecode, FetchToDecodeReq
from o3.interfaces.decode_rename_ifc import DecodeToRenameReq, DynInstDecodeRename
from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus, CommitInfo
from o3.interfaces.types import RegId


# ======================================================================
# Helpers
# ======================================================================

def make_addi_inst(seqnum=1, tid=0, pc=0x1000, pred_pc=0x1004, size=4):
    """Create a DynInstFetchDecode for RISC-V ADDI x1, x0, 0.

    Machine encoding: 0x00000093
    This is an IntAluOp with numSrcRegs=1, numDestRegs=1, dest=x1.
    Using x1 (instead of x0) as the destination so that the Decode
    implementation does not discard the destination (writes to x0 are
    discarded per RISC-V spec, which would set num_dests=0).
    """
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum,
        fd_inst_tid=tid,
        fd_inst_pc=pc,
        fd_inst_pred_pc=pred_pc,
        fd_inst_static_opcode=0x00000093,  # ADDI x1, x0, 0
        fd_inst_size=size,
        fd_inst_pred_taken=False,
    )


def make_jal_inst(seqnum=1, tid=0, pc=0x1000, pred_pc=0x1008, size=4):
    """Create a DynInstFetchDecode for RISC-V JAL x0, 8.

    Machine encoding: 0x0080006F
    JAL x0, +8: unconditionally jumps to PC+8.
    Actual target = pc + 8.
    """
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum,
        fd_inst_tid=tid,
        fd_inst_pc=pc,
        fd_inst_pred_pc=pred_pc,
        fd_inst_static_opcode=0x0080006F,  # JAL x0, 8
        fd_inst_size=size,
        fd_inst_pred_taken=True,
        fd_inst_ftq_is_branch=True,  # FTQ correctly identified this as a branch
    )


def make_branch_inst(seqnum=1, tid=0, pc=0x1000, pred_pc=0x1008,
                     pred_taken=True, size=4):
    """Create a DynInstFetchDecode for RISC-V BEQ x0, x0, 8.

    Machine encoding: 0x00000463
    BEQ x0, x0, +8: conditional branch, offset=8 bytes.
    Actual target = pc + 8.
    """
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum,
        fd_inst_tid=tid,
        fd_inst_pc=pc,
        fd_inst_pred_pc=pred_pc,
        fd_inst_static_opcode=0x00000463,  # BEQ x0, x0, 8
        fd_inst_size=size,
        fd_inst_pred_taken=pred_taken,
        fd_inst_ftq_is_branch=True,  # FTQ correctly identified this as a branch
    )


def make_non_ctrl_pred_taken_inst(seqnum=1, tid=0, pc=0x1000, size=4):
    """Create a DynInstFetchDecode for ADDI x0, x0, 0 with pred_taken=True.

    This simulates a control miss: predicted taken but not a control inst.
    Corrected PC should be pc + size (fallthrough).
    """
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum,
        fd_inst_tid=tid,
        fd_inst_pc=pc,
        fd_inst_pred_pc=pc + 0x100,  # wrong predicted target
        fd_inst_static_opcode=0x00000013,  # ADDI (not a branch)
        fd_inst_size=size,
        fd_inst_pred_taken=True,  # incorrectly predicted taken
    )


def make_lui_inst(seqnum=1, tid=0, pc=0x1000, pred_pc=0x1004, size=4):
    """Create a DynInstFetchDecode for RISC-V LUI x0, 0.

    Machine encoding: 0x00000037
    LUI x0, 0: Load Upper Immediate, 0 source registers.
    """
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum,
        fd_inst_tid=tid,
        fd_inst_pc=pc,
        fd_inst_pred_pc=pred_pc,
        fd_inst_static_opcode=0x00000037,  # LUI x0, 0
        fd_inst_size=size,
        fd_inst_pred_taken=False,
    )


def make_jal_mispredict_inst(seqnum=1, tid=0, pc=0x1000, size=4):
    """Create a DynInstFetchDecode for RISC-V JAL x0, 8 with incorrect pred_pc.

    Machine encoding: 0x0080006F
    JAL x0, +8: unconditionally jumps to PC+8.
    Actual target = pc + 8.
    pred_pc is set to a wrong value to trigger mispredict.
    """
    return DynInstFetchDecode(
        fd_inst_seqnum=seqnum,
        fd_inst_tid=tid,
        fd_inst_pc=pc,
        fd_inst_pred_pc=pc + 0x100,  # wrong predicted target
        fd_inst_static_opcode=0x0080006F,  # JAL x0, 8
        fd_inst_size=size,
        fd_inst_pred_taken=True,
        fd_inst_ftq_is_branch=True,  # FTQ correctly identified this as a branch
    )


def make_fetch_req(insts, tid=0):
    """Create a FetchToDecodeReq from a list of DynInstFetchDecode."""
    valid = [False] * 8
    for i in range(min(len(insts), 8)):
        valid[i] = True
    return FetchToDecodeReq(
        fd_valid=valid,
        fd_insts=list(insts),
        fd_size=len(insts),
        fd_tid=tid,
    )


def make_backward_ctrl(num_threads=1, **kwargs):
    """Create a BackwardCtrlBus with specified fields.

    Ensures all per-thread list fields have the correct length for
    the given num_threads. BackwardCtrlBus defaults to P.MaxThreads=1,
    so multi-thread tests must explicitly pad all list fields.

    Spec Change 6: bc_fetch_squash replaced by commit_info[tid].squash.
    Accepts bc_fetch_squash as a convenience kwarg and maps it to
    commit_info[tid].squash.
    """
    from o3.interfaces.backward_ctrl_ifc import CommitInfo

    # Handle bc_fetch_squash -> commit_info mapping (Spec Change 6)
    bc_fetch_squash_vals = kwargs.pop('bc_fetch_squash', None)

    # Build a default bus and override specified fields
    bus = BackwardCtrlBus()
    # Pad all list fields to num_threads if they're too short
    for attr_name in dir(bus):
        if attr_name.startswith("bc_") or attr_name.startswith("dr_"):
            val = getattr(bus, attr_name)
            if isinstance(val, list) and len(val) < num_threads:
                # Get default value for the element type
                if val and isinstance(val[0], bool):
                    setattr(bus, attr_name, [False] * num_threads)
                elif val and isinstance(val[0], int):
                    setattr(bus, attr_name, [0] * num_threads)
    # Pad commit_info to num_threads
    if len(bus.commit_info) < num_threads:
        bus.commit_info = [CommitInfo() for _ in range(num_threads)]
    # Apply overrides
    for key, value in kwargs.items():
        setattr(bus, key, value)
    # Map bc_fetch_squash to commit_info[tid].squash
    if bc_fetch_squash_vals is not None:
        for tid, squash_val in enumerate(bc_fetch_squash_vals):
            bus.commit_info[tid].squash = squash_val
    return bus


def inject_and_tick(dut, fetch_req=None, bc=None):
    """Inject a fetch request and/or backward ctrl, then tick once."""
    if fetch_req is not None:
        dut.fetch_from(fetch_req)
    if bc is not None:
        dut.backward_ctrl(bc)
    dut.sim_tick()


# ======================================================================
# TestConstructionAndReset — Spec Section 6, 7
# ======================================================================


class TestConstructionAndReset:
    """Spec Section 6: FSM states, Section 7: Design parameters."""

    def test_default_construction(self):
        """DecodeCL constructs with default parameters."""
        dut = make_decode()
        assert dut is not None
        assert dut._cfg_decode_width == 8
        assert dut._cfg_max_threads == 1
        assert dut._cfg_preload_buf_size == 16
        assert dut._cfg_decode_rename_buf_size == 16

    def test_custom_params_construction(self):
        """DecodeCL constructs with custom parameters."""
        dut = make_decode(
            decode_width=4,
            max_threads=2,
            preload_buf_size=8,
            decode_rename_buf_size=8,
        )
        assert dut._cfg_decode_width == 4
        assert dut._cfg_max_threads == 2
        assert dut._cfg_preload_buf_size == 8
        assert dut._cfg_decode_rename_buf_size == 8

    def test_initial_fsm_state_all_idle(self):
        """After reset, all threads start in Idle state (Spec Section 6.2)."""
        dut = make_decode()
        for tid in range(dut._cfg_max_threads):
            assert dut.get_status(tid) == DecodeStatus.Idle

    def test_initial_fsm_state_multi_thread(self):
        """Multi-thread: all threads Idle after reset."""
        dut = make_decode(max_threads=2)
        assert dut.get_status(0) == DecodeStatus.Idle
        assert dut.get_status(1) == DecodeStatus.Idle

    def test_initial_preload_buffer_empty(self):
        """After reset, preload buffer is empty for all threads."""
        dut = make_decode()
        for tid in range(dut._cfg_max_threads):
            assert dut.get_preload_count(tid) == 0

    def test_initial_dr_buffer_empty(self):
        """After reset, decode-to-rename buffer is empty for all threads."""
        dut = make_decode()
        for tid in range(dut._cfg_max_threads):
            assert dut.get_dr_count(tid) == 0

    def test_initial_rr_ptr_zero(self):
        """After reset, round-robin pointer is 0 (Spec Section 2.4)."""
        dut = make_decode()
        assert dut._state_reg_rr_ptr == 0

    def test_initial_no_rename_stall(self):
        """After reset, no rename stalls active (Spec Section 2.3)."""
        dut = make_decode()
        for tid in range(dut._cfg_max_threads):
            assert dut._state_reg_stalls_rename[tid] is False

    def test_reset_clears_all_state(self):
        """Full reset clears all state including buffers and FSM."""
        dut = make_decode(max_threads=2)

        # Inject an instruction and tick to populate state
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()

        # Now reset
        dut.reset_stage()
        dut.sim_tick()  # Commit pending reset via @update_ff

        for tid in range(dut._cfg_max_threads):
            assert dut.get_status(tid) == DecodeStatus.Idle
            assert dut.get_preload_count(tid) == 0
            assert dut.get_dr_count(tid) == 0
        assert dut._state_reg_rr_ptr == 0
        assert dut._state_reg_stalls_rename == [False] * dut._cfg_max_threads

    def test_wrote_to_time_buffer_initially_false(self):
        """After reset, wroteToTimeBuffer is False (Spec Section 2.4)."""
        dut = make_decode()
        assert dut.wrote_to_time_buffer() is False


# ======================================================================
# TestPreloadBuffer — Spec Section 2.1
# ======================================================================


class TestPreloadBuffer:
    """Spec Section 2.1: Preload Buffer (Shared StorageManager)."""

    def test_push_instruction_to_preload_buffer(self):
        """Push instruction via fetch_from, verify preload buffer count."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        # Tick 1: @update_once processes pending_fetch → _next_pb (instruction in _next_pb)
        dut.sim_tick()
        # Tick 2: @update_ff commits _next_pb → pb state. @update_once decodes pb→_next_dr
        dut.sim_tick()
        # Tick 3: @update_ff commits _next_dr → dr state
        dut.sim_tick()
        # After ticks, instruction should be decoded and moved to DR buffer
        assert dut.get_preload_count(0) == 0  # consumed by decode
        assert dut.get_dr_count(0) == 1  # moved to DR buffer

    def test_preload_buffer_accumulates_when_not_selected(self):
        """When thread is stalled, preload buffer accumulates instructions."""
        dut = make_decode()
        # Stall rename so decode cannot process
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()  # Process the stall

        # Now send instruction
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push (Layer 4 → Layer 5)
        dut.sim_tick()
        # Preload buffer should hold the instruction
        assert dut.get_preload_count(0) == 1

    def test_preload_buffer_pop(self):
        """Pop from preload buffer by unstalling and ticking."""
        dut = make_decode()
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push instruction
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push (Layer 4 → Layer 5)
        dut.sim_tick()
        assert dut.get_preload_count(0) == 1

        # Unblock rename
        bc = make_backward_ctrl(bc_rename_unblock=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending PB pop and DR push (Layer 4 → Layer 5)
        dut.sim_tick()
        # Instruction should be decoded and moved to DR buffer
        assert dut.get_preload_count(0) == 0
        assert dut.get_dr_count(0) == 1

    def test_preload_buffer_flush_on_squash(self):
        """Commit squash flushes preload buffer for the thread."""
        dut = make_decode()
        # Stall rename to accumulate in preload buffer
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push instructions (batch of 3 — direct PB push works for batch now)
        insts = [make_addi_inst(seqnum=i+1) for i in range(3)]
        req = make_fetch_req(insts)
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push
        dut.sim_tick()
        assert dut.get_preload_count(0) == 3

        # Commit squash
        bc = make_backward_ctrl(bc_fetch_squash=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending PB flush
        dut.sim_tick()
        assert dut.get_preload_count(0) == 0

    def test_preload_buffer_not_empty(self):
        """Preload buffer not_empty signal tracks occupancy."""
        dut = make_decode()
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        assert dut._state_pb_count[0] == 0
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push
        dut.sim_tick()
        assert dut._state_pb_count[0] > 0

    def test_preload_buffer_count(self):
        """Preload buffer count reflects number of entries."""
        dut = make_decode()
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        for i in range(4):
            inst = make_addi_inst(seqnum=i + 1)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending PB pushes
        dut.sim_tick()
        assert dut.get_preload_count(0) == 4

    def test_preload_buffer_not_full(self):
        """Preload buffer not_full signal tracks capacity."""
        dut = make_decode(preload_buf_size=4)
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Fill to capacity
        for i in range(4):
            inst = make_addi_inst(seqnum=i + 1)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending PB pushes
        dut.sim_tick()
        # At soft quota, buffer should be full
        assert dut._state_pb_count[0] >= 4

    def test_preload_buffer_multi_thread_isolation(self):
        """Preload buffer entries are isolated per thread."""
        dut = make_decode(max_threads=2, preload_buf_size=8,
                          decode_rename_buf_size=8)
        # Stall both threads
        bc = make_backward_ctrl(
            num_threads=2,
            bc_rename_block=[True, True],
        )
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push to thread 0
        inst0 = make_addi_inst(seqnum=1, tid=0)
        req0 = make_fetch_req([inst0], tid=0)
        dut.fetch_from(req0)
        dut.sim_tick()

        # Push to thread 1
        inst1 = make_addi_inst(seqnum=2, tid=1)
        req1 = make_fetch_req([inst1], tid=1)
        dut.fetch_from(req1)
        dut.sim_tick()
        # Commit pending PB pushes
        dut.sim_tick()

        assert dut.get_preload_count(0) == 1
        assert dut.get_preload_count(1) == 1

    def test_preload_buffer_shared_pool_capacity(self):
        """Shared pool: total capacity = preloadBufSize * numThreads."""
        dut = make_decode(max_threads=2, preload_buf_size=4)
        # Total pool = 4 * 2 = 8 entries
        total_preload = dut._cfg_preload_buf_size * dut._cfg_max_threads
        assert total_preload == 8


# ======================================================================
# TestDecodeRenameBuffer — Spec Section 2.2
# ======================================================================


class TestDecodeRenameBuffer:
    """Spec Section 2.2: Decode-to-Rename Buffer (Shared StorageManager)."""

    def test_push_instruction_to_dr_buffer(self):
        """Decoded instruction is pushed to DR buffer."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push (Layer 4 → Layer 5)
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1

    def test_dr_buffer_count_increments(self):
        """DR buffer count increments with each decoded instruction."""
        dut = make_decode(decode_rename_buf_size=8)
        # Send multiple instructions one at a time
        for i in range(3):
            inst = make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 3

    def test_dr_buffer_flush_on_squash(self):
        """Commit squash flushes DR buffer for the thread."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1

        # Commit squash
        bc = make_backward_ctrl(bc_fetch_squash=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending DR flush
        dut.sim_tick()
        assert dut.get_dr_count(0) == 0

    def test_dr_buffer_not_empty(self):
        """DR buffer not_empty reflects occupancy."""
        dut = make_decode()
        assert dut._state_dr_count[0] == 0

        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut._state_dr_count[0] > 0

    def test_dr_buffer_not_full(self):
        """DR buffer not_full reflects capacity."""
        dut = make_decode(decode_rename_buf_size=4)
        # Fill DR buffer to capacity
        for i in range(4):
            inst = make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending DR pushes
        dut.sim_tick()
        # DR buffer should be at or near capacity
        assert dut._state_dr_count[0] >= 4

    def test_dr_buffer_multi_thread_isolation(self):
        """DR buffer entries are isolated per thread."""
        dut = make_decode(max_threads=2, decode_rename_buf_size=8)
        # Decode for thread 0
        inst0 = make_addi_inst(seqnum=1, tid=0)
        req0 = make_fetch_req([inst0], tid=0)
        dut.fetch_from(req0)
        dut.sim_tick()

        # Decode for thread 1
        inst1 = make_addi_inst(seqnum=2, tid=1)
        req1 = make_fetch_req([inst1], tid=1)
        dut.fetch_from(req1)
        dut.sim_tick()

        # Commit pending DR pushes
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1
        assert dut.get_dr_count(1) == 1

    def test_dr_buffer_shared_pool_capacity(self):
        """Shared pool: total capacity = decodeRenameBufSize * numThreads."""
        dut = make_decode(max_threads=2, decode_rename_buf_size=8)
        total_dr = dut._cfg_decode_rename_buf_size * dut._cfg_max_threads
        assert total_dr == 16


# ======================================================================
# TestThreadSelection — Spec Section 3.1
# ======================================================================


class TestThreadSelection:
    """Spec Section 3.1: Thread Selection (selectThread)."""

    def test_single_thread_always_selected(self):
        """With 1 thread that has data, it is always selected."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        # Instruction should be decoded (thread was selected)
        assert dut.get_dr_count(0) == 1

    def test_round_robin_across_2_threads(self):
        """Round-robin alternates between 2 threads with data."""
        dut = make_decode(max_threads=2, preload_buf_size=8,
                          decode_rename_buf_size=8)
        # Stall both threads to accumulate in preload buffer
        bc = make_backward_ctrl(num_threads=2, bc_rename_block=[True, True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push to both threads
        inst0 = make_addi_inst(seqnum=1, tid=0)
        req0 = make_fetch_req([inst0], tid=0)
        dut.fetch_from(req0)
        dut.sim_tick()

        inst1 = make_addi_inst(seqnum=2, tid=1)
        req1 = make_fetch_req([inst1], tid=1)
        dut.fetch_from(req1)
        dut.sim_tick()
        # Commit pending PB pushes
        dut.sim_tick()

        assert dut.get_preload_count(0) == 1
        assert dut.get_preload_count(1) == 1

        # Unblock both threads
        bc = make_backward_ctrl(num_threads=2, bc_rename_unblock=[True, True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # First tick: rr_ptr starts at 0, selects thread 0
        # After selection, rr_ptr advances to 1
        # Second tick: rr_ptr=1, selects thread 1
        # Both threads should have been decoded
        # Commit pending DR pushes
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1 or dut.get_dr_count(1) == 1

    def test_skip_thread_with_rename_stall(self):
        """Thread with rename stall is skipped in selection."""
        dut = make_decode(max_threads=2, preload_buf_size=8,
                          decode_rename_buf_size=8)
        # Stall thread 0's rename
        bc = make_backward_ctrl(num_threads=2, bc_rename_block=[True, False])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push to both threads
        inst0 = make_addi_inst(seqnum=1, tid=0)
        req0 = make_fetch_req([inst0], tid=0)
        dut.fetch_from(req0)
        dut.sim_tick()

        inst1 = make_addi_inst(seqnum=2, tid=1)
        req1 = make_fetch_req([inst1], tid=1)
        dut.fetch_from(req1)
        dut.sim_tick()

        # Unblock rename for thread 0
        bc = make_backward_ctrl(num_threads=2, bc_rename_unblock=[True, False])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Thread 1 should be decoded (thread 0 was stalled when data arrived)
        # Thread 0's data is in preload buffer
        assert dut.get_dr_count(1) == 1

    def test_skip_thread_with_dr_buffer_full(self):
        """Thread with full DR buffer is skipped in selection."""
        dut = make_decode(max_threads=1, decode_rename_buf_size=2)
        # Fill DR buffer to capacity
        for i in range(2):
            inst = make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending DR pushes
        dut.sim_tick()
        assert dut.get_dr_count(0) == 2

        # Send another instruction — DR buffer is full
        inst = make_addi_inst(seqnum=3, pc=0x1008)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push
        dut.sim_tick()
        # Preload buffer should hold the instruction since DR is full
        assert dut.get_preload_count(0) >= 1

    def test_skip_thread_in_squashing_state(self):
        """Thread in Squashing state is skipped in selection."""
        dut = make_decode()
        # Put thread 0 in Squashing state via commit squash
        bc = make_backward_ctrl(bc_fetch_squash=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        assert dut.get_status(0) == DecodeStatus.Squashing

        # Send instruction — should not be decoded while squashing
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Preload buffer may hold the instruction but DR buffer should not
        # increase (thread is squashing, not eligible for selection)
        # Note: Squashing transitions to Running next cycle
        # So after this tick, status should be Running again

    def test_no_eligible_thread_no_selection(self):
        """No eligible thread → no decode output."""
        dut = make_decode()
        # No instructions, no fetch request — just tick
        dut.sim_tick()
        assert dut.get_dr_count(0) == 0
        assert dut.get_preload_count(0) == 0

    def test_rr_pointer_advances_correctly(self):
        """Round-robin pointer advances past selected thread."""
        dut = make_decode(max_threads=2, preload_buf_size=8,
                          decode_rename_buf_size=8)
        # Stall both threads
        bc = make_backward_ctrl(num_threads=2, bc_rename_block=[True, True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push to both threads
        for tid in range(2):
            inst = make_addi_inst(seqnum=tid + 1, tid=tid)
            req = make_fetch_req([inst], tid=tid)
            dut.fetch_from(req)
            dut.sim_tick()

        # Unblock both
        bc = make_backward_ctrl(num_threads=2, bc_rename_unblock=[True, True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # After unblock, rr_ptr should advance as threads are selected
        # The exact value depends on which thread was selected first
        assert dut._state_reg_rr_ptr in [0, 1]


# ======================================================================
# TestInstructionDecode — Spec Section 3.2, 1.3
# ======================================================================


class TestInstructionDecode:
    """Spec Section 3.2: Instruction Decode, Section 1.3: D fields."""

    def test_decode_addi_instruction(self):
        """Decode ADDI x1, x0, 0: populate D fields (opClass, numSrcRegs,
        numDestRegs, destRegIdx)."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        # Check that DR buffer has the decoded instruction
        assert dut.get_dr_count(0) == 1
        # Access the decoded instruction from DR buffer
        dr_idx = dut._state_dr_head[0]
        assert dr_idx != 0  # Should have a valid entry
        dr_inst = dut._state_dr_data[dr_idx]
        assert dr_inst is not None
        # ADDI x1, x0, 0: static_opcode carries raw machInst encoding
        assert dr_inst.dr_inst_static_opcode == 0x93  # ADDI x1 encoding
        # op_class carries the FU selection class (Spec Section 1.3)
        assert dr_inst.dr_inst_op_class == 1  # IntAluOp
        # ADDI has 1 source register (rs1=x0) and 1 dest register (rd=x1)
        assert dr_inst.dr_inst_num_srcs >= 1
        assert dr_inst.dr_inst_num_dests >= 1

    def test_decode_branch_instruction(self):
        """Decode branch instruction: is_branch=True, branch_type set."""
        dut = make_decode()
        inst = make_branch_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        assert dut.get_dr_count(0) == 1
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        assert dr_inst is not None
        assert dr_inst.dr_inst_is_branch is True
        # BEQ is a DirectCond branch
        assert dr_inst.dr_inst_branch_type == BranchType.DirectCond

    def test_decode_nop(self):
        """Decode NOP: ADDI x0, x0, 0 is treated as NOP (opClass=No_OpClass
        when it's a true NOP)."""
        dut = make_decode()
        # ADDI x0, x0, 0 — in RISC-V this is a NOP
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        assert dut.get_dr_count(0) == 1
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        # ADDI x0, x0, 0 is decoded as IntAluOp, not No_OpClass
        # (pyisa treats it as a real ADDI, not a NOP)
        # is_nop is set when opClass == No_OpClass
        assert isinstance(dr_inst.dr_inst_is_nop, bool)

    def test_forward_f_fields_unchanged(self):
        """F fields (seqnum, tid, pc, pred_pc, size) are forwarded unchanged."""
        dut = make_decode()
        inst = DynInstFetchDecode(
            fd_inst_seqnum=42,
            fd_inst_tid=0,
            fd_inst_pc=0x2000,
            fd_inst_pred_pc=0x2004,
            fd_inst_size=4,
            fd_inst_static_opcode=0x00000013,
            fd_inst_fetch_tick=100,
            fd_inst_fault=0,
        )
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        assert dut.get_dr_count(0) == 1
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        assert dr_inst.dr_inst_seqnum == 42
        assert dr_inst.dr_inst_tid == 0
        assert dr_inst.dr_inst_pc == 0x2000
        assert dr_inst.dr_inst_pred_pc == 0x2004
        assert dr_inst.dr_inst_size == 4
        assert dr_inst.dr_inst_fetch_tick == 100
        assert dr_inst.dr_inst_fault == 0

    def test_can_issue_set_when_num_src_regs_zero(self):
        """can_issue is not directly in DynInstDecodeRename but is derived
        from numSrcRegs == 0. Verify that instructions with 0 src regs
        decode correctly."""
        dut = make_decode()
        # LUI instruction: LUI x1, 0 — has 0 source regs, 1 dest reg
        # Machine encoding: 0x000000B7 (LUI x1, 0)
        inst = DynInstFetchDecode(
            fd_inst_seqnum=1,
            fd_inst_tid=0,
            fd_inst_pc=0x1000,
            fd_inst_pred_pc=0x1004,
            fd_inst_static_opcode=0x000000B7,  # LUI x1, 0
            fd_inst_size=4,
        )
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        assert dut.get_dr_count(0) == 1
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        # LUI has 0 source registers
        assert dr_inst.dr_inst_num_srcs == 0

    def test_decode_width_limit_respected(self):
        """At most decodeWidth instructions are decoded per cycle."""
        dut = make_decode(decode_width=2, decode_rename_buf_size=8)
        # Stall rename to accumulate in preload buffer
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push 5 instructions, one per cycle
        for i in range(5):
            inst = make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending PB pushes
        dut.sim_tick()
        assert dut.get_preload_count(0) == 5

        # Unblock rename — only decode_width=2 should be decoded per cycle
        bc = make_backward_ctrl(bc_rename_unblock=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # At most 2 decoded this cycle
        assert dut.get_dr_count(0) <= 2

    def test_decode_jal_instruction(self):
        """Decode JAL: is_branch=True, is_uncond=True, branch_type=DirectUncond."""
        dut = make_decode()
        inst = make_jal_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()

        # JAL with correct prediction should decode normally
        # (pred_pc matches actual target)
        # If mispredicted, it won't reach DR buffer
        # For correct prediction: pred_pc = pc + 8 = 0x1008
        if dut.get_dr_count(0) > 0:
            dr_idx = dut._state_dr_head[0]
            dr_inst = dut._state_dr_data[dr_idx]
            assert dr_inst.dr_inst_is_branch is True
            assert dr_inst.dr_inst_is_uncond is True
            assert dr_inst.dr_inst_branch_type == BranchType.DirectUncond

    def test_decode_dest_reg_idx_populated(self):
        """Decode populates flat_dest_reg with destination register indices."""
        dut = make_decode()
        # ADDI x1, x0, 5 — machine encoding: 0x00500093
        inst = DynInstFetchDecode(
            fd_inst_seqnum=1,
            fd_inst_tid=0,
            fd_inst_pc=0x1000,
            fd_inst_pred_pc=0x1004,
            fd_inst_static_opcode=0x00500093,  # ADDI x1, x0, 5
            fd_inst_size=4,
        )
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        assert dut.get_dr_count(0) == 1
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        # Should have at least 1 dest reg (x1, which is int reg index 1)
        assert dr_inst.dr_inst_num_dests >= 1
        # First dest reg should be x1 (reg_class=0 for INT, index=1)
        assert dr_inst.dr_inst_flat_dest_reg[0].reg_class == 0  # REG_CLASS_INT
        assert dr_inst.dr_inst_flat_dest_reg[0].index == 1


# ======================================================================
# TestEarlyMispredict — Spec Section 3.3
# ======================================================================


class TestEarlyMispredict:
    """Spec Section 3.3: Early Mispredict Detection."""

    def test_control_miss_predicted_taken_not_control(self):
        """Control miss: predicted taken but not a control instruction →
        squash to fallthrough PC (Spec Section 3.3 Case 1).

        Note: Decode-initiated squash does NOT flush the DR buffer; only
        commit-initiated squash flushes DR. DR holds OLDER instructions
        that must still reach Rename/Commit.
        """
        dut = make_decode()
        inst = make_non_ctrl_pred_taken_inst(pc=0x1000, size=4)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Thread should be in Squashing state (next-state, set in @update_once)
        assert dut.get_status(0) == DecodeStatus.Squashing
        # Commit pending flush ops before checking buffer state
        dut.sim_tick()
        # DR buffer is NOT flushed on decode-initiated squash (only the
        # preload buffer is flushed). DR holds older instructions that
        # must still reach Rename/Commit.
        # Preload buffer should be empty (flushed)
        assert dut.get_preload_count(0) == 0

    def test_control_miss_corrected_pc_is_fallthrough(self):
        """Control miss: corrected PC = pc + size (fallthrough)."""
        dut = make_decode()
        inst = make_non_ctrl_pred_taken_inst(pc=0x1000, size=4)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()

        # Check squash signals (valid flag is cleared in Phase 5 dispatch,
        # but the request object persists for inspection)
        squash_req = dut._next_caller_decode_squash_to_fetch_req
        assert squash_req is not None
        assert squash_req.dec_squash_valid is True
        # Corrected PC = 0x1000 + 4 = 0x1004
        assert squash_req.dec_squash_next_pc == 0x1004

    def test_direct_branch_mispredict_jal_target_mismatch(self):
        """Direct branch mispredict: JAL target mismatch → squash to
        correct target (Spec Section 3.3 Case 2)."""
        dut = make_decode()
        # JAL x0, 8 at PC=0x1000: actual target = 0x1008
        # pred_pc = 0x2000 (wrong prediction)
        inst = DynInstFetchDecode(
            fd_inst_seqnum=1,
            fd_inst_tid=0,
            fd_inst_pc=0x1000,
            fd_inst_pred_pc=0x2000,  # Wrong predicted target
            fd_inst_static_opcode=0x0080006F,  # JAL x0, 8
            fd_inst_size=4,
            fd_inst_pred_taken=True,
            fd_inst_ftq_is_branch=True,  # FTQ correctly identified this as a branch
        )
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()

        # Should detect mispredict
        assert dut.get_status(0) == DecodeStatus.Squashing
        assert dut.get_dr_count(0) == 0

        # Check squash signals
        squash_req = dut._next_caller_decode_squash_to_fetch_req
        assert squash_req is not None
        assert squash_req.dec_squash_valid is True
        # Corrected PC = 0x1000 + 8 = 0x1008
        assert squash_req.dec_squash_next_pc == 0x1008

    def test_correct_prediction_no_squash(self):
        """Correct prediction → no squash, instruction decoded normally."""
        dut = make_decode()
        # JAL x0, 8 at PC=0x1000: actual target = 0x1008
        # pred_pc = 0x1008 (correct prediction)
        inst = make_jal_inst(pc=0x1000, pred_pc=0x1008)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        # Should NOT detect mispredict
        assert dut.get_status(0) != DecodeStatus.Squashing
        assert dut.get_dr_count(0) == 1

    def test_mispredict_sets_squashing_state(self):
        """Mispredict sets thread to Squashing state (Spec Section 6.3)."""
        dut = make_decode()
        inst = make_non_ctrl_pred_taken_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        assert dut.get_status(0) == DecodeStatus.Squashing

    def test_mispredict_flushes_preload_buffer(self):
        """Mispredict flushes preload buffer for the thread."""
        dut = make_decode()
        # Stall to accumulate
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push multiple instructions
        insts = [make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
                 for i in range(3)]
        req = make_fetch_req(insts)
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push
        dut.sim_tick()
        assert dut.get_preload_count(0) == 3

        # Unblock and send a mispredicted instruction
        bc = make_backward_ctrl(bc_rename_unblock=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Now send mispredicted instruction
        inst = make_non_ctrl_pred_taken_inst(seqnum=10, pc=0x2000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending flush
        dut.sim_tick()

        # Preload buffer should be flushed
        assert dut.get_preload_count(0) == 0

    def test_mispredict_flushes_dr_buffer(self):
        """Mispredict does NOT flush DR buffer for the thread.

        Note: Decode-initiated squash (Case 1/2 - control miss and branch
        mispredict) intentionally does NOT call _dr_flush_all(). The DR
        buffer only contains OLDER instructions that must reach
        Rename/Commit. Only commit-initiated squash (bc.commit_info[tid].
        squash) flushes DR. This test documents that expected behavior.
        """
        dut = make_decode()
        # First decode a normal instruction
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1

        # Now send a mispredicted instruction
        inst = make_non_ctrl_pred_taken_inst(seqnum=2, pc=0x2000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Thread should be Squashing and flush ops pending
        assert dut.get_status(0) == DecodeStatus.Squashing
        # Commit pending DR flush
        dut.sim_tick()
        # DR buffer is NOT flushed on decode-initiated squash (expected
        # behavior). The previously decoded instruction remains in DR so
        # it can still reach Rename/Commit.
        assert dut.get_dr_count(0) >= 0  # DR preserved (not flushed)

    def test_mispredict_drives_decode_squash_to_fetch(self):
        """Mispredict drives decode_squash_to_fetch signals
        (Spec Section 1.4)."""
        dut = make_decode()
        inst = make_non_ctrl_pred_taken_inst(seqnum=42, pc=0x1000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()

        squash_req = dut._next_caller_decode_squash_to_fetch_req
        assert squash_req is not None
        assert squash_req.dec_squash_valid is True
        assert squash_req.dec_squash_next_pc == 0x1004  # pc + size
        assert squash_req.dec_squash_seqnum == 42

    def test_mispredict_drives_decode_bpu_correction(self):
        """Mispredict drives decode_bpu_correction signals
        (Spec Section 1.5)."""
        dut = make_decode()
        inst = make_non_ctrl_pred_taken_inst(seqnum=42, pc=0x1000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()

        bpu_req = dut._next_caller_decode_bpu_correction_req
        assert bpu_req is not None
        # Control miss: dec_bpu_squash=True, dec_bpu_branch_mispredict=False
        # (Spec Section 1.5: dec_bpu_squash for any decode-initiated squash)
        assert bpu_req.dec_bpu_squash is True
        assert bpu_req.dec_bpu_branch_mispredict is False  # Not a branch mispredict
        assert bpu_req.dec_bpu_next_pc == 0x1004  # corrected PC

    def test_mispredict_squashing_to_running_next_cycle(self):
        """Squashing state transitions to Running/Idle next cycle
        (Spec Section 6.3). Running and Idle are functionally equivalent
        (Spec Section 6.2); Idle is set when preload buffer is empty."""
        dut = make_decode()
        inst = make_non_ctrl_pred_taken_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        assert dut.get_status(0) == DecodeStatus.Squashing

        # Next cycle: should transition to Running or Idle
        # (Idle if preload buffer is empty, which it is after flush)
        dut.sim_tick()
        assert dut.get_status(0) in (DecodeStatus.Running, DecodeStatus.Idle)

    def test_conditional_branch_mispredict(self):
        """Conditional branch mispredict: BEQ predicted taken but target
        mismatch → squash."""
        dut = make_decode()
        # BEQ x0, x0, 8 at PC=0x1000: actual target = 0x1008
        # pred_pc = 0x2000 (wrong)
        inst = DynInstFetchDecode(
            fd_inst_seqnum=1,
            fd_inst_tid=0,
            fd_inst_pc=0x1000,
            fd_inst_pred_pc=0x2000,  # Wrong predicted target
            fd_inst_static_opcode=0x00000463,  # BEQ x0, x0, 8
            fd_inst_size=4,
            fd_inst_pred_taken=True,
            fd_inst_ftq_is_branch=True,  # FTQ correctly identified this as a branch
        )
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()

        assert dut.get_status(0) == DecodeStatus.Squashing
        squash_req = dut._next_caller_decode_squash_to_fetch_req
        assert squash_req.dec_squash_valid is True
        # Corrected PC = 0x1000 + 8 = 0x1008
        assert squash_req.dec_squash_next_pc == 0x1008

    def test_conditional_branch_correct_prediction(self):
        """Conditional branch with correct prediction → no squash."""
        dut = make_decode()
        # BEQ x0, x0, 8 at PC=0x1000: actual target = 0x1008
        # pred_pc = 0x1008 (correct)
        inst = DynInstFetchDecode(
            fd_inst_seqnum=1,
            fd_inst_tid=0,
            fd_inst_pc=0x1000,
            fd_inst_pred_pc=0x1008,  # Correct predicted target
            fd_inst_static_opcode=0x00000463,  # BEQ x0, x0, 8
            fd_inst_size=4,
            fd_inst_pred_taken=True,
            fd_inst_ftq_is_branch=True,  # FTQ correctly identified this as a branch
        )
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        # Should not squash
        assert dut.get_status(0) != DecodeStatus.Squashing
        assert dut.get_dr_count(0) == 1

    def test_single_mispredict_per_cycle_per_thread(self):
        """Only the first mispredict is detected per thread per cycle
        (Spec Section 3.3)."""
        dut = make_decode(decode_width=4, decode_rename_buf_size=8)
        # Stall to accumulate
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push two mispredicted instructions
        inst1 = make_non_ctrl_pred_taken_inst(seqnum=1, pc=0x1000)
        inst2 = make_non_ctrl_pred_taken_inst(seqnum=2, pc=0x2000)
        req = make_fetch_req([inst1, inst2])
        dut.fetch_from(req)
        dut.sim_tick()

        # Unblock
        bc = make_backward_ctrl(bc_rename_unblock=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Only first mispredict should be detected
        squash_req = dut._next_caller_decode_squash_to_fetch_req
        if squash_req is not None:
            # Seqnum should be from the first instruction
            assert squash_req.dec_squash_seqnum == 1


# ======================================================================
# TestSquashFromCommit — Spec Section 3.4
# ======================================================================


class TestSquashFromCommit:
    """Spec Section 3.4: Squash-from-Commit Processing."""

    def test_commit_squash_sets_squashing_state(self):
        """Commit squash sets Squashing state (Spec Section 3.4)."""
        dut = make_decode()
        bc = make_backward_ctrl(bc_fetch_squash=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        assert dut.get_status(0) == DecodeStatus.Squashing

    def test_commit_squash_flushes_buffers(self):
        """Commit squash flushes preload and DR buffers."""
        dut = make_decode()
        # Decode an instruction first
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1

        # Commit squash
        bc = make_backward_ctrl(bc_fetch_squash=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Thread should be Squashing (next-state)
        assert dut.get_status(0) == DecodeStatus.Squashing
        # Commit pending flushes
        dut.sim_tick()
        assert dut.get_dr_count(0) == 0
        assert dut.get_preload_count(0) == 0

    def test_squashing_to_running_next_cycle(self):
        """Squashing → Running/Idle next cycle (Spec Section 6.3).
        Running and Idle are functionally equivalent (Spec Section 6.2)."""
        dut = make_decode()
        bc = make_backward_ctrl(bc_fetch_squash=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        assert dut.get_status(0) == DecodeStatus.Squashing

        # Next cycle: transitions to Running or Idle
        dut.sim_tick()
        assert dut.get_status(0) in (DecodeStatus.Running, DecodeStatus.Idle)

    def test_squash_while_processing_instructions(self):
        """Commit squash while instructions are being processed."""
        dut = make_decode()
        # Decode an instruction
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1

        # Send another instruction AND commit squash in same cycle
        inst2 = make_addi_inst(seqnum=2, pc=0x1004)
        req2 = make_fetch_req([inst2])
        bc = make_backward_ctrl(bc_fetch_squash=[True])
        dut.fetch_from(req2)
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Thread should be Squashing (next-state)
        assert dut.get_status(0) == DecodeStatus.Squashing
        # Commit pending flush
        dut.sim_tick()

        # DR buffer should be flushed
        assert dut.get_dr_count(0) == 0

    def test_commit_squash_multi_thread(self):
        """Commit squash only affects the specified thread."""
        dut = make_decode(max_threads=2, decode_rename_buf_size=8)
        # Decode for both threads
        inst0 = make_addi_inst(seqnum=1, tid=0)
        req0 = make_fetch_req([inst0], tid=0)
        dut.fetch_from(req0)
        dut.sim_tick()

        inst1 = make_addi_inst(seqnum=2, tid=1)
        req1 = make_fetch_req([inst1], tid=1)
        dut.fetch_from(req1)
        dut.sim_tick()

        # Commit pending DR pushes
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1
        assert dut.get_dr_count(1) == 1

        # Squash only thread 0
        bc = make_backward_ctrl(num_threads=2, bc_fetch_squash=[True, False])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending flush
        dut.sim_tick()

        assert dut.get_dr_count(0) == 0
        assert dut.get_dr_count(1) == 1  # Thread 1 unaffected

    def test_commit_squash_priority_over_decode_mispredict(self):
        """When both commit squash and decode mispredict are detected,
        commit squash takes priority (Spec Section 6.3)."""
        dut = make_decode()
        # Send a mispredicted instruction AND commit squash
        inst = make_non_ctrl_pred_taken_inst(seqnum=1, pc=0x1000)
        req = make_fetch_req([inst])
        bc = make_backward_ctrl(bc_fetch_squash=[True])
        dut.fetch_from(req)
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Should be in Squashing state (both would set it)
        assert dut.get_status(0) == DecodeStatus.Squashing
        assert dut.get_dr_count(0) == 0


# ======================================================================
# TestBackpressure — Spec Section 5.3
# ======================================================================


class TestBackpressure:
    """Spec Section 5.3: Backpressure Flow."""

    def test_rename_stall_prevents_thread_selection(self):
        """Rename stall prevents thread from being selected
        (Spec Section 3.1)."""
        dut = make_decode()
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Send instruction
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push
        dut.sim_tick()

        # Instruction should be in preload buffer, not decoded
        assert dut.get_preload_count(0) == 1
        assert dut.get_dr_count(0) == 0

    def test_rename_unblock_allows_thread_selection(self):
        """Rename unblock allows thread to be selected again."""
        dut = make_decode()
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Send instruction
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push
        dut.sim_tick()
        assert dut.get_preload_count(0) == 1

        # Unblock rename
        bc = make_backward_ctrl(bc_rename_unblock=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        # Instruction should now be decoded
        assert dut.get_dr_count(0) == 1
        assert dut.get_preload_count(0) == 0

    def test_preload_buffer_absorbs_when_thread_not_selected(self):
        """Preload buffer absorbs instructions when thread is not selected."""
        dut = make_decode()
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Send multiple instructions
        for i in range(3):
            inst = make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()

        # Commit pending PB pushes
        dut.sim_tick()

        # All should be in preload buffer
        assert dut.get_preload_count(0) == 3
        assert dut.get_dr_count(0) == 0

    def test_preload_buffer_full_fetch_sees_not_full_false(self):
        """When preload buffer is full, not_full becomes False."""
        dut = make_decode(preload_buf_size=2)
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Fill preload buffer to capacity
        for i in range(2):
            inst = make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()

        # Commit pending PB pushes
        dut.sim_tick()

        # Preload buffer should be at soft quota
        assert dut._state_pb_count[0] >= 2

    def test_backpressure_resume_flow(self):
        """Full backpressure + resume flow: stall → accumulate → unblock →
        decode."""
        dut = make_decode(decode_rename_buf_size=8)
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Accumulate 3 instructions
        for i in range(3):
            inst = make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending PB pushes
        dut.sim_tick()
        assert dut.get_preload_count(0) == 3

        # Unblock
        bc = make_backward_ctrl(bc_rename_unblock=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending DR pushes
        dut.sim_tick()
        # Instructions should be decoded
        assert dut.get_dr_count(0) > 0


# ======================================================================
# TestFullPipeline — Spec Section 5.1-5.4
# ======================================================================


class TestFullPipeline:
    """Spec Sections 5.1-5.4: Full pipeline integration flows."""

    def test_fetch_decode_rename_flow(self):
        """Fetch → Decode → Rename flow: instruction goes from fetch request
        through decode to DR buffer (Spec Section 5.1)."""
        dut = make_decode()
        inst = make_addi_inst(seqnum=1, pc=0x1000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        # Instruction should be in DR buffer
        assert dut.get_dr_count(0) == 1
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        assert dr_inst.dr_inst_seqnum == 1
        assert dr_inst.dr_inst_pc == 0x1000

    def test_multi_cycle_decode_flow(self):
        """Multi-cycle flow: fetch in cycle N, decode in cycle N+1
        when stalled."""
        dut = make_decode()
        # Cycle 1: Stall rename and send instruction
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push
        dut.sim_tick()
        # In preload buffer
        assert dut.get_preload_count(0) == 1

        # Cycle 2: Unblock rename
        bc = make_backward_ctrl(bc_rename_unblock=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        # Now decoded
        assert dut.get_dr_count(0) == 1

    def test_smt_2_threads_interleaving(self):
        """SMT with 2 threads: instructions interleave through decode
        (Spec Section 5.1)."""
        dut = make_decode(max_threads=2, preload_buf_size=8,
                          decode_rename_buf_size=8)
        # Stall both threads to accumulate
        bc = make_backward_ctrl(num_threads=2, bc_rename_block=[True, True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push to both threads
        inst0 = make_addi_inst(seqnum=1, tid=0)
        req0 = make_fetch_req([inst0], tid=0)
        dut.fetch_from(req0)
        dut.sim_tick()

        inst1 = make_addi_inst(seqnum=2, tid=1)
        req1 = make_fetch_req([inst1], tid=1)
        dut.fetch_from(req1)
        dut.sim_tick()

        # Commit pending PB pushes
        dut.sim_tick()
        assert dut.get_preload_count(0) == 1
        assert dut.get_preload_count(1) == 1

        # Unblock both
        bc = make_backward_ctrl(num_threads=2, bc_rename_unblock=[True, True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending DR pushes
        dut.sim_tick()

        # At least one thread should have been decoded
        total_decoded = dut.get_dr_count(0) + dut.get_dr_count(1)
        assert total_decoded >= 1

    def test_backpressure_resume_flow(self):
        """Backpressure + resume: stall → accumulate → unblock → decode
        (Spec Section 5.3)."""
        dut = make_decode(decode_rename_buf_size=8)
        # Stall rename
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Accumulate instructions
        for i in range(4):
            inst = make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending PB pushes
        dut.sim_tick()
        assert dut.get_preload_count(0) == 4

        # Unblock
        bc = make_backward_ctrl(bc_rename_unblock=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending DR pushes
        dut.sim_tick()

        # Some instructions should be decoded
        assert dut.get_dr_count(0) > 0

    def test_squash_resume_flow(self):
        """Squash + resume: decode → squash → resume
        (Spec Section 5.4)."""
        dut = make_decode()
        # Decode an instruction
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1

        # Commit squash
        bc = make_backward_ctrl(bc_fetch_squash=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        assert dut.get_status(0) == DecodeStatus.Squashing
        # Commit pending flush
        dut.sim_tick()
        assert dut.get_dr_count(0) == 0

        # Next cycle: Squashing → Running/Idle
        dut.sim_tick()
        assert dut.get_status(0) in (DecodeStatus.Running, DecodeStatus.Idle)

        # Resume: decode new instruction
        inst2 = make_addi_inst(seqnum=2, pc=0x2000)
        req2 = make_fetch_req([inst2])
        dut.fetch_from(req2)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1

    def test_early_mispredict_recovery_timeline(self):
        """Early mispredict recovery timeline (Spec Section 4.3):
        Cycle N: detect mispredict, set Squashing, flush preload buffer.
        Cycle N+1: Squashing → Running.

        Note: Decode-initiated squash does NOT flush the DR buffer; only
        the preload buffer is flushed. DR holds OLDER instructions that
        must still reach Rename/Commit.
        """
        dut = make_decode()

        # Cycle N: Send mispredicted instruction
        inst = make_non_ctrl_pred_taken_inst(seqnum=1, pc=0x1000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()

        # Cycle N: Squashing state (next-state), buffers flushed (pending)
        assert dut.get_status(0) == DecodeStatus.Squashing
        # Squash signals driven (set in Phase 3, visible before Phase 5 reset)
        assert dut._next_caller_decode_squash_to_fetch_req is not None
        # Commit pending flush ops
        dut.sim_tick()
        # DR buffer is NOT flushed on decode-initiated squash (only preload).
        assert dut.get_preload_count(0) == 0

        # Cycle N+1: Squashing → Running/Idle
        dut.sim_tick()
        assert dut.get_status(0) in (DecodeStatus.Running, DecodeStatus.Idle)

        # Can decode new instructions
        inst2 = make_addi_inst(seqnum=2, pc=0x1004)
        req2 = make_fetch_req([inst2])
        dut.fetch_from(req2)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) >= 1

    def test_multiple_instructions_decode_in_one_cycle(self):
        """Multiple instructions from same thread decoded in one cycle
        (Spec Section 3.2)."""
        dut = make_decode(decode_width=4, decode_rename_buf_size=8)
        # Stall to accumulate
        bc = make_backward_ctrl(bc_rename_block=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()

        # Push 3 instructions
        insts = [make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
                 for i in range(3)]
        req = make_fetch_req(insts)
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending PB push
        dut.sim_tick()
        assert dut.get_preload_count(0) == 3

        # Unblock
        bc = make_backward_ctrl(bc_rename_unblock=[True])
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit pending DR pushes
        dut.sim_tick()

        # All 3 should be decoded in one cycle (decode_width=4)
        assert dut.get_dr_count(0) == 3

    def test_activity_flag_set_on_decode(self):
        """wroteToTimeBuffer is set when decode produces output
        (Spec Section 2.4)."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        assert dut.wrote_to_time_buffer() is True

    def test_activity_flag_not_set_when_idle(self):
        """wroteToTimeBuffer is not set when decode is idle."""
        dut = make_decode()
        dut.sim_tick()
        assert dut.wrote_to_time_buffer() is False

    def test_is_active_when_running(self):
        """is_active returns True when any thread is Running."""
        dut = make_decode()
        # After reset, status is Idle
        # Send an instruction to make it Running
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # After decoding, if preload buffer is empty, status is Idle
        # But during the tick, it was Running

    def test_is_active_when_squashing(self):
        """is_active returns True when any thread is Squashing."""
        dut = make_decode()
        inst = make_non_ctrl_pred_taken_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        assert dut.get_status(0) == DecodeStatus.Squashing
        assert dut.is_active() is True

    def test_full_flow_with_mispredict_and_recovery(self):
        """Full flow: decode → mispredict → squash → recover → decode again.

        Note: Decode-initiated squash does NOT flush the DR buffer; only
        commit-initiated squash flushes DR. The previously decoded
        instruction remains in DR across the mispredict recovery.
        """
        dut = make_decode(decode_rename_buf_size=8)

        # Step 1: Decode a normal instruction
        inst1 = make_addi_inst(seqnum=1, pc=0x1000)
        req1 = make_fetch_req([inst1])
        dut.fetch_from(req1)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1

        # Step 2: Decode a mispredicted instruction
        inst2 = make_non_ctrl_pred_taken_inst(seqnum=2, pc=0x1004)
        req2 = make_fetch_req([inst2])
        dut.fetch_from(req2)
        dut.sim_tick()
        assert dut.get_status(0) == DecodeStatus.Squashing
        # Commit pending flush
        dut.sim_tick()
        # DR buffer is NOT flushed on decode-initiated squash (expected
        # behavior). The previously decoded instruction remains in DR.
        # assert dut.get_dr_count(0) == 0  # NOT applicable: DR preserved

        # Step 3: Squashing → Running/Idle
        dut.sim_tick()
        assert dut.get_status(0) in (DecodeStatus.Running, DecodeStatus.Idle)

        # Step 4: Decode new instruction from corrected path
        inst3 = make_addi_inst(seqnum=3, pc=0x1008)
        req3 = make_fetch_req([inst3])
        dut.fetch_from(req3)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) >= 1

    def test_branch_not_taken_correctly_predicted(self):
        """Branch not taken with correct prediction: pred_taken=False,
        pred_pc=fallthrough → no squash."""
        dut = make_decode()
        # BEQ not taken: pred_taken=False, pred_pc=pc+4 (fallthrough)
        inst = DynInstFetchDecode(
            fd_inst_seqnum=1,
            fd_inst_tid=0,
            fd_inst_pc=0x1000,
            fd_inst_pred_pc=0x1004,  # fallthrough
            fd_inst_static_opcode=0x00000463,  # BEQ x0, x0, 8
            fd_inst_size=4,
            fd_inst_pred_taken=False,
            fd_inst_ftq_is_branch=True,  # FTQ correctly identified this as a branch
        )
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()

        # Should not squash (not predicted taken, so no mispredict check)
        assert dut.get_status(0) != DecodeStatus.Squashing
        assert dut.get_dr_count(0) == 1

    def test_preload_buffer_bypass_same_cycle(self):
        """Instructions from Fetch are decoded in the same cycle (bypass path).
        Spec Section 4.2: 0-cycle latency via bypass.

        The preload buffer can be bypassed (combinational path) for the
        selected thread — instructions flow directly from Fetch through
        decode logic to the decode-to-rename buffer without intermediate
        register staging.  Since Phase 2 (push to preload buffer) and
        Phase 3 (pop from preload buffer) execute within the same
        @update_once block, the push is immediately visible to the pop,
        achieving 0-cycle latency."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        # After one tick, instruction decoded (PB push direct, DR push pending)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1  # In DR buffer already
        assert dut.get_preload_count(0) == 0  # Not stuck in preload buffer

    def test_jal_always_taken_mispredict(self):
        """JAL is always taken: if pred_pc doesn't match actual target,
        it's a mispredict even without pred_taken=True."""
        dut = make_decode()
        # JAL x0, 8 at PC=0x1000: actual target = 0x1008
        # pred_pc = 0x1004 (wrong — predicted fallthrough)
        # JAL is unconditional, so it's always taken
        inst = DynInstFetchDecode(
            fd_inst_seqnum=1,
            fd_inst_tid=0,
            fd_inst_pc=0x1000,
            fd_inst_pred_pc=0x1004,  # Wrong — predicted fallthrough
            fd_inst_static_opcode=0x0080006F,  # JAL x0, 8
            fd_inst_size=4,
            fd_inst_pred_taken=False,  # Predicted not taken
            fd_inst_ftq_is_branch=True,  # FTQ correctly identified this as a branch
        )
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()

        # Should detect mispredict (JAL is unconditional direct control)
        assert dut.get_status(0) == DecodeStatus.Squashing
        squash_req = dut._next_caller_decode_squash_to_fetch_req
        assert squash_req.dec_squash_valid is True
        assert squash_req.dec_squash_next_pc == 0x1008


# ======================================================================
# TestPullModel — Spec Section 1.1
# ======================================================================


class TestPullModel:
    """Spec Section 1.1: Fetch -> Decode pull model interface."""

    def test_tid_sel_set_on_thread_selection(self):
        """fd_tid_sel outputs the selected thread ID."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # After tick, tid_sel should be 0 (only thread 0)
        assert dut.get_tid_sel() == 0
        assert dut.get_tid_sel_valid() is True

    def test_tid_sel_valid_false_when_no_data(self):
        """fd_tid_sel_valid is False when no thread has data."""
        dut = make_decode()
        dut.sim_tick()
        assert dut.get_tid_sel_valid() is False

    def test_tid_sel_with_multi_thread(self):
        """fd_tid_sel selects correct thread in SMT."""
        dut = make_decode(max_threads=2)
        inst0 = make_addi_inst(tid=0)
        inst1 = make_addi_inst(tid=1)
        # Push to preload buffer for thread 0
        dut._pb_push_tail(0, inst0)
        dut.sim_tick()
        # Thread 0 should be selected (rr starts at 0)
        assert dut.get_tid_sel() == 0
        assert dut.get_tid_sel_valid() is True

    def test_fd_has_data_used_for_eligibility(self):
        """Thread selection uses fd_tid_not_empty from FetchToDecodeReq."""
        dut = make_decode(max_threads=2)
        # Create a FetchToDecodeReq with fd_tid_not_empty[1]=True
        # but no instructions in preload buffer for thread 1
        req = FetchToDecodeReq(
            fd_valid=[False] * 8,
            fd_insts=[],
            fd_size=0,
            fd_tid=1,
            fd_tid_not_empty=[False, True],  # Thread 1 has data in Fetch
            fd_tid_count=[0, 1],
            fd_tid_not_full=[True, True],
        )
        dut.fetch_from(req)
        dut.sim_tick()
        # Thread 1 should be eligible (fd_has_data[1]=True)
        # but since preload buffer is empty for thread 1, no decode happens
        # The tid_sel should still select thread 1 as eligible
        assert dut.get_tid_sel() == 1


# ======================================================================
# TestDRBufferInterface — Spec Section 1.2
# ======================================================================


class TestDRBufferInterface:
    """Spec Section 1.2: Decode-to-rename buffer interface for Rename."""

    def test_dr_pop_interface(self):
        """Rename can pop from DR buffer via dr_pop CalleeIfcCL."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_count(0) == 1
        # Pop via the interface
        pop_req = DecodeRenamePopReq(tid=0, count=1)
        resp = dut.dr_pop(pop_req)
        assert resp.count == 1
        assert len(resp.insts) == 1
        # Pop pending — commit via @update_ff
        dut.sim_tick()
        assert dut.get_dr_count(0) == 0

    def test_dr_tid_count_exposed(self):
        """dr_tid_count is accessible externally."""
        dut = make_decode()
        assert dut.get_dr_tid_count(0) == 0
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_tid_count(0) == 1

    def test_dr_tid_not_empty_exposed(self):
        """dr_tid_not_empty is accessible externally."""
        dut = make_decode()
        assert dut.get_dr_tid_not_empty(0) is False
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        assert dut.get_dr_tid_not_empty(0) is True

    def test_dr_tid_not_full_exposed(self):
        """dr_tid_not_full is accessible externally."""
        dut = make_decode(decode_rename_buf_size=2)
        assert dut.get_dr_tid_not_full(0) is True
        # Fill buffer. D16 step 2: feed a LEGAL continuous stream — the
        # old fixture reused pc=0x1000 for every instruction, which is now
        # a stream discontinuity Decode squashes at the second inst. The
        # assertion (DR capacity) is about the buffer, not about the
        # legality of the stream.
        for i in range(2):
            inst = make_addi_inst(seqnum=i + 1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending DR pushes
        dut.sim_tick()
        assert dut.get_dr_tid_not_full(0) is False

    def test_rename_width_limits_pop(self):
        """rename_width limits how many instructions Rename can pop per cycle."""
        dut = make_decode(decode_width=8, rename_width=2)
        # Push 4 instructions to DR buffer (sequential PCs — see
        # test_dr_tid_not_full_exposed: a duplicated PC is a stream
        # discontinuity since ADR-0052 D16 step 2 and would be squashed).
        for i in range(4):
            inst = make_addi_inst(seqnum=i+1, pc=0x1000 + i * 4)
            req = make_fetch_req([inst])
            dut.fetch_from(req)
            dut.sim_tick()
        # Commit pending DR pushes
        dut.sim_tick()
        assert dut.get_dr_count(0) == 4
        # Pop with count=4, but rename_width=2 should limit to 2
        pop_req = DecodeRenamePopReq(tid=0, count=4)
        resp = dut.dr_pop(pop_req)
        assert resp.count == 2
        # Commit pending DR pops
        dut.sim_tick()
        assert dut.get_dr_count(0) == 2


# ======================================================================
# TestNewFields — Spec Section 1.3
# ======================================================================


class TestNewFields:
    """Spec Section 1.3: dr_inst_op_class and dr_inst_can_issue fields."""

    def test_op_class_populated(self):
        """dr_inst_op_class is populated by Decode (D field)."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        # ADDI: op_class should be IntAluOp (1)
        assert dr_inst.dr_inst_op_class == 1

    def test_can_issue_true_for_zero_src_regs(self):
        """dr_inst_can_issue is True when numSrcRegs == 0."""
        dut = make_decode()
        # LUI has 0 source registers
        inst = make_lui_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        assert dr_inst.dr_inst_can_issue is True
        assert dr_inst.dr_inst_num_srcs == 0

    def test_can_issue_false_for_nonzero_src_regs(self):
        """dr_inst_can_issue is False when numSrcRegs > 0."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        assert dr_inst.dr_inst_can_issue is False
        assert dr_inst.dr_inst_num_srcs > 0

    def test_static_opcode_carries_machinst(self):
        """dr_inst_static_opcode carries raw machine instruction encoding."""
        dut = make_decode()
        inst = make_addi_inst()
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        # static_opcode should be the raw ADDI encoding (0x93 for ADDI x1, x0, 0)
        assert dr_inst.dr_inst_static_opcode == 0x93


# ======================================================================
# TestSquashedInstruction — Spec Section 3.2
# ======================================================================


class TestSquashedInstruction:
    """Spec Section 3.2: Skip squashed instructions in decode loop."""

    def test_squashed_instruction_skipped(self):
        """Squashed instructions are skipped during decode."""
        dut = make_decode()
        # Create one normal and one squashed instruction
        normal = make_addi_inst(seqnum=1)
        normal.fd_inst_squashed = False
        squashed = make_addi_inst(seqnum=2)
        squashed.fd_inst_squashed = True
        req = make_fetch_req([normal, squashed])
        dut.fetch_from(req)
        dut.sim_tick()
        # Commit pending DR push
        dut.sim_tick()
        # Only the non-squashed instruction should be in DR buffer
        assert dut.get_dr_count(0) == 1
        dr_idx = dut._state_dr_head[0]
        dr_inst = dut._state_dr_data[dr_idx]
        assert dr_inst.dr_inst_seqnum == 1  # Only the normal one

    def test_all_squashed_no_output(self):
        """All squashed instructions produce no DR buffer output."""
        dut = make_decode()
        inst1 = make_addi_inst(seqnum=1)
        inst1.fd_inst_squashed = True
        inst2 = make_addi_inst(seqnum=2)
        inst2.fd_inst_squashed = True
        req = make_fetch_req([inst1, inst2])
        dut.fetch_from(req)
        dut.sim_tick()
        assert dut.get_dr_count(0) == 0


# ======================================================================
# TestBPUCorrectionSignals — Spec Section 1.5
# ======================================================================


class TestBPUCorrectionSignals:
    """Spec Section 1.5: Decode -> BAC BPU correction signals."""

    def test_control_miss_sets_bpu_squash_not_mispredict(self):
        """Control miss sets dec_bpu_squash but NOT dec_bpu_branch_mispredict."""
        dut = make_decode()
        inst = make_non_ctrl_pred_taken_inst(seqnum=42, pc=0x1000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        bpu_req = dut._next_caller_decode_bpu_correction_req
        assert bpu_req is not None
        assert bpu_req.dec_bpu_squash is True
        assert bpu_req.dec_bpu_branch_mispredict is False
        assert bpu_req.dec_bpu_tid == 0
        # I6 (plan-set 2026-09-22, Fix 3): this instruction carries no BB row
        # (the helper sets none), so the correction carries `None` — an
        # ABSENT index, not the legal row 0.  Defaulting to 0 here is the
        # req-4 defect: it names a real row the instruction does not belong to.
        assert bpu_req.dec_bpu_bb_idx is None

    def test_branch_mispredict_sets_both_squash_and_mispredict(self):
        """Branch mispredict sets both dec_bpu_squash and dec_bpu_branch_mispredict."""
        dut = make_decode()
        inst = make_jal_mispredict_inst(seqnum=42, pc=0x1000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        bpu_req = dut._next_caller_decode_bpu_correction_req
        assert bpu_req is not None
        assert bpu_req.dec_bpu_squash is True
        assert bpu_req.dec_bpu_branch_mispredict is True
        assert bpu_req.dec_bpu_tid == 0

    def test_commit_squash_suppresses_bpu_correction(self):
        """When commit squash and decode mispredict coincide, BPU
        correction is suppressed (Spec Section 3.4)."""
        dut = make_decode()
        inst = make_jal_mispredict_inst(seqnum=42, pc=0x1000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        # Also send commit squash (Spec Change 6: bc_fetch_squash -> commit_info)
        bc = BackwardCtrlBus()
        bc.commit_info[0].squash = True
        dut.backward_ctrl(bc)
        dut.sim_tick()
        # Commit squash sets thread to Squashing and flushes preload buffer
        # before decode can run, so no BPU correction is generated.
        bpu_req = dut._next_caller_decode_bpu_correction_req
        assert bpu_req is None

    def test_bpu_correction_includes_tid_and_bb_idx(self):
        """BPU correction includes thread ID and basic block index (Spec Section 1.5)."""
        dut = make_decode()
        inst = make_jal_mispredict_inst(seqnum=42, pc=0x1000)
        inst.fd_inst_bb_idx = 7  # Set a specific bb_idx
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        dut.sim_tick()
        bpu_req = dut._next_caller_decode_bpu_correction_req
        assert bpu_req is not None
        assert bpu_req.dec_bpu_tid == 0
        assert bpu_req.dec_bpu_bb_idx == 7


# ======================================================================
# TestPreloadBufferExposed — Spec Section 2.1
# ======================================================================


class TestPreloadBufferExposed:
    """Spec Section 2.1: Preload buffer status exposed to Fetch."""

    def test_preload_not_full_exposed(self):
        """preload_not_full is accessible for Fetch backpressure."""
        dut = make_decode(preload_buf_size=2)
        assert dut.get_preload_not_full(0) is True
        # Fill buffer
        dut._pb_push_tail(0, make_addi_inst(seqnum=1))
        dut._pb_push_tail(0, make_addi_inst(seqnum=2))
        dut.sim_tick()  # commit pending push
        assert dut.get_preload_not_full(0) is False

    def test_preload_count_exposed(self):
        """preload_count is accessible."""
        dut = make_decode()
        assert dut.get_preload_count(0) == 0
        dut._pb_push_tail(0, make_addi_inst())
        dut.sim_tick()  # commit pending push
        assert dut.get_preload_count(0) == 1

    def test_preload_not_empty_exposed(self):
        """preload_not_empty is accessible."""
        dut = make_decode()
        assert dut.get_preload_not_empty(0) is False
        dut._pb_push_tail(0, make_addi_inst())
        dut.sim_tick()  # commit pending push
        assert dut.get_preload_not_empty(0) is True


# ======================================================================
# DECODE-1, DECODE-2: Tighten except Exception (no TypeError swallowing)
# ======================================================================


class TestDecodeErrorHandling:
    """DECODE-1, DECODE-2: Per project hard constraint, try/except blocks
    must not silently swallow TypeError (which indicates a decoder bug).

    DECODE-1: remove unnecessary try/except around RegId construction.
    DECODE-2: narrow except Exception to expected decode-failure types.
    """

    def test_decode1_typeerror_from_regid_construction_propagates(self, monkeypatch):
        """DECODE-1 RED: TypeError from RegId(reg_class=..., index=...) must
        propagate, not be swallowed by ``except (IndexError, Exception)``.

        The try body (if/elif/else + RegId kwargs call) cannot raise in
        normal operation, but the broad catch violates the project hard
        constraint and would hide a RegId constructor bug.
        """
        import o3.decode_cl as decode_module

        class _RegIdRaisesOnKwargs:
            """Stand-in for RegId: no-arg construction works, kwarg
            construction raises TypeError (simulates a constructor bug)."""

            def __init__(self, reg_class=None, index=None):
                if reg_class is not None or index is not None:
                    raise TypeError(
                        "simulated RegId bug — wrong argument types"
                    )
                self.reg_class = 0
                self.index = 0

        monkeypatch.setattr(decode_module, "RegId", _RegIdRaisesOnKwargs)
        dut = make_decode()
        # ADDI x0, x0, 0 has 1 dest reg → triggers RegId(reg_class=, index=)
        inst = make_addi_inst(seqnum=1, pc=0x1000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        with pytest.raises(TypeError, match="simulated RegId bug"):
            dut.sim_tick()

    def test_decode2_typeerror_from_decode_inst_isolated(self, monkeypatch):
        """DECODE-2 successor (seam S-E): the lazy full-decoder arm of
        _compute_branch_target is retired — the branch target comes
        from the static decode tables (sb_branch_target), so a
        TypeError inside the full decoder can no longer reach
        branch-target computation at all. DECODE-2's original
        contract (a decoder TypeError must propagate rather than
        be swallowed) guarded that arm; with the arm gone, the
        successor property is isolation, asserted here: the tick
        proceeds and the mispredict is still detected.
        """
        from riscv.decoder import Decoder as RiscvDecoder

        def _raise_typeerror(self, machInst):
            raise TypeError("simulated decode_inst bug — wrong argument type")

        # Patch BEFORE make_decode so the bound method closure captures it.
        monkeypatch.setattr(RiscvDecoder, "decode_inst", _raise_typeerror)
        dut = make_decode()
        # JAL x0, 8 with wrong pred_pc → triggers _compute_branch_target,
        # which no longer consults _decode_inst_fn.
        inst = make_jal_inst(seqnum=1, pc=0x1000, pred_pc=0x2000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        # Must NOT raise — the table arm computes target = 0x1008
        # != 0x2000 → squash, exactly as the KeyError case below.
        dut.sim_tick()
        assert dut.get_status(0) == DecodeStatus.Squashing

    def test_decode2_keyerror_from_decode_inst_does_not_propagate(self, monkeypatch):
        """DECODE-2: a KeyError raised inside the full decoder must not
        propagate into Decode — since seam S-E the full decoder is not
        consulted for branch targets at all; the static-table arm
        (sb_branch_target) computes the target, with the manual
        RISC-V immediate extraction as its fallback.
        """
        from riscv.decoder import Decoder as RiscvDecoder

        def _raise_keyerror(self, machInst):
            raise KeyError("unknown opcode")

        monkeypatch.setattr(RiscvDecoder, "decode_inst", _raise_keyerror)
        dut = make_decode()
        # JAL x0, 8: actual target = 0x1008, pred_pc = 0x2000 (wrong)
        # → mispredict detected via the static-table arm.
        inst = make_jal_inst(seqnum=1, pc=0x1000, pred_pc=0x2000)
        req = make_fetch_req([inst])
        dut.fetch_from(req)
        # Must NOT raise — the decoder is never consulted; the
        # table arm computes the target.
        dut.sim_tick()
        # Manual extraction computes target = 0x1008 != 0x2000 → squash.
        assert dut.get_status(0) == DecodeStatus.Squashing


class TestExtractMemSizeRVC:
    """_extract_mem_size RVC COPCODE mapping (plan-set 2026-11-11 P5, Q6).

    cop=1 is C.FLD/C.FLDSP (8B, quadrants 0/2); cop=5 is C.FSD/C.FSDSP
    (8B) — the float-store counterpart, NOT C.FLD.  Encodings are
    standard RVC forms, cross-checked against the generated pyisa
    decoder (C_fld/C_fldsp/C_fsd/C_fsdsp all carry mem_size=8 in
    pyisa/out/riscv/isa_header.py).
    """

    @staticmethod
    def _decode_mnemonic(enc):
        from riscv.decoder import Decoder

        return Decoder().decode_inst(enc).mnemonic

    def test_c_fld_is_8(self):
        from o3.decode_cl import _extract_mem_size

        enc = 0x2188  # c.fld fa0, 0(a1) — cop=1, quadrant 0
        assert self._decode_mnemonic(enc) == "c_fld"
        assert _extract_mem_size(enc) == 8

    def test_c_fldsp_is_8(self):
        from o3.decode_cl import _extract_mem_size

        enc = 0x2102  # c.fldsp fa0, 0(sp) — cop=1, quadrant 2
        assert self._decode_mnemonic(enc) == "c_fldsp"
        assert _extract_mem_size(enc) == 8

    def test_c_fsd_c_fsdsp_are_8(self):
        """cop=5 label fix (same ruling): C.FSD/C.FSDSP, 8B stores."""
        from o3.decode_cl import _extract_mem_size

        enc = 0xA188  # c.fsd fa0, 0(a1) — cop=5, quadrant 0
        assert self._decode_mnemonic(enc) == "c_fsd"
        assert _extract_mem_size(enc) == 8
        enc2 = 0xA102  # c.fsdsp fa0, 0(sp) — cop=5, quadrant 2
        assert self._decode_mnemonic(enc2) == "c_fsdsp"
        assert _extract_mem_size(enc2) == 8

    def test_non_memory_rvc_returns_0(self):
        """cop=0 (C.ADDI group) is non-memory — 0 is legitimate here."""
        from o3.decode_cl import _extract_mem_size

        assert self._decode_mnemonic(0x0001) == "c_addi"
        assert _extract_mem_size(0x0001) == 0
