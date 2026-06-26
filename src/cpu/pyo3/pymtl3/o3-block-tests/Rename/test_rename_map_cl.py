"""RenameMapCL unit tests.

Spec reference: RenameMap_Block_Spec.md Sections 1-8.

Test classes:
  - TestConstructionAndReset: map initialization from FreeList
  - TestRenameBundle: basic lookup + rename with FreeList allocation
  - TestIntraBundleBypass: inst i+1's source sees inst i's dest rename
  - TestSetEntry: squash recovery setEntry (spec_map only)
  - TestCommitSetEntry: commit setEntry (both spec+arch map)
  - TestMiscReg: identity mapping, no FreeList alloc
  - TestCheckpointSave: save spec_map to checkpoint slot
  - TestCheckpointRestore: restore spec_map from checkpoint slot
  - TestPinnedWrites: pinned register reuse, pin counter behavior
  - TestCanRename: capacity check from FreeList
"""

from .conftest import make_rename_map, make_phys_reg


def make_lookup_req(valid_list, arch_reg_list):
    """Create a RenameMapLookupReq.

    Args:
        valid_list: list of bools (N_lookup = MaxWidth*MaxSrcRegs = 32)
        arch_reg_list: list of RegId
    """
    from o3.interfaces.rename_map_lookup_ifc import RenameMapLookupReq
    from o3.interfaces.types import RegId

    N = 32  # MaxWidth * MaxSrcRegs
    req = RenameMapLookupReq()
    for i in range(min(len(valid_list), N)):
        req.lookup_req_valid[i] = valid_list[i]
        req.lookup_arch_reg[i] = arch_reg_list[i]
    return req


def make_rename_req(valid_list, arch_reg_list):
    """Create a RenameMapRenameReq.

    Args:
        valid_list: list of bools (N_rename = MaxWidth*MaxDestRegs = 16)
        arch_reg_list: list of RegId
    """
    from o3.interfaces.rename_map_rename_ifc import RenameMapRenameReq
    from o3.interfaces.types import RegId

    N = 16  # MaxWidth * MaxDestRegs
    req = RenameMapRenameReq()
    for i in range(min(len(valid_list), N)):
        req.rename_req_valid[i] = valid_list[i]
        req.rename_arch_reg[i] = arch_reg_list[i]
    return req


def make_set_req(valid_list, arch_reg_list, phys_reg_list):
    """Create a RenameMapSetReq for squash recovery."""
    from o3.interfaces.rename_map_set_ifc import RenameMapSetReq
    from o3.interfaces.types import RegId, PhysRegId

    N = 16  # SquashWidth * MaxDestRegs
    req = RenameMapSetReq()
    for i in range(min(len(valid_list), N)):
        req.set_req_valid[i] = valid_list[i]
        req.set_arch_reg[i] = arch_reg_list[i]
        req.set_phys_reg[i] = phys_reg_list[i]
    return req


def make_commit_req(arch_reg, phys_reg, is_commit=True):
    """Create a CommitRenameMapReq."""
    from o3.interfaces.commit_renamemap_ifc import CommitRenameMapReq

    return CommitRenameMapReq(
        cmt_map_set_req_valid=True,
        cmt_map_arch_reg=arch_reg,
        cmt_map_phys_reg=phys_reg,
        cmt_map_is_commit=is_commit,
    )


def make_ckpt_save_req(slot_id, tid=0):
    """Create a RenameMapCheckpointSaveReq."""
    from o3.interfaces.renamemap_checkpoint_ifc import RenameMapCheckpointSaveReq

    return RenameMapCheckpointSaveReq(
        rmap_ckpt_save_valid=True,
        rmap_ckpt_id=slot_id,
        rmap_ckpt_tid=tid,
    )


def make_ckpt_restore_req(slot_id, tid=0):
    """Create a RenameMapCheckpointRestoreReq."""
    from o3.interfaces.renamemap_checkpoint_ifc import RenameMapCheckpointRestoreReq

    return RenameMapCheckpointRestoreReq(
        rmap_ckpt_restore_valid=True,
        rmap_ckpt_restore_id=slot_id,
        rmap_ckpt_restore_tid=tid,
    )


class TestConstructionAndReset:
    """Spec Section 4.7: Reset and Initialization."""

    def test_spec_map_initialized(self):
        """On reset, spec_map is initialized with initial phys regs (Spec 4.7)."""
        rmap = make_rename_map()
        # Class 0 (Int), arch reg 0 should map to phys reg (class=0, index=0)
        entry = rmap.get_spec_map_entry(0, 0, 0)
        assert entry.reg_class == 0
        assert entry.index == 0

    def test_arch_map_initialized(self):
        """On reset, arch_map is initialized with same initial phys regs (Spec 4.7)."""
        rmap = make_rename_map()
        entry = rmap.get_arch_map_entry(0, 0, 0)
        assert entry.reg_class == 0
        assert entry.index == 0

    def test_spec_arch_map_match_after_reset(self):
        """Spec and arch maps should match after reset (Spec 4.7)."""
        rmap = make_rename_map()
        arch_counts = [8, 8, 4, 4, 2, 1, 0]  # default arch regs per class
        for c in range(7):
            for a in range(arch_counts[c]):
                spec = rmap.get_spec_map_entry(0, c, a)
                arch = rmap.get_arch_map_entry(0, c, a)
                assert spec.reg_class == arch.reg_class
                assert spec.index == arch.index


class TestRenameBundle:
    """Spec Sections 4.1, 4.2: lookup and rename."""

    def test_basic_lookup(self):
        """Basic lookup returns the current spec_map mapping (Spec 4.1)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # Lookup arch reg (class=0, index=0)
        lookup_req = make_lookup_req(
            [True] + [False] * 31,
            [RegId(reg_class=0, index=0)] + [RegId()] * 31,
        )
        rename_req = make_rename_req([False] * 16, [RegId()] * 16)
        lookup_resp, rename_resp = rmap.rename_bundle(lookup_req, rename_req, 0)
        assert lookup_resp.lookup_resp_valid[0]
        # Initial mapping: phys reg (class=0, index=0)
        assert lookup_resp.lookup_phys_reg[0].reg_class == 0
        assert lookup_resp.lookup_phys_reg[0].index == 0

    def test_basic_rename(self):
        """Basic rename allocates a new phys reg and returns (new, prev) (Spec 4.2)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # Rename arch reg (class=0, index=0) — should allocate a new phys reg
        # The first N_arch phys regs are used for initial mappings.
        # FreeList starts with phys regs 0..15 for class 0.
        # Initial mapping consumes phys regs 0..7 (8 arch regs).
        # So the next free phys reg is index 8.
        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        lookup_resp, rename_resp = rmap.rename_bundle(lookup_req, rename_req, 0)
        assert rename_resp.rename_resp_valid[0]
        # New phys reg should be the first free one (index = num_arch_regs = 8)
        assert rename_resp.rename_new_phys_reg[0].reg_class == 0
        # Prev phys reg should be the initial mapping (index=0)
        assert rename_resp.rename_prev_phys_reg[0].reg_class == 0
        assert rename_resp.rename_prev_phys_reg[0].index == 0
        # Tick to apply the bypass to spec_map
        rmap.sim_tick()
        # Now lookup should return the new mapping
        lookup_req2 = make_lookup_req(
            [True] + [False] * 31,
            [RegId(reg_class=0, index=0)] + [RegId()] * 31,
        )
        rename_req2 = make_rename_req([False] * 16, [RegId()] * 16)
        lookup_resp2, _ = rmap.rename_bundle(lookup_req2, rename_req2, 0)
        assert lookup_resp2.lookup_phys_reg[0].index == 8


class TestIntraBundleBypass:
    """Spec Section 1.3: intra-bundle dependency handling."""

    def test_inst1_source_sees_inst0_dest_rename(self):
        """Instruction 1's source lookup sees instruction 0's dest rename
        in the same bundle (Spec 1.3, 3.3)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # Instruction 0: rename dest (class=0, index=1) → gets new phys reg
        # Instruction 1: lookup source (class=0, index=1) → should see inst 0's rename
        # Instruction 0 has 0 sources, 1 dest
        # Instruction 1 has 1 source, 0 dests
        # Layout: N_lookup = MaxWidth * MaxSrcRegs = 8*4 = 32
        #         N_rename = MaxWidth * MaxDestRegs = 8*2 = 16
        # Inst 0: lookup slots 0-3 (no sources), rename slots 0-1 (1 dest at slot 0)
        # Inst 1: lookup slot 4 (1 source), rename slots 2-3 (no dests)

        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        # Inst 1 source at lookup slot 4 (MaxSrcRegs=4, so inst 1 starts at slot 4)
        lookup_req.lookup_req_valid[4] = True
        lookup_req.lookup_arch_reg[4] = RegId(reg_class=0, index=1)

        rename_req = make_rename_req([False] * 16, [RegId()] * 16)
        # Inst 0 dest at rename slot 0 (MaxDestRegs=2, so inst 0 starts at slot 0)
        rename_req.rename_req_valid[0] = True
        rename_req.rename_arch_reg[0] = RegId(reg_class=0, index=1)

        lookup_resp, rename_resp = rmap.rename_bundle(lookup_req, rename_req, 0)

        # Inst 0's rename should succeed
        assert rename_resp.rename_resp_valid[0]
        new_phys = rename_resp.rename_new_phys_reg[0]

        # Inst 1's lookup should see the new mapping (bypass)
        assert lookup_resp.lookup_resp_valid[4]
        assert lookup_resp.lookup_phys_reg[4].reg_class == new_phys.reg_class
        assert lookup_resp.lookup_phys_reg[4].index == new_phys.index


class TestSetEntry:
    """Spec Section 4.3: setEntry for squash recovery."""

    def test_set_entry_updates_spec_map_only(self):
        """Squash recovery setEntry updates spec_map only, not arch_map (Spec 4.3)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId, PhysRegId

        # Set spec_map[0][0][0] to a different phys reg
        new_phys = PhysRegId(reg_class=0, index=99, flat_index=99)
        set_req = make_set_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
            [new_phys] + [PhysRegId()] * 15,
        )
        rmap.set_req(set_req, 0)
        rmap.sim_tick()

        # spec_map should be updated
        spec_entry = rmap.get_spec_map_entry(0, 0, 0)
        assert spec_entry.index == 99
        # arch_map should NOT be updated
        arch_entry = rmap.get_arch_map_entry(0, 0, 0)
        assert arch_entry.index == 0  # Still the initial mapping


class TestCommitSetEntry:
    """Spec Section 4.3: commit setEntry updates both maps."""

    def test_commit_updates_both_maps(self):
        """Commit setEntry with is_commit=True updates both spec and arch maps (Spec 4.3)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId, PhysRegId

        new_phys = PhysRegId(reg_class=0, index=50, flat_index=50)
        req = make_commit_req(
            RegId(reg_class=0, index=0), new_phys, is_commit=True
        )
        rmap.commit_set_req(req, 0)
        rmap.sim_tick()

        # Both spec and arch maps should be updated
        assert rmap.get_spec_map_entry(0, 0, 0).index == 50
        assert rmap.get_arch_map_entry(0, 0, 0).index == 50

    def test_non_commit_updates_spec_only(self):
        """Commit setEntry with is_commit=False updates spec_map only (Spec 4.3)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId, PhysRegId

        new_phys = PhysRegId(reg_class=0, index=50, flat_index=50)
        req = make_commit_req(
            RegId(reg_class=0, index=0), new_phys, is_commit=False
        )
        rmap.commit_set_req(req, 0)
        rmap.sim_tick()

        assert rmap.get_spec_map_entry(0, 0, 0).index == 50
        assert rmap.get_arch_map_entry(0, 0, 0).index == 0  # Unchanged


class TestMiscReg:
    """Spec Section 4.4: Misc register handling."""

    def test_misc_reg_identity_mapping(self):
        """Misc registers use fixed identity mapping (Spec 4.4)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # Lookup a misc register (class=7)
        lookup_req = make_lookup_req(
            [True] + [False] * 31,
            [RegId(reg_class=7, index=0)] + [RegId()] * 31,
        )
        rename_req = make_rename_req([False] * 16, [RegId()] * 16)
        lookup_resp, _ = rmap.rename_bundle(lookup_req, rename_req, 0)
        # Should return the identity mapping (class=7, index=0)
        assert lookup_resp.lookup_resp_valid[0]
        assert lookup_resp.lookup_phys_reg[0].reg_class == 7

    def test_misc_reg_rename_returns_identity(self):
        """Rename of a misc register returns (phys, phys) identity (Spec 4.4)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=7, index=0)] + [RegId()] * 15,
        )
        _, rename_resp = rmap.rename_bundle(lookup_req, rename_req, 0)
        # new and prev should be the same (identity mapping)
        assert rename_resp.rename_resp_valid[0]
        assert (
            rename_resp.rename_new_phys_reg[0].reg_class
            == rename_resp.rename_prev_phys_reg[0].reg_class
        )


class TestCheckpointSave:
    """Spec Section 3.4, 4.3: Checkpoint save."""

    def test_save_captures_spec_map(self):
        """Checkpoint save captures the current spec_map state (Spec 3.4)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # Rename to change spec_map
        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        rmap.rename_bundle(lookup_req, rename_req, 0)
        rmap.sim_tick()

        # Save checkpoint
        rmap.checkpoint_save(make_ckpt_save_req(0, 0))
        rmap.sim_tick()

        # Checkpoint should have the saved state
        ckpt_entry = rmap.get_ckpt_map_entry(0, 0, 0)
        spec_entry = rmap.get_spec_map_entry(0, 0, 0)
        assert ckpt_entry.index == spec_entry.index


class TestCheckpointRestore:
    """Spec Section 3.4, 4.4: Checkpoint restore."""

    def test_restore_returns_to_saved_state(self):
        """Checkpoint restore returns spec_map to the saved state."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # Save initial state
        rmap.checkpoint_save(make_ckpt_save_req(0, 0))
        rmap.sim_tick()

        # Rename to change spec_map
        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        rmap.rename_bundle(lookup_req, rename_req, 0)
        rmap.sim_tick()

        # spec_map should be changed
        assert rmap.get_spec_map_entry(0, 0, 0).index != 0

        # Restore
        rmap.checkpoint_restore(make_ckpt_restore_req(0, 0))
        rmap.sim_tick()

        # spec_map should be back to initial state
        assert rmap.get_spec_map_entry(0, 0, 0).index == 0

    def test_restore_done_pulse(self):
        """Restore done is a one-cycle pulse."""
        rmap = make_rename_map()
        rmap.checkpoint_save(make_ckpt_save_req(0, 0))
        rmap.sim_tick()
        rmap.checkpoint_restore(make_ckpt_restore_req(0, 0))
        assert not rmap.is_restore_done()
        rmap.sim_tick()
        assert rmap.is_restore_done()
        rmap.sim_tick()
        assert not rmap.is_restore_done()


class TestPinnedWrites:
    """Spec Section 4.2: Pinned register reuse.

    When pin_count > 0 for an arch reg, rename reuses the previous
    mapping instead of allocating a new phys reg (Spec 4.2).  The
    pin counter is stored in RenameMap (separate from PhysRegId
    metadata) and initialized to 0 on reset.

    Implementation note (CONTEXT.md item 14): in the current CL
    model the pin counter is never incremented/decremented; the
    reuse path exists but is only reachable when a test directly
    sets the counter (simulating what PhysRegFile does in RTL).
    The spec describes the intended RTL behavior where PhysRegFile
    increments the counter and rename decrements it.
    """

    def test_pin_count_zero_allocates_normally(self):
        """When pin_count == 0, rename allocates from FreeList (Spec 4.2)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # pin_count is 0 by default (reset initializes to 0)
        assert rmap.get_pin_count(0, 0, 0) == 0

        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        _, rename_resp = rmap.rename_bundle(lookup_req, rename_req, 0)

        # Normal alloc: new != prev (new is freshly allocated)
        assert rename_resp.rename_resp_valid[0]
        assert (
            rename_resp.rename_new_phys_reg[0].index
            != rename_resp.rename_prev_phys_reg[0].index
        )
        # prev should be the initial mapping (index 0)
        assert rename_resp.rename_prev_phys_reg[0].index == 0
        # new should be the first free phys reg (index 8)
        assert rename_resp.rename_new_phys_reg[0].index == 8

    def test_pinned_register_reuses_mapping(self):
        """When pin_count > 0, rename reuses prev mapping (Spec 4.2)."""
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # Rename arch reg (class=0, index=0) once to establish a non-initial
        # mapping.  Initial mapping: phys reg index 0.  First alloc: index 8.
        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        _, rename_resp = rmap.rename_bundle(lookup_req, rename_req, 0)
        assert rename_resp.rename_new_phys_reg[0].index == 8
        rmap.sim_tick()  # Apply bypass to spec_map

        # Set pin_count > 0 to force the reuse path (simulating
        # PhysRegFile's numPinnedWrites in RTL -- Spec 4.2).
        rmap._state_pin_count[0][0][0] = 1

        # Rename the same arch reg again -- should reuse the current mapping
        # (index 8) instead of allocating a new phys reg (index 9).
        lookup_req2 = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req2 = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        _, rename_resp2 = rmap.rename_bundle(lookup_req2, rename_req2, 0)

        # Pinned: new == prev (reuse path taken, no new allocation)
        assert rename_resp2.rename_resp_valid[0]
        assert (
            rename_resp2.rename_new_phys_reg[0].index
            == rename_resp2.rename_prev_phys_reg[0].index
        )
        # new should equal the current mapping (index 8 from first rename)
        assert rename_resp2.rename_new_phys_reg[0].index == 8

    def test_pin_counter_not_decremented_in_cl(self):
        """CL model does not decrement pin counter (CONTEXT.md item 14).

        The spec (Section 4.2) describes decrement as intended RTL
        behavior.  The CL keeps the counter unchanged (dead code path).
        This test documents the implementation gap.
        """
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # Set pin_count > 0 (simulating PhysRegFile's increment in RTL)
        rmap._state_pin_count[0][0][0] = 2

        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        rmap.rename_bundle(lookup_req, rename_req, 0)
        rmap.sim_tick()

        # Pin counter should NOT be decremented (CL implementation gap).
        # The spec describes decrement as RTL behavior; CL does not implement it.
        assert rmap.get_pin_count(0, 0, 0) == 2


class TestCanRename:
    """Spec Section 4.5: Capacity check."""

    def test_can_rename_when_free_regs_available(self):
        """FreeList has free regs → can_rename should pass."""
        rmap = make_rename_map()
        assert not rmap.is_class_empty(0)  # Int has free regs

    def test_can_rename_fails_when_empty(self):
        """FreeList empty → can_rename should fail."""
        rmap = make_rename_map()
        # CC class has 0 phys regs → always empty
        assert rmap.is_class_empty(6)
