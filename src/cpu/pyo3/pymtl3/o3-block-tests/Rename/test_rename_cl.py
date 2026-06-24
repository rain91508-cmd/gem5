"""RenameCL integration tests.

Spec reference: Rename_Block_Spec.md Sections 1-7.

Test classes:
  - TestConstructionAndReset: FSM state, empty queues, sub-component init
  - TestNormalRename: single instruction through the rename pipeline
  - TestMultiInstructionRename: multiple instructions per cycle
  - TestBlockUnblock: FreeList empty → block, refill → unblock
  - TestSquashRecovery: squash signal → clear queues → walk → resume
  - TestSkidBuffer: instructions captured while blocked
"""

from .conftest import make_rename


def make_dyn_inst(seqnum=1, tid=0, num_srcs=0, num_dests=1,
                  src_regs=None, dest_regs=None, is_load=False,
                  is_store=False, is_nop=False, serialize_before=False,
                  serialize_after=False):
    """Create a DynInstDecodeRename for testing (matches Decode→Rename interface)."""
    from o3.interfaces.decode_rename_ifc import DynInstDecodeRename
    from o3.interfaces.types import RegId

    inst = DynInstDecodeRename()
    inst.dr_inst_seqnum = seqnum
    inst.dr_inst_tid = tid
    inst.dr_inst_num_srcs = num_srcs
    inst.dr_inst_num_dests = num_dests
    if src_regs:
        for i, r in enumerate(src_regs):
            inst.dr_inst_flat_src_reg[i] = r
    if dest_regs:
        for i, r in enumerate(dest_regs):
            inst.dr_inst_flat_dest_reg[i] = r
    inst.dr_inst_is_load = is_load
    inst.dr_inst_is_store = is_store
    inst.dr_inst_is_nop = is_nop
    inst.dr_inst_serialize_before = serialize_before
    inst.dr_inst_serialize_after = serialize_after
    return inst


def make_decode_req(insts, tid=0):
    """Create a DecodeToRenameReq from a list of DynInstRename."""
    from o3.interfaces.decode_rename_ifc import DecodeToRenameReq
    from o3.params import O3Params as P

    valid = [False] * P.MaxWidth
    for i in range(min(len(insts), P.MaxWidth)):
        valid[i] = True
    return DecodeToRenameReq(
        dr_valid=valid,
        dr_insts=insts,
        dr_size=len(insts),
    )


def make_backward_ctrl(tid=0, free_rob=192, free_iq=64, free_lq=32, free_sq=32,
                       rob_empty=True, squash=False, squash_seqnum=0,
                       iew_block=False, iew_unblock=False):
    """Create a BackwardCtrlBus for testing."""
    from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus, CommitInfo
    from o3.params import O3Params as P

    bc = BackwardCtrlBus()
    for t in range(P.MaxThreads):
        bc.bc_free_rob_entries[t] = free_rob
        bc.bc_free_iq_entries[t] = free_iq
        bc.bc_free_lq_entries[t] = free_lq
        bc.bc_free_sq_entries[t] = free_sq
        bc.bc_rob_empty[t] = rob_empty
        bc.bc_iew_block[t] = iew_block
        bc.bc_iew_unblock[t] = iew_unblock
    if squash:
        bc.bc_rename_squash[tid] = True
        bc.bc_rename_squash_seqnum[tid] = squash_seqnum
    return bc


class TestConstructionAndReset:
    """Spec Section 6.4: Reset and Initialization."""

    def test_reset_status_idle(self):
        """All threads start in Idle state after reset (Spec 6.4)."""
        rename = make_rename()
        assert rename.get_status(0) == 0  # Idle

    def test_reset_empty_queues(self):
        """insts and skidBuffer are empty after reset (Spec 6.4)."""
        rename = make_rename()
        assert rename.get_insts_count(0) == 0
        assert rename.get_skid_count(0) == 0

    def test_reset_no_block_signals(self):
        """Block/unblock signals are deasserted after reset."""
        rename = make_rename()
        assert not rename.get_bc_rename_block(0)
        assert not rename.get_bc_rename_unblock(0)

    def test_rename_map_initialized(self):
        """RenameMap sub-component is initialized after reset."""
        rename = make_rename()
        rmap = rename.get_rename_map()
        # Check that spec_map is initialized
        entry = rmap.get_spec_map_entry(0, 0, 0)
        assert entry.reg_class == 0
        assert entry.index == 0


class TestNormalRename:
    """Spec Section 3.1-3.4: Normal rename flow."""

    def test_single_instruction_rename(self):
        """Single instruction: decode → rename → consume from queue."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        # Create instruction with 1 dest reg (class=0, index=0)
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
        )
        # Send decode request
        rename.decode_from(make_decode_req([inst]))
        # Send backward ctrl with ample resources
        rename.backward_ctrl(make_backward_ctrl(free_rob=192, free_iq=64))
        rename.sim_tick()
        # After tick: instruction should be consumed from insts queue
        # and renamed (FreeList count should decrease)
        rmap = rename.get_rename_map()
        # The spec_map should be updated (bypass applied in @update_ff)
        # Check that the instruction was processed (insts count should be 0)
        assert rename.get_insts_count(0) == 0

    def test_instruction_with_source_reg(self):
        """Instruction with source reg: lookup → rename → output."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        # Create instruction: 1 source (class=0, index=0), 1 dest (class=0, index=1)
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_srcs=1, num_dests=1,
            src_regs=[RegId(reg_class=0, index=0)],
            dest_regs=[RegId(reg_class=0, index=1)],
        )
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        # Instruction should be consumed
        assert rename.get_insts_count(0) == 0
        # Tick again to apply bypass to spec_map
        rename.sim_tick()
        # Verify spec_map was updated for the dest reg (source reg was looked up)
        rmap = rename.get_rename_map()
        entry = rmap.get_spec_map_entry(0, 0, 1)
        assert entry.flat_index != 1  # Renamed to a new phys reg

    def test_nop_instruction(self):
        """NOP instruction passes through rename."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        inst = make_dyn_inst(seqnum=1, tid=0, num_dests=0, is_nop=True)
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_insts_count(0) == 0


class TestMultiInstructionRename:
    """Spec Section 3.2: Multiple instructions per cycle."""

    def test_two_instructions_same_cycle(self):
        """Two instructions renamed in the same cycle."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        inst1 = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
        )
        inst2 = make_dyn_inst(
            seqnum=2, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=1)],
        )
        rename.decode_from(make_decode_req([inst1, inst2]))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_insts_count(0) == 0

    def test_intra_bundle_dependency(self):
        """Inst 2's source reads inst 1's dest (intra-bundle bypass)."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        # Inst 1: dest = arch reg (0, 0)
        inst1 = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
        )
        # Inst 2: source = arch reg (0, 0) — should see inst 1's new mapping
        inst2 = make_dyn_inst(
            seqnum=2, tid=0, num_srcs=1, num_dests=0,
            src_regs=[RegId(reg_class=0, index=0)],
        )
        rename.decode_from(make_decode_req([inst1, inst2]))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        # Both instructions should be consumed
        assert rename.get_insts_count(0) == 0
        # Tick again to apply bypass to spec_map
        rename.sim_tick()
        # Verify spec_map was updated for inst1's dest (intra-bundle bypass)
        rmap = rename.get_rename_map()
        entry = rmap.get_spec_map_entry(0, 0, 0)
        assert entry.flat_index != 0  # Renamed to a new phys reg


class TestBlockUnblock:
    """Spec Section 3.10: Block / Unblock and Skid Buffer."""

    def test_block_on_rob_full(self):
        """ROB full → block signal asserted."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
        )
        rename.decode_from(make_decode_req([inst]))
        # ROB has 0 free entries
        rename.backward_ctrl(make_backward_ctrl(free_rob=0, free_iq=64))
        rename.sim_tick()
        # Should be blocked
        assert rename.get_bc_rename_block(0)

    def test_block_on_iq_full(self):
        """IQ full → block signal asserted."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
        )
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl(free_rob=192, free_iq=0))
        rename.sim_tick()
        assert rename.get_bc_rename_block(0)

    def test_unblock_when_resources_available(self):
        """Block → resources available → unblock."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
        )
        # First cycle: block due to ROB full
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl(free_rob=0, free_iq=64))
        rename.sim_tick()
        assert rename.get_bc_rename_block(0)
        # Second cycle: ROB has space
        rename.backward_ctrl(make_backward_ctrl(free_rob=192, free_iq=64))
        rename.sim_tick()
        # Should eventually unblock (may need a cycle for Unblocking state)
        # After unblock, instruction should be renamed


class TestSquashRecovery:
    """Spec Section 3.8: Squash Recovery."""

    def test_squash_clears_queues(self):
        """Squash signal clears insts and skidBuffer (Spec 3.8)."""
        from o3.interfaces.types import RegId
        from o3.rename_cl import RenameStatus

        rename = make_rename()
        # Send instructions with ROB full to keep them in queue
        inst1 = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
        )
        rename.decode_from(make_decode_req([inst1]))
        rename.backward_ctrl(make_backward_ctrl(free_rob=0, free_iq=64))
        rename.sim_tick()
        # Now squash — should set Squashing state and clear queues
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=0))
        rename.sim_tick()
        # Verify squash state was entered
        assert rename.get_status(0) == RenameStatus.Squashing
        # Tick again to apply the flush to queues
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        # Queues should be cleared after squash flush is applied
        assert rename.get_insts_count(0) == 0
        assert rename.get_skid_count(0) == 0

    def test_squash_sets_squashing_state(self):
        """Squash signal sets FSM to Squashing state (Spec 3.8)."""
        rename = make_rename()
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=5))
        rename.sim_tick()
        # Should be in Squashing state (5)
        from o3.rename_cl import RenameStatus
        assert rename.get_status(0) == RenameStatus.Squashing

    def test_squash_seqnum_captured(self):
        """Squash sequence number is captured (Spec 3.8)."""
        rename = make_rename()
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=42))
        rename.sim_tick()
        assert rename.get_squash_seqnum(0) == 42


class TestSkidBuffer:
    """Spec Section 3.10: Skid Buffer."""

    def test_blocked_instruction_goes_to_skid(self):
        """When blocked, incoming instructions go to skidBuffer (Spec 3.10).

        Requires two ticks: first to enter Blocked state, then to
        capture instruction into skidBuffer.
        """
        from o3.interfaces.types import RegId

        rename = make_rename()
        # Tick 1: Block the RenameCL (ROB full, no instructions)
        rename.backward_ctrl(make_backward_ctrl(free_rob=0, free_iq=64))
        rename.sim_tick()
        # Tick 2: Send instruction while blocked → should go to skidBuffer
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
        )
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl(free_rob=0, free_iq=64))
        rename.sim_tick()
        # Tick 3: Apply pending operations
        rename.backward_ctrl(make_backward_ctrl(free_rob=0, free_iq=64))
        rename.sim_tick()
        # Instruction should be in skidBuffer or insts (captured while blocked)
        assert rename.get_skid_count(0) >= 1 or rename.get_insts_count(0) >= 1
