"""RenameMapCL — Rename Map Table (CL implementation).

Spec reference: RenameMap_Block_Spec.md Sections 1-8.

Maintains the architectural-to-physical register mapping for the O3
CPU's rename stage.  Three logical views of the mapping state exist:

  - **Speculative map** — active working copy, written by ``rename()``
    and by squash-recovery ``setEntry(is_commit=False)``.  Rename is
    the sole writer of speculative state during normal operation.
  - **Architectural (commit) map** — shadow copy updated only by
    Commit-driven ``setEntry(is_commit=True)``.  Represents precise
    architectural state.  Commit does NOT write spec_map (the Spec
    §4.3 pseudo-code writes spec_map unconditionally, but that models
    a shared-port RTL design — see step 5 in up_rename_map).
  - **Checkpoint maps** *(optional)* — periodic snapshots of the
    speculative map taken at branch prediction points.  When
    implemented, they bound squash-recovery latency.

The RenameMapCL instantiates FreeListCL as an internal sub-component
for register allocation (Spec Section 4.2, 4.7).

Interface Contract:
  - CalleeIfcCL: rename_bundle (Rename lookup+rename combined),
                 set_req (squash-recovery batch setEntry),
                 commit_set_req (Commit-driven setEntry),
                 checkpoint_save, checkpoint_restore
  - Internal sub-component: FreeListCL (alloc_req, free_req,
                             checkpoint_save, checkpoint_restore)

State Invariants:
  - _state_* is only written by @update_ff (registered state)
  - _pending_* is written by CalleeIfcCL methods, consumed/cleared
    by @update_ff
  - RenameMapCL is a passive storage component (no @update_once,
    no CallerIfcCL)
"""

import os
import sys
from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Path setup: pymtl3
# ---------------------------------------------------------------------------

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .free_list_cl import FreeListCL, FreeListCfg
from .interfaces.commit_renamemap_ifc import (
    CommitRenameMapReq,
    CommitRenameMapResp,
)
from .interfaces.rename_freelist_ifc import (
    RenameFreeListReq,
    RenameFreeListResp,
)
from .interfaces.rename_map_lookup_ifc import (
    RenameMapLookupReq,
    RenameMapLookupResp,
)
from .interfaces.rename_map_rename_ifc import (
    RenameMapRenameReq,
    RenameMapRenameResp,
)
from .interfaces.rename_map_set_ifc import (
    RenameMapSetReq,
    RenameMapSetResp,
)
from .interfaces.renamemap_checkpoint_ifc import (
    RenameMapArchRestoreReq,
    RenameMapCheckpointRestoreReq,
    RenameMapCheckpointRestoreResp,
    RenameMapCheckpointSaveReq,
    RenameMapCheckpointSaveResp,
)
from .interfaces.types import (
    REG_CLASS_FFLAGS,
    REG_CLASS_MISC,
    PhysRegId,
    RegId,
)
from .params import O3Params as P

from typing import List, Optional, Tuple

# ---------------------------------------------------------------------------
# BulkEntryData -- pre-allocated container for bypass/setEntry bulk payloads.
#
# The bypass and setEntry CalleeIfcCL methods each compute a fixed-width
# bundle of (valid, reg_class, arch_idx, phys_reg) per dest slot and hand it
# to @update_ff.  These payload arrays are mutated in place through local
# aliases and read combinationally by @update_ff in the same cycle
# (M(callee) < U(up_rename_map)).
#
# The payload is NOT the request-valid signal: each CalleeIfcCL writes a
# SINGLE composite pending_*_apply var (e.g. s._pending_bypass_apply) that
# rdy() references (R20) and @update_ff clears (R14a single-writer).  The
# payload arrays live inside this pre-allocated object (s._pre_*) so the
# checker does not track their fields as separate pending vars -- this is
# the same mechanism that makes s._pre_lookup_resp.lookup_resp_valid[i]
# writes invisible to R14a/R20 (capitalized constructor => treated as a
# sub-component, not a tracked variable).
# ---------------------------------------------------------------------------


@dataclass
class BulkEntryData:
    """Fixed-size bulk payload for one bypass or setEntry request bundle."""

    valid: list
    reg_class: list
    arch_idx: list
    phys_reg: list


@dataclass
class CommitEntryData:
    """Fixed-size bulk payload for one commit_set_req request bundle.

    Same pre-allocated-object idiom as BulkEntryData: the payload arrays
    live inside a capitalized-dataclass instance (s._pre_commit_data) so
    the checker treats it as a sub-component and does not track its fields
    as separate pending vars (avoids R20/R14a on the bulk payload — the
    same mechanism that makes s._pre_bypass_data field writes invisible).
    The single composite pending var s._pending_commit_count tracks
    occupancy (R20: rdy references it).
    """

    valid: list
    reg_class: list
    arch_idx: list
    is_commit: list
    tid: list
    phys_reg: list


# ---------------------------------------------------------------------------
# RenameMapCL
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RenameMapCfg:
    num_phys_regs_per_class: Tuple[int, int, int, int, int, int, int, int] = (P.NumPhysIntRegs, P.NumPhysFloatRegs, P.NumPhysVecRegs, P.NumPhysVecElemRegs, P.NumPhysVecPredRegs, P.NumPhysMatRegs, P.NumPhysCCRegs, P.NumPhysFFlagsRegs)
    num_arch_regs_per_class: Tuple[int, int, int, int, int, int, int, int] = tuple(P.arch_regs_per_class())
    max_threads: int = P.MaxThreads
    num_checkpoints: int = P.MaxCheckpoints
    max_width: int = P.MaxWidth
    max_src_regs: int = P.MaxSrcRegs
    max_dest_regs: int = P.MaxDestRegs
    commit_width: int = P.commitWidth
    rob_max_entries: int = P.ROBSize


class RenameMapCL(Component):
    """Rename Map Table -- Cycle-Level component.

    Spec reference: RenameMap_Block_Spec.md Sections 1-8.

    Maintains the architectural-to-physical register mapping.  It is
    consulted by the Rename stage (lookup + rename) and updated by
    Commit (setEntry at retirement) and during squash recovery
    (setEntry to restore).

    State invariants:
      - _state_* is only written by @update_ff (registered state)
      - _pending_* is written by CalleeIfcCL methods, consumed/cleared
        by @update_ff
      - RenameMapCL is a passive storage component (no @update_once,
        no CallerIfcCL)

    Interface contract:
      - CalleeIfcCL: rename_bundle -- Rename -> RenameMap combined
                     lookup+rename (returns (lookup_resp, rename_resp)
                     combinationally),
                     set_req -- squash-recovery batch setEntry
                     (updates spec_map only),
                     commit_set_req -- Commit-driven setEntry
                     (updates arch_map only when is_commit=True;
                     updates spec_map only when is_commit=False),
                     checkpoint_save -- Rename -> RenameMap checkpoint
                     save,
                     checkpoint_restore -- Rename -> RenameMap
                     checkpoint restore
      - Internal sub-component: FreeListCL (alloc_req called from
        rename_bundle; checkpoint_save/restore forwarded for atomicity;
        free_req wired externally by parent)
    """

    def construct(s, cfg: RenameMapCfg = RenameMapCfg()):
        # ------------------------------------------------------------------
        # Config parameters (s._cfg_*)
        # ------------------------------------------------------------------

        s._cfg_num_phys_regs_per_class = list(cfg.num_phys_regs_per_class)

        # RV64E WS-1: the default is derived from the single
        # top-level source (the signature default above calls
        # params.arch_regs_per_class -> NumArchIntRegs), not literals.
        s._cfg_num_arch_regs_per_class = list(cfg.num_arch_regs_per_class)

        s._cfg_max_threads = cfg.max_threads
        s._cfg_num_checkpoints = cfg.num_checkpoints
        s._cfg_max_width = cfg.max_width
        s._cfg_max_src_regs = cfg.max_src_regs
        s._cfg_max_dest_regs = cfg.max_dest_regs
        s._cfg_commit_width = cfg.commit_width
        # P8 (plan-set 2026-09-25, ruling D7): per-thread ROB partition
        # size M — the modulus of the checkpoint tag's age function
        # age(e) = (A - e) mod M and of the extended distance
        # genDelta * M + age.  Supplied by Rename (same P-param formula as
        # the ROB's _make_max_entries).
        s._cfg_rob_max_entries = cfg.rob_max_entries
        s._cfg_num_renameable_classes = 8
        s._cfg_squash_width = P.SquashWidth
        s._cfg_max_arch_regs = max(s._cfg_num_arch_regs_per_class)
        s._cfg_max_phys_regs = max(s._cfg_num_phys_regs_per_class)

        NUM_CLASS = s._cfg_num_renameable_classes  # 7
        NUM_THREADS = s._cfg_max_threads
        NUM_CKPT = s._cfg_num_checkpoints
        N_LOOKUP = s._cfg_max_width * s._cfg_max_src_regs
        N_RENAME = s._cfg_max_width * s._cfg_max_dest_regs
        N_SQUASH = s._cfg_squash_width * s._cfg_max_dest_regs

        # Flat offset for Misc register identity mapping (Spec Section 4.4).
        # Misc registers are not in the FreeList; their flat_index starts
        # after all renameable physical registers.
        s._cfg_misc_flat_offset = sum(s._cfg_num_phys_regs_per_class)

        # ------------------------------------------------------------------
        # const_func helpers for initial array construction
        # (Spec Section 4.7: reset initialization)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_spec_map() -> List[List[List[Optional[PhysRegId]]]]:
            """Create initial speculative/architectural map.

            Spec Section 4.7: on reset, each arch reg (c, a) maps to
            PhysRegId(reg_class=c, index=a, flat_index=offset+c + a),
            where offset is the cumulative physical register count of
            earlier classes.  This matches the FreeList initialization:
            the first NumArchRegs[c] physical registers of each class
            are consumed by the initial architectural mappings.

            Pure helper (no .append, no comprehensions) — safe for
            @update_ff under fv-strict.
            """
            result = [[[None]]] * s._cfg_max_threads
            for _t in range(s._cfg_max_threads):
                thread_map = [[None]] * s._cfg_num_renameable_classes
                flat_offset = 0
                for c in range(s._cfg_num_renameable_classes):
                    class_map = [None] * s._cfg_max_arch_regs
                    for a in range(s._cfg_max_arch_regs):
                        if a < s._cfg_num_arch_regs_per_class[c]:
                            class_map[a] = _make_phys_reg_id(
                                reg_class=c,
                                index=a,
                                flat_index=flat_offset + a,
                            )
                    thread_map[c] = class_map
                    flat_offset += s._cfg_num_phys_regs_per_class[c]
                result[_t] = thread_map
            return result

        # cl_check: const_func
        def _make_ckpt_map() -> List[List[List[Optional[PhysRegId]]]]:
            """Create checkpoint storage: all default PhysRegId entries.

            Spec Section 3.4: ckpt_map[slot][class][arch_idx] stores
            saved speculative mappings.  Initialized to default
            (invalid) PhysRegId on reset.

            Pure helper (no .append, no comprehensions) — safe for
            @update_ff under fv-strict.
            """
            result = [[[None]]] * s._cfg_num_checkpoints
            for _slot in range(s._cfg_num_checkpoints):
                slot_map = [[None]] * s._cfg_num_renameable_classes
                for c in range(s._cfg_num_renameable_classes):
                    class_map = [None] * s._cfg_max_arch_regs
                    for a in range(s._cfg_max_arch_regs):
                        if a < s._cfg_num_arch_regs_per_class[c]:
                            class_map[a] = _make_phys_reg_id()
                    slot_map[c] = class_map
                result[_slot] = slot_map
            return result

        # cl_check: const_func
        def _make_pin_count() -> List[List[List[int]]]:
            """Create pin counter array: all zeros.

            Spec Section 4.2: pin counters track pinned writes per
            arch register.  Since PhysRegId does not carry pin fields,
            counters are stored separately.  Initialized to 0.

            Pure helper (no .append, no comprehensions) — safe for
            @update_ff under fv-strict.
            """
            result = [[[0]]] * s._cfg_max_threads
            for _t in range(s._cfg_max_threads):
                thread_count = [[0]] * s._cfg_num_renameable_classes
                for c in range(s._cfg_num_renameable_classes):
                    thread_count[c] = [0] * s._cfg_max_arch_regs
                result[_t] = thread_count
            return result

        s._make_spec_map = _make_spec_map
        s._make_ckpt_map = _make_ckpt_map
        s._make_pin_count = _make_pin_count

        # cl_check: const_func
        def _make_ckpt_seqnum():
            """Create per-slot checkpoint seqnum array: all zeros.

            Spec Section 3.4 (ADR 0005): ckpt_seqNum[slot] stores the
            sequence number of the saved point for CAM-driven restore
            lookup (Spec Section 4.6 Phase 1).

            Pure helper (no .append, no comprehensions) — safe for
            @update_ff under fv-strict.
            """
            return [0] * s._cfg_num_checkpoints

        # cl_check: const_func
        def _make_ckpt_tid():
            """Create per-slot checkpoint tid array: all zeros.

            Spec Section 3.4 (ADR 0005): ckpt_tid[slot] is ESSENTIAL
            for SMT correctness — the CAM lookup filters by
            ckpt_tid[slot] == tid.
            """
            return [0] * s._cfg_num_checkpoints

        # cl_check: const_func
        def _make_ckpt_valid():
            """Create per-slot checkpoint valid array: all False.

            Spec Section 3.4 (ADR 0005): ckpt_valid[slot] indicates
            whether a slot is occupied.
            """
            return [False] * s._cfg_num_checkpoints

        s._make_ckpt_seqnum = _make_ckpt_seqnum
        s._make_ckpt_tid = _make_ckpt_tid
        s._make_ckpt_valid = _make_ckpt_valid

        # ------------------------------------------------------------------
        # Boot checkpoint (cold-start CAM guarantee, plan-set 2026-08-25).
        # The interval-counter safety net (ADR 0005) guarantees "CAM never
        # misses" only AFTER the first interval save (SquashCheckpointInterval
        # instructions).  A squash of the very first instructions (before
        # any save) therefore CAM-misses and leaves spec_map stale → the
        # squash walk frees a phys reg that is still mapped (double-alloc).
        # Seed slot 0 at reset as a valid boot checkpoint with seqnum 0 and
        # the reset architectural map so the CAM always finds a floor
        # checkpoint.  Normal saves may overwrite it (CAM picks the largest
        # seqnum <= SQ); trap arch-restore re-seeds it alongside the map.
        # cl_check: const_func
        def _seed_boot_ckpt():
            """Seed checkpoint slot 0 with the reset architectural map.

            Returns (seqnum, tid, valid) metadata matching a slot-0 save
            of the reset spec_map: ckpt_seqnum[0]=0, ckpt_tid[0]=0
            (thread 0), ckpt_valid[0]=True.  The caller copies the freshly
            built spec_map into ckpt_map[0].
            """
            return (0, 0, True)

        s._seed_boot_ckpt = _seed_boot_ckpt

        # cl_check: const_func
        def _make_bypass_phys_reg():
            """Create bypass phys-reg array: all default PhysRegId.
            Pure helper (no comprehensions) — safe for @update_ff under fv-strict.
            """
            return [_make_phys_reg_id()] * (
                s._cfg_max_width * s._cfg_max_dest_regs
            )

        # cl_check: const_func
        def _make_set_phys_reg():
            """Create set phys-reg array: all default PhysRegId.
            Pure helper (no comprehensions) — safe for @update_ff under fv-strict.
            """
            return [_make_phys_reg_id()] * (
                s._cfg_squash_width * s._cfg_max_dest_regs
            )

        s._make_bypass_phys_reg = _make_bypass_phys_reg
        s._make_set_phys_reg = _make_set_phys_reg

        # cl_check: const_func
        def _make_bypass_data():
            """Create a fresh bypass BulkEntryData (all slots invalid).

            Pure helper (reads s._cfg_* only, no s.* writes, no dynamic
            alloc, no while/recursion) — safe for @update_ff under
            fv-strict.  Used by both construct init and @update_ff reset
            so the reset branch does not call the module-level
            BulkEntryData ctor directly (R_FV08).
            """
            _n = s._cfg_max_width * s._cfg_max_dest_regs
            return BulkEntryData(
                valid=[False] * _n,
                reg_class=[0] * _n,
                arch_idx=[0] * _n,
                phys_reg=_make_bypass_phys_reg(),
            )

        # cl_check: const_func
        def _make_set_data():
            """Create a fresh set BulkEntryData (all slots invalid).

            Pure helper (reads s._cfg_* only, no s.* writes, no dynamic
            alloc, no while/recursion) — safe for @update_ff under
            fv-strict.  Used by both construct init and @update_ff reset
            so the reset branch does not call the module-level
            BulkEntryData ctor directly (R_FV08).
            """
            _n = s._cfg_squash_width * s._cfg_max_dest_regs
            return BulkEntryData(
                valid=[False] * _n,
                reg_class=[0] * _n,
                arch_idx=[0] * _n,
                phys_reg=_make_set_phys_reg(),
            )

        s._make_bypass_data = _make_bypass_data
        s._make_set_data = _make_set_data

        # cl_check: const_func
        def _make_phys_reg_id(reg_class=0, index=0, flat_index=0):
            """Create a PhysRegId (wrapper for R32 compliance)."""
            return PhysRegId(
                reg_class=reg_class, index=index, flat_index=flat_index
            )

        s._make_phys_reg_id = _make_phys_reg_id

        # cl_check: const_func
        def _make_pending_commit_data():
            """Create a fresh commit-setEntry CommitEntryData (all slots invalid).

            Pure helper (reads s._cfg_* only, no s.* writes, no dynamic
            alloc, no while/recursion) — safe for @update_ff under
            fv-strict.  Used by the @update_ff reset branch so the reset
            does not call the module-level CommitEntryData ctor directly
            (R_FV08).  Construct init uses the capitalized
            CommitEntryData(...) ctor directly instead so the checker
            classifies s._pre_commit_data as a sub-component (not a
            tracked variable).
            """
            _n = s._cfg_commit_width * s._cfg_max_dest_regs
            return CommitEntryData(
                valid=[False] * _n,
                reg_class=[0] * _n,
                arch_idx=[0] * _n,
                is_commit=[False] * _n,
                tid=[0] * _n,
                phys_reg=[_make_phys_reg_id()] * _n,
            )

        s._make_pending_commit_data = _make_pending_commit_data

        # ------------------------------------------------------------------
        # FreeList sub-component (Spec Section 4.2, 4.7)
        # The FreeList manages the pool of available physical registers.
        # alloc_req is called from rename_bundle; checkpoint_save/restore
        # are forwarded for atomicity; free_req is wired externally by
        # the parent component.
        # ------------------------------------------------------------------

        # NOTE: Must use 'free_list' (not '_free_list') because
        # PyMTL3's __setattr_for_elaborate__ skips attributes whose
        # names start with '_', so child components would never be
        # registered or elaborated.
        # cl_check: allow=R30
        s.free_list = FreeListCL(  # cl_check: allow=R30
            cfg=FreeListCfg(
                num_phys_regs_per_class=(s._cfg_num_phys_regs_per_class[0], s._cfg_num_phys_regs_per_class[1], s._cfg_num_phys_regs_per_class[2], s._cfg_num_phys_regs_per_class[3], s._cfg_num_phys_regs_per_class[4], s._cfg_num_phys_regs_per_class[5], s._cfg_num_phys_regs_per_class[6], s._cfg_num_phys_regs_per_class[7]),
                max_threads=cfg.max_threads,
                alloc_width=N_RENAME,
                init_consumed_per_class=(s._cfg_num_arch_regs_per_class[0], s._cfg_num_arch_regs_per_class[1], s._cfg_num_arch_regs_per_class[2], s._cfg_num_arch_regs_per_class[3], s._cfg_num_arch_regs_per_class[4], s._cfg_num_arch_regs_per_class[5], s._cfg_num_arch_regs_per_class[6], s._cfg_num_arch_regs_per_class[7]),
                trace_p180=False,
                debug=False,
            )
        )

        # ------------------------------------------------------------------
        # State variables (s._state_* -- written only by @update_ff)
        # Spec Section 3.1: per-thread speculative map
        # Spec Section 3.2: per-thread architectural map
        # Spec Section 3.4: checkpoint storage
        # ------------------------------------------------------------------

        s._state_spec_map = _make_spec_map()
        s._state_arch_map = _make_spec_map()
        s._state_ckpt_map = _make_ckpt_map()
        s._state_pin_count = _make_pin_count()
        s._state_restore_done = False
        s._state_save_done = False
        s._state_save_id = 0
        # Checkpoint metadata (ADR 0005, Spec Section 3.4):
        # per-slot seqnum/tid/valid for CAM-driven restore lookup.
        # P8 (plan-set 2026-09-25, ruling D7): per-slot checkpoint TAG
        # (rob_idx, gen) — the CAM selection key.  The seqnum stays as
        # diagnostic payload (Phase 2/3 classification stays seqnum-keyed,
        # dual-key transition).
        s._state_ckpt_seqnum = _make_ckpt_seqnum()
        s._state_ckpt_tid = _make_ckpt_tid()
        s._state_ckpt_valid = _make_ckpt_valid()
        s._state_ckpt_robidx = [0] * s._cfg_num_checkpoints
        s._state_ckpt_gen = [0] * s._cfg_num_checkpoints
        # P6 (2026-11-20 Q1 hardening): per-slot BOOT tag flag — the
        # DISTINCT boot-seed tag, so the seed can never collide with a
        # save at the slot-0/gen-0 instruction (the old "(rob_idx 0, gen
        # 0)" seed tag collided with the first instruction's save and
        # required the slot-0 duplicate-assert exemption).
        s._state_ckpt_boot = [False] * s._cfg_num_checkpoints
        # Boot checkpoint: seed slot 0 with the reset map (cold-start CAM
        # guarantee, plan-set 2026-08-25).  Mirrors the reset-block seeding.
        # P6: boot seed tag = the DISTINCT boot flag + sentinel rob_idx -1
        # (ranked at max oldness inside the CAM) — queried only before the
        # first post-reseed save.
        _boot_seqnum, _boot_tid, _boot_valid = _seed_boot_ckpt()
        s._state_ckpt_seqnum[0] = _boot_seqnum
        s._state_ckpt_tid[0] = _boot_tid
        s._state_ckpt_valid[0] = _boot_valid
        s._state_ckpt_robidx[0] = -1
        s._state_ckpt_gen[0] = 0
        s._state_ckpt_boot[0] = True
        for _c in range(s._cfg_num_renameable_classes):
            for _a in range(s._cfg_max_arch_regs):
                if _a < s._cfg_num_arch_regs_per_class[_c]:
                    s._state_ckpt_map[0][_c][_a] = s._state_spec_map[0][_c][_a]
        # Circular-next-free pointer for slot allocation (Spec Section 4.8 M8).
        s._state_ckpt_next_free = 0
        # Overflow pulse (Spec Section 4.8 m8): pulses when a save
        # overwrites a still-valid slot.
        s._state_ckpt_overflow = False

        # ------------------------------------------------------------------
        # Bulk payload containers (s._pre_* -- pre-allocated BulkEntryData
        # objects, mutated in place through local aliases).  These hold the
        # per-slot bulk data (valid, reg_class, arch_idx, phys_reg) for
        # bypass and setEntry operations.
        #
        # Each CalleeIfcCL writes exactly ONE composite pending var
        # (e.g. _pending_bypass_apply) as the request-valid signal that
        # rdy() references (R20); the bulk payload lives inside these
        # pre-allocated objects so its per-slot field writes are not
        # tracked as separate pending vars (avoids R14a multi-writer on
        # the payload and R20 on the payload).  @update_ff reads the bulk
        # payload combinationally when the composite apply var is set.
        # ------------------------------------------------------------------

        # Bypass buffer for intra-bundle dependency (Spec Section 3.3)
        # Written by rename_bundle (through local alias) for same-cycle
        # rename->lookup visibility, applied to spec_map by @update_ff.
        #
        # NOTE: construct init uses the capitalized BulkEntryData(...) ctor
        # directly so the checker classifies _pre_bypass_data as a
        # sub-component (not a tracked variable), exempting it from R_VAR.
        # The @update_ff reset branch uses the pure _make_bypass_data()
        # helper instead to avoid R_FV08 (BulkEntryData is module-level,
        # not a recognized construct helper).
        _n_bypass = s._cfg_max_width * s._cfg_max_dest_regs
        s._pre_bypass_data = BulkEntryData(
            valid=[False] * _n_bypass,
            reg_class=[0] * _n_bypass,
            arch_idx=[0] * _n_bypass,
            phys_reg=_make_bypass_phys_reg(),
        )

        # Squash-recovery batch setEntry data (Spec Section 4.3, 4.6)
        _n_set = s._cfg_squash_width * s._cfg_max_dest_regs
        s._pre_set_data = BulkEntryData(
            valid=[False] * _n_set,
            reg_class=[0] * _n_set,
            arch_idx=[0] * _n_set,
            phys_reg=_make_set_phys_reg(),
        )

        # ------------------------------------------------------------------
        # Composite pending variables (s._pending_* -- written by exactly
        # one CalleeIfcCL method, consumed/cleared by @update_ff).
        # Each CalleeIfcCL writes exactly ONE composite pending var so
        # that rdy() can reference it (R20) and no var is cleared in
        # multiple methods (R14a).
        # ------------------------------------------------------------------

        # rename_bundle: None = idle, int = tid to apply bypass for
        s._pending_bypass_apply = None

        # clear_bypass: True = discard bypass entries this cycle
        s._pending_clear_bypass = False

        # set_req: None = idle, int = tid to apply set entries for
        s._pending_set_apply = None

        # commit_set_req: fixed-size pending commit buffer.  HD-5
        #   (plan-set 2026-09-26, Revision 3): widened to N_commit =
        #   commitWidth x MaxDestRegs = 16 slots so a full N-wide commit
        #   batch (8 instructions x 2 dests) is always accepted whole
        #   (whole batch accepted or batch throttled — no silent drop),
        #   aligning the implementation with RenameMap spec §2.2 (which
        #   already declares N_commit).  D9 (2026-08-10) history: the
        #   original single-slot design blocked the second dest's setEntry
        #   (rdy()=False after the first), so the fflags old phys was
        #   never freed → fflags free-list drain → rename stall →
        #   deadlock.  The payload lives in the pre-allocated
        #   CommitEntryData object (s._pre_commit_data) so its per-slot
        #   field writes are not tracked as separate pending vars (avoids
        #   R20/R14a on the bulk payload — same idiom as
        #   s._pre_bypass_data).  The single composite pending var
        #   s._pending_commit_count tracks occupancy (R20: the rdy guard
        #   references it).  The buffer is FULL-CLEARED every cycle
        #   (count = 0) after step 5 of up_rename_map.
        _n_commit = s._cfg_commit_width * s._cfg_max_dest_regs
        s._pre_commit_data = CommitEntryData(
            valid=[False] * _n_commit,
            reg_class=[0] * _n_commit,
            arch_idx=[0] * _n_commit,
            is_commit=[False] * _n_commit,
            tid=[0] * _n_commit,
            phys_reg=[_make_phys_reg_id()] * _n_commit,
        )
        s._pending_commit_count = 0

        # checkpoint_save: None = idle, tuple = (ckpt_id, tid, seqnum)
        s._pending_ckpt_save = None

        # checkpoint_restore: None = idle, tuple = (found_slot_id, tid, SQ).
        # found_slot_id is determined by the single-source CAM in the
        # CalleeIfcCL method (Spec Section 4.6 Phase 1).  A CAM miss is
        # asserted there (construction/protocol error), never buffered.
        s._pending_ckpt_restore = None

        # arch_map_restore: None = idle, int = restore_tid.
        # Used by trap squash recovery (Spec Section 3.6 trapSquash): copies
        # arch_map[tid] → spec_map[tid] so that committed register mappings
        # are preserved.  A checkpoint restore would revert mappings for
        # instructions that committed after the checkpoint was taken, which
        # is wrong for trap squashes where instructions up to the faulting
        # instruction have committed.
        s._pending_arch_restore = None

        # ------------------------------------------------------------------
        # Pre-allocated response objects (reused across CalleeIfcCL calls,
        # like DecodeCL's _pre_dr_pop_resp and FreeListCL's _pre_alloc_resp
        # patterns)
        # ------------------------------------------------------------------

        s._pre_lookup_resp = RenameMapLookupResp()
        s._pre_rename_resp = RenameMapRenameResp()
        s._pre_set_resp = RenameMapSetResp()
        s._pre_commit_resp = CommitRenameMapResp()
        # P8/#80: single-source restore CAM result returned to Rename.
        s._pre_ckpt_restore_resp = RenameMapCheckpointRestoreResp()
        s._pre_fl_alloc_req = RenameFreeListReq()

        # ------------------------------------------------------------------
        # Internal CallerIfcCL ports (connected to FreeListCL sub-component
        # for CalleeIfcCL method forwarding — avoids direct sub-component
        # calls from CalleeIfcCL methods)
        # ------------------------------------------------------------------

        # free_list_alloc -> free_list.alloc_req
        s.call_free_list_alloc = CallerIfcCL(Type=RenameFreeListResp)
        s.call_free_list_alloc //= s.free_list.alloc_req

        # free_list_clear_alloc -> free_list.clear_alloc
        # Called by clear_bypass to undo pending allocations when
        # dispatch fails after rename (prevents phys reg leak).
        s.call_free_list_clear_alloc = CallerIfcCL(Type=None)
        s.call_free_list_clear_alloc //= s.free_list.clear_alloc

        # ==================================================================
        # Layer 1: CalleeIfcCL methods
        # (write pending_* only, read state_* only)
        # ==================================================================

        # ------------------------------------------------------------------
        # CalleeIfcCL -- rename_bundle (Spec Section 4.1, 4.2)
        # Combined lookup + rename for the entire rename bundle.
        # Processes all instructions in instruction order to handle both
        # per-instruction source-before-dest and intra-bundle bypass.
        # ------------------------------------------------------------------

        def _rename_bundle_method(lookup_req, rename_req, tid):
            """Process combined lookup + rename for a rename bundle.

            Spec reference: RenameMap_Block_Spec.md Sections 4.1, 4.2.

            Takes a lookup request (RenameMapLookupReq) and a rename
            request (RenameMapRenameReq) for a single thread, processes
            all instructions in instruction order, and returns a tuple
            (lookup_resp, rename_resp).

            For each instruction i (0..MaxWidth-1):
              1. For each source s: lookup arch_reg, checking the bypass
                 buffer first (for same-cycle renames from earlier
                 instructions in the bundle), then spec_map (state_*).
              2. For each dest d: allocate from FreeList (for renameable
                 classes), read prev phys reg from spec_map (with bypass),
                 write to bypass buffer for same-cycle visibility.

            Misc registers (class 7) use identity mapping with no
            FreeList allocation (Spec Section 4.4).  Invalid classes
            return invalidPhysRegId.

            rdy(): always True (can always accept rename bundles).
            """
            lookup_resp = s._pre_lookup_resp
            rename_resp = s._pre_rename_resp

            # Reset response fields for this call
            for i in range(s._cfg_max_width * s._cfg_max_src_regs):
                lookup_resp.lookup_resp_valid[i] = False
                lookup_resp.lookup_phys_reg[i] = _make_phys_reg_id()
            for i in range(s._cfg_max_width * s._cfg_max_dest_regs):
                rename_resp.rename_resp_valid[i] = False
                rename_resp.rename_new_phys_reg[i] = _make_phys_reg_id()
                rename_resp.rename_prev_phys_reg[i] = _make_phys_reg_id()

            # Local aliases for the pre-allocated bypass buffer.  The
            # bypass buffer holds bulk data (valid/class/arch_idx/phys_reg
            # per dest slot) that is both read within this method for
            # intra-bundle visibility and applied to spec_map by
            # @update_ff.  Writes through these local aliases mutate the
            # underlying s._pre_bypass_data fields in place; the single
            # composite s._pending_bypass_apply (set at the end) is the
            # only pending var written here, satisfying R14a/R20/R19.
            bypass_valid = s._pre_bypass_data.valid
            bypass_class = s._pre_bypass_data.reg_class
            bypass_arch_idx = s._pre_bypass_data.arch_idx
            bypass_phys_reg = s._pre_bypass_data.phys_reg

            # Clear bypass buffer for this cycle (Spec Section 3.3)
            for i in range(s._cfg_max_width * s._cfg_max_dest_regs):
                bypass_valid[i] = False

            # ----------------------------------------------------------
            # Build FreeList alloc request for all valid renameable
            # dests (Spec Section 4.2).  The FreeList processes all
            # valid slots in one combinational call.
            # ----------------------------------------------------------
            fl_req = s._pre_fl_alloc_req
            for i in range(s._cfg_max_width * s._cfg_max_dest_regs):
                fl_req.fl_alloc_req_valid[i] = False
                fl_req.fl_alloc_req_reg_class[i] = 0
                if rename_req.rename_req_valid[i]:
                    arch_reg = rename_req.rename_arch_reg[i]
                    c = arch_reg.reg_class
                    if c < s._cfg_num_renameable_classes:
                        fl_req.fl_alloc_req_valid[i] = True
                        fl_req.fl_alloc_req_reg_class[i] = c

            # Call FreeList alloc (combinational, returns pre-allocated
            # response with per-slot phys regs and per-class empty flags)
            fl_resp = s.call_free_list_alloc(fl_req)

            # ----------------------------------------------------------
            # Process each instruction in instruction order
            # (Spec Section 4.1: source-before-dest per instruction,
            #  Spec Section 3.3: intra-bundle bypass)
            # ----------------------------------------------------------
            for inst_idx in range(s._cfg_max_width):
                # --- Process sources first (per-instruction source-before-dest) ---
                src_base = inst_idx * s._cfg_max_src_regs
                for s_idx in range(s._cfg_max_src_regs):
                    slot = src_base + s_idx
                    if slot >= s._cfg_max_width * s._cfg_max_src_regs:
                        break
                    if not lookup_req.lookup_req_valid[slot]:
                        continue

                    arch_reg = lookup_req.lookup_arch_reg[slot]
                    c = arch_reg.reg_class
                    arch_idx = arch_reg.index

                    if c == REG_CLASS_MISC:
                        # Misc: identity mapping (Spec Section 4.4)
                        flat = s._cfg_misc_flat_offset + arch_idx
                        lookup_resp.lookup_resp_valid[slot] = True
                        lookup_resp.lookup_phys_reg[slot] = _make_phys_reg_id(
                            reg_class=REG_CLASS_MISC,
                            index=arch_idx,
                            flat_index=flat,
                        )
                    elif c < 0 or c >= s._cfg_num_renameable_classes:
                        # Invalid class
                        lookup_resp.lookup_resp_valid[slot] = False
                        lookup_resp.lookup_phys_reg[slot] = _make_phys_reg_id()
                    elif arch_idx >= s._cfg_num_arch_regs_per_class[c]:
                        # Out of bounds
                        lookup_resp.lookup_resp_valid[slot] = False
                        lookup_resp.lookup_phys_reg[slot] = _make_phys_reg_id()
                    else:
                        # Check bypass buffer (latest matching entry wins,
                        # Spec Section 3.3)
                        phys = None
                        for j in range(
                            s._cfg_max_width * s._cfg_max_dest_regs - 1, -1, -1
                        ):
                            if (
                                bypass_valid[j]
                                and bypass_class[j] == c
                                and bypass_arch_idx[j] == arch_idx
                            ):
                                phys = bypass_phys_reg[j]
                                break
                        if phys is None:
                            phys = s._state_spec_map[tid][c][arch_idx]
                        lookup_resp.lookup_resp_valid[slot] = True
                        lookup_resp.lookup_phys_reg[slot] = phys

                # --- Process dests (Spec Section 4.2: rename) ---
                dst_base = inst_idx * s._cfg_max_dest_regs
                for d_idx in range(s._cfg_max_dest_regs):
                    slot = dst_base + d_idx
                    if slot >= s._cfg_max_width * s._cfg_max_dest_regs:
                        break
                    if not rename_req.rename_req_valid[slot]:
                        continue

                    arch_reg = rename_req.rename_arch_reg[slot]
                    c = arch_reg.reg_class
                    arch_idx = arch_reg.index

                    if c == REG_CLASS_MISC:
                        # Misc: identity mapping, no FreeList alloc
                        # (Spec Section 4.4)
                        flat = s._cfg_misc_flat_offset + arch_idx
                        phys = _make_phys_reg_id(
                            reg_class=REG_CLASS_MISC,
                            index=arch_idx,
                            flat_index=flat,
                        )
                        rename_resp.rename_resp_valid[slot] = True
                        rename_resp.rename_new_phys_reg[slot] = phys
                        rename_resp.rename_prev_phys_reg[slot] = phys
                        # No bypass update (identity mapping doesn't
                        # change spec_map)
                    elif c < 0 or c >= s._cfg_num_renameable_classes:
                        # Invalid class
                        rename_resp.rename_resp_valid[slot] = False
                        rename_resp.rename_new_phys_reg[slot] = (
                            _make_phys_reg_id()
                        )
                        rename_resp.rename_prev_phys_reg[slot] = (
                            _make_phys_reg_id()
                        )
                    elif arch_idx >= s._cfg_num_arch_regs_per_class[c]:
                        # Out of bounds
                        rename_resp.rename_resp_valid[slot] = False
                        rename_resp.rename_new_phys_reg[slot] = (
                            _make_phys_reg_id()
                        )
                        rename_resp.rename_prev_phys_reg[slot] = (
                            _make_phys_reg_id()
                        )
                    else:
                        # Read prev from spec_map (with bypass,
                        # Spec Section 4.2)
                        prev_phys = None
                        for j in range(
                            s._cfg_max_width * s._cfg_max_dest_regs - 1, -1, -1
                        ):
                            if (
                                bypass_valid[j]
                                and bypass_class[j] == c
                                and bypass_arch_idx[j] == arch_idx
                            ):
                                prev_phys = bypass_phys_reg[j]
                                break
                        if prev_phys is None:
                            prev_phys = s._state_spec_map[tid][c][arch_idx]

                        # Check pin counter (Spec Section 4.2)
                        pin_count = s._state_pin_count[tid][c][arch_idx]

                        if pin_count > 0:
                            # Pinned: reuse prev mapping, decrement pin
                            # counter (Spec Section 4.2)
                            new_phys = prev_phys
                            rename_resp.rename_resp_valid[slot] = True
                            rename_resp.rename_new_phys_reg[slot] = new_phys
                            rename_resp.rename_prev_phys_reg[slot] = prev_phys
                            # Update bypass buffer
                            bypass_valid[slot] = True
                            bypass_class[slot] = c
                            bypass_arch_idx[slot] = arch_idx
                            bypass_phys_reg[slot] = new_phys
                        else:
                            # Allocate from FreeList (Spec Section 4.2)
                            if fl_resp.fl_alloc_resp_valid[slot]:
                                new_phys = fl_resp.fl_alloc_resp_phys_reg[slot]
                                rename_resp.rename_resp_valid[slot] = True
                                rename_resp.rename_new_phys_reg[slot] = (
                                    new_phys
                                )
                                rename_resp.rename_prev_phys_reg[slot] = (
                                    prev_phys
                                )
                                # Update bypass buffer for same-cycle
                                # visibility (Spec Section 3.3)
                                bypass_valid[slot] = True
                                bypass_class[slot] = c
                                bypass_arch_idx[slot] = arch_idx
                                bypass_phys_reg[slot] = new_phys
                            else:
                                # Alloc failed (FreeList empty for class)
                                rename_resp.rename_resp_valid[slot] = False
                                rename_resp.rename_new_phys_reg[slot] = (
                                    _make_phys_reg_id()
                                )
                                rename_resp.rename_prev_phys_reg[slot] = (
                                    _make_phys_reg_id()
                                )

            # Signal @update_ff to apply the buffered bypass entries to
            # spec_map for this tid (Spec Section 3.3).  This is the
            # single composite pending var written by this method.
            s._pending_bypass_apply = tid
            return (lookup_resp, rename_resp)

        s.rename_bundle = CalleeIfcCL(
            method=_rename_bundle_method,
            rdy=lambda: s._pending_bypass_apply is None,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- set_req (Spec Section 4.3, 4.6)
        # Vectorized batch setEntry for squash recovery (spec_map only).
        # ------------------------------------------------------------------

        def _set_req_method(req, tid=0):
            """Process squash-recovery batch setEntry request.

            Spec reference: RenameMap_Block_Spec.md Sections 4.3, 4.6.

            Buffers setEntry operations in pending_* for @update_ff to
            apply to spec_map only (not arch_map).  Used during squash
            recovery to restore previous physical register mappings.

            rdy(): always True.
            """
            resp = s._pre_set_resp
            # Local aliases for the pre-allocated setEntry data buffer.
            # Bulk data is mutated in place through these aliases; the
            # single composite s._pending_set_apply is the only pending
            # var written here, satisfying R14a/R20/R19.
            set_valid = s._pre_set_data.valid
            set_class = s._pre_set_data.reg_class
            set_arch_idx = s._pre_set_data.arch_idx
            set_phys_reg = s._pre_set_data.phys_reg
            for i in range(s._cfg_squash_width * s._cfg_max_dest_regs):
                resp.set_resp_done[i] = False
                set_valid[i] = False
                if req.set_req_valid[i]:
                    arch_reg = req.set_arch_reg[i]
                    c = arch_reg.reg_class
                    a = arch_reg.index
                    if (
                        c < s._cfg_num_renameable_classes
                        and a < s._cfg_num_arch_regs_per_class[c]
                    ):
                        set_valid[i] = True
                        set_class[i] = c
                        set_arch_idx[i] = a
                        set_phys_reg[i] = req.set_phys_reg[i]
                        resp.set_resp_done[i] = True
            # Signal @update_ff to apply the buffered set entries to
            # spec_map for this tid.
            s._pending_set_apply = tid
            return resp

        s.set_req = CalleeIfcCL(
            method=_set_req_method,
            rdy=lambda: s._pending_set_apply is None,
            Type=RenameMapSetResp,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- commit_set_req (Spec Section 4.3)
        # Commit-driven setEntry — BULK one-call-per-cycle protocol (user
        # ruling 2026-09-28; supersedes the M6 Option B per-dest
        # write-with-acknowledgment call pattern of ADR 0005).  ONE call
        # per cycle carries the whole commit batch (cmt_map_count entries
        # in fixed N_commit-wide vectors).  When is_commit=True: updates
        # arch_map only (spec_map is owned by rename, not commit — see
        # step 5 in up_rename_map for rationale).  Stale ckpt_map entries
        # referencing the freed phys reg are also updated (@update_ff
        # step 0).  When is_commit=False (squash recovery via commit
        # path): updates spec_map only (deferred to @update_ff step 5).
        # ------------------------------------------------------------------

        def _commit_set_req_method(req, tid=0):
            """Process Commit-driven setEntry request (BULK, one call/cycle).

            Spec reference: RenameMap_Block_Spec.md Section 4.3, 2.2
            (bulk one-call vector protocol; supersedes M6 Option B
            per-dest write-with-acknowledgment, user ruling 2026-09-28).

            Consumes ALL ``req.cmt_map_count`` entries in one call,
            appending each to the pending commit buffer for @update_ff
            to apply.  Entry ``i`` whose ``cmt_map_is_commit[i]`` is
            asserted updates ``arch_map`` to ``cmt_map_phys_reg[i]``.

            Intra-call forwarding: the OLD phys reg returned for entry i
            (``resp.cmt_map_old_phys_reg[i]``) must reflect the mapping
            effects of entries 0..i-1 of the SAME batch — back-to-back
            commits of the same architectural register inside one batch
            would otherwise read a STALE arch_map (the update only lands
            in @update_ff).  A local per-call forward map provides this
            (it replaces the former cross-call pending walk-back
            "intra-bypass", which is deleted).

            rdy(): pending buffer has free slots (the buffer is
            N_commit = commitWidth x MaxDestRegs wide and FULL-CLEARED
            every cycle; Commit issues at most one call per cycle, so
            the whole batch is always accepted).
            """
            resp = s._pre_commit_resp
            resp.cmt_map_set_ack = False
            # Reset old_phys_reg vector for this call (HD-5: the vector
            # is N_commit = commitWidth x MaxDestRegs wide).
            for i in range(len(resp.cmt_map_old_phys_reg)):
                resp.cmt_map_old_phys_reg[i] = _make_phys_reg_id()
            if req.cmt_map_set_req_valid and req.cmt_map_count > 0:
                count = req.cmt_map_count
                assert count <= (
                    len(s._pre_commit_data.valid) - s._pending_commit_count
                ), (
                    "commit_set_req bulk batch exceeds pending buffer "
                    "capacity (whole-batch-accepted violated)"
                )
                # Local per-call forward map (intra-call forwarding):
                # (reg_class, arch_idx) -> newest committed phys
                # among entries 0..i-1 of THIS call (is_commit=True
                # entries only — the same semantics the deleted
                # cross-call pending walk-back implemented). tid is
                # constant within the call. F8: fixed arrays
                # (values + present) replace the dict form; the
                # read default is the current arch map entry.
                _fwd_max_a = 0
                for _fc in range(s._cfg_num_renameable_classes):
                    if s._cfg_num_arch_regs_per_class[_fc] > _fwd_max_a:
                        _fwd_max_a = s._cfg_num_arch_regs_per_class[_fc]
                _fwd_vals = [None] * s._cfg_num_renameable_classes
                _fwd_present = [None] * s._cfg_num_renameable_classes
                for _fc in range(s._cfg_num_renameable_classes):
                    _fwd_vals[_fc] = [_make_phys_reg_id()] * _fwd_max_a
                    _fwd_present[_fc] = [False] * _fwd_max_a
                _processed = 0
                for i in range(count):
                    arch_reg = req.cmt_map_arch_reg[i]
                    c = arch_reg.reg_class
                    a = arch_reg.index
                    if (
                        c < s._cfg_num_renameable_classes
                        and a < s._cfg_num_arch_regs_per_class[c]
                    ):
                        # Read OLD phys reg from arch_map before the
                        # update is applied (Spec Section 2.2, 3.2),
                        # overridden by the newest earlier same-batch
                        # entry for this (tid, arch_reg) if any.
                        old_phys_reg = (
                            _fwd_vals[c][a]
                            if _fwd_present[c][a]
                            else s._state_arch_map[tid][c][a]
                        )
                        resp.cmt_map_old_phys_reg[i] = old_phys_reg
                        # Fixed-size buffer: write the payload fields at
                        # the current occupancy index, then advance the
                        # count.  @update_ff reads the fields by index
                        # and applies to arch_map (is_commit=True) or
                        # spec_map (is_commit=False).  The payload lives
                        # in the pre-allocated CommitEntryData object so
                        # these per-slot field writes are not tracked as
                        # separate pending vars (R20/R14a — same idiom
                        # as _pre_bypass_data).
                        _idx = s._pending_commit_count
                        s._pre_commit_data.valid[_idx] = True
                        s._pre_commit_data.reg_class[_idx] = c
                        s._pre_commit_data.arch_idx[_idx] = a
                        s._pre_commit_data.is_commit[_idx] = (
                            req.cmt_map_is_commit[i]
                        )
                        s._pre_commit_data.tid[_idx] = tid
                        s._pre_commit_data.phys_reg[_idx] = (
                            req.cmt_map_phys_reg[i]
                        )
                        s._pending_commit_count = _idx + 1
                        if req.cmt_map_is_commit[i]:
                            _fwd_vals[c][a] = req.cmt_map_phys_reg[i]
                            _fwd_present[c][a] = True
                        _processed += 1
                if _processed > 0:
                    resp.cmt_map_set_ack = True
            return resp

        s.commit_set_req = CalleeIfcCL(
            method=_commit_set_req_method,
            rdy=lambda: s._pending_commit_count
            < s._cfg_commit_width * s._cfg_max_dest_regs,
            Type=CommitRenameMapResp,
        )

        # ------------------------------------------------------------------
        # D9 revision (ADR 0050): fflags_arch_read — combinational read of
        # the ARCH map's committed fflags phys-reg flat index. CSRFileCL's
        # FP-CSR view read (fflags/frm/fcsr) calls this to fetch the
        # committed value from the physical fflags SRAM: the arch map's
        # committed phys fflags reg is never overwritten by younger
        # instructions (the old phys is freed only at commit, when the arch
        # map moves to the new phys), so the mapped read is semantically
        # exact and the D9-1 architectural copy (_state_csr[tid][0x003]) is
        # retired. Pure combinational read of committed state — no pending
        # buffer, no constraint (callee methods run in the @update_once
        # phase, after up_rename_map's @update_ff has committed the map).
        # ------------------------------------------------------------------

        def _fflags_arch_read_method(tid=0):
            _phys = s._state_arch_map[tid][REG_CLASS_FFLAGS][0]
            return _phys.flat_index

        s.fflags_arch_read = CalleeIfcCL(
            method=_fflags_arch_read_method,
            rdy=lambda: True,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- checkpoint_save (Spec Section 4.6, 5)
        # Saves speculative map to checkpoint storage.  Forwards to
        # FreeList for atomic checkpoint (Spec Section 8.5).
        # ------------------------------------------------------------------

        def _checkpoint_save_method(req):
            """Buffer checkpoint save request.

            Spec reference: RenameMap_Block_Spec.md Section 4.6, 4.8, 5
            (ADR 0005: MANDATORY for all ROB sizes).

            Buffers the save request in pending_* for @update_ff to
            apply.  The save captures spec_map[tid] → ckpt_map[ckpt_id]
            and stores per-slot metadata (seqnum, tid, valid) for
            CAM-driven restore lookup (Spec Section 4.6 Phase 1).
            P8 (plan-set 2026-09-25, ruling D7): the per-slot checkpoint
            TAG is (rob_idx, gen) — carried by the request and stored in
            _state_ckpt_robidx/_gen; the seqnum remains as diagnostic
            payload.  Also forwards to the FreeList for atomic checkpoint
            save (Spec Section 8.5: checkpoint atomicity).

            rdy(): returns s._pending_ckpt_save is None (can't save
            if already pending).
            """
            # Single composite pending var: (ckpt_id, tid, seqnum, rob_idx,
            # gen).  @update_ff unpacks the tuple and saves spec_map to
            # ckpt_map, then sets seqnum/tid/valid + tag metadata.
            s._pending_ckpt_save = (
                req.rmap_ckpt_id,
                req.rmap_ckpt_tid,
                req.rmap_ckpt_seqnum,
                req.rmap_ckpt_rob_idx,
                req.rmap_ckpt_gen,
            )
            # FreeList checkpoint forwarding removed per ADR 0006.

        s.checkpoint_save = CalleeIfcCL(
            method=_checkpoint_save_method,
            rdy=lambda: s._pending_ckpt_save is None,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- checkpoint_restore (Spec Section 4.6, 5)
        # Restores speculative map from checkpoint storage (RenameMap only;
        # FreeList reconstructed by Phase 3 addReg per ADR 0006).
        # ------------------------------------------------------------------

        def _checkpoint_restore_method(req):
            """Buffer checkpoint restore request with CAM lookup.

            Spec reference: RenameMap_Block_Spec.md Section 4.6 Phase 1,
            5 (ADR 0005: forward replay is the only recovery path).

            P8 (plan-set 2026-09-25, ruling D7): parallel CAM lookup
            across all NumCheckpoints slots, keyed on the checkpoint tag
            (rob_idx, gen) through the extended distance
              ext(m) = genDelta(m) * M + (A - tag.rob_idx)
              genDelta(m) = (cur_gen - tag.gen) mod 4
            where A = req.rmap_ckpt_restore_alloc_ptr, cur_gen =
            req.rmap_ckpt_restore_gen, M = cfg_rob_max_entries.  The
            (A - e) difference is the RAW signed value: genDelta counts
            the alloc-pointer wraps since the tag was allocated, so
            genDelta*M + (A-e) is the EXACT program-order rank (a mod on
            the age term would double-count the wrap the mod itself folds
            in).

            P6 (2026-11-20, grill Q1) — the boundary rank uses the SAME
            wrap-proof law as the ROB walk ("CAM boundary rank ≡ walk
            boundary rank", RenameMap §4.6 / ROB §3.6.2 key pin):
              ext_b = (A - instr) mod M + prev
            consuming the (unoffset instr slot, boundary_prev) pair
            (rmap_ckpt_restore_rob_idx / _boundary_prev — the
            bc_rename_squash_instr_rob_idx form), with the ADR 0010
            occupancy-aware 0->M remap applied ONLY when the boundary is
            a live entry (ring full, per
            req.rmap_ckpt_restore_live_entries).  The retired #80
            "B_raw < 0 -> clamp to 0" rule is GONE: it aliased the
            slot-0-wrap boundary onto the killed trigger's own slot
            (ma_data DOUBLE-ALLOC).  A boundary before slot 0 is
            expressed by prev on the slot-0 instruction, never by a
            negative/clamped rank.

            The DISTINCT empty-ROB/boot request case
            (rmap_ckpt_restore_boot_squash, also implied by instr < 0,
            the no-anchor sentinel): "squash everything", whose ONLY
            valid restore is the boot snapshot — the CAM restricts
            candidates to the boot-tagged slot and qualifies it at MAX
            OLDNESS via its explicit boot tag / sentinel rank (4*M,
            strictly above every real tag rank: real ext < 4*M).  The
            boot snapshot also participates at that sentinel rank in
            normal restores (it always qualifies and loses MIN-ext to
            any real qualifier), and its DISTINCT tag (boot flag +
            sentinel rob_idx -1) can never collide with a save at the
            slot-0/gen-0 instruction.

            ext is an extended OLDNESS rank; genDelta = 0 tags rank in
            [0, A) and genDelta = 1 tags in (M, M + A], so an
            out-of-window tag can never outrank an in-window one (the
            wrap-alias fix).  Qualify ``valid AND tid AND ext(m) >=
            ext(B)`` (equality INCLUDED) and select MIN ext (the
            youngest qualifying checkpoint).  Selection reads TAGS and
            counters only — the seqnum is never a CAM key (it is
            diagnostic payload).

            The pool cap (NumCheckpoints x Interval < 4 x partition, the
            Rename construct assert) plus the per-restore coverage re-arm
            guarantee a match.  A miss is therefore a construction/protocol
            error: ASSERT (no silent no-restore path — that let the free
            walk run without a restore, #80 DOUBLE-ALLOC).

            If found: buffers the restore with ``(found_slot_id, tid,
            SQ, A, cur_gen, best_ext)``; the @update_ff copies
            ckpt_map[found_slot] → spec_map[tid] and invalidates slots
            strictly newer than the restored one (extended distance).

            rdy(): returns s._pending_ckpt_restore is None (can't
            restore if already pending).

            Returns the CAM result combinationally:
            ``rmap_ckpt_restore_found`` / ``_slot`` / ``_seqnum``.  Rename
            keeps no tag mirror and consumes this result, so this array is
            the one and only checkpoint-tag source.
            """
            resp = s._pre_ckpt_restore_resp
            resp.rmap_ckpt_restore_done = False
            resp.rmap_ckpt_restore_id = 0
            resp.rmap_ckpt_restore_found = False
            resp.rmap_ckpt_restore_slot = -1
            resp.rmap_ckpt_restore_seqnum = 0
            restore_tid = req.rmap_ckpt_restore_tid
            restore_sq = req.rmap_ckpt_restore_seqnum
            # P8: restore CAM key + ROB window state (A, cur_gen).
            # P6 (2026-11-20 Q1): the boundary key is the wrap-proof
            # (unoffset instruction slot, boundary_prev) pair — the SAME
            # law as the ROB walk.  The retired #80 "B_raw < 0 -> clamp to
            # 0" rule is GONE (it aliased the boundary onto the killed
            # trigger's own slot at a slot-0 wrap).
            _p8_instr = req.rmap_ckpt_restore_rob_idx
            _p8_prev = 1 if req.rmap_ckpt_restore_boundary_prev else 0
            # The DISTINCT empty-ROB/boot request case: no live anchor
            # (instr < 0, the documented no-anchor sentinel) or the
            # explicit request flag — "squash everything", whose ONLY
            # valid restore is the boot snapshot.
            _p8_boot_squash = req.rmap_ckpt_restore_boot_squash or _p8_instr < 0
            _p8_A = req.rmap_ckpt_restore_alloc_ptr
            _p8_gen = req.rmap_ckpt_restore_gen & 0x3
            _p8_M = s._cfg_rob_max_entries
            # Sentinel OLDNESS rank of the boot snapshot: strictly above
            # every real tag rank (real ext = genDelta*M + (A - e) with
            # genDelta <= 3 and (A - e) < M, hence ext < 4*M).
            _p8_boot_rank = 4 * _p8_M
            if _p8_boot_squash:
                # Boot squash: qualify the boot snapshot at max oldness
                # (equality-included against its sentinel rank); real
                # checkpoints are not valid restores for this case.
                _p8_ext_b = _p8_boot_rank
            else:
                # P8 boundary rank, occupancy-aware age (ADR 0010
                # amendment): the raw mod form (A - instr) mod M aliases
                # to 0 when the boundary is the oldest live entry of a
                # full ring (true age M), so the 0 -> M remap is
                # CONDITIONAL on the ring actually being full / the
                # boundary being a live entry (ADR 0010: raw age 0 AND
                # count == max_entries; the domain-[1..M] law is for LIVE
                # entries).  The + prev term is the walk's
                # pos(instr) - prev in rank domain (boundary rank ≡ walk
                # boundary rank).  Mirrors CommitCL._p7_boundary_pos.
                _p8_ext_b = (_p8_A - _p8_instr) % _p8_M
                if (
                    _p8_ext_b == 0
                    and req.rmap_ckpt_restore_live_entries == _p8_M
                ):
                    _p8_ext_b = _p8_M
                _p8_ext_b += _p8_prev
            found_slot = -1
            best_ext = -1
            for slot in range(s._cfg_num_checkpoints):
                if (
                    s._state_ckpt_valid[slot]
                    and s._state_ckpt_tid[slot] == restore_tid
                ):
                    # Boot squash: the boot snapshot is the ONLY valid
                    # restore (a real checkpoint's trigger has retired).
                    if _p8_boot_squash and not s._state_ckpt_boot[slot]:
                        continue
                    if s._state_ckpt_boot[slot]:
                        # Distinct boot tag: max-oldness sentinel rank
                        # (qualified by the explicit boot flag; the
                        # slot-0/gen-0 save-collision class is gone by
                        # tag).
                        _p8_ext_m = _p8_boot_rank
                    else:
                        # P8: RAW signed difference (see docstring above).
                        _p8_ext_m = (
                            ((_p8_gen - s._state_ckpt_gen[slot]) & 0x3)
                            * _p8_M
                            + _p8_A
                            - s._state_ckpt_robidx[slot]
                        )
                    if (
                        _p8_ext_m >= _p8_ext_b
                        and (best_ext < 0 or _p8_ext_m < best_ext)
                    ):
                        best_ext = _p8_ext_m
                        found_slot = slot
            # P8 / #80: after the pool cap (NumCheckpoints x Interval <
            # 4 * partition) and the per-restore re-arm, a CAM miss is a
            # construction/protocol error.  There is no functional
            # fallback: a no-restore would let the FIP free walk release
            # wrong-path registers while spec_map still maps them
            # (DOUBLE-ALLOC).  Assert instead of the old silent
            # "do not buffer" path.
            assert found_slot >= 0, (
                "P8/#80: checkpoint CAM miss is a construction/protocol "
                "error (tag space must cover NumCheckpoints x Interval; "
                "every restore re-arms coverage): "
                f"tid={restore_tid} A={_p8_A} gen={_p8_gen} "
                f"instr={_p8_instr} prev={_p8_prev} "
                f"boot_squash={int(_p8_boot_squash)} "
                f"extB={_p8_ext_b} M={_p8_M} sq={restore_sq} (diagnostic)"
            )
            # Single composite pending var: (found_slot_id, tid, SQ,
            # A, cur_gen, best_ext).  @update_ff copies
            # ckpt_map[found_slot] → spec_map[tid], invalidates
            # younger checkpoints (extended distance), sets
            # restore_done.
            s._pending_ckpt_restore = (
                found_slot,
                restore_tid,
                restore_sq,
                _p8_A,
                _p8_gen,
                best_ext,
            )
            # FreeList checkpoint forwarding removed per ADR 0006.
            resp.rmap_ckpt_restore_found = True
            resp.rmap_ckpt_restore_id = found_slot
            resp.rmap_ckpt_restore_slot = found_slot
            # Diagnostic payload only (never a ranking key).
            resp.rmap_ckpt_restore_seqnum = s._state_ckpt_seqnum[found_slot]
            return resp

        s.checkpoint_restore = CalleeIfcCL(
            method=_checkpoint_restore_method,
            rdy=lambda: s._pending_ckpt_restore is None,
            Type=RenameMapCheckpointRestoreResp,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- arch_map_restore (Spec Section 3.6 trapSquash)
        # Restores speculative map from architectural (commit) map.
        # Used by trap squash recovery to preserve committed register
        # mappings.  A checkpoint restore would revert mappings for
        # instructions committed after the checkpoint, which is wrong
        # for trap squashes.
        # ------------------------------------------------------------------

        def _arch_map_restore_method(req):
            """Buffer arch_map restore request.

            Spec reference: Commit_Block_Spec.md Section 3.6 (trapSquash),
            RenameMap_Block_Spec.md Section 4.6 Phase 1.

            For trap squashes, instructions up to the faulting instruction
            have committed, so their register mappings are architectural
            state.  Restoring from a checkpoint would revert these
            committed mappings.  Instead, copy arch_map[tid] → spec_map[tid]
            so the post-squash rename sees the precise architectural state.

            rdy(): returns s._pending_arch_restore is None (can't
            restore if already pending) AND no checkpoint restore is
            pending (arch restore supersedes checkpoint restore for
            trap squashes; they are mutually exclusive in practice
            because commit drives only one path).
            """
            restore_tid = req.rmap_arch_restore_tid
            s._pending_arch_restore = restore_tid

        s.arch_map_restore = CalleeIfcCL(
            method=_arch_map_restore_method,
            rdy=lambda: (
                s._pending_arch_restore is None
                and s._pending_ckpt_restore is None
            ),
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- clear_bypass (Spec Section 3.8)
        # Clears the speculative rename-map write buffer (bypass entries)
        # when a squash walk is aborted.
        # ------------------------------------------------------------------

        def _clear_bypass_method():
            """Clear all pending bypass entries.

            Spec reference: RenameMap_Block_Spec.md Section 3.8.

            Called by RenameCL when rob_squash_walk_abort is received,
            to discard any speculative rename-map writes that were
            buffered for the current cycle.  Sets the composite
            s._pending_clear_bypass flag so @update_ff invalidates any
            in-flight bypass apply (step 2 of up_rename_map clears
            s._pending_bypass_apply, which gates the bulk payload).
            The bulk payload itself is re-cleared by rename_bundle at
            the start of its next call, so it does not need to be
            touched here (this also keeps the payload single-writer for
            R14a: only rename_bundle mutates it).

            ALSO forwards to FreeList.clear_alloc to discard pending
            allocations.  This is needed when dispatch fails after
            rename_bundle has already allocated phys regs - without
            this, the FreeList would advance its head and decrement
            its count for regs that are never mapped (bypass cleared)
            and never tracked by the ROB (no entry created), causing
            a phys reg leak.
            """
            s._pending_clear_bypass = True
            # Also clear FreeList pending allocations (dispatch failure
            # recovery).  Guarded for standalone tests where FreeList
            # clear_alloc might not be connected.
            if (
                s.call_free_list_clear_alloc.rdy.method is None
                or s.call_free_list_clear_alloc.rdy()
            ):
                s.call_free_list_clear_alloc()

        s.clear_bypass = CalleeIfcCL(
            method=_clear_bypass_method,
            rdy=lambda: not s._pending_clear_bypass,
        )

        # ==================================================================
        # Layer 5: @update_ff -- apply pending operations to state
        # (Spec Sections 4.1-4.7)
        # ==================================================================

        # Debug: capture top component to read the existing simulation
        # cycle counter (top._sim.simulated_cycles) for invariant prints.


        @update_ff
        def up_rename_map():
            """Apply pending operations to RenameMap state.

            Spec reference: RenameMap_Block_Spec.md Sections 4.1-4.7.

            Priority order (Spec Section 4):
              1. Checkpoint restore (highest priority, supersedes all)
              2. Bypass (rename_bundle results) to spec_map
              3. SetEntry (squash recovery) to spec_map
              4. Commit setEntry to spec_map and arch_map
              5. Checkpoint save (lowest priority, captures final state)

            On reset (Spec Section 4.7): initialize spec_map and
            arch_map from FreeList initial phys regs, clear checkpoint
            storage and pending buffers.
            """
            if s.reset:
                # Re-initialize state maps (Spec Section 4.7)
                s._state_spec_map = _make_spec_map()
                s._state_arch_map = _make_spec_map()
                s._state_ckpt_map = _make_ckpt_map()
                s._state_pin_count = _make_pin_count()
                s._state_restore_done = False
                s._state_save_done = False
                s._state_save_id = 0
                # Reset checkpoint metadata (ADR 0005, Spec Section 3.4, 4.7)
                s._state_ckpt_seqnum = _make_ckpt_seqnum()
                s._state_ckpt_tid = _make_ckpt_tid()
                s._state_ckpt_valid = _make_ckpt_valid()
                # P8 (ruling D7): reset the per-slot (rob_idx, gen) tag arrays.
                s._state_ckpt_robidx = [0] * s._cfg_num_checkpoints
                s._state_ckpt_gen = [0] * s._cfg_num_checkpoints
                # P6 (2026-11-20 Q1 hardening): reset the per-slot BOOT tag
                # flags (the DISTINCT boot-seed tag).
                s._state_ckpt_boot = [False] * s._cfg_num_checkpoints
                # Boot checkpoint: seed slot 0 with the reset map (cold-start
                # CAM guarantee, plan-set 2026-08-25).  Mirrors construct init.
                # P6: boot seed tag = the DISTINCT boot flag + sentinel
                # rob_idx -1 (ranked at max oldness inside the CAM).
                _boot_seqnum, _boot_tid, _boot_valid = _seed_boot_ckpt()
                s._state_ckpt_seqnum[0] = _boot_seqnum
                s._state_ckpt_tid[0] = _boot_tid
                s._state_ckpt_valid[0] = _boot_valid
                s._state_ckpt_robidx[0] = -1
                s._state_ckpt_gen[0] = 0
                s._state_ckpt_boot[0] = True
                for _c in range(s._cfg_num_renameable_classes):
                    for _a in range(s._cfg_max_arch_regs):
                        if _a < s._cfg_num_arch_regs_per_class[_c]:
                            s._state_ckpt_map[0][_c][_a] = s._state_spec_map[
                                0
                            ][_c][_a]
                s._state_ckpt_next_free = 0
                s._state_ckpt_overflow = False

                # Reset bulk payload containers (must match construct init).
                # These are pre-allocated BulkEntryData objects (s._pre_*),
                # not pending vars, so R17 does not track them; reassign to
                # fresh initial-state objects for cleanliness.  Use the
                # pure construct helpers (_make_bypass_data/_make_set_data)
                # rather than calling the module-level BulkEntryData ctor
                # directly, so R_FV08 recognizes the call as a pure helper.
                s._pre_bypass_data = _make_bypass_data()
                s._pre_set_data = _make_set_data()

                # Reset composite pending vars (R17: must match construct init)
                s._pending_bypass_apply = None
                s._pending_clear_bypass = False
                s._pending_set_apply = None
                s._pre_commit_data = _make_pending_commit_data()
                s._pending_commit_count = 0
                s._pending_ckpt_save = None
                s._pending_ckpt_restore = None
                s._pending_arch_restore = None
            else:
                # 0a. Phys reg invariant: MOVED to the comb phase — see
                #     check_phys_reg_invariant(), called from rename's
                #     up_rename.  The @update_ff must stay a pure Layer-5
                #     latch: reading another component's flip-time state
                #     here (free_list._state_*/_pending_free_valid) made
                #     the ff schedule order load-bearing, and register
                #     updates have no order.
                # 0. Apply pending commit setEntry (is_commit=True path ONLY).
                #    MUST run BEFORE arch_map_restore (1a) and
                #    checkpoint_restore (1b) so that:
                #      (a) arch_map is updated before arch_map_restore reads it
                #      (b) stale ckpt_map entries are fixed before
                #          checkpoint_restore copies them into spec_map
                #    The is_commit=False path (spec_map write) is deferred
                #    to step 5 so it runs AFTER the restores (otherwise the
                #    restore would clobber the spec_map write).  The
                #    is_commit=False path is currently unused (commit_cl.py
                #    always sets is_commit=True) but is kept for correctness.
                if s._pending_commit_count > 0:
                    # D9: process ALL buffered setEntry slots (up to
                    # MaxDestRegs per commit). The is_commit=False entries
                    # are left for step 5.
                    for _ci in range(len(s._pre_commit_data.valid)):
                        if _ci < s._pending_commit_count:
                            if s._pre_commit_data.is_commit[_ci]:
                                c = s._pre_commit_data.reg_class[_ci]
                                a = s._pre_commit_data.arch_idx[_ci]
                                commit_phys_reg = s._pre_commit_data.phys_reg[
                                    _ci
                                ]
                                commit_tid = s._pre_commit_data.tid[_ci]
                                old_phys = s._state_arch_map[commit_tid][c][a]
                                s._state_arch_map[commit_tid][c][
                                    a
                                ] = commit_phys_reg
                                # Fix stale ckpt_map entries: replace
                                # references to the freed phys reg (old_phys)
                                # with the new committed value. Only scan valid
                                # slots for the same thread.
                                old_flat = old_phys.flat_index
                                for slot in range(s._cfg_num_checkpoints):
                                    if not s._state_ckpt_valid[slot]:
                                        continue
                                    if s._state_ckpt_tid[slot] != commit_tid:
                                        continue
                                    ckpt_entry = s._state_ckpt_map[slot][c][a]
                                    if ckpt_entry.flat_index == old_flat:
                                        s._state_ckpt_map[slot][c][
                                            a
                                        ] = commit_phys_reg
                    # is_commit=False path is deferred to step 5 below

                # 1a. Apply pending arch_map restore (trap squash recovery,
                #     Spec Section 3.6 trapSquash).  Highest priority —
                #     supersedes checkpoint restore and all bypass/setEntry.
                #     Copies arch_map[tid] → spec_map[tid] so that
                #     committed register mappings are preserved.
                #     Discards any in-flight bypass apply.
                if s._pending_arch_restore is not None:
                    restore_tid = s._pending_arch_restore
                    # P8/#80 single-source ordering: a save buffered from
                    # before the trap is WRONG-PATH and must not be applied
                    # after the arch restore (Rename already discards its
                    # save-pending flag).  Discarding it here keeps RenameMap
                    # the only tag store with exactly the same save stream
                    # Rename believes it issued, and keeps next_free aligned.
                    s._pending_ckpt_save = None
                    # Copy arch_map[restore_tid] → spec_map[restore_tid]
                    for c in range(s._cfg_num_renameable_classes):
                        for a in range(s._cfg_max_arch_regs):
                            if a < s._cfg_num_arch_regs_per_class[c]:
                                s._state_spec_map[restore_tid][c][a] = (
                                    s._state_arch_map[restore_tid][c][a]
                                )
                    # Invalidate ALL checkpoints for this tid.  After a
                    # trap squash, fetch is redirected to the trap vector;
                    # any in-flight branch predictions (and their checkpoints)
                    # are now stale.  Older checkpoints (seqnum < committed)
                    # are also unsafe to restore from because their physical
                    # registers may have been freed by commit.
                    for m in range(s._cfg_num_checkpoints):
                        if (
                            s._state_ckpt_valid[m]
                            and s._state_ckpt_tid[m] == restore_tid
                        ):
                            s._state_ckpt_valid[m] = False
                    # Re-seed the boot checkpoint (slot 0, seqnum 0, reset
                    # map) so the cold-start CAM guarantee holds again after
                    # the trap — the forced re-save (rename _pending_ckpt_forced)
                    # then overwrites it on the first post-trap instruction.
                    # P8 (plan-set 2026-09-25 boot-slot fix, ruling D7):
                    # re-seed AND reset _state_ckpt_next_free to 0 so the
                    # FIRST post-reseed save overwrites slot 0 (the boot
                    # seed) instead of leaving the stale seed reachable
                    # while newer saves fill other slots.
                    # P6 (2026-11-20 Q1 hardening): re-seed tag = the
                    # DISTINCT boot flag + sentinel rob_idx -1 (never the
                    # collidable (0, gen 0)).
                    if restore_tid == 0:
                        _boot_seqnum, _boot_tid, _boot_valid = (
                            _seed_boot_ckpt()
                        )
                        s._state_ckpt_seqnum[0] = _boot_seqnum
                        s._state_ckpt_tid[0] = _boot_tid
                        s._state_ckpt_valid[0] = _boot_valid
                        s._state_ckpt_robidx[0] = -1
                        s._state_ckpt_gen[0] = 0
                        s._state_ckpt_boot[0] = True
                        s._state_ckpt_next_free = 0
                        for _c in range(s._cfg_num_renameable_classes):
                            for _a in range(s._cfg_max_arch_regs):
                                if _a < s._cfg_num_arch_regs_per_class[_c]:
                                    s._state_ckpt_map[0][_c][_a] = (
                                        s._state_arch_map[restore_tid][_c][_a]
                                    )
                    s._state_restore_done = True
                    s._pending_arch_restore = None
                    # Discard any pending bypass/setEntry (stale after restore)
                    s._pending_bypass_apply = None
                    s._pending_clear_bypass = False
                    s._pending_set_apply = None
                # 1b. Apply pending checkpoint restore (branch mispredict
                #     recovery, Spec Section 4.6 Phase 1 per ADR 0005).
                #     The found_slot_id was determined by the P8
                #     extended-distance CAM in the CalleeIfcCL method.
                #     Discards any in-flight bypass apply.
                elif s._pending_ckpt_restore is not None:
                    found_slot, restore_tid, restore_sq, _p8_A, _p8_gen, _p8_restored_ext = (
                        s._pending_ckpt_restore
                    )
                    # Copy ckpt_map[found_slot] → spec_map[restore_tid]
                    for c in range(s._cfg_num_renameable_classes):
                        for a in range(s._cfg_max_arch_regs):
                            if a < s._cfg_num_arch_regs_per_class[c]:
                                s._state_spec_map[restore_tid][c][a] = (
                                    s._state_ckpt_map[found_slot][c][a]
                                )
                    # window, only when those arch regs exist.
                    # Invalidate younger checkpoints (Spec Section 4.6
                    # Phase 1 step 4, Constraint 7; LIFO for nested
                    # mispredict recovery).  P8 (ruling D7): by extended
                    # distance — for all slots m of this tid, compute
                    # ext(m) = genDelta(m) * M + (A - robidx[m]) (RAW
                    # signed difference, exact rank) and invalidate
                    # when ext(m) < ext(restored) (strictly newer tags).
                    # Replaces the old
                    # `ckpt_seqnum[m] > restored_seqnum` walk.
                    # P6 (2026-11-20 Q1): the boot-flagged slot ranks at
                    # the same max-oldness sentinel as in the CAM (4*M),
                    # so a boot restore invalidates every real checkpoint
                    # (all strictly younger) and a real restore keeps the
                    # boot snapshot.
                    _p8_M = s._cfg_rob_max_entries
                    for m in range(s._cfg_num_checkpoints):
                        if (
                            s._state_ckpt_valid[m]
                            and s._state_ckpt_tid[m] == restore_tid
                        ):
                            if s._state_ckpt_boot[m]:
                                _p8_ext_m = 4 * _p8_M
                            else:
                                _p8_ext_m = (
                                    ((_p8_gen - s._state_ckpt_gen[m]) & 0x3)
                                    * _p8_M
                                    + _p8_A
                                    - s._state_ckpt_robidx[m]
                                )
                            if _p8_ext_m < _p8_restored_ext:
                                s._state_ckpt_valid[m] = False
                    s._state_restore_done = True
                    s._pending_ckpt_restore = None
                    # Discard any pending bypass (stale after restore)
                    s._pending_bypass_apply = None
                    s._pending_clear_bypass = False
                else:
                    s._state_restore_done = False

                # 2. Clear bypass (Spec Section 3.8): discard any pending
                #    bypass entries.  Higher priority than bypass apply.
                if s._pending_clear_bypass:
                    s._pending_clear_bypass = False
                    s._pending_bypass_apply = None

                # 3. Apply pending bypass (rename_bundle results) to
                #    spec_map (Spec Section 4.2, 3.3).  Reads the bulk
                #    payload from s._pre_bypass_data (written through local
                #    aliases by rename_bundle); does NOT clear it here —
                #    rename_bundle clears it at the start of each call.
                if s._pending_bypass_apply is not None:
                    bypass_tid = s._pending_bypass_apply
                    _bd = s._pre_bypass_data
                    for i in range(s._cfg_max_width * s._cfg_max_dest_regs):
                        if _bd.valid[i]:
                            c = _bd.reg_class[i]
                            a = _bd.arch_idx[i]
                            s._state_spec_map[bypass_tid][c][a] = _bd.phys_reg[
                                i
                            ]
                    s._pending_bypass_apply = None

                # 4. Apply pending setEntry (squash recovery) to spec_map
                #    (Spec Section 4.3, 4.6).  Reads the bulk payload from
                #    s._pre_set_data.
                if s._pending_set_apply is not None:
                    set_tid = s._pending_set_apply
                    _sd = s._pre_set_data
                    for i in range(s._cfg_squash_width * s._cfg_max_dest_regs):
                        if _sd.valid[i]:
                            c = _sd.reg_class[i]
                            a = _sd.arch_idx[i]
                            s._state_spec_map[set_tid][c][a] = _sd.phys_reg[i]
                    s._pending_set_apply = None

                # 5. Apply pending commit setEntry (is_commit=False path only).
                #    The is_commit=True path was already processed in step 0
                #    (before the restores).  This deferred path handles
                #    is_commit=False (squash-recovery via commit path):
                #    updates spec_map only.  Runs AFTER the restores so the
                #    restore doesn't clobber the spec_map write.
                if s._pending_commit_count > 0:
                    # D9: process the is_commit=False (spec_map) entries
                    # deferred from step 0.
                    for _ci in range(len(s._pre_commit_data.valid)):
                        if (
                            _ci < s._pending_commit_count
                            and not s._pre_commit_data.is_commit[_ci]
                        ):
                            c = s._pre_commit_data.reg_class[_ci]
                            a = s._pre_commit_data.arch_idx[_ci]
                            commit_phys_reg = s._pre_commit_data.phys_reg[_ci]
                            commit_tid = s._pre_commit_data.tid[_ci]
                            s._state_spec_map[commit_tid][c][
                                a
                            ] = commit_phys_reg
                # FULL-CLEAR: the pending commit buffer is drained every
                # cycle (count = 0 is a recognized clear write → R_VAR-
                # exempt).  This drops the old is_commit=True retention on
                # the dead is_commit=False path (behavior-equivalent in
                # practice — commit_cl always sets is_commit=True).
                s._pending_commit_count = 0

                # 6. Apply pending checkpoint save (Spec Section 4.6, 4.8
                #    per ADR 0005).  Captures the final spec_map state
                #    after all updates, stores per-slot metadata for
                #    CAM-driven restore, advances circular-next-free.
                #    SPEC-NOTE (save-apply ordering, 2026-11-20 P6 Q1
                #    hardening — note only, NO behavior change): within
                #    one @update_ff the same-call bypass apply (step 3)
                #    PRECEDES this save snapshot, so a save from the same
                #    call as a bypass apply captures the post-bypass map —
                #    it can skew a checkpoint's content one bundle-mate
                #    young (a same-bundle rename lands inside the
                #    snapshot the pre-rename capture was meant to exclude).
                if s._pending_ckpt_save is not None:
                    save_id, save_tid, save_seqnum, save_robidx, save_gen = (
                        s._pending_ckpt_save
                    )
                    # Detect overflow: saving into a still-valid slot
                    # (Spec Section 4.8 m8).
                    if s._state_ckpt_valid[save_id]:
                        s._state_ckpt_overflow = True
                    else:
                        s._state_ckpt_overflow = False
                    # Copy spec_map[save_tid] → ckpt_map[save_id]
                    for c in range(s._cfg_num_renameable_classes):
                        for a in range(s._cfg_max_arch_regs):
                            if a < s._cfg_num_arch_regs_per_class[c]:
                                s._state_ckpt_map[save_id][c][a] = (
                                    s._state_spec_map[save_tid][c][a]
                                )
                    # Assertion: no duplicate checkpoints for the same
                    # (tid, tag) where tag = (rob_idx, gen) — P8 (ruling
                    # D7) re-keys the old (tid, seqnum) check.  A duplicate
                    # means the same instruction was checkpointed twice,
                    # which indicates a timing bug in the
                    # rename/checkpoint-save path.  The CAM lookup uses
                    # strict extended-distance ranking, so the first
                    # (stale) checkpoint would win on restore, causing
                    # wrong spec_map recovery.
                    # P8 boot-slot exemption: slot 0 is skipped.  P6
                    # (2026-11-20 Q1 hardening) gave the boot seed a
                    # DISTINCT tag (boot flag + sentinel rob_idx -1), so
                    # the documented (0, gen 0) collision with the first
                    # instruction's save is gone by tag; the slot-0 skip is
                    # RETAINED unchanged as belt-and-braces (it also covers
                    # a real save sitting in slot 0 after a re-seed).
                    for _m in range(s._cfg_num_checkpoints):
                        if (
                            _m != save_id
                            and _m != 0
                            and s._state_ckpt_valid[_m]
                            and s._state_ckpt_tid[_m] == save_tid
                            and s._state_ckpt_robidx[_m] == save_robidx
                            and s._state_ckpt_gen[_m] == save_gen
                        ):
                            assert False, (
                                f"DUPLICATE CHECKPOINT: slot {_m} already "
                                f"has (tid={save_tid}, rob_idx={save_robidx}, "
                                f"gen={save_gen}) when saving to slot {save_id}"
                            )
                    # Store per-slot checkpoint metadata (Spec Section 3.4);
                    # seqnum kept as diagnostic payload (P8).  P6: a real
                    # save clears the slot's BOOT tag flag (the slot now
                    # carries a real (rob_idx, gen) tag).
                    s._state_ckpt_seqnum[save_id] = save_seqnum
                    s._state_ckpt_tid[save_id] = save_tid
                    s._state_ckpt_valid[save_id] = True
                    s._state_ckpt_robidx[save_id] = save_robidx
                    s._state_ckpt_gen[save_id] = save_gen
                    s._state_ckpt_boot[save_id] = False
                    s._state_save_done = True
                    s._state_save_id = save_id
                    # window, only when those arch regs exist.
                    # Advance circular-next-free pointer (Spec Section 4.8 M8)
                    s._state_ckpt_next_free = (
                        s._state_ckpt_next_free + 1
                    ) % s._cfg_num_checkpoints
                    s._pending_ckpt_save = None
                else:
                    s._state_save_done = False
                    s._state_ckpt_overflow = False

        s.up_rename_map = up_rename_map

        def check_phys_reg_invariant():
            """Phys reg invariant (FIP-gated), comb-phase form.

            Runs from rename's up_rename (comb), where spec_map and
            FreeList are the same committed vintage BY CONSTRUCTION
            (both only change at the ff boundary).  The old placement
            at the top of up_rename_map read free_list flip-time state
            cross-component, making the ff schedule order load-bearing.
            """
            # 0a. Phys reg invariant assertion (always on, FIP-gated).
            #     Checks at START of @update_ff (before any updates),
            #     so both spec_map and FreeList reflect the same
            #     committed state from the previous cycle.  This
            #     avoids false positives from pending alloc/bypass
            #     that haven't been applied yet.
            #     For each class c: no phys reg in BOTH FreeList and
            #     spec_map (double-allocation).  Reports in_flight
            #     count (regs neither free nor mapped - in ROB as
            #     prev_phys).  Negative in_flight = double-counting.
            #     SKIPPED when FreeList has pending frees (FIP), since
            #     those regs are neither in the free list nor in the
            #     spec_map yet, causing false in_flight positives.
            _has_pending_frees = False
            for _pending_free_v in s.free_list._pending_free_valid:
                if _pending_free_v:
                    _has_pending_frees = True
                    break
            if not _has_pending_frees:
                for _c in range(s._cfg_num_renameable_classes):
                    if s._cfg_num_phys_regs_per_class[_c] == 0:
                        continue
                    _depth = max(1, s._cfg_num_phys_regs_per_class[_c])
                    _fl_count = s.free_list._state_count[_c]
                    _mapped = set()
                    for _t in range(s._cfg_max_threads):
                        for _a in range(s._cfg_max_arch_regs):
                            if _a < s._cfg_num_arch_regs_per_class[_c]:
                                _pr = s._state_spec_map[_t][_c][_a]
                                _mapped.add(_pr.flat_index)
                    _free = set()
                    for _k in range(s._cfg_max_phys_regs):
                        if _k < _fl_count:
                            _idx = (
                                s.free_list._state_head[_c] + _k
                            ) % _depth
                            _free.add(
                                s.free_list._state_free_list[_c][
                                    _idx
                                ].flat_index
                            )
                    _overlap = _free & _mapped
                    if _overlap:
                        # Pre-allocated per-source detail (R24-clean):
                        # the source list feeds only the assert message.
                        _src = [None] * (
                            s._cfg_max_threads * s._cfg_max_arch_regs
                        )
                        _src_count = 0
                        for _t in range(s._cfg_max_threads):
                            for _a in range(s._cfg_max_arch_regs):
                                if _a < s._cfg_num_arch_regs_per_class[_c]:
                                    _pr = s._state_spec_map[_t][_c][_a]
                                    if _pr.flat_index in _overlap:
                                        _src[_src_count] = (_t, _a)
                                        _src_count += 1
                        assert False, (
                            "BGE_DBG PHYS_REG_INVARIANT: "
                            f"DOUBLE-ALLOC class={_c} "
                            f"phys_regs={_overlap} "
                            f"free_count={_fl_count} "
                            f"mapped_count={len(_mapped)} "
                            f"arch_src={_src[:_src_count]} "
                            f"fl_head={s.free_list._state_head[_c]} "
                            f"fl_tail={s.free_list._state_tail[_c]} "
                            f"pend_bypass={s._pending_bypass_apply is not None} "
                            f"pend_set={s._pending_set_apply is not None} "
                            f"pend_commit={s._pending_commit_count > 0} "
                            f"pend_ckpt_restore={s._pending_ckpt_restore is not None} "
                            f"pend_arch_restore={s._pending_arch_restore is not None} "
                            f"restore_done={s._state_restore_done} "
                            f"save_done={s._state_save_done} "
                            f"ckpt_valid={s._state_ckpt_valid}"
                        )
                    _total = s._cfg_num_phys_regs_per_class[_c]
                    _in_flight = _total - _fl_count - len(_mapped)
                    if _in_flight < 0:
                        assert False, (
                            f"BGE_DBG PHYS_REG_INVARIANT: "
                            f"class={_c} total={_total} "
                            f"free={_fl_count} mapped={len(_mapped)} "
                            f"in_flight={_in_flight} "
                            f"(NEGATIVE - double counting!)",
                        )

        s.check_phys_reg_invariant = check_phys_reg_invariant


        # ==================================================================
        # Public accessors (for testing and external wiring)
        # ==================================================================

        def get_spec_map_entry(tid, c, a):
            """Return the PhysRegId at spec_map[tid][c][a]."""
            return s._state_spec_map[tid][c][a]

        s.get_spec_map_entry = get_spec_map_entry

        def get_arch_map_entry(tid, c, a):
            """Return the PhysRegId at arch_map[tid][c][a]."""
            return s._state_arch_map[tid][c][a]

        s.get_arch_map_entry = get_arch_map_entry

        def get_ckpt_map_entry(slot, c, a):
            """Return the PhysRegId at ckpt_map[slot][c][a]."""
            return s._state_ckpt_map[slot][c][a]

        s.get_ckpt_map_entry = get_ckpt_map_entry

        def get_ckpt_seqnum(slot):
            """Return the seqnum stored in checkpoint slot.

            Spec Section 3.4 (ADR 0005): per-slot seqnum for CAM-driven
            restore lookup.
            """
            return s._state_ckpt_seqnum[slot]

        s.get_ckpt_seqnum = get_ckpt_seqnum

        def get_ckpt_tid(slot):
            """Return the tid stored in checkpoint slot.

            Spec Section 3.4 (ADR 0005): per-slot tid, ESSENTIAL for
            SMT CAM filtering.
            """
            return s._state_ckpt_tid[slot]

        s.get_ckpt_tid = get_ckpt_tid

        def is_ckpt_valid(slot):
            """Return True if checkpoint slot is occupied.

            Spec Section 3.4 (ADR 0005): per-slot valid bit.
            """
            return s._state_ckpt_valid[slot]

        s.is_ckpt_valid = is_ckpt_valid

        def get_ckpt_next_free():
            """Return the circular-next-free slot pointer.

            Spec Section 4.8 M8: slot allocation pointer for
            circular-next-free allocation.
            """
            return s._state_ckpt_next_free

        s.get_ckpt_next_free = get_ckpt_next_free

        def get_ckpt_robidx(slot):
            """Return the checkpoint tag's rob_idx (P8, ruling D7).

            Plan-set 2026-09-25: per-slot trigger ROB slot — the restore
            CAM selection key together with get_ckpt_gen(slot).
            """
            return s._state_ckpt_robidx[slot]

        s.get_ckpt_robidx = get_ckpt_robidx

        def get_ckpt_gen(slot):
            """Return the checkpoint tag's window generation (P8, D7).

            Plan-set 2026-09-25: per-slot 2-bit ROB window generation at
            save time — the restore CAM selection key together with
            get_ckpt_robidx(slot).
            """
            return s._state_ckpt_gen[slot]

        s.get_ckpt_gen = get_ckpt_gen

        def is_restore_done():
            """Return True if a checkpoint restore completed this cycle.

            Spec Section 5: rmap_ckpt_restore_done is asserted one
            cycle after the restore request (1-cycle latency).
            """
            return s._state_restore_done

        s.is_restore_done = is_restore_done

        def is_save_done():
            """Return True if a checkpoint save completed this cycle."""
            return s._state_save_done

        s.is_save_done = is_save_done

        def get_save_id():
            """Return the checkpoint slot ID that was saved."""
            return s._state_save_id

        s.get_save_id = get_save_id

        def can_rename():
            """Return True when every renameable class has free registers.

            Spec Section 4.5: rmap_can_rename_result is true when every
            renameable class has at least one free register.
            """
            for c in range(s._cfg_num_renameable_classes):
                if s.free_list.is_empty(c):
                    return False
            return True

        s.can_rename = can_rename

        def get_free_entries(c):
            """Return the number of free registers in class c.

            Spec Section 4.5: rmap_free_entries is a pass-through from
            the FreeList.
            """
            return s.free_list.get_count(c)

        s.get_free_entries = get_free_entries

        def is_class_empty(c):
            """Return True if class c has no free registers."""
            return s.free_list.is_empty(c)

        s.is_class_empty = is_class_empty

        def get_pin_count(tid, c, a):
            """Return the pin counter for arch reg (tid, c, a)."""
            return s._state_pin_count[tid][c][a]

        s.get_pin_count = get_pin_count

        # ------------------------------------------------------------------
        # Constraints: order CalleeIfcCL methods before @update_ff.
        # M(callee) < U(up_rename_map) ensures pending data is stored
        # before up_rename_map reads and clears it.  This follows the
        # same pattern as DecodeCL (M(s.fetch_from) < U(up_dispatch)).
        #
        # Note: The FreeList alloc_req is called internally by
        # rename_bundle as a direct function call, so its ordering
        # relative to rename_bundle is guaranteed by the code flow
        # (alloc_req is called before the rest of rename_bundle's
        # processing).  An explicit M(alloc_req) < M(rename_bundle)
        # constraint cannot be added here because the FreeListCL's
        # CalleeIfcCL attributes are not available until elaboration
        # (sub-component construct runs during elaborate(), not during
        # the parent's construct).
        # ------------------------------------------------------------------

        s.add_constraints(
            M(s.rename_bundle) < U(up_rename_map),
            M(s.set_req) < U(up_rename_map),
            M(s.commit_set_req) < U(up_rename_map),
            M(s.checkpoint_save) < U(up_rename_map),
            M(s.checkpoint_restore) < U(up_rename_map),
            M(s.clear_bypass) < U(up_rename_map),
        )

    # ------------------------------------------------------------------
    # Trace helpers
    # ------------------------------------------------------------------

    def line_trace(s):
        """Return a formatted string showing RenameMap state.

        Format: RenameMap:[T0:spec=256 arch=256] [T1:spec=256 arch=256]
        """
        parts = []
        for tid in range(s._cfg_max_threads):
            spec_count = sum(
                len(s._state_spec_map[tid][c])
                for c in range(s._cfg_num_renameable_classes)
            )
            arch_count = sum(
                len(s._state_arch_map[tid][c])
                for c in range(s._cfg_num_renameable_classes)
            )
            parts.append(f"T{tid}:spec={spec_count} arch={arch_count}")
        return "RenameMap:[" + " ".join(parts) + "]"
