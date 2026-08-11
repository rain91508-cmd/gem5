"""FreeListCL — Free List (CL implementation).

Spec reference: FreeList_Block_Spec.md Sections 1-8.
ADR references: 0002 (FIP buffer sizing), 0006 (remove FreeList checkpoints).

Manages the pool of available physical registers for each renameable
register class (0-6). Allocates registers on demand from Rename and
reclaims freed registers from Commit. The FreeList is a pure FIFO
(no checkpoint storage) — squash recovery reconstructs the FreeList state
by Phase 3 addReg (freeing squashed registers via cmt_fl_free_req_*),
per ADR 0006.

Bug Fix C1 (count double-write): count[c] is written exactly ONCE per
@update_ff invocation via a single unified commit loop that combines
allocation pops and reclamation pushes into one registered update:
count[c] = prev_count[c] + num_pushes[c] - num_pops[c] (Spec §4.1/§4.2,
R14 single-writer).

Bug Fix C2 (FIP depth reconciliation): Per ADR 0002, FreeInProgressBufDepth
= 2 * SquashWidth * MaxDestRegs (streaming-drain with cmt_fip_full
backpressure — the chosen design point). The FIP buffer lives in Commit,
not in the FreeList; the FreeList only observes the resulting
cmt_fl_free_req_* traffic (Spec §6.4).

Interface Contract:
  - CalleeIfcCL: alloc_req (Rename -> FreeList allocation request/response),
                 free_req (Commit -> FreeList reclamation, fire-and-forget)

State Invariants:
  - _state_* is only written by @update_ff (registered state)
  - _pending_* is written by CalleeIfcCL methods, consumed/cleared by @update_ff
  - FreeListCL is a passive storage component (no @update_once, no CallerIfcCL)
"""

import os
import sys

if os.environ.get("SB_TRACE_P180"):
    print(f"[FL_LOAD] free_list_cl.py loaded from {__file__}", flush=True)

# ---------------------------------------------------------------------------
# Path setup: pymtl3
# ---------------------------------------------------------------------------

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.commit_freelist_ifc import CommitFreeListReq
from .interfaces.rename_freelist_ifc import (
    RenameFreeListReq,
    RenameFreeListResp,
)
from .interfaces.types import (
    PhysRegId,
    RegId,
)
from .params import O3Params as P

# ---------------------------------------------------------------------------
# FreeListCL
# ---------------------------------------------------------------------------


class FreeListCL(Component):
    """Free List -- Cycle-Level component.

    Spec reference: FreeList_Block_Spec.md Sections 1-8.
    ADR references: 0002 (FIP buffer sizing), 0006 (remove FreeList
                    checkpoints).

    Manages the pool of available physical registers for each renameable
    register class (0-6). Allocates registers on demand from Rename and
    reclaims freed registers from Commit. The FreeList is a pure FIFO
    (no checkpoint storage) — squash recovery reconstructs the FreeList
    state by Phase 3 addReg per ADR 0006.

    Bug Fix C1 (count double-write): count[c] is written exactly ONCE per
    @update_ff invocation via a single unified commit loop combining
    allocation pops and reclamation pushes: count[c] = prev_count[c] +
    num_pushes[c] - num_pops[c] (Spec §4.1/§4.2, R14 single-writer).

    Bug Fix C2 (FIP depth reconciliation, Spec §6.4): FreeInProgressBufDepth
    = 2 * SquashWidth * MaxDestRegs per ADR 0002 (with cmt_fip_full
    backpressure — the chosen design point). The FIP buffer is
    Commit-owned; the FreeList only observes the resulting cmt_fl_free_req_*
    traffic.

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
                     (fire-and-forget)
    """

    def construct(
        s,
        cfg_num_phys_regs_per_class=None,
        cfg_max_threads=P.MaxThreads,
        cfg_alloc_width=None,
        cfg_init_consumed_per_class=None,
    ):
        # ------------------------------------------------------------------
        # Config parameters (s._cfg_*)
        # ------------------------------------------------------------------

        if cfg_num_phys_regs_per_class is None:
            cfg_num_phys_regs_per_class = [
                P.NumPhysIntRegs,  # 0: Int (256)
                P.NumPhysFloatRegs,  # 1: Float (256)
                P.NumPhysVecRegs,  # 2: Vec (256)
                P.NumPhysVecElemRegs,  # 3: VecElem (32)
                P.NumPhysVecPredRegs,  # 4: VecPred (32)
                P.NumPhysMatRegs,  # 5: Mat (2)
                P.NumPhysCCRegs,  # 6: CC (0)
                P.NumPhysFFlagsRegs,  # 7: FFlags (64, D9)
            ]
        s._cfg_num_phys_regs_per_class = list(cfg_num_phys_regs_per_class)
        s._cfg_max_threads = cfg_max_threads
        if cfg_alloc_width is None:
            cfg_alloc_width = P.MaxWidth * P.MaxDestRegs
        s._cfg_alloc_width = cfg_alloc_width
        s._cfg_num_renameable_classes = 8
        # Per-class consumed count (for initial arch mappings consumed by RenameMap)
        if cfg_init_consumed_per_class is None:
            cfg_init_consumed_per_class = [0] * 8
        s._cfg_init_consumed_per_class = list(cfg_init_consumed_per_class)
        s._cfg_max_phys_regs = max(s._cfg_num_phys_regs_per_class)

        N = s._cfg_alloc_width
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

            Per ADR 0006: the per-class FIFO depth is NumPhysRegs[c]
            (no oversizing — FreeList checkpoints removed).
            """
            result = [None] * s._cfg_num_renameable_classes
            flat_offset = 0
            for c in range(s._cfg_num_renameable_classes):
                n = s._cfg_num_phys_regs_per_class[c]
                depth = max(1, n)
                class_list = [None] * depth
                for i in range(s._cfg_max_phys_regs):
                    if i < n:
                        class_list[i] = _make_phys_reg_id(
                            reg_class=c,
                            index=i,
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
            slot, which is index NumPhysRegs[c] (mod depth, where depth
            = NumPhysRegs[c] per ADR 0006).

            (Known Gap #20 resolution: the previous value of 0 was an
            off-by-one bug that only worked because depth was equal to
            NumPhysRegs[c], making 0 ≡ NumPhysRegs[c] (mod depth).)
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
                    s._cfg_num_phys_regs_per_class[c]
                    - s._cfg_init_consumed_per_class[c]
                )
            return result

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
            return PhysRegId(
                reg_class=reg_class, index=index, flat_index=flat_index
            )

        s._make_free_list = _make_free_list
        s._make_head = _make_head
        s._make_tail = _make_tail
        s._make_count = _make_count
        s._make_pending_free_reg = _make_pending_free_reg
        s._make_phys_reg_id = _make_phys_reg_id

        # ------------------------------------------------------------------
        # State variables (s._state_* -- written only by @update_ff)
        # Spec Section 3.1: per-class FIFO queues
        # ------------------------------------------------------------------

        s._state_free_list = _make_free_list()
        s._state_head = _make_head()
        s._state_tail = _make_tail()
        s._state_count = _make_count()

        # ------------------------------------------------------------------
        # Pending variables (s._pending_* -- written by CalleeIfcCL,
        # consumed/cleared by @update_ff)
        # ------------------------------------------------------------------

        s._pending_alloc_valid = [False] * s._cfg_alloc_width
        s._pending_alloc_class = [0] * s._cfg_alloc_width
        s._pending_free_valid = [False] * s._cfg_alloc_width
        s._pending_free_reg = _make_pending_free_reg()
        s._pending_fl_trace_cnt = 0
        # Clear-alloc flag: set by clear_alloc CalleeIfcCL to discard
        # pending allocations (dispatch failure after rename).  @update_ff
        # checks this before applying allocations.
        s._pending_clear_alloc = False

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
            """
            if os.environ.get("SB_TRACE_P180"):
                print(f"[FL_ALLOC_ENTER] alloc_req called", flush=True)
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
                        depth = max(1, s._cfg_num_phys_regs_per_class[c])
                        resp.fl_alloc_resp_valid[i] = True
                        resp.fl_alloc_resp_phys_reg[i] = s._state_free_list[c][
                            virtual_head[c]
                        ]
                        _alloc_pidx = s._state_free_list[c][
                            virtual_head[c]
                        ].flat_index
                        if os.environ.get("SB_TRACE_P180") and (
                            _alloc_pidx == 180 or s._pending_fl_trace_cnt < 3
                        ):
                            s._pending_fl_trace_cnt += 1
                            print(
                                f"[FL_ALLOC] P{_alloc_pidx} allocated class={c} head={virtual_head[c]} count={available[c]}",
                                flush=True,
                            )
                        if _alloc_pidx == 180 and os.environ.get(
                            "SB_TRACE_P180"
                        ):
                            import traceback as _tb

                            print(
                                f"[FL_ALLOC] P180 allocated class={c} head={virtual_head[c]} count={available[c]}",
                                flush=True,
                            )
                            _tb.print_stack()
                        if os.environ.get("BGE_DEBUG") and _alloc_pidx in (
                            208,
                            206,
                            63,
                            80,
                        ):
                            import traceback as _tb

                            print(
                                f"[FL_ALLOC] P{_alloc_pidx} allocated class={c} head={virtual_head[c]} count={available[c]}",
                                flush=True,
                            )
                            _tb.print_stack()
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
                resp.fl_alloc_empty[c] = available[c] == 0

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

            rdy(): always True.
            """
            for i in range(s._cfg_alloc_width):
                if req.cmt_fl_free_req_valid[i]:
                    phys_reg = req.cmt_fl_free_phys_reg[i]
                    if phys_reg.flat_index == 180 and os.environ.get(
                        "SB_TRACE_P180"
                    ):
                        print(
                            f"[FL_FREE] P180 freed class={phys_reg.reg_class}",
                            flush=True,
                        )
                        import traceback as _tb

                        _tb.print_stack()
                    if os.environ.get("BGE_DEBUG") and phys_reg.flat_index in (
                        208,
                        206,
                        63,
                        80,
                        240,
                        234,
                        236,
                        214,
                    ):
                        import traceback as _tb

                        print(
                            f"[FL_FREE] P{phys_reg.flat_index} freed class={phys_reg.reg_class}",
                            flush=True,
                        )
                        _tb.print_stack()
                    s._pending_free_valid[i] = True
                    s._pending_free_reg[i] = phys_reg

        s.free_req = CalleeIfcCL(  # cl_check: allow=R20
            method=_free_req_method,
            rdy=lambda: True,
        )

        # ------------------------------------------------------------------
        # CalleeIfcCL -- clear_alloc (dispatch failure recovery)
        # Discards pending allocations so @update_ff does NOT advance head
        # or decrement count.  Called by RenameMap.clear_bypass when
        # dispatch fails after a successful rename_bundle, to undo the
        # FreeList allocation and prevent a phys reg leak.
        # ------------------------------------------------------------------

        def _clear_alloc_method():
            """Discard all pending allocations for this cycle.

            Called when dispatch fails after rename_bundle has already
            allocated phys regs.  Sets a flag that up_free_list checks
            before applying allocations - if set, _pending_alloc_valid
            is cleared without advancing head or decrementing count,
            so the allocated phys regs remain in the free pool.

            rdy(): not already pending clear.
            """
            s._pending_clear_alloc = True

        s.clear_alloc = CalleeIfcCL(  # cl_check: allow=R20
            method=_clear_alloc_method,
            rdy=lambda: not s._pending_clear_alloc,
        )

        # ==================================================================
        # Layer 5: @update_ff -- apply pending operations to state
        # (Spec Sections 4.1-4.2, 4.5)
        # ==================================================================

        @update_ff
        def up_free_list():
            """Apply pending operations to FreeList state.

            Spec reference: FreeList_Block_Spec.md Sections 4.1-4.2, 4.5.

            Priority order (Spec Section 4):
              1. Frees (push to FIFO)
              2. Allocations (pop from FIFO)

            On reset (Spec Section 4.5): initialize all FIFOs with
            physical registers in ascending order per class, clear
            pending buffers.
            """
            if s.reset:
                # Initialize state using const_func helpers (Spec Section 4.5)
                s._state_free_list = _make_free_list()
                s._state_head = _make_head()
                s._state_tail = _make_tail()
                s._state_count = _make_count()
                # Clear pending buffers
                s._pending_alloc_valid = [False] * s._cfg_alloc_width
                s._pending_alloc_class = [0] * s._cfg_alloc_width
                s._pending_free_valid = [False] * s._cfg_alloc_width
                s._pending_free_reg = _make_pending_free_reg()
                # R17: reset trace counter to match construct init (0).
                s._pending_fl_trace_cnt = 0
                s._pending_clear_alloc = False
            else:
                # 0. Clear-alloc check (dispatch failure recovery).
                #    If clear_alloc was called this cycle, discard all
                #    pending allocations WITHOUT advancing head or
                #    decrementing count.  This undoes the alloc_req call
                #    that happened during rename_bundle, preventing a phys
                #    reg leak when dispatch fails after rename succeeds.
                #    Frees are still applied (they come from Commit, not
                #    from the failed rename).
                if s._pending_clear_alloc:
                    s._pending_clear_alloc = False
                    for i in range(s._cfg_alloc_width):
                        s._pending_alloc_valid[i] = False

                # Unified commit: frees + allocs (Fix C1).
                #
                # Fix C1 (count double-write, Spec §4.1/§4.2, R14):
                # count[c] is written exactly ONCE per @update_ff
                # invocation. Per-class num_pops and num_pushes are
                # accumulated first, then a single atomic update writes
                # count[c] = prev_count[c] + num_pushes[c] - num_pops[c].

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
                            depth = max(1, s._cfg_num_phys_regs_per_class[c])
                            s._state_free_list[c][s._state_tail[c] % depth] = (
                                s._pending_free_reg[i]
                            )
                            s._state_tail[c] = (s._state_tail[c] + 1) % depth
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
                            depth = max(1, s._cfg_num_phys_regs_per_class[c])
                            s._state_head[c] = (s._state_head[c] + 1) % depth
                        s._pending_alloc_valid[i] = False

                # Step D: single atomic count update per class (Fix C1:
                # count[c] written ONCE per @update_ff invocation, R14
                # single-writer).
                for c in range(s._cfg_num_renameable_classes):
                    s._state_count[c] = (
                        s._state_count[c] + num_pushes[c] - num_pops[c]
                    )

                # --------------------------------------------------------
                # DOUBLE-FREE GUARD (debug assertion, Spec §3.1 invariant:
                # every phys reg appears at most once in each per-class
                # free FIFO). After applying this cycle's frees/allocs,
                # verify no class's free region holds a duplicate phys
                # reg. A duplicate means a phys reg was freed while
                # ALREADY free — the jalr 3/10 double-free bug
                # (2026-08-04, rob_cl.py Phase-2 squash_seq re-stamp)
                # was this class of error: the ROB freed an
                # already-freed phys reg via FIP, polluting the FreeList
                # so a later allocation handed the SAME phys reg to two
                # different architectural registers, silently
                # corrupting state and producing a bad tohost.
                #
                # Only checked for classes that received frees this
                # cycle (num_pushes[c] > 0); allocations only remove
                # entries and cannot introduce duplicates, and a
                # duplicate is caught the SAME cycle it is introduced
                # (before the duplicate can be re-allocated), so there
                # is no need to re-scan quiescent classes. Style mirrors
                # the phys_reg_file_cl.py §4.3 N-2 invariant assertion.
                for c in range(s._cfg_num_renameable_classes):
                    if num_pushes[c] > 0 and s._state_count[c] > 1:
                        depth = max(1, s._cfg_num_phys_regs_per_class[c])
                        _seen_flat = set()
                        # R_FV02: bound by cfg max phys regs, guard on
                        # _state_count[c] (count never exceeds the pool).
                        for _k in range(s._cfg_max_phys_regs):
                            if _k >= s._state_count[c]:
                                break
                            _idx = (s._state_head[c] + _k) % depth
                            _fi = s._state_free_list[c][_idx].flat_index
                            assert _fi not in _seen_flat, (
                                f"FreeList DOUBLE-FREE DETECTED: phys "
                                f"reg flat_index={_fi} appears twice in "
                                f"class {c} free region (head="
                                f"{s._state_head[c]}, count="
                                f"{s._state_count[c]}, depth={depth}). "
                                f"A phys reg was freed while already "
                                f"free — check the ROB squash "
                                f"Phase-2/Phase-3 walks for squash_seq "
                                f"re-stamping bugs (see rob_cl.py "
                                f"DOUBLE-FREE FIX)."
                            )
                            _seen_flat.add(_fi)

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
