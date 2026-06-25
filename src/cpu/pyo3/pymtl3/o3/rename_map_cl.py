"""RenameMapCL — Rename Map Table (CL implementation).

Spec reference: RenameMap_Block_Spec.md Sections 1-8.

Maintains the architectural-to-physical register mapping for the O3
CPU's rename stage.  Three logical views of the mapping state exist:

  - **Speculative map** — active working copy, updated on every
    ``rename()`` and squash-recovery ``setEntry()``.
  - **Architectural (commit) map** — shadow copy updated only by
    Commit-driven ``setEntry()`` (when ``cmt_map_is_commit`` is
    asserted).  Represents precise architectural state.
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

# ---------------------------------------------------------------------------
# Path setup: pymtl3
# ---------------------------------------------------------------------------

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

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
from .interfaces.commit_renamemap_ifc import (
    CommitRenameMapReq,
    CommitRenameMapResp,
)
from .interfaces.renamemap_checkpoint_ifc import (
    RenameMapCheckpointSaveReq,
    RenameMapCheckpointSaveResp,
    RenameMapCheckpointRestoreReq,
    RenameMapCheckpointRestoreResp,
)
from .interfaces.rename_freelist_ifc import RenameFreeListReq, RenameFreeListResp
from .interfaces.free_list_checkpoint_ifc import (
    FreeListCheckpointSaveReq,
    FreeListCheckpointRestoreReq,
)
from .interfaces.types import PhysRegId, RegId, REG_CLASS_MISC
from .params import O3Params as P
from .free_list_cl import FreeListCL


# ---------------------------------------------------------------------------
# RenameMapCL
# ---------------------------------------------------------------------------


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
                     (updates both spec_map and arch_map when
                     is_commit=True),
                     checkpoint_save -- Rename -> RenameMap checkpoint
                     save,
                     checkpoint_restore -- Rename -> RenameMap
                     checkpoint restore
      - Internal sub-component: FreeListCL (alloc_req called from
        rename_bundle; checkpoint_save/restore forwarded for atomicity;
        free_req wired externally by parent)
    """

    def construct(
        s,
        cfg_num_phys_regs_per_class=None,
        cfg_num_arch_regs_per_class=None,
        cfg_max_threads=P.MaxThreads,
        cfg_num_checkpoints=P.MaxCheckpoints,
        cfg_max_width=P.MaxWidth,
        cfg_max_src_regs=P.MaxSrcRegs,
        cfg_max_dest_regs=P.MaxDestRegs,
    ):
        # ------------------------------------------------------------------
        # Config parameters (s._cfg_*)
        # ------------------------------------------------------------------

        if cfg_num_phys_regs_per_class is None:
            cfg_num_phys_regs_per_class = [
                P.NumPhysIntRegs,      # 0: Int (256)
                P.NumPhysFloatRegs,    # 1: Float (256)
                P.NumPhysVecRegs,      # 2: Vec (256)
                P.NumPhysVecRegs,      # 3: VecElem (256)
                P.NumPhysVecPredRegs,  # 4: VecPred (32)
                P.NumPhysMatRegs,      # 5: Mat (2)
                P.NumPhysCCRegs,       # 6: CC (0)
            ]
        s._cfg_num_phys_regs_per_class = list(cfg_num_phys_regs_per_class)

        if cfg_num_arch_regs_per_class is None:
            cfg_num_arch_regs_per_class = [32, 32, 32, 32, 32, 2, 0]
        s._cfg_num_arch_regs_per_class = list(cfg_num_arch_regs_per_class)

        s._cfg_max_threads = cfg_max_threads
        s._cfg_num_checkpoints = cfg_num_checkpoints
        s._cfg_max_width = cfg_max_width
        s._cfg_max_src_regs = cfg_max_src_regs
        s._cfg_max_dest_regs = cfg_max_dest_regs
        s._cfg_num_renameable_classes = 7
        s._cfg_squash_width = P.SquashWidth
        s._cfg_max_arch_regs = max(s._cfg_num_arch_regs_per_class)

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
        def _make_spec_map():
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
            result = [None] * s._cfg_max_threads
            for _t in range(s._cfg_max_threads):
                thread_map = [None] * s._cfg_num_renameable_classes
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
        def _make_ckpt_map():
            """Create checkpoint storage: all default PhysRegId entries.

            Spec Section 3.4: ckpt_map[slot][class][arch_idx] stores
            saved speculative mappings.  Initialized to default
            (invalid) PhysRegId on reset.

            Pure helper (no .append, no comprehensions) — safe for
            @update_ff under fv-strict.
            """
            result = [None] * s._cfg_num_checkpoints
            for _slot in range(s._cfg_num_checkpoints):
                slot_map = [None] * s._cfg_num_renameable_classes
                for c in range(s._cfg_num_renameable_classes):
                    class_map = [None] * s._cfg_max_arch_regs
                    for a in range(s._cfg_max_arch_regs):
                        if a < s._cfg_num_arch_regs_per_class[c]:
                            class_map[a] = _make_phys_reg_id()
                    slot_map[c] = class_map
                result[_slot] = slot_map
            return result

        # cl_check: const_func
        def _make_pin_count():
            """Create pin counter array: all zeros.

            Spec Section 4.2: pin counters track pinned writes per
            arch register.  Since PhysRegId does not carry pin fields,
            counters are stored separately.  Initialized to 0.

            Pure helper (no .append, no comprehensions) — safe for
            @update_ff under fv-strict.
            """
            result = [None] * s._cfg_max_threads
            for _t in range(s._cfg_max_threads):
                thread_count = [None] * s._cfg_num_renameable_classes
                for c in range(s._cfg_num_renameable_classes):
                    thread_count[c] = [0] * s._cfg_max_arch_regs
                result[_t] = thread_count
            return result

        s._make_spec_map = _make_spec_map
        s._make_ckpt_map = _make_ckpt_map
        s._make_pin_count = _make_pin_count

        # cl_check: const_func
        def _make_bypass_phys_reg():
            """Create bypass phys-reg array: all default PhysRegId.
            Pure helper (no comprehensions) — safe for @update_ff under fv-strict."""
            return [_make_phys_reg_id()] * (s._cfg_max_width * s._cfg_max_dest_regs)

        # cl_check: const_func
        def _make_set_phys_reg():
            """Create set phys-reg array: all default PhysRegId.
            Pure helper (no comprehensions) — safe for @update_ff under fv-strict."""
            return [_make_phys_reg_id()] * (s._cfg_squash_width * s._cfg_max_dest_regs)

        s._make_bypass_phys_reg = _make_bypass_phys_reg
        s._make_set_phys_reg = _make_set_phys_reg

        # cl_check: const_func
        def _make_phys_reg_id(reg_class=0, index=0, flat_index=0):
            """Create a PhysRegId (wrapper for R32 compliance)."""
            return PhysRegId(
                reg_class=reg_class, index=index, flat_index=flat_index
            )

        s._make_phys_reg_id = _make_phys_reg_id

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
        # cl_check: allow R30
        s.free_list = FreeListCL(  # cl_check: allow R30
            cfg_num_phys_regs_per_class=s._cfg_num_phys_regs_per_class,
            cfg_max_threads=cfg_max_threads,
            cfg_alloc_width=N_RENAME,
            cfg_num_checkpoints=cfg_num_checkpoints,
            cfg_init_consumed_per_class=s._cfg_num_arch_regs_per_class,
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

        # ------------------------------------------------------------------
        # Pending variables (s._pending_* -- written by CalleeIfcCL,
        # consumed/cleared by @update_ff)
        # ------------------------------------------------------------------

        # Bypass buffer for intra-bundle dependency (Spec Section 3.3)
        # Written by rename_bundle, read within the same call for
        # same-cycle rename->lookup visibility, applied to spec_map
        # by @update_ff.
        s._pending_bypass_valid = [False] * (s._cfg_max_width * s._cfg_max_dest_regs)
        s._pending_bypass_class = [0] * (s._cfg_max_width * s._cfg_max_dest_regs)
        s._pending_bypass_arch_idx = [0] * (s._cfg_max_width * s._cfg_max_dest_regs)
        s._pending_bypass_phys_reg = _make_bypass_phys_reg()
        s._pending_bypass_tid = 0

        # Squash-recovery batch setEntry (Spec Section 4.3, 4.6)
        s._pending_set_valid = [False] * (s._cfg_squash_width * s._cfg_max_dest_regs)
        s._pending_set_class = [0] * (s._cfg_squash_width * s._cfg_max_dest_regs)
        s._pending_set_arch_idx = [0] * (s._cfg_squash_width * s._cfg_max_dest_regs)
        s._pending_set_phys_reg = _make_set_phys_reg()
        s._pending_set_tid = 0

        # Commit-driven setEntry (Spec Section 4.3)
        s._pending_commit_valid = False
        s._pending_commit_class = 0
        s._pending_commit_arch_idx = 0
        s._pending_commit_phys_reg = _make_phys_reg_id()
        s._pending_commit_is_commit = False
        s._pending_commit_tid = 0

        # Checkpoint save/restore (Spec Section 4.6, 5)
        s._pending_ckpt_save_valid = False
        s._pending_ckpt_save_id = 0
        s._pending_ckpt_save_tid = 0
        s._pending_ckpt_restore_valid = False
        s._pending_ckpt_restore_id = 0
        s._pending_ckpt_restore_tid = 0

        # ------------------------------------------------------------------
        # Pre-allocated response objects (reused across CalleeIfcCL calls,
        # like DecodeCL's _pre_dr_pop_resp and FreeListCL's _pre_alloc_resp
        # patterns)
        # ------------------------------------------------------------------

        s._pre_lookup_resp = RenameMapLookupResp()
        s._pre_rename_resp = RenameMapRenameResp()
        s._pre_set_resp = RenameMapSetResp()
        s._pre_commit_resp = CommitRenameMapResp()
        s._pre_fl_alloc_req = RenameFreeListReq()
        s._pre_fl_ckpt_save_req = FreeListCheckpointSaveReq()
        s._pre_fl_ckpt_restore_req = FreeListCheckpointRestoreReq()

        # ------------------------------------------------------------------
        # Internal CallerIfcCL ports (connected to FreeListCL sub-component
        # for CalleeIfcCL method forwarding — avoids direct sub-component
        # calls from CalleeIfcCL methods)
        # ------------------------------------------------------------------

        # free_list_alloc -> free_list.alloc_req
        s.call_free_list_alloc = CallerIfcCL(Type=RenameFreeListResp)
        s.call_free_list_alloc //= s.free_list.alloc_req

        # free_list_ckpt_save -> free_list.checkpoint_save
        s.call_free_list_ckpt_save = CallerIfcCL(Type=None)
        s.call_free_list_ckpt_save //= s.free_list.checkpoint_save

        # free_list_ckpt_restore -> free_list.checkpoint_restore
        s.call_free_list_ckpt_restore = CallerIfcCL(Type=None)
        s.call_free_list_ckpt_restore //= s.free_list.checkpoint_restore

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

            # Clear bypass buffer for this cycle (Spec Section 3.3)
            for i in range(s._cfg_max_width * s._cfg_max_dest_regs):
                s._pending_bypass_valid[i] = False  # cl_check: allow=R14a
            s._pending_bypass_tid = tid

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
                            reg_class=7,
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
                        for j in range(s._cfg_max_width * s._cfg_max_dest_regs - 1, -1, -1):
                            if (
                                s._pending_bypass_valid[j]
                                and s._pending_bypass_class[j] == c
                                and s._pending_bypass_arch_idx[j] == arch_idx
                            ):
                                phys = s._pending_bypass_phys_reg[j]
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
                            reg_class=7,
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
                        rename_resp.rename_new_phys_reg[slot] = _make_phys_reg_id()
                        rename_resp.rename_prev_phys_reg[slot] = _make_phys_reg_id()
                    elif arch_idx >= s._cfg_num_arch_regs_per_class[c]:
                        # Out of bounds
                        rename_resp.rename_resp_valid[slot] = False
                        rename_resp.rename_new_phys_reg[slot] = _make_phys_reg_id()
                        rename_resp.rename_prev_phys_reg[slot] = _make_phys_reg_id()
                    else:
                        # Read prev from spec_map (with bypass,
                        # Spec Section 4.2)
                        prev_phys = None
                        for j in range(s._cfg_max_width * s._cfg_max_dest_regs - 1, -1, -1):
                            if (
                                s._pending_bypass_valid[j]
                                and s._pending_bypass_class[j] == c
                                and s._pending_bypass_arch_idx[j] == arch_idx
                            ):
                                prev_phys = s._pending_bypass_phys_reg[j]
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
                            s._pending_bypass_valid[slot] = True
                            s._pending_bypass_class[slot] = c
                            s._pending_bypass_arch_idx[slot] = arch_idx
                            s._pending_bypass_phys_reg[slot] = new_phys
                        else:
                            # Allocate from FreeList (Spec Section 4.2)
                            if fl_resp.fl_alloc_resp_valid[slot]:
                                new_phys = fl_resp.fl_alloc_resp_phys_reg[slot]
                                rename_resp.rename_resp_valid[slot] = True
                                rename_resp.rename_new_phys_reg[slot] = new_phys
                                rename_resp.rename_prev_phys_reg[slot] = prev_phys
                                # Update bypass buffer for same-cycle
                                # visibility (Spec Section 3.3)
                                s._pending_bypass_valid[slot] = True
                                s._pending_bypass_class[slot] = c
                                s._pending_bypass_arch_idx[slot] = arch_idx
                                s._pending_bypass_phys_reg[slot] = new_phys
                            else:
                                # Alloc failed (FreeList empty for class)
                                rename_resp.rename_resp_valid[slot] = False
                                rename_resp.rename_new_phys_reg[slot] = _make_phys_reg_id()
                                rename_resp.rename_prev_phys_reg[slot] = _make_phys_reg_id()

            return (lookup_resp, rename_resp)

        s.rename_bundle = CalleeIfcCL(  # cl_check: allow=R20
            method=_rename_bundle_method,
            rdy=lambda: True,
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
            for i in range(s._cfg_squash_width * s._cfg_max_dest_regs):
                resp.set_resp_done[i] = False
                if req.set_req_valid[i]:
                    arch_reg = req.set_arch_reg[i]
                    c = arch_reg.reg_class
                    a = arch_reg.index
                    if c < s._cfg_num_renameable_classes and a < s._cfg_num_arch_regs_per_class[c]:
                        s._pending_set_valid[i] = True
                        s._pending_set_class[i] = c
                        s._pending_set_arch_idx[i] = a
                        s._pending_set_phys_reg[i] = req.set_phys_reg[i]
                        resp.set_resp_done[i] = True
            s._pending_set_tid = tid
            return resp

        s.set_req = CalleeIfcCL(  # cl_check: allow=R20
            method=_set_req_method,
            rdy=lambda: True,
            Type=RenameMapSetResp,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- commit_set_req (Spec Section 4.3)
        # Commit-driven setEntry (updates both spec_map and arch_map
        # when is_commit=True).
        # ------------------------------------------------------------------

        def _commit_set_req_method(req, tid=0):
            """Process Commit-driven setEntry request.

            Spec reference: RenameMap_Block_Spec.md Section 4.3.

            Buffers a single setEntry operation in pending_* for
            @update_ff to apply.  When cmt_map_is_commit is asserted,
            both spec_map and arch_map are updated.  Otherwise (squash
            recovery via commit path), only spec_map is updated.

            rdy(): always True.
            """
            resp = s._pre_commit_resp
            resp.cmt_map_set_ack = False
            if req.cmt_map_set_req_valid:
                arch_reg = req.cmt_map_arch_reg
                c = arch_reg.reg_class
                a = arch_reg.index
                if c < s._cfg_num_renameable_classes and a < s._cfg_num_arch_regs_per_class[c]:
                    s._pending_commit_valid = True
                    s._pending_commit_class = c
                    s._pending_commit_arch_idx = a
                    s._pending_commit_phys_reg = req.cmt_map_phys_reg
                    s._pending_commit_is_commit = req.cmt_map_is_commit
                    s._pending_commit_tid = tid
                    resp.cmt_map_set_ack = True
            return resp

        s.commit_set_req = CalleeIfcCL(  # cl_check: allow=R20
            method=_commit_set_req_method,
            rdy=lambda: True,
            Type=CommitRenameMapResp,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- checkpoint_save (Spec Section 4.6, 5)
        # Saves speculative map to checkpoint storage.  Forwards to
        # FreeList for atomic checkpoint (Spec Section 8.5).
        # ------------------------------------------------------------------

        def _checkpoint_save_method(req):
            """Buffer checkpoint save request.

            Spec reference: RenameMap_Block_Spec.md Section 4.6, 5.

            Buffers the save request in pending_* for @update_ff to
            apply.  Also forwards to the FreeList for atomic checkpoint
            save (Spec Section 8.5: checkpoint atomicity).

            rdy(): returns not s._pending_ckpt_save_valid (can't save
            if already pending).
            """
            s._pending_ckpt_save_valid = True
            s._pending_ckpt_save_id = req.rmap_checkpoint_id
            s._pending_ckpt_save_tid = req.rmap_checkpoint_tid
            # Forward to FreeList for atomic checkpoint (Spec Section 8.5)
            fl_req = s._pre_fl_ckpt_save_req
            fl_req.fl_ckpt_save_valid = True
            fl_req.fl_ckpt_save_id = req.rmap_checkpoint_id
            s.call_free_list_ckpt_save(fl_req)

        s.checkpoint_save = CalleeIfcCL(  # cl_check: allow=R20
            method=_checkpoint_save_method,
            rdy=lambda: not s._pending_ckpt_save_valid,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- checkpoint_restore (Spec Section 4.6, 5)
        # Restores speculative map from checkpoint storage.  Forwards to
        # FreeList for atomic checkpoint (Spec Section 8.5).
        # ------------------------------------------------------------------

        def _checkpoint_restore_method(req):
            """Buffer checkpoint restore request.

            Spec reference: RenameMap_Block_Spec.md Section 4.6, 5.

            Buffers the restore request in pending_* for @update_ff to
            apply.  Restore is a registered 1-cycle operation; state is
            updated in the next @update_ff.  Also forwards to the
            FreeList for atomic checkpoint restore (Spec Section 8.5).

            rdy(): returns not s._pending_ckpt_restore_valid (can't
            restore if already pending).
            """
            s._pending_ckpt_restore_valid = True
            s._pending_ckpt_restore_id = req.rmap_checkpoint_restore_id
            s._pending_ckpt_restore_tid = req.rmap_checkpoint_restore_tid
            # Forward to FreeList for atomic checkpoint (Spec Section 8.5)
            fl_req = s._pre_fl_ckpt_restore_req
            fl_req.fl_ckpt_restore_valid = True
            fl_req.fl_ckpt_restore_id = req.rmap_checkpoint_restore_id
            s.call_free_list_ckpt_restore(fl_req)

        s.checkpoint_restore = CalleeIfcCL(  # cl_check: allow=R20
            method=_checkpoint_restore_method,
            rdy=lambda: not s._pending_ckpt_restore_valid,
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
            buffered for the current cycle.
            """
            for i in range(s._cfg_max_width * s._cfg_max_dest_regs):
                s._pending_bypass_valid[i] = False  # cl_check: allow=R14a

        s.clear_bypass = CalleeIfcCL(  # cl_check: allow=R20
            method=_clear_bypass_method,
            rdy=lambda: True,
        )

        # ==================================================================
        # Layer 5: @update_ff -- apply pending operations to state
        # (Spec Sections 4.1-4.7)
        # ==================================================================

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

                # Clear all pending buffers
                s._pending_bypass_valid = [False] * (s._cfg_max_width * s._cfg_max_dest_regs)
                s._pending_bypass_class = [0] * (s._cfg_max_width * s._cfg_max_dest_regs)
                s._pending_bypass_arch_idx = [0] * (s._cfg_max_width * s._cfg_max_dest_regs)
                s._pending_bypass_phys_reg = _make_bypass_phys_reg()
                s._pending_bypass_tid = 0
                s._pending_set_valid = [False] * (s._cfg_squash_width * s._cfg_max_dest_regs)
                s._pending_set_class = [0] * (s._cfg_squash_width * s._cfg_max_dest_regs)
                s._pending_set_arch_idx = [0] * (s._cfg_squash_width * s._cfg_max_dest_regs)
                s._pending_set_phys_reg = _make_set_phys_reg()
                s._pending_set_tid = 0
                s._pending_commit_valid = False
                s._pending_commit_class = 0
                s._pending_commit_arch_idx = 0
                s._pending_commit_phys_reg = _make_phys_reg_id()
                s._pending_commit_is_commit = False
                s._pending_commit_tid = 0
                s._pending_ckpt_save_valid = False
                s._pending_ckpt_save_id = 0
                s._pending_ckpt_save_tid = 0
                s._pending_ckpt_restore_valid = False
                s._pending_ckpt_restore_id = 0
                s._pending_ckpt_restore_tid = 0
            else:
                # 1. Apply pending checkpoint restore (highest priority,
                #    Spec Section 4.6)
                if s._pending_ckpt_restore_valid:
                    restore_id = s._pending_ckpt_restore_id
                    restore_tid = s._pending_ckpt_restore_tid
                    for c in range(s._cfg_num_renameable_classes):
                        for a in range(s._cfg_max_arch_regs):
                            if a < s._cfg_num_arch_regs_per_class[c]:
                                s._state_spec_map[restore_tid][c][a] = (
                                    s._state_ckpt_map[restore_id][c][a]
                                )
                    # Invalidate bypass buffer (stale pre-restore entries)
                    for i in range(s._cfg_max_width * s._cfg_max_dest_regs):
                        s._pending_bypass_valid[i] = False
                    s._state_restore_done = True
                    s._pending_ckpt_restore_valid = False
                else:
                    s._state_restore_done = False

                # 2. Apply pending bypass (rename_bundle results) to
                #    spec_map (Spec Section 4.2, 3.3)
                bypass_tid = s._pending_bypass_tid
                for i in range(s._cfg_max_width * s._cfg_max_dest_regs):
                    if s._pending_bypass_valid[i]:
                        c = s._pending_bypass_class[i]
                        a = s._pending_bypass_arch_idx[i]
                        s._state_spec_map[bypass_tid][c][a] = (
                            s._pending_bypass_phys_reg[i]
                        )
                        s._pending_bypass_valid[i] = False

                # 3. Apply pending setEntry (squash recovery) to spec_map
                #    (Spec Section 4.3, 4.6)
                set_tid = s._pending_set_tid
                for i in range(s._cfg_squash_width * s._cfg_max_dest_regs):
                    if s._pending_set_valid[i]:
                        c = s._pending_set_class[i]
                        a = s._pending_set_arch_idx[i]
                        s._state_spec_map[set_tid][c][a] = (
                            s._pending_set_phys_reg[i]
                        )
                        s._pending_set_valid[i] = False

                # 4. Apply pending commit setEntry to spec_map and
                #    arch_map (Spec Section 4.3)
                if s._pending_commit_valid:
                    c = s._pending_commit_class
                    a = s._pending_commit_arch_idx
                    commit_tid = s._pending_commit_tid
                    s._state_spec_map[commit_tid][c][a] = (
                        s._pending_commit_phys_reg
                    )
                    if s._pending_commit_is_commit:
                        s._state_arch_map[commit_tid][c][a] = (
                            s._pending_commit_phys_reg
                        )
                    s._pending_commit_valid = False

                # 5. Apply pending checkpoint save (Spec Section 4.6)
                #    Captures the final spec_map state after all updates.
                if s._pending_ckpt_save_valid:
                    save_id = s._pending_ckpt_save_id
                    save_tid = s._pending_ckpt_save_tid
                    for c in range(s._cfg_num_renameable_classes):
                        for a in range(s._cfg_max_arch_regs):
                            if a < s._cfg_num_arch_regs_per_class[c]:
                                s._state_ckpt_map[save_id][c][a] = (
                                    s._state_spec_map[save_tid][c][a]
                                )
                    s._state_save_done = True
                    s._state_save_id = save_id
                    s._pending_ckpt_save_valid = False
                else:
                    s._state_save_done = False

        s.up_rename_map = up_rename_map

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

        def is_restore_done():
            """Return True if a checkpoint restore completed this cycle.

            Spec Section 5: rmap_checkpoint_restore_ack is asserted one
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
