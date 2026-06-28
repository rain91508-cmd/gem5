"""FreeListCL — Free List (CL implementation).

Spec reference: FreeList_Block_Spec.md Sections 1-8.
ADR references: 0002 (FIP buffer sizing), 0003 (checkpoint save atomicity),
                0005 (checkpoint mandate + forward replay).

Manages the pool of available physical registers for each renameable
register class (0-6). Allocates registers on demand from Rename and
reclaims freed registers from Commit. Supports checkpoint save/restore
for squash recovery.

ADR 0005 (checkpoint mandate): Checkpoint save/restore is MANDATORY for
ALL ROB sizes. The ckpt_head/tail/count + ckpt_valid storage (Spec §3.2)
is a required part of the FreeList for every configuration — it is not an
optional optimization and is not deferred to RTL.

Bug Fix C1 (count double-write): count[c] is written exactly ONCE per
@update_ff invocation via a single unified commit loop that combines
allocation pops and reclamation pushes into one registered update:
count[c] = prev_count[c] + num_pushes[c] - num_pops[c] (Spec §4.1/§4.2,
R14 single-writer).

Bug Fix C2 (FIP depth reconciliation): Per ADR 0002, FreeInProgressBufDepth
= 2 * SquashWidth * MaxDestRegs (streaming-drain with cmt_fip_full
backpressure — the chosen design point). ROBSize * MaxDestRegs is the
no-backpressure worst case (NOT the chosen design). The FIP buffer lives
in Commit, not in the FreeList; the FreeList only observes the resulting
cmt_fl_free_req_* traffic (Spec §6.4). A near-full threshold is enforced
in Commit: cmt_fip_full is asserted when entries >= depth -
SquashWidth * MaxDestRegs (one-beat headroom).

Interface Contract:
  - CalleeIfcCL: alloc_req (Rename -> FreeList allocation request/response),
                 free_req (Commit -> FreeList reclamation, fire-and-forget),
                 checkpoint_save (Rename -> FreeList checkpoint save),
                 checkpoint_restore (Rename -> FreeList checkpoint restore)

State Invariants:
  - _state_* is only written by @update_ff (registered state)
  - _pending_* is written by CalleeIfcCL methods, consumed/cleared by @update_ff
  - FreeListCL is a passive storage component (no @update_once, no CallerIfcCL)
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

from .interfaces.rename_freelist_ifc import RenameFreeListReq, RenameFreeListResp
from .interfaces.commit_freelist_ifc import CommitFreeListReq
from .interfaces.free_list_checkpoint_ifc import (
    FreeListCheckpointSaveReq,
    FreeListCheckpointSaveResp,
    FreeListCheckpointRestoreReq,
    FreeListCheckpointRestoreResp,
)
from .interfaces.types import PhysRegId, RegId
from .params import O3Params as P


# ---------------------------------------------------------------------------
# FreeListCL
# ---------------------------------------------------------------------------


class FreeListCL(Component):
    """Free List -- Cycle-Level component.

    Spec reference: FreeList_Block_Spec.md Sections 1-8.
    ADR references: 0002 (FIP buffer sizing), 0003 (checkpoint save
                    atomicity), 0005 (checkpoint mandate + forward replay).

    Manages the pool of available physical registers for each renameable
    register class (0-6). Allocates registers on demand from Rename and
    reclaims freed registers from Commit. Supports checkpoint save/restore
    for squash recovery.

    ADR 0005 (checkpoint mandate): Checkpoint save/restore is MANDATORY
    for ALL ROB sizes. The ckpt_head/tail/count + ckpt_valid storage
    (Spec §3.2) is a required part of the FreeList for every
    configuration — not optional, not deferred to RTL.

    Bug Fix C1 (count double-write): count[c] is written exactly ONCE per
    @update_ff invocation via a single unified commit loop combining
    allocation pops and reclamation pushes: count[c] = prev_count[c] +
    num_pushes[c] - num_pops[c] (Spec §4.1/§4.2, R14 single-writer).

    Bug Fix C2 (FIP depth reconciliation, Spec §6.4): FreeInProgressBufDepth
    = 2 * SquashWidth * MaxDestRegs per ADR 0002 (with cmt_fip_full
    backpressure — the chosen design point). ROBSize * MaxDestRegs is the
    no-backpressure worst case (NOT the chosen design). The FIP buffer is
    Commit-owned; the FreeList only observes the resulting cmt_fl_free_req_*
    traffic. SMT FIP drain thread arbitration (Spec §8.8) is also a
    Commit-side concern.

    State invariants:
      - _state_* is only written by @update_ff (registered state)
      - _pending_* is written by CalleeIfcCL methods, consumed/cleared
        by @update_ff
      - FreeListCL is a passive storage component (no @update_once,
        no CallerIfcCL)

    Interface contract:
      - CalleeIfcCL: alloc_req -- Rename -> FreeList allocation (returns
                     RenameFreeListResp combinationally),
                     free_req -- Commit -> FreeList reclamation
                     (fire-and-forget),
                     checkpoint_save -- Rename -> FreeList checkpoint save,
                     checkpoint_restore -- Rename -> FreeList checkpoint
                     restore
    """

    def construct(
        s,
        cfg_num_phys_regs_per_class=None,
        cfg_max_threads=P.MaxThreads,
        cfg_alloc_width=None,
        cfg_num_checkpoints=P.MaxCheckpoints,
        cfg_init_consumed_per_class=None,
        cfg_max_pushes_between_checkpoints=None,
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
        s._cfg_max_threads = cfg_max_threads
        if cfg_alloc_width is None:
            cfg_alloc_width = P.MaxWidth * P.MaxDestRegs
        s._cfg_alloc_width = cfg_alloc_width
        s._cfg_num_checkpoints = cfg_num_checkpoints
        s._cfg_num_renameable_classes = 7
        # Per-class consumed count (for initial arch mappings consumed by RenameMap)
        if cfg_init_consumed_per_class is None:
            cfg_init_consumed_per_class = [0] * 7
        s._cfg_init_consumed_per_class = list(cfg_init_consumed_per_class)
        s._cfg_max_phys_regs = max(s._cfg_num_phys_regs_per_class)
        # Max frees between checkpoints (Spec Section 7: SquashCheckpointInterval x MaxDestRegs)
        # Used to oversize per-class FIFO depth for checkpoint wrap-around safety (Spec 3.1)
        if cfg_max_pushes_between_checkpoints is None:
            cfg_max_pushes_between_checkpoints = (
                P.SquashCheckpointInterval * P.MaxDestRegs
            )
        s._cfg_max_pushes_between_checkpoints = cfg_max_pushes_between_checkpoints

        N = s._cfg_alloc_width
        NUM_CKPT = s._cfg_num_checkpoints
        NUM_CLASS = s._cfg_num_renameable_classes

        # ------------------------------------------------------------------
        # const_func helpers for initial array construction
        # (Spec Section 4.5: reset initialization)
        # ------------------------------------------------------------------

        # cl_check: const_func
        def _make_free_list():
            """Create initial free list: PhysRegId(c, i) per class.

            Spec Section 4.5: each per-class FIFO is loaded with all
            physical registers of that class in ascending index order.
            free_list[c][i] = PhysRegId(reg_class=c, index=i,
                                        flat_index=offset + i)
            for i in 0..NumPhysRegs[c]-1.

            Spec Section 3.1: the per-class FIFO storage is oversized to
            depth = NumPhysRegs[c] + MaxPushesBetweenCheckpoints so that
            pushes (frees) after a checkpoint cannot wrap around and
            overwrite SRAM positions that were valid at checkpoint time
            (checkpoint wrap-around safety). The first NumPhysRegs[c]
            slots are populated with the initial physical registers;
            the remaining MaxPushesBetweenCheckpoints slots are left as
            None placeholders (safe because the FIFO invariant guarantees
            pushes always write a slot before any read touches it).
            """
            result = [None] * s._cfg_num_renameable_classes
            flat_offset = 0
            for c in range(s._cfg_num_renameable_classes):
                n = s._cfg_num_phys_regs_per_class[c]
                depth = max(1, n + s._cfg_max_pushes_between_checkpoints)
                # Oversized storage: the first n slots hold the real
                # initial physical registers; the remaining
                # (depth - n) slots are left as None placeholders.
                # This is safe because the FIFO invariant guarantees
                # pushes always write a slot before any read touches it
                # (reads are bounded by [head, head+count) which starts
                # within [0, n)). List multiplication ([None]*depth) is
                # permitted by R_FV08; comprehensions / range(local) are
                # not, so we fill the first n slots using the
                # max-phys-regs range bound with an `if i < n` filter
                # (same pattern as the original implementation).
                class_list = [None] * depth
                for i in range(s._cfg_max_phys_regs):
                    if i < n:
                        class_list[i] = _make_phys_reg_id(
                            reg_class=c, index=i,
                            flat_index=flat_offset + i,
                        )
                result[c] = class_list
                flat_offset += n
            return result

        # cl_check: const_func
        def _make_head():
            """Create initial head pointers: consumed[c] per class.

            Spec Section 4.5 + 8.5: the first NumArchRegs[c] physical
            registers are consumed by the RenameMap initial mappings.
            """
            result = [None] * s._cfg_num_renameable_classes
            for c in range(s._cfg_num_renameable_classes):
                result[c] = s._cfg_init_consumed_per_class[c]
            return result

        # cl_check: const_func
        def _make_tail():
            """Create initial tail pointers: NumPhysRegs[c] per class.

            Spec Section 4.5 item 2: tail[c] = NumPhysRegs[c]. The
            per-class FIFO is loaded with registers 0..NumPhysRegs[c]-1
            using the write-then-advance convention (same as Section 4.2
            addReg), so after loading the tail points at the next free
            slot, which is index NumPhysRegs[c]. This is a valid index
            because the FIFO is oversized to depth =
            NumPhysRegs[c] + MaxPushesBetweenCheckpoints (Spec Section
            3.1).

            (Known Gap #20 resolution: the previous value of 0 was an
            off-by-one bug that only worked because depth was equal to
            NumPhysRegs[c], making 0 ≡ NumPhysRegs[c] (mod depth). With
            the oversized depth, tail must explicitly be NumPhysRegs[c].)
            """
            result = [0] * s._cfg_num_renameable_classes
            for c in range(s._cfg_num_renameable_classes):
                result[c] = s._cfg_num_phys_regs_per_class[c]
            return result

        # cl_check: const_func
        def _make_count():
            """Create initial count: NumPhysRegs[c] - consumed[c] per class.

            Spec Section 4.5 + 8.5: consumed regs are removed from the
            free pool for initial architectural mappings.
            """
            result = [None] * s._cfg_num_renameable_classes
            for c in range(s._cfg_num_renameable_classes):
                result[c] = (
                    s._cfg_num_phys_regs_per_class[c] - s._cfg_init_consumed_per_class[c]
                )
            return result

        # cl_check: const_func
        def _make_ckpt_storage():
            """Create checkpoint storage: NUM_CLASS x NUM_CKPT, all 0.

            Spec Section 3.2: per-class per-checkpoint head/tail/count.
            """
            result = [None] * s._cfg_num_renameable_classes
            ckpt_row = [0] * s._cfg_num_checkpoints
            for c in range(s._cfg_num_renameable_classes):
                result[c] = ckpt_row[:]
            return result

        # cl_check: const_func
        def _make_ckpt_valid():
            """Create checkpoint valid flags: all False (Spec Section 3.2).

            Spec Section 3.2 + 4.5 item 3: ckpt_valid[slot] is a 1-bit
            per-checkpoint slot occupancy flag, cleared to 0 (False) on
            reset (all checkpoint storage invalidated).
            """
            return [False] * s._cfg_num_checkpoints

        # cl_check: const_func
        def _make_pending_free_reg():
            """Create pending free-reg array: all default PhysRegId."""
            result = [None] * s._cfg_alloc_width
            for i in range(s._cfg_alloc_width):
                result[i] = _make_phys_reg_id()
            return result

        # cl_check: const_func
        def _make_phys_reg_id(reg_class=0, index=0, flat_index=0):
            """Create a PhysRegId with optional fields."""
            return PhysRegId(reg_class=reg_class, index=index, flat_index=flat_index)

        s._make_free_list = _make_free_list
        s._make_head = _make_head
        s._make_tail = _make_tail
        s._make_count = _make_count
        s._make_ckpt_storage = _make_ckpt_storage
        s._make_ckpt_valid = _make_ckpt_valid
        s._make_pending_free_reg = _make_pending_free_reg
        s._make_phys_reg_id = _make_phys_reg_id

        # ------------------------------------------------------------------
        # State variables (s._state_* -- written only by @update_ff)
        # Spec Section 3.1: per-class FIFO queues
        # Spec Section 3.2: checkpoint storage (incl. ckpt_valid)
        # ------------------------------------------------------------------

        s._state_free_list = _make_free_list()
        s._state_head = _make_head()
        s._state_tail = _make_tail()
        s._state_count = _make_count()
        s._state_ckpt_head = _make_ckpt_storage()
        s._state_ckpt_tail = _make_ckpt_storage()
        s._state_ckpt_count = _make_ckpt_storage()
        s._state_ckpt_valid = _make_ckpt_valid()
        # fl_ckpt_save_done / fl_ckpt_restore_done are 1-cycle pulses
        # (Spec Section 2.4 + 5.3a/5.3b). Asserted one cycle after the
        # request. Tracked as registered state so callers can poll via
        # is_save_done() / is_restore_done() after a sim_tick().
        s._state_save_done = False
        s._state_restore_done = False

        # ------------------------------------------------------------------
        # Pending variables (s._pending_* -- written by CalleeIfcCL,
        # consumed/cleared by @update_ff)
        # ------------------------------------------------------------------

        s._pending_alloc_valid = [False] * s._cfg_alloc_width
        s._pending_alloc_class = [0] * s._cfg_alloc_width
        s._pending_free_valid = [False] * s._cfg_alloc_width
        s._pending_free_reg = _make_pending_free_reg()
        s._pending_ckpt_save_valid = False
        s._pending_ckpt_save_id = 0
        s._pending_ckpt_restore_valid = False
        s._pending_ckpt_restore_id = 0

        # ------------------------------------------------------------------
        # Pre-allocated response object (reused across alloc_req calls,
        # like DecodeCL's _pre_dr_pop_resp pattern)
        # ------------------------------------------------------------------

        s._pre_alloc_resp = RenameFreeListResp()

        # ==================================================================
        # Layer 1: CalleeIfcCL methods
        # (write pending_* only, read state_* only)
        # ==================================================================

        # ------------------------------------------------------------------
        # CalleeIfcCL -- alloc_req (Spec Section 4.1: getReg)
        # ------------------------------------------------------------------

        def _alloc_req_method(req):
            """Process allocation request from Rename.

            Spec reference: FreeList_Block_Spec.md Section 4.1.

            Combinational response based on committed state. Reads
            state_head/state_count, tracks per-class virtual head
            advancement using local variables, and returns the
            pre-allocated response object. Buffers successful allocations
            in pending_* for @update_ff to apply.

            For each valid slot i:
              - If class c has available registers (available[c] > 0),
                reads free_list[c][virtual_head[c]], returns it in resp,
                advances virtual_head, decrements available.
              - If class c is empty, resp.fl_alloc_resp_valid[i] = False.

            Sets resp.fl_alloc_empty[c] for all 7 classes based on
            final available counts.

            rdy(): always True (can always accept allocation requests).
            Note (Spec §2.4/§4.4, ADR 0005): Rename is stalled from
            fl_ckpt_restore_valid assertion through fl_ckpt_restore_done
            — concurrent allocation/free during pointer restore is
            forbidden. Ideally alloc_req.rdy() would return False during
            restore; since Rename is stalled upstream, the always-True
            rdy() is functionally correct, and the @update_ff priority
            (restore supersedes alloc/free) provides the safety net.
            """
            resp = s._pre_alloc_resp

            # Reset response fields for this call
            for i in range(s._cfg_alloc_width):
                resp.fl_alloc_resp_valid[i] = False
                resp.fl_alloc_resp_phys_reg[i] = _make_phys_reg_id()
            for c in range(s._cfg_num_renameable_classes):
                resp.fl_alloc_empty[c] = False

            # Track virtual head advancement and available count per class.
            # These are local copies -- state_* is never modified here.
            virtual_head = list(s._state_head)
            available = list(s._state_count)

            # Process each valid slot in order (Spec Section 4.1)
            for i in range(s._cfg_alloc_width):
                if req.fl_alloc_req_valid[i]:
                    c = req.fl_alloc_req_reg_class[i]
                    if c < s._cfg_num_renameable_classes and available[c] > 0:
                        # Spec Section 3.1: oversized depth for
                        # checkpoint wrap-around safety.
                        depth = max(
                            1,
                            s._cfg_num_phys_regs_per_class[c]
                            + s._cfg_max_pushes_between_checkpoints,
                        )
                        resp.fl_alloc_resp_valid[i] = True
                        resp.fl_alloc_resp_phys_reg[i] = (
                            s._state_free_list[c][virtual_head[c]]
                        )
                        virtual_head[c] = (virtual_head[c] + 1) % depth
                        available[c] -= 1
                        # Buffer pending alloc for @update_ff to apply
                        s._pending_alloc_valid[i] = True
                        s._pending_alloc_class[i] = c
                    else:
                        # Class empty or invalid -- alloc fails
                        resp.fl_alloc_resp_valid[i] = False

            # Set empty flags based on final available counts
            for c in range(s._cfg_num_renameable_classes):
                resp.fl_alloc_empty[c] = (available[c] == 0)

            return resp

        s.alloc_req = CalleeIfcCL(  # cl_check: allow=R20
            method=_alloc_req_method,
            rdy=lambda: True,
            Type=RenameFreeListResp,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- free_req (Spec Section 4.2: addReg)
        # ------------------------------------------------------------------

        def _free_req_method(req):
            """Process reclamation request from Commit.

            Spec reference: FreeList_Block_Spec.md Section 4.2.

            Fire-and-forget: buffers free requests in pending_* for
            @update_ff to apply. Target class is derived from the
            physical register's reg_class field.

            Spec Constraint 8.1: per-class isolation -- a physical
            register must be pushed only to the FIFO matching its
            reg_class.

            Per-class write-port limits (Spec §4.2): when per-class
            reclamation demand exceeds available write ports, Commit is
            responsible for serializing across cycles (cumulative-demand
            algorithm, symmetric to Rename's read-port serialization).
            The CL model assumes sufficient write ports and processes
            all frees in one cycle.

            Note (Spec §2.4/§4.4, ADR 0005): Rename is stalled from
            fl_ckpt_restore_valid assertion through fl_ckpt_restore_done
            — concurrent allocation/free during pointer restore is
            forbidden. The always-True rdy() is functionally correct
            because the @update_ff priority (restore supersedes
            alloc/free) provides the safety net.

            rdy(): always True.
            """
            for i in range(s._cfg_alloc_width):
                if req.cmt_fl_free_req_valid[i]:
                    phys_reg = req.cmt_fl_free_phys_reg[i]
                    s._pending_free_valid[i] = True
                    s._pending_free_reg[i] = phys_reg

        s.free_req = CalleeIfcCL(  # cl_check: allow=R20
            method=_free_req_method,
            rdy=lambda: True,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- checkpoint_save (Spec Section 4.3)
        # ------------------------------------------------------------------

        def _checkpoint_save_method(req):
            """Buffer checkpoint save request.

            Spec reference: FreeList_Block_Spec.md Section 4.3.

            Buffers the save request in pending_* for @update_ff to apply.
            Checkpoint save captures head, tail, and count for each class.

            rdy(): returns not s._pending_ckpt_save_valid (can't save if
            already pending).
            """
            s._pending_ckpt_save_valid = True
            s._pending_ckpt_save_id = req.fl_ckpt_save_id

        s.checkpoint_save = CalleeIfcCL(  # cl_check: allow=R20
            method=_checkpoint_save_method,
            rdy=lambda: not s._pending_ckpt_save_valid,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- checkpoint_restore (Spec Section 4.4)
        # ------------------------------------------------------------------

        def _checkpoint_restore_method(req):
            """Buffer checkpoint restore request.

            Spec reference: FreeList_Block_Spec.md Section 4.4.

            Buffers the restore request in pending_* for @update_ff to
            apply. Restore is a registered 1-cycle operation; state is
            updated in the next @update_ff. fl_ckpt_restore_done is
            asserted one cycle after the restore request (tracked via
            state_restore_done / is_restore_done()).

            Rename stall during restore (Spec §2.4/§4.4, ADR 0005):
            Rename is stalled from fl_ckpt_restore_valid assertion
            through fl_ckpt_restore_done. Concurrent allocation/free
            during pointer restore is forbidden; the @update_ff priority
            (restore supersedes alloc/free) discards any concurrent
            pending alloc/free buffers when a restore is applied.
            Restored registers are available for allocation in the cycle
            after restore completes (N+1, Spec §5.3b; assumes
            combinational FIFO read per Pure Passive Pattern — RTL with
            registered-output SRAM incurs N+2).

            rdy(): returns not s._pending_ckpt_restore_valid (can't
            restore if already pending).
            """
            s._pending_ckpt_restore_valid = True
            s._pending_ckpt_restore_id = req.fl_ckpt_restore_id

        s.checkpoint_restore = CalleeIfcCL(  # cl_check: allow=R20
            method=_checkpoint_restore_method,
            rdy=lambda: not s._pending_ckpt_restore_valid,
        )

        # ==================================================================
        # Layer 5: @update_ff -- apply pending operations to state
        # (Spec Sections 4.1-4.5)
        # ==================================================================

        @update_ff
        def up_free_list():
            """Apply pending operations to FreeList state.

            Spec reference: FreeList_Block_Spec.md Sections 4.1-4.5.

            Priority order (Spec Section 4):
              1. Checkpoint restore (highest priority, supersedes alloc/free)
              2. Checkpoint save
              3. Frees (push to FIFO)
              4. Allocations (pop from FIFO)

            On reset (Spec Section 4.5): initialize all FIFOs with
            physical registers in ascending order per class, clear
            checkpoint storage and pending buffers.
            """
            if s.reset:
                # Initialize state using const_func helpers (Spec Section 4.5)
                s._state_free_list = _make_free_list()
                s._state_head = _make_head()
                s._state_tail = _make_tail()
                s._state_count = _make_count()
                s._state_ckpt_head = _make_ckpt_storage()
                s._state_ckpt_tail = _make_ckpt_storage()
                s._state_ckpt_count = _make_ckpt_storage()
                # Spec Section 4.5 item 3: all checkpoint storage
                # invalidated on reset.
                s._state_ckpt_valid = _make_ckpt_valid()
                # Spec Section 2.4 + 5.3: done pulses are 1-cycle and
                # deasserted on reset.
                s._state_save_done = False
                s._state_restore_done = False
                # Clear pending buffers
                s._pending_alloc_valid = [False] * s._cfg_alloc_width
                s._pending_alloc_class = [0] * s._cfg_alloc_width
                s._pending_free_valid = [False] * s._cfg_alloc_width
                s._pending_free_reg = _make_pending_free_reg()
                s._pending_ckpt_save_valid = False
                s._pending_ckpt_save_id = 0
                s._pending_ckpt_restore_valid = False
                s._pending_ckpt_restore_id = 0
            else:
                # Default: deassert both 1-cycle done pulses (Spec §2.4,
                # §5.3a/5.3b). They are only asserted below when the
                # corresponding operation completes this cycle.
                s._state_restore_done = False
                s._state_save_done = False

                # 1. Apply pending checkpoint restore (highest priority,
                #    supersedes alloc/free) (Spec Section 4.4).
                #    Registered 1-cycle operation; restored registers
                #    available for allocation in the cycle after restore
                #    completes (N+1, Spec Section 5.3b; assumes
                #    combinational FIFO read per Pure Passive Pattern).
                #
                #    Rename stall during restore (Spec §2.4/§4.4, ADR 0005):
                #    Rename is stalled from fl_ckpt_restore_valid assertion
                #    through fl_ckpt_restore_done. Concurrent allocation/free
                #    during pointer restore is forbidden. When a restore is
                #    applied, any concurrent pending alloc/free buffers are
                #    discarded (restore supersedes alloc/free), and the save
                #    + unified commit (steps 2-4) are skipped.
                if s._pending_ckpt_restore_valid:
                    restore_id = s._pending_ckpt_restore_id
                    for c in range(s._cfg_num_renameable_classes):
                        s._state_head[c] = s._state_ckpt_head[c][restore_id]
                        s._state_tail[c] = s._state_ckpt_tail[c][restore_id]
                        s._state_count[c] = s._state_ckpt_count[c][restore_id]
                    # fl_ckpt_restore_done pulse (1-cycle)
                    s._state_restore_done = True
                    s._pending_ckpt_restore_valid = False
                    # Discard concurrent alloc/free (superseded by restore).
                    # Rename is stalled upstream so this is a safety net.
                    for i in range(s._cfg_alloc_width):
                        s._pending_alloc_valid[i] = False
                        s._pending_free_valid[i] = False
                else:
                    # 2. Apply pending checkpoint save (Spec Section 4.3).
                    #    Registered 1-cycle operation per ADR 0003; Rename is
                    #    stalled during the save cycle so FreeList and
                    #    RenameMap observe identical state. fl_ckpt_save_done
                    #    is asserted one cycle after the save request.
                    #    Save captures the pre-alloc/free committed state.
                    if s._pending_ckpt_save_valid:
                        save_id = s._pending_ckpt_save_id
                        for c in range(s._cfg_num_renameable_classes):
                            s._state_ckpt_head[c][save_id] = s._state_head[c]
                            s._state_ckpt_tail[c][save_id] = s._state_tail[c]
                            s._state_ckpt_count[c][save_id] = s._state_count[c]
                        # Spec Section 3.2 + 4.3: mark slot occupied
                        s._state_ckpt_valid[save_id] = True
                        # fl_ckpt_save_done pulse (1-cycle)
                        s._state_save_done = True
                        s._pending_ckpt_save_valid = False

                    # 3-4. Unified commit: frees + allocs (Fix C1).
                    #
                    # Per-class write-port limits for reclamation (Spec
                    # §4.2): when per-class reclamation demand exceeds
                    # available write ports, Commit is responsible for
                    # serializing across cycles. The CL model assumes
                    # sufficient write ports and processes all frees in
                    # one cycle.
                    #
                    # Fix C1 (count double-write, Spec §4.1/§4.2, R14):
                    # count[c] is written exactly ONCE per @update_ff
                    # invocation. Per-class num_pops and num_pushes are
                    # accumulated first, then a single atomic update writes
                    # count[c] = prev_count[c] + num_pushes[c] - num_pops[c].
                    # The previous structure had separate free/alloc loops
                    # that each wrote count[c] (a registered-update race).

                    # Step A: accumulate per-class num_pops and num_pushes.
                    num_pops = [0] * s._cfg_num_renameable_classes
                    num_pushes = [0] * s._cfg_num_renameable_classes
                    for i in range(s._cfg_alloc_width):
                        if s._pending_free_valid[i]:
                            c = s._pending_free_reg[i].reg_class
                            if (
                                c < s._cfg_num_renameable_classes
                                and s._cfg_num_phys_regs_per_class[c] > 0
                            ):
                                num_pushes[c] += 1
                        if s._pending_alloc_valid[i]:
                            c = s._pending_alloc_class[i]
                            if (
                                c < s._cfg_num_renameable_classes
                                and s._state_count[c] > 0
                            ):
                                num_pops[c] += 1

                    # Step B: apply frees (push to FIFO) and advance tail
                    # (Spec Section 4.2). count[c] is NOT updated here --
                    # the single atomic update in Step D writes it once.
                    for i in range(s._cfg_alloc_width):
                        if s._pending_free_valid[i]:
                            c = s._pending_free_reg[i].reg_class
                            if (
                                c < s._cfg_num_renameable_classes
                                and s._cfg_num_phys_regs_per_class[c] > 0
                            ):
                                # Spec Section 3.1: oversized depth for
                                # checkpoint wrap-around safety.
                                depth = max(
                                    1,
                                    s._cfg_num_phys_regs_per_class[c]
                                    + s._cfg_max_pushes_between_checkpoints,
                                )
                                s._state_free_list[c][s._state_tail[c]] = (
                                    s._pending_free_reg[i]
                                )
                                s._state_tail[c] = (
                                    s._state_tail[c] + 1
                                ) % depth
                            s._pending_free_valid[i] = False

                    # Step C: apply allocations (pop from FIFO) and advance
                    # head (Spec Section 4.1). count[c] is NOT updated
                    # here -- the single atomic update in Step D writes it.
                    for i in range(s._cfg_alloc_width):
                        if s._pending_alloc_valid[i]:
                            c = s._pending_alloc_class[i]
                            if (
                                c < s._cfg_num_renameable_classes
                                and s._state_count[c] > 0
                            ):
                                # Spec Section 3.1: oversized depth for
                                # checkpoint wrap-around safety.
                                depth = max(
                                    1,
                                    s._cfg_num_phys_regs_per_class[c]
                                    + s._cfg_max_pushes_between_checkpoints,
                                )
                                s._state_head[c] = (
                                    s._state_head[c] + 1
                                ) % depth
                            s._pending_alloc_valid[i] = False

                    # Step D: single atomic count update per class (Fix C1:
                    # count[c] written ONCE per @update_ff invocation, R14
                    # single-writer). Combines pushes (Step B) and pops
                    # (Step C) into one registered update.
                    for c in range(s._cfg_num_renameable_classes):
                        s._state_count[c] = (
                            s._state_count[c]
                            + num_pushes[c]
                            - num_pops[c]
                        )

        s.up_free_list = up_free_list

        # ==================================================================
        # Public accessors (for testing)
        # ==================================================================

        def get_count(c):
            """Return the number of free registers in class c."""
            return s._state_count[c]

        s.get_count = get_count

        def get_head(c):
            """Return the head pointer for class c."""
            return s._state_head[c]

        s.get_head = get_head

        def get_tail(c):
            """Return the tail pointer for class c."""
            return s._state_tail[c]

        s.get_tail = get_tail

        def is_empty(c):
            """Return True if class c has no free registers."""
            return s._state_count[c] == 0

        s.is_empty = is_empty

        def is_restore_done():
            """Return True if a checkpoint restore completed this cycle.

            Spec Section 2.4: fl_ckpt_restore_done is asserted one cycle
            after the restore request (1-cycle latency).
            """
            return s._state_restore_done

        s.is_restore_done = is_restore_done

        def is_save_done():
            """Return True if a checkpoint save completed this cycle.

            Spec Section 2.4 + 5.3a (ADR 0003): fl_ckpt_save_done is
            asserted one cycle after the save request (registered 1-cycle
            save). Symmetric with is_restore_done().
            """
            return s._state_save_done

        s.is_save_done = is_save_done

        def is_ckpt_valid(slot):
            """Return True if checkpoint slot is occupied.

            Spec Section 3.2 + 4.3: ckpt_valid[slot] is set when a save
            captures state into the slot, cleared on reset. Used to verify
            a restore targets a valid (previously-saved) checkpoint.
            """
            return s._state_ckpt_valid[slot]

        s.is_ckpt_valid = is_ckpt_valid

        def get_free_list_entry(c, i):
            """Return the PhysRegId at position i in class c's free list."""
            return s._state_free_list[c][i]

        s.get_free_list_entry = get_free_list_entry

    # ------------------------------------------------------------------
    # Trace helpers
    # ------------------------------------------------------------------

    def line_trace(s):
        """Return a formatted string showing FreeList per-class counts.

        Format: FreeList:[C0:256 C1:256 C2:256 C3:256 C4:32 C5:2 C6:0]
        """
        parts = []
        for c in range(s._cfg_num_renameable_classes):
            parts.append(f"C{c}:{s._state_count[c]}")
        return "FreeList:[" + " ".join(parts) + "]"
