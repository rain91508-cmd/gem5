"""Shared test infrastructure for ROB CL component tests.

Uses real PyMTL3 (v3.1+) for simulation with DefaultPassGroup(),
sim_reset(), and sim_tick().

Import strategy:
  1. Import real pymtl3 FIRST (before any local path manipulation)
  2. Add local pymtl3/ directory to sys.path for o3.* imports
  3. Create dummy 'o3' package module to prevent o3/__init__.py
     from importing the full pipeline (O3CoreCL)
"""

import os
import sys
import types

import pymtl3

# ---------------------------------------------------------------------------
# Step 1: Import real pymtl3 FIRST
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Step 2: Add local pymtl3/ directory to sys.path for o3.* imports
# ---------------------------------------------------------------------------

_o3_dir = os.path.join(os.path.dirname(__file__), "..", "..")
_o3_dir = os.path.abspath(_o3_dir)
if _o3_dir not in sys.path:
    sys.path.insert(0, _o3_dir)

# ---------------------------------------------------------------------------
# Step 3: Create dummy 'o3' and 'o3.interfaces' package modules
# ---------------------------------------------------------------------------

_o3_path = os.path.join(_o3_dir, "o3")
if "o3" in sys.modules:
    _existing = sys.modules["o3"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_path]:
        _existing.__path__ = [_o3_path]
    if not hasattr(_existing, "__package__") or _existing.__package__ != "o3":
        _existing.__package__ = "o3"
else:
    _o3_module = types.ModuleType("o3")
    _o3_module.__path__ = [_o3_path]
    _o3_module.__package__ = "o3"
    sys.modules["o3"] = _o3_module

_o3_interfaces_path = os.path.join(_o3_dir, "o3", "interfaces")
if "o3.interfaces" in sys.modules:
    _existing = sys.modules["o3.interfaces"]
    _existing_path = getattr(_existing, "__path__", None)
    if _existing_path is None or _existing_path != [_o3_interfaces_path]:
        _existing.__path__ = [_o3_interfaces_path]
    if (
        not hasattr(_existing, "__package__")
        or _existing.__package__ != "o3.interfaces"
    ):
        _existing.__package__ = "o3.interfaces"
else:
    _o3_interfaces = types.ModuleType("o3.interfaces")
    _o3_interfaces.__path__ = [_o3_interfaces_path]
    _o3_interfaces.__package__ = "o3.interfaces"
    sys.modules["o3.interfaces"] = _o3_interfaces

import pytest
from pymtl3 import DefaultPassGroup

# ---------------------------------------------------------------------------
# Prevent global state leakage between tests (Pitfall 5)
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def reset_pymtl3_test_state():
    """Reset PyMTL3 global state between tests.

    Uses PYMTL3_SEED env var for random seed control:
    - PYMTL3_SEED=N: random.seed(N) for deterministic schedule
    - PYMTL3_SEED not set: random.seed() for truly random schedule (default)
    """
    import os
    import random

    from pymtl3.dsl.Component import Component

    if hasattr(Component, "reset_test_state"):
        Component.reset_test_state()  # linecache + GC + random.seed(42)

    seed = os.environ.get("PYMTL3_SEED")
    if seed is not None and seed != "":
        random.seed(int(seed))
    else:
        random.seed()  # reseed from system entropy (truly random)


# ---------------------------------------------------------------------------
# Factory functions
# ---------------------------------------------------------------------------


def make_rob(**kwargs):
    """Create a ROBCL DUT with real pymtl3 simulation setup.

    Accepts short parameter names and translates to cfg_ prefixed names.
    Default config uses small ROB size for faster testing.
    """
    from o3.rob_cl import ROBCL, ROBCfg

    param_map = {
        "rob_size": "cfg_rob_size",
        "max_threads": "cfg_max_threads",
        "insert_width": "cfg_insert_width",
        "commit_width": "cfg_commit_width",
        "squash_width": "cfg_squash_width",
        "rob_policy": "cfg_rob_policy",
        "smt_rob_threshold": "cfg_smt_rob_threshold",
    }
    translated = {}
    for k, v in kwargs.items():
        translated[param_map.get(k, k)] = v

    defaults = {
        "cfg_rob_size": 16,
        "cfg_max_threads": 2,
        "cfg_insert_width": 4,
        "cfg_commit_width": 4,
        "cfg_squash_width": 4,
        "cfg_rob_policy": "Dynamic",
    }
    defaults.update(translated)
    rob = ROBCL(cfg=ROBCfg(**{k[4:] if k.startswith("cfg_") else k: (tuple(v) if k.endswith("_per_class") and isinstance(v, list) else v) for k, v in defaults.items()}))
    rob.apply(DefaultPassGroup())
    rob.sim_reset()
    return rob


# ---------------------------------------------------------------------------
# Helper: create insert request
# ---------------------------------------------------------------------------


def make_insert_req(
    valid_list,
    thread=0,
    inst_list=None,
    set_can_commit=None,
    set_executed=None,
    allocated_new=None,
):
    """Create a RenameROBInsertReq for insertion.

    Args:
        valid_list: list of bools for each slot's valid flag
        thread: thread ID for the insert
        inst_list: list of instruction dicts (seqnum, pc, etc.)
        set_can_commit: list of bools for can_commit at insert
        set_executed: list of bools for is_executed at insert
        allocated_new: list of per-slot [MaxDestRegs] bool lists (ADR 0005).
            If None, defaults to all-False per slot. If an inst dict in
            inst_list carries an "allocated_new" key, that value is used
            unless explicitly overridden by this argument.
    """
    from o3.interfaces.rename_rob_ifc import RenameROBInsertReq
    from o3.params import O3Params as P

    N = P.MaxWidth
    req = RenameROBInsertReq()
    for i in range(min(len(valid_list), N)):
        req.rob_insert_req_valid[i] = valid_list[i]
    req.rob_insert_thread = thread

    if inst_list is not None:
        for i in range(min(len(inst_list), N)):
            req.rob_insert_inst[i] = inst_list[i]

    if set_can_commit is not None:
        for i in range(min(len(set_can_commit), N)):
            req.rob_insert_set_can_commit[i] = set_can_commit[i]

    if set_executed is not None:
        for i in range(min(len(set_executed), N)):
            req.rob_insert_set_executed[i] = set_executed[i]

    # ADR 0005: allocated_new is a per-slot per-destination flag
    if allocated_new is not None:
        for i in range(min(len(allocated_new), N)):
            for d in range(P.MaxDestRegs):
                req.rob_insert_allocated_new[i][d] = bool(allocated_new[i][d])
    else:
        # Default: pull from inst dicts if present, else all False
        if inst_list is not None:
            for i in range(min(len(inst_list), N)):
                inst = inst_list[i]
                if inst is not None:
                    src = inst.allocated_new
                    for d in range(P.MaxDestRegs):
                        req.rob_insert_allocated_new[i][d] = bool(src[d])

    return req


def make_inst(
    seqnum,
    tid=0,
    pc=0,
    num_dests=0,
    flat_dest_reg=None,
    phys_dest_reg=None,
    allocated_new=None,
    is_store=False,
    serialize_after=False,
    num_misc_dests=0,
    dest_misc_reg_idx=None,
):
    """Create a RenameInstRecord for insertion into the ROB (R-4: the
    typed form of the old inst dict; fields needed by ROBEntry, spec
    Section 2.2).

    ADR 0005: ``allocated_new`` replaces ``prev_phys_reg``. The
    ``allocated_new`` flag is passed via ``RenameROBInsertReq`` (not the
    record) at insert time; it is carried here only for documentation
    symmetry and is consumed by tests that build ``make_insert_req`` with
    explicit ``allocated_new`` slots.
    """
    from o3.interfaces.rename_types import RenameInstRecord
    from o3.interfaces.types import (
        PhysRegId,
        RegId,
    )
    from o3.params import O3Params as P

    return RenameInstRecord(
        ri_inst_seqnum=seqnum,
        ri_inst_tid=tid,
        ri_inst_pc=pc,
        ri_inst_num_dests=num_dests,
        ri_inst_flat_dest_reg=flat_dest_reg
        or [RegId() for _ in range(P.MaxDestRegs)],
        ri_inst_phys_dest_reg=phys_dest_reg
        or [PhysRegId() for _ in range(P.MaxDestRegs)],
        allocated_new=allocated_new or [False] * P.MaxDestRegs,
        ri_inst_is_store=is_store,
        ri_inst_serialize_after=serialize_after,
        num_misc_dests=num_misc_dests,
        dest_misc_reg_idx=dest_misc_reg_idx or [0] * P.MaxMiscRegs,
    )


# ---------------------------------------------------------------------------
# Helper: create commit request
# ---------------------------------------------------------------------------


def make_commit_req(
    read_head=False,
    retire=False,
    squash=False,
    find=False,
    thread=0,
    retire_count=0,
    squash_seqnum=0,
    find_seqnum=0,
    clear_can_commit=False,
    clear_seqnum=0,
    bc_thread_exiting=None,
):
    """Create a CommitToROBReq.

    Args:
        read_head: read head entry
        retire: retire request
        squash: squash request
        find: find by seqnum
        thread: thread ID
        retire_count: max instructions to retire
        squash_seqnum: squash target seqnum
        find_seqnum: seqnum to find
        clear_can_commit: clear can_commit on head
        clear_seqnum: seqnum of head entry being cleared
        bc_thread_exiting: per-thread thread-exiting override (Spec 3.5).
            Accepts an int (sets that thread to True) or a list of bools.

    Note: ADR 0005 checkpoint save/restore metadata is now driven by
    Rename via the dedicated ``rob_ckpt_save`` / ``rob_ckpt_restore``
    CalleeIfcCLs (see ``rob_ckpt_save`` / ``rob_ckpt_restore`` helpers).
    The legacy ckpt_* fields on CommitToROBReq have been removed.
    """
    from o3.interfaces.commit_rob_ifc import CommitToROBReq
    from o3.params import O3Params as P

    req = CommitToROBReq(
        rob_read_head_req=read_head,
        rob_read_head_thread=thread,
        rob_retire_req=retire,
        rob_retire_thread=thread,
        rob_retire_count=retire_count,
        rob_squash_req=squash,
        rob_squash_seqnum=squash_seqnum,
        rob_squash_thread=thread,
        rob_find_req=find,
        rob_find_thread=thread,
        rob_find_seqnum=find_seqnum,
        rob_clear_can_commit_req=clear_can_commit,
        rob_clear_can_commit_thread=thread,
        rob_clear_can_commit_seqnum=clear_seqnum,
    )
    if bc_thread_exiting is not None:
        if isinstance(bc_thread_exiting, int):
            te = [False] * P.MaxThreads
            te[bc_thread_exiting] = True
        else:
            te = list(bc_thread_exiting)
            while len(te) < P.MaxThreads:
                te.append(False)
        req.bc_thread_exiting = te
    return req


# ---------------------------------------------------------------------------
# New split request helpers (post rob_commit split)
# ---------------------------------------------------------------------------


def rob_read_head(rob, tid=0):
    """Read ROB head entry via rob_read_head CalleeIfcCL."""
    from o3.interfaces.commit_rob_ifc import ROBReadHeadReq

    return rob.rob_read_head(ROBReadHeadReq(tid=tid))


def rob_retire(rob, tid=0, count=1):
    """Retire from ROB head via rob_retire CalleeIfcCL."""
    from o3.interfaces.commit_rob_ifc import ROBRetireReq

    return rob.rob_retire(ROBRetireReq(tid=tid, count=count))


def rob_squash(rob, tid=0, seqnum=0, bc_thread_exiting=False, rob_idx=None):
    """Squash ROB via rob_squash CalleeIfcCL.

    P7: the FUNCTIONAL squash boundary is the boundary instruction's
    ALLOCATION POSITION, carried as the raw (instruction slot, prev) pair
    (``rob_squash_rob_idx`` / ``rob_squash_boundary_prev``); the seqnum is
    diagnostic payload.  This fixture family inserts the instruction with
    seqnum S at live slot S-1 (no wrap/retirement), so the identity mapping
    "boundary position ≡ boundary seqnum" is realized by the boundary's own
    slot: ``rob_idx = seqnum - 1`` with ``prev=False``.  ``seqnum=0``
    (squash-all) keeps the -1 sentinel → empty-ROB/last-retired fallback,
    which puts every live entry in the squash range.
    """
    from o3.interfaces.commit_rob_ifc import ROBSquashReq

    if rob_idx is None:
        rob_idx = seqnum - 1 if seqnum > 0 else -1
    return rob.rob_squash(
        ROBSquashReq(
            tid=tid,
            seqnum=seqnum,
            bc_thread_exiting=bc_thread_exiting,
            rob_squash_rob_idx=rob_idx,
            rob_squash_boundary_prev=False,
        )
    )


def rob_clear_can_commit(rob, tid=0, seqnum=0):
    """Clear can_commit via rob_clear_can_commit CalleeIfcCL."""
    from o3.interfaces.commit_rob_ifc import ROBClearCanCommitReq

    return rob.rob_clear_can_commit(
        ROBClearCanCommitReq(tid=tid, seqnum=seqnum)
    )


def rob_ckpt_save(rob, tid=0, seqnum=0, rob_idx=0, alloc_no=None, ckpt_id=0):
    """Issue checkpoint save via rob_ckpt_save CalleeIfcCL (ADR 0005, §1.5).

    On save, the ROB records ``ckpt_seqnum[tid] = seqnum`` and
    ``ckpt_slot_index[tid] = rob_idx`` (P8, plan-set 2026-09-25: the
    trigger's assigned ROB slot, supplied by Rename from the insert
    response).  P7 adds the trigger's allocation position ``alloc_no``
    (stored per ``ckpt_id`` for the mispredict restore readback); the
    fixture default is the identity mapping ``alloc_no = rob_idx`` (the
    trigger's live slot is its position in this suite).
    """
    from o3.interfaces.commit_rob_ifc import ROBCkptSaveReq

    if alloc_no is None:
        alloc_no = rob_idx
    return rob.rob_ckpt_save(
        ROBCkptSaveReq(
            tid=tid,
            seqnum=seqnum,
            rob_idx=rob_idx,
            alloc_no=alloc_no,
            ckpt_id=ckpt_id,
        )
    )


def rob_ckpt_restore(rob, tid=0, seqnum=0, rob_idx=-1, rob_idx_prev=False,
                     restore_ckpt_id=-1):
    """Issue checkpoint restore via rob_ckpt_restore CalleeIfcCL (ADR 0005, §1.5).

    On restore, the ROB records ``ckpt_seqnum[tid] = seqnum`` and
    recomputes ``ckpt_slot_index[tid]`` as the first live entry YOUNGER
    than the restore boundary in ALLOCATION-POSITION order (P7; the
    retired seqnum scan survives as the diagnostic mirror).

    The functional bound is either the selected checkpoint slot's stored
    trigger position (``restore_ckpt_id >= 0``, the mispredict path) or
    the ``(rob_idx, rob_idx_prev)`` boundary pair (the trap path);
    ``rob_idx=-1`` falls back to the last-retired position.
    """
    from o3.interfaces.commit_rob_ifc import ROBCkptRestoreReq

    return rob.rob_ckpt_restore(
        ROBCkptRestoreReq(
            tid=tid,
            seqnum=seqnum,
            rob_idx=rob_idx,
            rob_idx_prev=rob_idx_prev,
            restore_ckpt_id=restore_ckpt_id,
        )
    )


# ---------------------------------------------------------------------------
# Helper: create WB update
# ---------------------------------------------------------------------------


def make_wb_update(
    valid_list,
    seqnum_list,
    set_completed=None,
    set_can_commit=None,
    fault_list=None,
    rob_idx_list=None,
    tid_list=None,
):
    """Create a WBToROBUpdate.

    Args:
        valid_list: list of bools for each update's valid flag
        seqnum_list: list of seqnums for each update
        set_completed: list of bools to set is_executed and can_commit
        set_can_commit: list of bools to set can_commit
        fault_list: list of FaultInfo for each update
    """
    from o3.interfaces.types import FaultInfo
    from o3.interfaces.wb_rob_ifc import WBToROBUpdate
    from o3.params import O3Params as P

    N = P.MaxWidth
    req = WBToROBUpdate()
    count = sum(1 for v in valid_list if v)
    req.wb_rob_update_size = count

    for i in range(min(len(valid_list), N)):
        req.wb_rob_update_valid[i] = valid_list[i]
        if i < len(seqnum_list):
            req.wb_rob_update_seqnum[i] = seqnum_list[i]
        # P1 (plan-set 2026-09-05): the ROB matches WB updates on
        # (tid, rob_idx); seqnum is diagnostic only.
        if rob_idx_list is not None and i < len(rob_idx_list):
            req.wb_rob_update_rob_idx[i] = rob_idx_list[i]
        if tid_list is not None and i < len(tid_list):
            req.wb_rob_update_tid[i] = tid_list[i]

    if set_completed is not None:
        for i in range(min(len(set_completed), N)):
            req.wb_rob_update_set_completed[i] = set_completed[i]

    if set_can_commit is not None:
        for i in range(min(len(set_can_commit), N)):
            req.wb_rob_update_set_can_commit[i] = set_can_commit[i]

    if fault_list is not None:
        for i in range(min(len(fault_list), N)):
            req.wb_rob_update_fault[i] = fault_list[i]

    return req


# ---------------------------------------------------------------------------
# Helper: create squash walk request
# ---------------------------------------------------------------------------


def make_walk_req(
    req=False, thread=0, start_seqnum=0, cmt_fip_full=False, ckpt_seqnum=0,
    start_rob_idx=None,
):
    """Create a RenameROBSquashWalkReq.

    Args:
        req: True to start a new walk, False to continue
        thread: thread ID
        start_seqnum: squash point seqnum (SQ; diagnostic payload since P7)
        cmt_fip_full: Commit FIP FIFO full back-pressure (ADR 0002).
            When True on a continuation, Phase 3 (free collection) holds
            stable. Phase 2 (forward replay) is NOT FIP-limited.
        ckpt_seqnum: ADR 0005 checkpoint seqNum.  P7: the walk no longer
            honours it — Phase 2 (replay) starts unconditionally at the
            OLDEST LIVE entry (canonical replay-all-from-oldest-live) and
            runs to ``alloc_no > boundary_pos``.  Kept as inert diagnostic
            plumbing so the fixture signature stays explicit.
        start_rob_idx: the boundary instruction's UNOFFSET ROB slot (P7 —
            the walk's FUNCTIONAL bound derives ``boundary_pos`` from it).
            Defaults to ``start_seqnum - 1`` (this fixture family places
            the instruction with seqnum S at live slot S-1), i.e. the
            identity mapping "boundary position ≡ boundary seqnum";
            ``start_seqnum=0`` (squash-all) keeps the -1 sentinel →
            last-retired fallback.
    """
    from o3.interfaces.rename_rob_ifc import RenameROBSquashWalkReq

    if start_rob_idx is None:
        start_rob_idx = start_seqnum - 1 if start_seqnum > 0 else -1
    return RenameROBSquashWalkReq(
        rob_squash_walk_req=req,
        rob_squash_walk_thread=thread,
        rob_squash_walk_start_seqnum=start_seqnum,
        rob_squash_walk_ckpt_seqnum=ckpt_seqnum,
        rob_squash_walk_start_rob_idx=start_rob_idx,
        rob_squash_walk_boundary_prev=False,
        cmt_fip_full=cmt_fip_full,
    )


# ---------------------------------------------------------------------------
# Helper: create an ROBHeadInst for test assertions
# ---------------------------------------------------------------------------


def make_rob_entry(
    seqnum, tid=0, pc=0, can_commit=False, executed=False, squashed=False
):
    """Create an ROBHeadInst for test comparison.

    Args:
        seqnum: instruction sequence number
        tid: thread ID
        pc: instruction PC
        can_commit: can_commit flag
        executed: is_executed flag
        squashed: is_squashed flag (sets status to Squashed=2)
    """
    from o3.interfaces.commit_rob_ifc import ROBHeadInst

    status = 2 if squashed else (1 if can_commit else 0)
    return ROBHeadInst(
        robhi_seqnum=seqnum,
        robhi_tid=tid,
        robhi_pc=pc,
        robhi_can_commit=can_commit,
        robhi_status=status,
        robhi_executed=executed,
    )
