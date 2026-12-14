"""RenameCL integration tests.

Spec reference: Rename_Block_Spec.md Sections 1-7.

Test classes:
  - TestConstructionAndReset: FSM state, empty queues, sub-component init
  - TestNormalRename: single instruction through the rename pipeline
  - TestMultiInstructionRename: multiple instructions per cycle
  - TestBlockUnblock: FreeList empty → block, refill → unblock
  - TestSquashRecovery: squash signal → clear queues → walk → resume
  - TestSkidBuffer: instructions captured while blocked
  - TestCombinationalOccupancyReadback: CombinationalOccupancyReadback param (Spec 7)
  - TestFIPBackPressure: FIP buffer back-pressure via cmt_fip_full (Spec 1.8, ADR 0002)
  - TestShadowCounters: shadow counter / cached state reset (Spec 2.1, 7)
"""

from .conftest import make_rename


def make_dyn_inst(seqnum=1, tid=0, num_srcs=0, num_dests=1,
                  src_regs=None, dest_regs=None, is_load=False,
                  is_store=False, is_nop=False, serialize_before=False,
                  serialize_after=False, op_class=0):
    """Create a DynInstDecodeRename for testing (matches Decode→Rename interface).

    ADR 0005: ``op_class`` selects the operation class for checkpoint
    trigger testing (14=CondBranch, 15=IndirectBranch, per Spec §3.9).
    """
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
    inst.dr_inst_op_class = op_class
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
                       iew_block=False, iew_unblock=False,
                       rob_alloc_ptr=None, rob_gen=0,
                       squash_rob_idx=None, squash_boundary_prev=False):
    """Create a BackwardCtrlBus for testing.

    P8 (plan-set 2026-09-25, ruling D7): ``rob_alloc_ptr``/``rob_gen``
    carry the ROB window state export.  P6 (2026-11-20 Q1): the restore
    boundary key is the wrap-proof (unoffset instr slot, prev) pair
    ``bc_rename_squash_instr_rob_idx``/``bc_rename_squash_boundary_prev``
    (the raw pre-decremented ``bc_rename_squash_rob_idx`` is deleted).
    Defaults build a consistent small-standalone world:
    alloc_ptr = squash_seqnum + 1 (just past the boundary; 1 when not
    squashing) and instr slot = squash_seqnum (include=False boundary),
    so the boot snapshot (max-oldness sentinel rank) always qualifies
    and selects exactly as under the old seqnum CAM.
    """
    from o3.interfaces.backward_ctrl_ifc import BackwardCtrlBus, CommitInfo
    from o3.params import O3Params as P

    if rob_alloc_ptr is None:
        rob_alloc_ptr = (squash_seqnum + 1) if squash else 1
    if squash_rob_idx is None:
        squash_rob_idx = squash_seqnum if squash else 0
    bc = BackwardCtrlBus()
    for t in range(P.MaxThreads):
        bc.bc_free_rob_entries[t] = free_rob
        bc.bc_free_iq_entries[t] = free_iq
        bc.bc_free_lq_entries[t] = free_lq
        bc.bc_free_sq_entries[t] = free_sq
        bc.bc_rob_empty[t] = rob_empty
        bc.bc_iew_block[t] = iew_block
        bc.bc_iew_unblock[t] = iew_unblock
        # P8: ROB window state export (every cycle, like production).
        bc.bc_rob_alloc_ptr[t] = rob_alloc_ptr
        bc.bc_rob_gen[t] = rob_gen
    if squash:
        bc.bc_rename_squash[tid] = True
        bc.bc_rename_squash_seqnum[tid] = squash_seqnum
        bc.bc_rename_squash_instr_rob_idx[tid] = squash_rob_idx
        bc.bc_rename_squash_boundary_prev[tid] = squash_boundary_prev
    return bc


def make_walk_resp(replay_done=False, free_done=False, abort=False,
                   num_dests=1, arch_reg_class=0, arch_reg_index=0,
                   new_flat_index=1, allocated_new=True, seqnum=1, phase=1):
    """Create a RenameROBSquashWalkResp with one valid slot (ADR 0005).

    The slot has one destination register. ``allocated_new`` gates both
    Phase 2 setEntry and Phase 3 FIP/scoreboard (Spec §3.8). ``replay_done``
    /``free_done`` replace the former ``rob_squash_walk_done`` (ADR 0005
    split).

    P7: the walk itself tags every beat's phase (rob_squash_walk_phase:
    0 = Phase-2 replay beat, 1 = Phase-3 free beat); rename no longer
    re-classifies a beat from its seqnum (hard error without the bit).
    This fixture's beat is a Phase-3 (squashed) entry — matching the
    retired seqnum classification of its callers (seqnum=10 > SQ=5).
    Pass ``phase=0`` for a Phase-2 replay beat.
    """
    from o3.interfaces.rename_rob_ifc import RenameROBSquashWalkResp
    from o3.interfaces.types import RegId, PhysRegId

    walk = RenameROBSquashWalkResp()
    walk.rob_squash_walk_valid[0] = True
    walk.rob_squash_walk_seqnum[0] = seqnum
    walk.rob_squash_walk_phase[0] = phase
    walk.rob_squash_walk_num_dests[0] = num_dests
    walk.rob_squash_walk_arch_reg[0][0] = RegId(
        reg_class=arch_reg_class, index=arch_reg_index
    )
    walk.rob_squash_walk_allocated_new[0][0] = allocated_new
    walk.rob_squash_walk_new_phys_reg[0][0] = PhysRegId(
        reg_class=arch_reg_class, index=1, flat_index=new_flat_index
    )
    walk.rob_replay_walk_done = replay_done
    walk.rob_free_walk_done = free_done
    walk.rob_squash_walk_abort = abort
    return walk


def mock_fip_write(rename, cmt_fip_full):
    """Mock the cmt_fip_write CallerIfcCL to return a fixed cmt_fip_full.

    Sets both ``method`` (the call) and ``rdy.method`` (the rdy guard)
    so the rename_cl back-pressure capture path is exercised (Spec 1.8,
    ADR 0002). The mock returns a RenameCommitFIPWriteResp with the
    requested ``cmt_fip_full`` value for every request.
    """
    from o3.interfaces.rename_commit_fip_ifc import RenameCommitFIPWriteResp

    def mock_method(req):
        return RenameCommitFIPWriteResp(cmt_fip_full=cmt_fip_full)

    rename.cmt_fip_write.method = mock_method
    rename.cmt_fip_write.rdy.method = lambda: True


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


class TestCombinationalOccupancyReadback:
    """Spec Section 7: CombinationalOccupancyReadback parameter.

    When true (default), the backward bus provides same-cycle occupancy
    readback with write-bypass and shadow counters are unused. When false,
    Rename maintains shadow counters (instsInProgress, loadsInProgress,
    storesInProgress) and cached state (freeEntries, emptyROB).
    """

    def test_comb_occupancy_readback_default_true(self):
        """Default config has CombinationalOccupancyReadback=True (Spec 7)."""
        rename = make_rename()
        assert rename.get_comb_occupancy_readback() is True

    def test_comb_occupancy_readback_false(self):
        """Construct with cfg_comb_occupancy_readback=False (Spec 7)."""
        rename = make_rename(cfg_comb_occupancy_readback=False)
        assert rename.get_comb_occupancy_readback() is False


class TestFIPBackPressure:
    """Spec Section 1.8 / ADR 0002: FIP buffer back-pressure via cmt_fip_full.

    During squash recovery, Rename writes squashed physical registers into
    Commit's freeingInProgress (FIP) buffer. When the FIP buffer is full,
    Commit asserts cmt_fip_full in the write response; Rename stalls the
    squash walk until the flag clears.

    Timing note (CL 5-layer pattern): @update_ff commits _state_fip_full
    from the previous cycle's _next_fip_full BEFORE @update_once computes
    the new _next_fip_full. So a walk processed in cycle N sets
    _next_fip_full=True, which becomes visible as _state_fip_full=True in
    cycle N+1. Tests must account for this one-cycle register delay.
    """

    def test_fip_full_reset_false(self):
        """FIP full flag resets to False after reset (Spec 6.4, 1.8)."""
        rename = make_rename()
        assert rename.get_fip_full(0) is False

    def test_fip_full_set_on_walk(self):
        """cmt_fip_write response with cmt_fip_full=True sets the flag
        for the next cycle (Spec 1.8, ADR 0002).

        Sequence:
          Cycle 1: enter Squashing state.
          Cycle 2: process walk beat — mock returns cmt_fip_full=True,
                  so _next_fip_full=True (committed in cycle 3).
          Cycle 3: _state_fip_full=True visible via get_fip_full.
        """
        from o3.rename_cl import RenameStatus

        rename = make_rename()
        mock_fip_write(rename, cmt_fip_full=True)

        # Cycle 1: enter Squashing state
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=5))
        rename.sim_tick()
        assert rename.get_status(0) == RenameStatus.Squashing

        # Cycle 2: send walk — _process_squash_walk captures cmt_fip_full=True
        rename.rob_squash_walk(make_walk_resp(seqnum=10))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()

        # Cycle 3: _state_fip_full committed from cycle 2's _next_fip_full
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_fip_full(0) is True

    def test_fip_back_pressure_stalls_walk(self):
        """When _state_fip_full is True, the next walk beat is stalled:
        the pending walk is not consumed and rob_squash_walk.rdy() stays
        False (Spec 1.8, ADR 0002).

        Sequence:
          Cycle 1: enter Squashing.
          Cycle 2: process walk1 → _next_fip_full=True.
          Cycle 3: _state_fip_full=True; send walk2 → stalled
                  (pending_walk_valid stays True, rdy() returns False).
        """
        from o3.rename_cl import RenameStatus

        rename = make_rename()
        mock_fip_write(rename, cmt_fip_full=True)

        # Cycle 1: enter Squashing
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=5))
        rename.sim_tick()
        assert rename.get_status(0) == RenameStatus.Squashing

        # Cycle 2: process walk1 → _next_fip_full=True
        rename.rob_squash_walk(make_walk_resp(seqnum=10))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()

        # Cycle 3: _state_fip_full=True committed; send walk2 → stalled
        rename.rob_squash_walk(make_walk_resp(seqnum=10))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()

        # Walk2 should still be pending — rdy() is False because
        # _pending_walk_valid was never cleared (the stall path `continue`s
        # before the pending-clear lines).
        assert rename.get_fip_full(0) is True
        assert not rename.rob_squash_walk.rdy()

    def test_fip_clear_on_new_squash(self):
        """A new squash clears the FIP full flag (Spec 3.8, 1.8).

        The new-squash handler sets _next_fip_full=False (Spec 3.8 step
        "Clear FIP back-pressure flag for the new squash"). Due to the
        one-cycle register delay, the clear is observable two cycles
        after the squash request.

        Sequence:
          Cycle 1: enter Squashing.
          Cycle 2: process walk1 → _next_fip_full=True.
          Cycle 3: commit _state_fip_full=True.
          Cycle 4: new squash → _next_fip_full=False.
          Cycle 5: commit _state_fip_full=False.
        """
        from o3.rename_cl import RenameStatus

        rename = make_rename()
        mock_fip_write(rename, cmt_fip_full=True)

        # Cycle 1: enter Squashing
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=5))
        rename.sim_tick()

        # Cycle 2: process walk1 → _next_fip_full=True
        rename.rob_squash_walk(make_walk_resp(seqnum=10))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()

        # Cycle 3: commit _state_fip_full=True
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_fip_full(0) is True

        # Cycle 4: new squash → _next_fip_full=False (Spec 3.8)
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=10))
        rename.sim_tick()

        # Cycle 5: commit _state_fip_full=False
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_fip_full(0) is False


class TestShadowCounters:
    """Spec Section 2.1 / 7: Shadow counters and cached state.

    Shadow counters (instsInProgress, loadsInProgress, storesInProgress)
    and cached state (freeEntries, emptyROB) are allocated unconditionally
    but used only when CombinationalOccupancyReadback == false. After
    reset they must all be zero / False (Spec 6.4).
    """

    def test_shadow_counters_reset_zero(self):
        """Shadow counters reset to 0 after reset (Spec 6.4, 2.1)."""
        rename = make_rename(cfg_comb_occupancy_readback=False)
        assert rename._state_insts_in_progress[0] == 0
        assert rename._state_loads_in_progress[0] == 0
        assert rename._state_stores_in_progress[0] == 0

    def test_cached_state_reset(self):
        """Cached freeEntries/emptyROB reset after reset (Spec 6.4, 2.1).

        freeEntries reset to 0 (not max) because they are only updated
        from the backward bus when CombinationalOccupancyReadback == false
        and the corresponding ``bc_used_*`` signal is asserted. emptyROB
        resets to False (conservative — ROB assumed non-empty until
        backward bus says otherwise).
        """
        rename = make_rename(cfg_comb_occupancy_readback=False)
        assert rename._state_free_entries_rob[0] == 0
        assert rename._state_free_entries_iq[0] == 0
        assert rename._state_free_entries_lq[0] == 0
        assert rename._state_free_entries_sq[0] == 0
        assert rename._state_empty_rob[0] is False


class TestADR0005CheckpointState:
    """ADR 0005: Checkpoint state initialization and accessors (Spec §3.8, §3.9)."""

    def test_ckpt_state_reset(self):
        """All checkpoint state variables reset to defaults after reset
        (Spec §6.4, ADR 0005)."""
        rename = make_rename()
        assert rename.get_ckpt_seqnum(0) == 0
        assert rename.get_restore_pending(0) is False
        assert rename.get_ckpt_save_pending(0) is False
        assert rename.get_interval_counter(0) == 0
        assert rename.get_replay_walk_done(0) is False
        assert rename.get_free_walk_done(0) is False
        assert rename.get_rob_squashing(0) is False

    def test_ckpt_pool_cap_construction_assert(self):
        """P8 D7 / #80: NumCheckpoints x Interval must fit the tag window.

        The capped default (47 x 16 = 752 < 4 x 192 = 768) constructs; the
        shipped 64-slot pool (64 x 16 = 1024) must fail the construction
        assert.  The expression lives in the Rename construct, not here.
        """
        import pytest

        from o3.params import O3Params as P
        from o3.rename_cl import RenameCL, RenameCfg

        assert P.MaxCheckpoints == 47
        assert (
            P.MaxCheckpoints * P.SquashCheckpointInterval
            < P.CheckpointWindowCount * P.ROBPartitionSize
        )
        # Capped pool holds: the bundle's -1 sentinel derives
        # exactly params.MaxCheckpoints at the default geometry.
        dut = RenameCL()
        dut.elaborate()
        assert dut._cfg_num_checkpoints == P.MaxCheckpoints
        # Too large a pool (the pre-fix 64) must assert.
        with pytest.raises(AssertionError):
            RenameCL(
                cfg=RenameCfg(num_checkpoints=64)).elaborate()

    def test_branch_confidence_high_default_false(self):
        """ri_inst_branch_confidence_high defaults to False on DynInstRename
        (Spec §1.10, ADR 0005)."""
        from o3.interfaces.rename_types import DynInstRename

        inst = DynInstRename()
        assert inst.ri_inst_branch_confidence_high is False


class TestADR0005CheckpointSaveTrigger:
    """ADR 0005: Checkpoint save trigger detection (Spec §3.9).

    4 trigger conditions: conditional branch (skip if high confidence),
    indirect branch (always), interval counter (always), serialization
    point (always). Pre-rename capture: state saved BEFORE trigger's
    dest regs renamed.
    """

    def test_cond_branch_triggers_checkpoint_save(self):
        """Conditional branch (op_class=14) with low confidence triggers
        a checkpoint save (Spec §3.9 trigger 1, ADR 0005)."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
            op_class=14,  # ConditionalBranchOp
        )
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        # Trigger detected → save initiated → ckpt_save_pending=True
        assert rename.get_ckpt_save_pending(0) is True

    def test_cond_branch_high_confidence_skips_save(self):
        """Conditional branch with ri_inst_branch_confidence_high=True skips
        the checkpoint save (Spec §3.9 trigger 1, §1.10, ADR 0005)."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
            op_class=14,  # ConditionalBranchOp
        )
        inst.ri_inst_branch_confidence_high = True
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        # High confidence → no checkpoint save
        assert rename.get_ckpt_save_pending(0) is False

    def test_indirect_branch_triggers_checkpoint_save(self):
        """Indirect branch (op_class=15) ALWAYS triggers a checkpoint
        save, regardless of ri_inst_branch_confidence_high (Spec §3.9 trigger
        2, ADR 0005)."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
            op_class=15,  # IndirectBranchOp
        )
        inst.ri_inst_branch_confidence_high = True  # should not matter
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_ckpt_save_pending(0) is True

    def test_interval_counter_increments_on_rename(self):
        """Interval counter increments by num_accepted after a successful
        rename of a non-trigger instruction (Spec §3.9 trigger 3, ADR 0005)."""
        from o3.interfaces.types import RegId

        rename = make_rename()
        inst = make_dyn_inst(
            seqnum=1, tid=0, num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
            op_class=0,  # Non-trigger op class
        )
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        # One instruction renamed → counter = 1
        assert rename.get_interval_counter(0) == 1


class TestADR0005ForwardReplay:
    """ADR 0005: 3-phase forward replay squash recovery (Spec §3.8).

    Phase 2 (survivors): ckpt_seqnum < seqnum <= SQ → setEntry only.
    Phase 3 (squashed): seqnum > SQ → FIP push + scoreboard set.
    allocated_new gates both phases (skip pinned-register-reuse entries).
    """

    def test_phase3_walk_triggers_fip_write(self):
        """Phase 3 walk entry (seqnum > SQ) triggers cmt_fip_write and
        captures cmt_fip_full (Spec §3.8 Phase 3, §1.8, ADR 0005)."""
        from o3.rename_cl import RenameStatus

        rename = make_rename()
        mock_fip_write(rename, cmt_fip_full=True)
        # Enter Squashing with SQ=5
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=5))
        rename.sim_tick()
        assert rename.get_status(0) == RenameStatus.Squashing
        # Walk with seqnum=10 > SQ=5 → Phase 3 → FIP write
        rename.rob_squash_walk(make_walk_resp(seqnum=10))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        # Commit _next_fip_full=True
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_fip_full(0) is True

    def test_allocated_new_false_skips_fip_write(self):
        """allocated_new=False skips Phase 3 FIP write (pinned-register-
        reuse entries, Spec §3.8, ADR 0005)."""
        from o3.rename_cl import RenameStatus

        rename = make_rename()
        mock_fip_write(rename, cmt_fip_full=True)
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=5))
        rename.sim_tick()
        # Walk with seqnum=10 (Phase 3) but allocated_new=False
        rename.rob_squash_walk(make_walk_resp(seqnum=10, allocated_new=False))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        # FIP full should NOT be set (allocated_new=False skips FIP write)
        assert rename.get_fip_full(0) is False


class TestADR0005SquashRecovery:
    """ADR 0005: Squash recovery with checkpoint restore and walk-done
    tracking (Spec §3.8, §3.9)."""

    def test_walk_done_flags_reset_on_squash(self):
        """A new squash resets replay_walk_done and free_walk_done flags
        (Spec §3.8, ADR 0005)."""
        from o3.rename_cl import RenameStatus

        rename = make_rename()
        # First squash
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=5))
        rename.sim_tick()
        # Walk with both done flags
        rename.rob_squash_walk(
            make_walk_resp(seqnum=10, replay_done=True, free_done=True)
        )
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        # Commit done flags
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_replay_walk_done(0) is True
        assert rename.get_free_walk_done(0) is True
        # New squash resets done flags
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=8))
        rename.sim_tick()
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_replay_walk_done(0) is False
        assert rename.get_free_walk_done(0) is False

    def test_squash_exits_on_both_walks_done(self):
        """Squashing state exits only when both replay_walk_done and
        free_walk_done are True (Spec §3.8, §6.3, ADR 0005)."""
        from o3.rename_cl import RenameStatus

        rename = make_rename()
        rename.backward_ctrl(make_backward_ctrl(squash=True, squash_seqnum=5))
        rename.sim_tick()
        assert rename.get_status(0) == RenameStatus.Squashing
        # Walk with only replay_done → stay in Squashing
        rename.rob_squash_walk(
            make_walk_resp(seqnum=10, replay_done=True, free_done=False)
        )
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_status(0) == RenameStatus.Squashing
        # Walk with free_done → both done → exit to Running
        rename.rob_squash_walk(
            make_walk_resp(seqnum=10, replay_done=False, free_done=True)
        )
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_status(0) == RenameStatus.Running

    def test_mispredict_restore_rearms_and_forces_new_target_save(self):
        """#80: a NON-trap restore re-arms coverage exactly like the trap
        path and forces a checkpoint on the first post-restore renamed
        instruction (the new target).

        The CAM/restore itself is RenameMap's single-source tag CAM; this
        test pins Rename's coverage policy: interval counter armed to its
        threshold, stale save-pending discarded, forced flag latched, and
        the first renamed instruction after the squash saves.
        """
        from o3.params import O3Params as P
        from o3.interfaces.types import RegId
        from o3.rename_cl import RenameStatus

        rename = make_rename()
        # Mispredict squash at seq 5 (boot-seed tag qualifies → restore).
        rename.backward_ctrl(
            make_backward_ctrl(squash=True, squash_seqnum=5)
        )
        rename.sim_tick()
        assert rename.get_restore_pending(0) is True
        assert rename.get_interval_counter(0) == (
            P.SquashCheckpointInterval
        )
        assert rename.get_ckpt_save_pending(0) is False
        # _pending_* is written this cycle and latched by the NEXT ff
        # (CL schedule: ff -> flip -> update_once).
        assert rename._pending_ckpt_forced[0] is True
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename._state_ckpt_forced[0] is True

        # Finish the walks → Running.
        rename.rob_squash_walk(
            make_walk_resp(seqnum=10, replay_done=True, free_done=True)
        )
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_status(0) in (
            RenameStatus.Running,
            RenameStatus.Idle,
        )

        # First post-restore instruction (non-trigger op class) is renamed
        # and MUST save a checkpoint at the new target.
        inst = make_dyn_inst(
            seqnum=10,
            tid=0,
            num_dests=1,
            dest_regs=[RegId(reg_class=0, index=0)],
            op_class=0,
        )
        rename.decode_from(make_decode_req([inst]))
        rename.backward_ctrl(make_backward_ctrl())
        rename.sim_tick()
        assert rename.get_ckpt_save_pending(0) is True
        # The forced flag is consumed by the trigger selection this cycle
        # (one-shot clear is committed by the next ff).
        assert rename._next_ckpt_forced_clear[0] is True
