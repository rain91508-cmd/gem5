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
    """Create a bulk CommitRenameMapReq carrying ONE entry.

    Bulk one-call-per-cycle protocol (user ruling 2026-09-28): the
    request vectors are N_commit-wide; this helper fills entry 0 and
    sets cmt_map_count = 1.
    """
    from o3.interfaces.commit_renamemap_ifc import CommitRenameMapReq

    req = CommitRenameMapReq()
    req.cmt_map_set_req_valid = True
    req.cmt_map_count = 1
    req.cmt_map_arch_reg[0] = arch_reg
    req.cmt_map_phys_reg[0] = phys_reg
    req.cmt_map_is_commit[0] = is_commit
    return req


def make_ckpt_save_req(slot_id, tid=0, seqnum=0, rob_idx=0, gen=0):
    """Create a RenameMapCheckpointSaveReq.

    P8 (plan-set 2026-09-25, ruling D7): ``rob_idx`` and ``gen`` carry
    the checkpoint TAG (rob_idx, gen) the restore CAM ranks by extended
    distance; ``seqnum`` is diagnostic payload.
    """
    from o3.interfaces.renamemap_checkpoint_ifc import RenameMapCheckpointSaveReq

    return RenameMapCheckpointSaveReq(
        rmap_ckpt_save_valid=True,
        rmap_ckpt_id=slot_id,
        rmap_ckpt_tid=tid,
        rmap_ckpt_seqnum=seqnum,
        rmap_ckpt_rob_idx=rob_idx,
        rmap_ckpt_gen=gen,
    )


def make_ckpt_restore_req(
    slot_id, tid=0, seqnum=0, rob_idx=0, alloc_ptr=0, gen=0,
    boundary_prev=False, boot_squash=False,
):
    """Create a RenameMapCheckpointRestoreReq.

    The seqnum parameter is the squash-point seqnum (SQ); since P8 it is
    diagnostic only (Phase 2/3 classification input).  The CAM key is the
    wrap-proof (unoffset instr slot ``rob_idx``, ``boundary_prev``) pair
    (P6, 2026-11-20 Q1) ranked against the checkpoint tags with the
    window state (``alloc_ptr`` = A, ``gen`` = current generation).
    ``boot_squash`` is the DISTINCT empty-ROB/boot request case whose only
    valid restore is the boot snapshot.  The slot_id is kept for backward
    compatibility but is ignored by the CAM-based restore.
    """
    from o3.interfaces.renamemap_checkpoint_ifc import RenameMapCheckpointRestoreReq

    return RenameMapCheckpointRestoreReq(
        rmap_ckpt_restore_valid=True,
        rmap_ckpt_restore_id=slot_id,
        rmap_ckpt_restore_tid=tid,
        rmap_ckpt_restore_seqnum=seqnum,
        rmap_ckpt_restore_rob_idx=rob_idx,
        rmap_ckpt_restore_boundary_prev=boundary_prev,
        rmap_ckpt_restore_boot_squash=boot_squash,
        rmap_ckpt_restore_alloc_ptr=alloc_ptr,
        rmap_ckpt_restore_gen=gen,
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
    """Spec Section 4.3: commit setEntry updates arch_map only.

    Note: Spec §4.3 setEntry() pseudo-code writes spec_map
    unconditionally, but that models a shared-port RTL design where
    commit and squash-recovery share a single SRAM write port and
    rename's write is discarded on conflict.  In the PyMTL3 CL model,
    rename_bundle writes spec_map directly (no discard mechanism), so
    a commit-time spec_map write would clobber younger speculative
    writes.  Commit therefore writes arch_map only; spec_map is owned
    by rename.
    """

    def test_commit_updates_arch_map_only(self):
        """Commit setEntry with is_commit=True updates arch_map only.

        spec_map is NOT updated by commit — rename is the sole writer
        of speculative state during normal operation.
        """
        rmap = make_rename_map()
        from o3.interfaces.types import RegId, PhysRegId

        new_phys = PhysRegId(reg_class=0, index=50, flat_index=50)
        req = make_commit_req(
            RegId(reg_class=0, index=0), new_phys, is_commit=True
        )
        rmap.commit_set_req(req, 0)
        rmap.sim_tick()

        # arch_map should be updated; spec_map should be unchanged
        # (spec_map is owned by rename, not commit).
        assert rmap.get_arch_map_entry(0, 0, 0).index == 50
        assert rmap.get_spec_map_entry(0, 0, 0).index == 0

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


class TestCommitSetReqOldPhysReg:
    """Spec Section 2.2 (M6 Option B, ADR 0005): write-with-acknowledgment."""

    def test_commit_set_req_returns_old_phys_reg(self):
        """commit_set_req returns the OLD phys reg from arch_map (M6 Option B).

        Spec Section 2.2: when Commit issues cmt_map_set_req, RenameMap
        returns cmt_map_old_phys_reg[0] containing the old mapping before
        the update, so Commit can free it without a dedicated read port.
        """
        rmap = make_rename_map()
        from o3.interfaces.types import RegId, PhysRegId

        # arch_map[0][0][0] is initialized to phys reg (class=0, index=0)
        old_entry = rmap.get_arch_map_entry(0, 0, 0)
        assert old_entry.index == 0

        # Commit a new phys reg for arch reg (class=0, index=0)
        new_phys = PhysRegId(reg_class=0, index=50, flat_index=50)
        req = make_commit_req(
            RegId(reg_class=0, index=0), new_phys, is_commit=True
        )
        resp = rmap.commit_set_req(req, 0)

        # The response should carry the old phys reg
        assert resp.cmt_map_set_ack
        assert resp.cmt_map_old_phys_reg[0].reg_class == 0
        assert resp.cmt_map_old_phys_reg[0].index == 0  # The old mapping


class TestCheckpointSaveMetadata:
    """Spec Section 3.4, 4.8 (ADR 0005): checkpoint metadata storage."""

    def test_checkpoint_save_stores_metadata(self):
        """Checkpoint save stores seqnum, tid, and valid per slot.

        Spec Section 3.4 (ADR 0005): ckpt_seqNum, ckpt_tid, ckpt_valid
        are stored per slot for CAM-driven restore lookup.
        """
        rmap = make_rename_map()

        # Save checkpoint with seqnum=100, tid=0, slot=0
        rmap.checkpoint_save(make_ckpt_save_req(0, tid=0, seqnum=100))
        rmap.sim_tick()

        # Verify per-slot metadata
        assert rmap.is_ckpt_valid(0)
        assert rmap.get_ckpt_seqnum(0) == 100
        assert rmap.get_ckpt_tid(0) == 0

    def test_checkpoint_save_done_pulse(self):
        """Save done is a one-cycle pulse."""
        rmap = make_rename_map()
        rmap.checkpoint_save(make_ckpt_save_req(0, tid=0, seqnum=10))
        assert not rmap.is_save_done()
        rmap.sim_tick()
        assert rmap.is_save_done()
        rmap.sim_tick()
        assert not rmap.is_save_done()


class TestCheckpointRestoreCAMLookup:
    """Spec Section 4.6 Phase 1 (ADR 0005): CAM-driven restore lookup."""

    def test_checkpoint_restore_cam_lookup(self):
        """CAM lookup finds the youngest checkpoint at-or-older-than B.

        Spec Section 4.6 Phase 1 step 1, P8 re-key (plan-set 2026-09-25
        ruling D7): parallel CAM lookup across all NumCheckpoints slots;
        qualify valid AND tid AND ext(tag) >= ext(B), select MIN extended
        distance (the youngest qualifying checkpoint — reproduces the old
        largest-ckpt_seqnum-<=-SQ selection).  Tags here use rob_idx ==
        seqnum, gen 0, A = 101 (alloc ptr past every tag).
        """
        rmap = make_rename_map()
        from o3.interfaces.types import RegId

        # Save 3 checkpoints with different spec_map states and seqnums.
        # Initial: spec_map[0][0][0].index == 0
        rmap.checkpoint_save(
            make_ckpt_save_req(0, tid=0, seqnum=10, rob_idx=10)
        )
        rmap.sim_tick()

        # Rename to change spec_map[0][0][0] → index 8
        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        rmap.rename_bundle(lookup_req, rename_req, 0)
        rmap.sim_tick()
        assert rmap.get_spec_map_entry(0, 0, 0).index == 8

        # Save checkpoint at slot 1, seqnum=50 (captures index=8)
        rmap.checkpoint_save(
            make_ckpt_save_req(1, tid=0, seqnum=50, rob_idx=50)
        )
        rmap.sim_tick()

        # Rename again → index 9
        lookup_req2 = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req2 = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        rmap.rename_bundle(lookup_req2, rename_req2, 0)
        rmap.sim_tick()
        assert rmap.get_spec_map_entry(0, 0, 0).index == 9

        # Save checkpoint at slot 2, seqnum=100 (captures index=9)
        rmap.checkpoint_save(
            make_ckpt_save_req(2, tid=0, seqnum=100, rob_idx=100)
        )
        rmap.sim_tick()

        # Rename again → index 10
        lookup_req3 = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req3 = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        rmap.rename_bundle(lookup_req3, rename_req3, 0)
        rmap.sim_tick()
        assert rmap.get_spec_map_entry(0, 0, 0).index == 10

        # Restore with B=60 (boundary), A=101 → CAM should find slot 1
        # (tag rob_idx=50, the youngest at-or-older-than the boundary;
        # slot 2's tag rob_idx=100 is younger than B and does not
        # qualify).  spec_map should be restored to index=8.
        rmap.checkpoint_restore(
            make_ckpt_restore_req(0, tid=0, seqnum=60, rob_idx=60, alloc_ptr=101)
        )
        rmap.sim_tick()

        assert rmap.is_restore_done()
        assert rmap.get_spec_map_entry(0, 0, 0).index == 8

    def test_checkpoint_restore_invalidates_younger(self):
        """Restore invalidates younger checkpoints (LIFO for nested mispredict).

        Spec Section 4.6 Phase 1 step 4, Constraint 7.  P8 re-key (D7):
        after restoring the selected checkpoint, all slots m of the tid
        with ext(m) < ext(restored) (strictly NEWER tags) are
        invalidated.
        """
        rmap = make_rename_map()

        # Save 2 checkpoints: seqnum=50 (slot 0), seqnum=100 (slot 1)
        rmap.checkpoint_save(
            make_ckpt_save_req(0, tid=0, seqnum=50, rob_idx=50)
        )
        rmap.sim_tick()
        rmap.checkpoint_save(
            make_ckpt_save_req(1, tid=0, seqnum=100, rob_idx=100)
        )
        rmap.sim_tick()

        assert rmap.is_ckpt_valid(0)
        assert rmap.is_ckpt_valid(1)

        # Restore with B=80, A=101 → matches slot 0 (tag rob_idx=50,
        # youngest at-or-older-than B; slot 1's tag rob_idx=100 is newer
        # than B and does not qualify)
        rmap.checkpoint_restore(
            make_ckpt_restore_req(0, tid=0, seqnum=80, rob_idx=80, alloc_ptr=101)
        )
        rmap.sim_tick()

        assert rmap.is_restore_done()
        # Slot 0 should still be valid (the restored checkpoint)
        assert rmap.is_ckpt_valid(0)
        # Slot 1 (ext 1 < restored ext 51: strictly newer) invalidated
        assert not rmap.is_ckpt_valid(1)

    def test_checkpoint_restore_no_match_asserts(self):
        """A CAM miss is a construction/protocol error (#80 hardening).

        The pool cap (NumCheckpoints x Interval < 4 x partition) and the
        per-restore coverage re-arm make a miss impossible in a correct
        configuration.  The old silent "do not buffer, restore_done=False"
        path let the free walk run without a restore (DOUBLE-ALLOC), so it
        is replaced by an assert.
        """
        import pytest

        rmap = make_rename_map()

        # Save one checkpoint with seqnum=100 (tag rob_idx=100)
        rmap.checkpoint_save(
            make_ckpt_save_req(0, tid=0, seqnum=100, rob_idx=100)
        )
        rmap.sim_tick()

        # Restore with B=50, A=101 → no qualify (tag rob_idx=100 is
        # younger than the boundary; ext 1 < ext_B 51) → assert.
        with pytest.raises(AssertionError):
            rmap.checkpoint_restore(
                make_ckpt_restore_req(
                    0, tid=0, seqnum=50, rob_idx=50, alloc_ptr=101
                )
            )
            rmap.sim_tick()

        assert not rmap.is_restore_done()


class TestForwardReplayPhase2:
    """Spec Section 4.6 Phase 2 (ADR 0005): forward replay of surviving entries."""

    def test_forward_replay_phase2_set_entry(self):
        """After checkpoint restore, set_req replays surviving entries.

        Spec Section 4.6 Phase 2: walk surviving ROB entries
        (ckpt_seqNum < seqNum <= SQ) and apply setEntry(arch, newPhysReg)
        to spec_map.  This test verifies the set_req path works after
        a restore.
        """
        rmap = make_rename_map()
        from o3.interfaces.types import RegId, PhysRegId

        # Save checkpoint at slot 0, seqnum=10 (captures initial state)
        rmap.checkpoint_save(make_ckpt_save_req(0, tid=0, seqnum=10))
        rmap.sim_tick()

        # Rename to change spec_map[0][0][0] → index 8
        lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
        rename_req = make_rename_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
        )
        rmap.rename_bundle(lookup_req, rename_req, 0)
        rmap.sim_tick()
        assert rmap.get_spec_map_entry(0, 0, 0).index == 8

        # Restore → spec_map returns to initial state (index=0)
        rmap.checkpoint_restore(make_ckpt_restore_req(0, tid=0, seqnum=20))
        rmap.sim_tick()
        assert rmap.is_restore_done()
        assert rmap.get_spec_map_entry(0, 0, 0).index == 0

        # Phase 2 forward replay: use set_req to replay the surviving
        # rename entry (arch reg 0 → phys reg 8)
        replay_phys = PhysRegId(reg_class=0, index=8, flat_index=8)
        set_req = make_set_req(
            [True] + [False] * 15,
            [RegId(reg_class=0, index=0)] + [RegId()] * 15,
            [replay_phys] + [PhysRegId()] * 15,
        )
        rmap.set_req(set_req, 0)
        rmap.sim_tick()

        # spec_map should now reflect the replayed entry
        assert rmap.get_spec_map_entry(0, 0, 0).index == 8


class TestCircularNextFreeAllocation:
    """Spec Section 4.8 M8 (ADR 0005): circular-next-free slot allocation."""

    def test_circular_next_free_slot_allocation(self):
        """Circular-next-free pointer wraps around after NumCheckpoints saves.

        Spec Section 4.8 M8: slot pointer increments by 1 (modulo
        NumCheckpoints) after each save.
        """
        rmap = make_rename_map(num_checkpoints=8)

        # Initial next_free should be 0
        assert rmap.get_ckpt_next_free() == 0

        # Save 8 checkpoints (slots 0-7), verify pointer advances.
        # P8: distinct tags (rob_idx = seqnum) — the re-keyed duplicate
        # (tid, tag) assert would reject identical tags.
        for i in range(8):
            rmap.checkpoint_save(
                make_ckpt_save_req(i, tid=0, seqnum=i * 10, rob_idx=i * 10)
            )
            rmap.sim_tick()
            assert rmap.get_ckpt_next_free() == (i + 1) % 8

        # After 8 saves, pointer should have wrapped to 0
        assert rmap.get_ckpt_next_free() == 0

        # Save one more (9th) → pointer wraps to 1
        rmap.checkpoint_save(
            make_ckpt_save_req(0, tid=0, seqnum=80, rob_idx=80)
        )
        rmap.sim_tick()
        assert rmap.get_ckpt_next_free() == 1


def _bump_spec_map_int0(rmap, expected_index):
    """Rename arch int reg 0 to the FreeList's next phys reg.

    Bumps spec_map[0][0][0] by one allocation per call; the caller
    asserts the resulting index.  Used to make checkpoint snapshots
    distinguishable.
    """
    from o3.interfaces.types import RegId

    lookup_req = make_lookup_req([False] * 32, [RegId()] * 32)
    rename_req = make_rename_req(
        [True] + [False] * 15,
        [RegId(reg_class=0, index=0)] + [RegId()] * 15,
    )
    rmap.rename_bundle(lookup_req, rename_req, 0)
    rmap.sim_tick()
    assert rmap.get_spec_map_entry(0, 0, 0).index == expected_index


class TestP8RobIdxTagCAM:
    """P8 (plan-set 2026-09-25, ruling D7): rob_idx-keyed checkpoint tags.

    The restore CAM ranks checkpoint tags (rob_idx, gen) by the extended
    distance ext = genDelta * M + age, genDelta = (cur_gen - tag.gen)
    mod 4, age = (A - tag.rob_idx) mod M, with A/cur_gen/B supplied on
    the restore request.  Qualify ext(m) >= ext(B) (B included — the
    original `<=' semantics), select MIN ext (the youngest qualifying
    checkpoint — the original max-seqnum select).  An out-of-window tag
    (genDelta >= 1) has ext >= M and can never outrank an in-window one.
    """

    def test_restore_no_valid_slots_cam_miss_asserts(self):
        """Forced CAM miss (no valid slot for the tid) asserts.

        #80 hardening: the old replay-all fallback freed without a
        restore.  tid=1 has no checkpoints (the boot seed belongs to
        tid 0), so the restore is a protocol error.
        """
        import pytest

        rmap = make_rename_map()
        before = rmap.get_spec_map_entry(0, 0, 0)

        with pytest.raises(AssertionError):
            rmap.checkpoint_restore(
                make_ckpt_restore_req(
                    0, tid=1, seqnum=20, rob_idx=20, alloc_ptr=21
                )
            )
            rmap.sim_tick()

        assert not rmap.is_restore_done()
        assert rmap.get_spec_map_entry(0, 0, 0) is before

    def test_distance_ordering_selects_youngest_qualifying(self):
        """In-window tags: min extended distance wins among qualifiers.

        Two in-window tags at rob_idx 30 (older) and 60 (younger);
        boundary B=40 (A=101): only the older tag qualifies (age 71 >=
        ext_B 61; the younger's age 11 < 61 is NEWER than B) and is
        selected — reproducing the old max-seqnum<=SQ selection.
        """
        rmap = make_rename_map()

        # Save slot 1 at tag rob_idx=30 (captures index 0)
        rmap.checkpoint_save(
            make_ckpt_save_req(1, tid=0, seqnum=30, rob_idx=30)
        )
        rmap.sim_tick()
        # Save slot 2 at tag rob_idx=60 (captures index 8)
        _bump_spec_map_int0(rmap, 8)
        rmap.checkpoint_save(
            make_ckpt_save_req(2, tid=0, seqnum=60, rob_idx=60)
        )
        rmap.sim_tick()

        # Restore with B=40, A=101 → slot 1 (the only qualifier)
        rmap.checkpoint_restore(
            make_ckpt_restore_req(0, tid=0, seqnum=40, rob_idx=40, alloc_ptr=101)
        )
        rmap.sim_tick()

        assert rmap.is_restore_done()
        assert rmap.get_spec_map_entry(0, 0, 0).index == 0

    def test_d7_out_of_window_tag_never_outranks_in_window(self):
        """D7 alias case: a tag older than one window must NOT win.

        With M=8: an ancient tag (rob_idx 5, gen 0 — one full window plus
        one behind A=6, raw age 1) sits next to an in-window tag
        (rob_idx 2, gen 1 — raw age 4).  Raw-age ranking would pick the
        ancient tag (the wrap-alias hole); the extended distance ranks it
        genDelta*M = 8+1 = 9 vs the in-window 4, so the in-window tag
        wins.
        """
        rmap = make_rename_map(cfg_rob_max_entries=8)

        # Save slot 1: tag (rob_idx 5, gen 0) — captures index 0
        rmap.checkpoint_save(
            make_ckpt_save_req(1, tid=0, seqnum=5, rob_idx=5, gen=0)
        )
        rmap.sim_tick()
        # Save slot 2: tag (rob_idx 2, gen 1) — captures index 8
        _bump_spec_map_int0(rmap, 8)
        rmap.checkpoint_save(
            make_ckpt_save_req(2, tid=0, seqnum=6, rob_idx=2, gen=1)
        )
        rmap.sim_tick()

        # Restore at A=6, cur_gen=1, B=6: ext(slot1) = 1*8 + 1 = 9,
        # ext(slot2) = 0*8 + 4 = 4 → MIN is slot 2 (in-window).
        rmap.checkpoint_restore(
            make_ckpt_restore_req(0, tid=0, seqnum=6, rob_idx=6, alloc_ptr=6, gen=1)
        )
        rmap.sim_tick()

        assert rmap.is_restore_done()
        # The IN-WINDOW tag's snapshot (index 8), not the ancient one's (0)
        assert rmap.get_spec_map_entry(0, 0, 0).index == 8

    def test_younger_invalidation_by_extended_distance(self):
        """Younger-checkpoint invalidation ranks by extended distance.

        With M=8, five tags at A=6, gen=1: (5, gen 0) ext 9,
        (2, gen 1) ext 4, (4, gen 1) ext 2, (3, gen 1) ext 3,
        (5, gen 1) ext 1.  Restoring at B=4 (ext_B 2) selects ext 2
        (rob_idx 4, gen 1, slot 3); the strictly-newer tag ext 1
        (rob_idx 5, gen 1, slot 5 — younger than the boundary, so it
        failed the CAM qualifier) is invalidated; the older tags
        (ext 3, 4, 9) survive.
        """
        rmap = make_rename_map(cfg_rob_max_entries=8)

        rmap.checkpoint_save(
            make_ckpt_save_req(1, tid=0, seqnum=1, rob_idx=5, gen=0)
        )
        rmap.sim_tick()
        _bump_spec_map_int0(rmap, 8)
        rmap.checkpoint_save(
            make_ckpt_save_req(2, tid=0, seqnum=2, rob_idx=2, gen=1)
        )
        rmap.sim_tick()
        _bump_spec_map_int0(rmap, 9)
        rmap.checkpoint_save(
            make_ckpt_save_req(3, tid=0, seqnum=3, rob_idx=4, gen=1)
        )
        rmap.sim_tick()
        _bump_spec_map_int0(rmap, 10)
        rmap.checkpoint_save(
            make_ckpt_save_req(4, tid=0, seqnum=4, rob_idx=3, gen=1)
        )
        rmap.sim_tick()
        _bump_spec_map_int0(rmap, 11)
        rmap.checkpoint_save(
            make_ckpt_save_req(5, tid=0, seqnum=5, rob_idx=5, gen=1)
        )
        rmap.sim_tick()

        for m in (1, 2, 3, 4, 5):
            assert rmap.is_ckpt_valid(m)

        # Restore at A=6, cur_gen=1, B=4 (ext_B 2) → slot 5 (ext 1) is
        # NEWER than the boundary and fails the CAM qualifier; slot 3
        # (ext 2) is the youngest qualifier and is restored.
        rmap.checkpoint_restore(
            make_ckpt_restore_req(0, tid=0, seqnum=7, rob_idx=4, alloc_ptr=6, gen=1)
        )
        rmap.sim_tick()

        assert rmap.is_restore_done()
        # Slot 5 (ext 1 < restored ext 2: strictly newer) invalidated
        assert not rmap.is_ckpt_valid(5)
        # Older tags (ext 3, 4, 9) and the restored slot survive
        assert rmap.is_ckpt_valid(1)
        assert rmap.is_ckpt_valid(2)
        assert rmap.is_ckpt_valid(3)
        assert rmap.is_ckpt_valid(4)
        # Restored spec_map is slot 3's snapshot (index 9)
        assert rmap.get_spec_map_entry(0, 0, 0).index == 9

    def test_capped_pool_ranks_across_a_full_generation_rotation(self):
        """#80 CAM age: a capped pool (47 x 16 = 752 < 4 x 192) rotated
        through the full 2-bit window still ranks the newest checkpoint.

        Tags are saved at the mandatory interval (16 instructions) from
        position 100 for 47 saves.  The newest tag is 16 behind the restore
        pointer A=84/gen=0; the oldest (752 behind) has the SAME 2-bit gen
        (a full 4-window alias) and computes ext = A - rob = -16, which is
        newer than A and therefore NOT a qualifier.  The CAM selects the
        newest tag, proving the pool cap keeps every live tag's extended
        distance in the meaningful range.
        """
        from o3.params import O3Params as P

        rmap = make_rename_map(
            num_checkpoints=P.MaxCheckpoints
        )  # capped default: 47 slots
        assert P.MaxCheckpoints == 47
        assert (
            P.MaxCheckpoints * P.SquashCheckpointInterval
            < P.CheckpointWindowCount * P.ROBPartitionSize
        )

        base = 100
        for i in range(P.MaxCheckpoints):
            pos = base + i * P.SquashCheckpointInterval
            rmap.checkpoint_save(
                make_ckpt_save_req(
                    i,
                    tid=0,
                    seqnum=i,  # diagnostic marker only
                    rob_idx=pos % P.ROBSize,
                    gen=(pos // P.ROBSize) & 0x3,
                )
            )
            rmap.sim_tick()
            assert rmap.is_ckpt_valid(i)

        end = base + P.MaxCheckpoints * P.SquashCheckpointInterval
        resp = rmap.checkpoint_restore(
            make_ckpt_restore_req(
                0,
                tid=0,
                seqnum=9999,  # diagnostic only
                rob_idx=end % P.ROBSize,
                alloc_ptr=end % P.ROBSize,
                gen=(end // P.ROBSize) & 0x3,
            )
        )
        assert resp is not None and resp.rmap_ckpt_restore_found
        # Newest tag (slot 46, 16 instructions old), not the gen-aliased
        # ancient slot 0 (which ranks as newer than A and is disqualified).
        assert resp.rmap_ckpt_restore_slot == P.MaxCheckpoints - 1
        rmap.sim_tick()
        assert rmap.is_restore_done()
        assert rmap.get_spec_map_entry(0, 0, 0) is not None

    def test_trap_reseed_resets_next_free_first_save_overwrites(self):
        """Post-trap re-seed: next_free reset to 0; first save overwrites
        the boot seed (plan-set boot-slot fix)."""
        rmap = make_rename_map()

        # Two saves advance next_free to 2
        rmap.checkpoint_save(
            make_ckpt_save_req(0, tid=0, seqnum=10, rob_idx=10)
        )
        rmap.sim_tick()
        rmap.checkpoint_save(
            make_ckpt_save_req(1, tid=0, seqnum=20, rob_idx=20)
        )
        rmap.sim_tick()
        assert rmap.get_ckpt_next_free() == 2

        # Trap squash arch_map_restore → inval-all + slot-0 re-seed +
        # next_free reset to 0
        from o3.interfaces.renamemap_checkpoint_ifc import RenameMapArchRestoreReq

        rmap.arch_map_restore(RenameMapArchRestoreReq(rmap_arch_restore_tid=0))
        rmap.sim_tick()

        assert rmap.get_ckpt_next_free() == 0
        # Boot seed re-established in slot 0 with the DISTINCT boot tag
        # (P6 2026-11-20 Q1 hardening: sentinel rob_idx -1 + boot flag,
        # never the collidable (rob_idx 0, gen 0))
        assert rmap.is_ckpt_valid(0)
        assert rmap.get_ckpt_robidx(0) == -1
        assert rmap.get_ckpt_gen(0) == 0
        assert not rmap.is_ckpt_valid(1)

        # The FIRST post-reseed save overwrites slot 0 (the boot seed)
        rmap.checkpoint_save(
            make_ckpt_save_req(
                0, tid=0, seqnum=30, rob_idx=30, gen=1
            )
        )
        rmap.sim_tick()
        assert rmap.is_save_done()
        assert rmap.get_ckpt_next_free() == 1
        assert rmap.get_ckpt_robidx(0) == 30
        assert rmap.get_ckpt_gen(0) == 1

    def test_slot0_duplicate_save_exempt(self):
        """Slot 0 is exempt from the duplicate-(tid, tag) save assert.

        P6 (2026-11-20 Q1 hardening) gave the boot seed a DISTINCT tag
        (boot flag + sentinel rob_idx -1), so its old (rob_idx 0, gen 0)
        collision with the first instruction's save is gone by tag; the
        slot-0 exemption is retained as belt-and-braces and must not
        reject such a save.
        """
        rmap = make_rename_map()

        # Boot seed in slot 0 holds the DISTINCT boot tag (sentinel
        # rob_idx -1).  Saving a (0, gen 0) real tag into slot 1 must NOT
        # trip the duplicate assert.
        rmap.checkpoint_save(
            make_ckpt_save_req(1, tid=0, seqnum=0, rob_idx=0, gen=0)
        )
        rmap.sim_tick()
        assert rmap.is_save_done()
        assert rmap.is_ckpt_valid(1)
        assert rmap.get_ckpt_robidx(1) == 0
        assert rmap.get_ckpt_gen(1) == 0

    def test_duplicate_tag_assert_still_fires(self):
        """The re-keyed duplicate-(tid, tag) assert still fires for two
        non-boot-slot saves with identical tags."""
        import pytest

        rmap = make_rename_map()

        rmap.checkpoint_save(
            make_ckpt_save_req(2, tid=0, seqnum=50, rob_idx=50, gen=1)
        )
        rmap.sim_tick()
        assert rmap.is_ckpt_valid(2)

        # Same tag into a different (non-zero) slot → assert
        with pytest.raises(AssertionError):
            rmap.checkpoint_save(
                make_ckpt_save_req(3, tid=0, seqnum=51, rob_idx=50, gen=1)
            )
            rmap.sim_tick()


class TestP6WrapProofBoundaryKey:
    """P6 (2026-11-20, grill Q1): wrap-proof restore-CAM boundary key.

    The boundary rank uses the SAME law as the ROB walk:
    ``ext_b = (A - instr) mod M + prev`` on the (unoffset instr slot,
    boundary_prev) pair — the retired #80 ``B_raw < 0 -> clamp to 0``
    rule aliased a slot-0-wrap boundary onto the killed trigger's own
    checkpoint (ma_data DOUBLE-ALLOC).  The empty-ROB/boot squash is a
    DISTINCT request case whose only valid restore is the boot snapshot
    (max-oldness sentinel rank), never rank-clamped.
    """

    def test_slot0_wrap_mem_violation_restores_strictly_older(self):
        """Mem-violation squash with the trigger at ROB slot 0 (ring just
        wrapped) and a trigger-owned checkpoint present: the restore must
        pick the strictly-older checkpoint.

        With M=8: the ring just wrapped (cur_gen=1, A=2); the trigger load
        sits at slot 0 with include_squash_inst=True (prev=1), so the
        boundary rank is (2 - 0) mod 8 + 1 = 3.  The trigger-owned
        checkpoint (tag (0, 1), ext 2) is strictly younger than the
        boundary and must NOT qualify; the strictly-older checkpoint
        (tag (6, 0), ext 4) must be selected.  Under the retired #80
        clamp (B=-1 -> 0, ext_b=2) the trigger's own checkpoint won the
        equality-included tie and was wrongly restored.
        """
        rmap = make_rename_map(cfg_rob_max_entries=8)

        # Strictly-older checkpoint (tag rob_idx=6, gen=0) — captures the
        # initial map (index 0).
        rmap.checkpoint_save(
            make_ckpt_save_req(1, tid=0, seqnum=60, rob_idx=6, gen=0)
        )
        rmap.sim_tick()
        # Rename -> index 8; the trigger-owned checkpoint (the interval
        # save at the trigger) at slot 0/gen 1 (ring just wrapped).
        _bump_spec_map_int0(rmap, 8)
        rmap.checkpoint_save(
            make_ckpt_save_req(2, tid=0, seqnum=2, rob_idx=0, gen=1)
        )
        rmap.sim_tick()
        # Post-trigger rename -> index 9 (must NOT appear after restore).
        _bump_spec_map_int0(rmap, 9)

        # Mem-violation squash: trigger at slot 0, include_squash_inst=True
        # -> (instr=0, prev=1), A=2, cur_gen=1.
        rmap.checkpoint_restore(
            make_ckpt_restore_req(
                0, tid=0, seqnum=2, rob_idx=0, alloc_ptr=2, gen=1,
                boundary_prev=True,
            )
        )
        rmap.sim_tick()

        assert rmap.is_restore_done()
        # The STRICTLY-OLDER checkpoint's snapshot (index 0), not the
        # trigger-owned one's (8).
        assert rmap.get_spec_map_entry(0, 0, 0).index == 0

    def test_empty_rob_boot_squash_restores_boot_snapshot(self):
        """Empty-ROB boot squash restores the boot snapshot.

        The DISTINCT request case (``boot_squash`` / instr<0 no-anchor
        sentinel): "squash everything", whose ONLY valid restore is the
        boot snapshot — even when a valid real checkpoint exists, its
        trigger has retired and restoring it would revert committed
        renames.  Qualified at max oldness via the explicit boot tag /
        sentinel rank; never rank-clamped.
        """
        rmap = make_rename_map(cfg_rob_max_entries=8)

        # A stale-but-valid real checkpoint (tag (5, 0)) whose content is
        # distinguishable from the boot snapshot (initial map).
        _bump_spec_map_int0(rmap, 8)
        rmap.checkpoint_save(
            make_ckpt_save_req(1, tid=0, seqnum=50, rob_idx=5, gen=0)
        )
        rmap.sim_tick()
        _bump_spec_map_int0(rmap, 9)

        # Empty-ROB squash: no live anchor (instr=-1) + explicit
        # boot-squash flag.
        rmap.checkpoint_restore(
            make_ckpt_restore_req(
                0, tid=0, seqnum=0, rob_idx=-1, alloc_ptr=9, gen=0,
                boot_squash=True,
            )
        )
        rmap.sim_tick()

        assert rmap.is_restore_done()
        # The BOOT snapshot (initial map, index 0), not the real
        # checkpoint's (8).
        assert rmap.get_spec_map_entry(0, 0, 0).index == 0
        # The real checkpoint is strictly younger than the boot snapshot
        # -> invalidated by the restore.
        assert not rmap.is_ckpt_valid(1)
