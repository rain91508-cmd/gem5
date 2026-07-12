"""StoreSetCL — StoreSet predictor sub-block (4th LSQ sub-block).

Spec reference: StoreSetCL_SubBlock_Spec.md (all sections)
ADR 0024 Decision 2: created as a new file containing ONLY the
SSIT/LFST/storeList/clear-counter predictor logic (extracted from the
deleted mem_dep_unit_cl.py). LSQ-private — no CallerIfcCL outputs.

5-Layer Design Pattern (pymtl3-modeling skill):
  Layer 1: CalleeIfcCL methods (violation, issue_store, squash) → pending_*
  Layer 5: @update_ff up_commit — commits pending_* → state_*
  Plain method: check_inst (combinational SSIT+LFST read, returns tuple)

check_inst is a PLAIN METHOD (not CalleeIfcCL).  PyMTL3 CalleeIfcCL methods
CAN return values (see the @non_blocking deq pattern in pymtl3-modeling
SKILL.md), but check_inst is called from inside nested factory-function
CalleeIfcCL method bodies (insert_load/insert_store) where R26 does not
statically traverse.  Leaving it as a plain method avoids the CallerIfcCL
wiring overhead for a call site that R26 doesn't flag.  The parent calls
s.store_set.check_inst(pc) directly.  Spec §1.1: combinational (same-cycle).
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    Component,
    M,
    U,
    update_ff,
)

from .params import O3Params as P


class StoreSetCL(Component):
    """StoreSet predictor CL (Spec: StoreSetCL_SubBlock_Spec.md).

    Owns the SSIT (PC→SSID), LFST (SSID→seqnum), storeList (seqnum→ssid),
    and clear-counter. Queried at dispatch via check_inst (combinational),
    trained on violation, updated on store issue, squashed on LSQ squash.

    Layer 1: violation/issue_store/squash CalleeIfcCL → pending_*
    Layer 5: up_commit @update_ff — commits pending_* → state_*
    """

    def construct(
        s,
        cfg_SSITSize=P.SSITSize,
        cfg_SSITAssoc=P.SSITAssoc,
        cfg_LFSTSize=P.LFSTSize,
        cfg_store_set_clear_period=P.store_set_clear_period,
        cfg_sq_size=P.SQSize,
    ):
        # -------------------------------------------------------------------
        # Configuration parameters (Spec §2). Stored as cfg_* (only
        # assigned in construct, never modified in @update_ff).
        # -------------------------------------------------------------------
        s.cfg_SSITSize = cfg_SSITSize
        s.cfg_SSITAssoc = cfg_SSITAssoc
        s.cfg_LFSTSize = cfg_LFSTSize
        s.cfg_store_set_clear_period = cfg_store_set_clear_period
        s.cfg_sq_size = cfg_sq_size

        # Derived constants
        s.cfg_SSITNumSets = cfg_SSITSize // cfg_SSITAssoc  # 1024 direct-mapped

        # -------------------------------------------------------------------
        # const_func helpers for state/pending initialization.
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_ssit_valid():
            return [False] * s.cfg_SSITSize

        # cl_check: const_func
        def _make_ssit_ssid():
            return [0] * s.cfg_SSITSize

        # cl_check: const_func
        def _make_lfst():
            return [0] * s.cfg_LFSTSize

        # cl_check: const_func
        def _make_lfst_valid():
            return [False] * s.cfg_LFSTSize

        # cl_check: const_func
        def _make_storeList_valid():
            return [False] * s.cfg_sq_size

        # cl_check: const_func
        def _make_storeList_seqnum():
            return [0] * s.cfg_sq_size

        # cl_check: const_func
        def _make_storeList_ssid():
            return [0] * s.cfg_sq_size

        # -------------------------------------------------------------------
        # Layer 5: state_* variables (Spec §2)
        # Written only by @update_ff up_commit.
        # -------------------------------------------------------------------

        # SSIT (Spec §2.1): PC → SSID mapping (direct-mapped)
        s.state_SSIT_valid = _make_ssit_valid()
        s.state_SSIT_ssid = _make_ssit_ssid()

        # LFST (Spec §2.2): SSID → store seqnum (direct-indexed)
        s.state_LFST = _make_lfst()
        s.state_validLFST = _make_lfst_valid()

        # storeList (Spec §2.3): seqnum → ssid (pre-allocated arrays, R24/R23 fix)
        s.state_storeList_valid = _make_storeList_valid()
        s.state_storeList_seqnum = _make_storeList_seqnum()
        s.state_storeList_ssid = _make_storeList_ssid()

        # Clear counter (Spec §2.4)
        s.state_clearCounter = 0

        # -------------------------------------------------------------------
        # Layer 1: pending_* buffers for CalleeIfcCL methods.
        # -------------------------------------------------------------------

        # pending_violation: buffered violation training request
        s.pending_violation_valid = False
        s.pending_violation_store_pc = 0
        s.pending_violation_load_pc = 0

        # pending_issue: buffered issue_store request
        s.pending_issue_valid = False
        s.pending_issue_seqnum = 0
        s.pending_issue_ssid = 0

        # pending_squash: buffered squash request
        s.pending_squash_valid = False
        s.pending_squash_num = 0
        s.pending_squash_tid = 0

        # -------------------------------------------------------------------
        # Helper functions for combinational SSIT/LFST reads.
        # Called from check_inst (plain method) and @update_ff.
        # -------------------------------------------------------------------

        def _ssit_idx(pc):
            """Compute SSIT set index (direct-mapped). Spec §2.1."""
            return (pc >> 2) % s.cfg_SSITNumSets

        def _ssit_lookup(pc):
            """Combinational SSIT read. Returns (valid, ssid). Spec §2.1."""
            idx = _ssit_idx(pc)
            if s.state_SSIT_valid[idx]:
                return (True, s.state_SSIT_ssid[idx])
            return (False, 0)

        def _lfst_lookup(ssid):
            """Combinational LFST read. Returns (valid, sn). Spec §2.2."""
            if s.state_validLFST[ssid]:
                return (True, s.state_LFST[ssid])
            return (False, 0)

        def _calc_ssid(pc):
            """Compute a fresh SSID for violation training. Spec §2.2."""
            return ((pc ^ (pc >> 10)) % s.cfg_LFSTSize)

        # -------------------------------------------------------------------
        # Plain method: check_inst (Spec §1.1, §3.1)
        # Combinational SSIT+LFST read. Returns (valid, ssid, producer_seqnum)
        # 3-tuple per ADR 0024 Decision 5 (N1 fix, 2026-07-08).
        #
        # Return value semantics:
        #   - SSIT invalid:                    (False, 0, 0)         — no prediction
        #   - SSIT valid, LFST invalid:        (False, ssid, 0)      — ssid returned so
        #                                                              parent can store on SQ entry
        #   - SSIT valid, LFST valid:          (True, ssid, sn)      — active prediction
        #
        # The ssid is returned even when LFST is invalid so the parent can store
        # it on the SQ entry at insert_store time.  When the store later executes,
        # the parent fires issue_store(seqnum, ssid) to populate LFST.
        #
        # Plain method (not CalleeIfcCL): called from inside nested
        # factory-function CalleeIfcCL method bodies (insert_load/
        # insert_store) where R26 does not statically traverse, so no
        # R26 waiver is needed.  The parent calls s.store_set.check_inst(pc)
        # directly to get the prediction same-cycle.
        # -------------------------------------------------------------------
        def _check_inst(pc):
            """Combinational SSIT+LFST read. Spec §3.1, ADR 0024 D5."""
            valid, ssid = _ssit_lookup(pc)
            if not valid:
                return (False, 0, 0)
            lfst_valid, sn = _lfst_lookup(ssid)
            if not lfst_valid:
                # SSIT valid but LFST not yet populated (issue_store not called).
                # Return ssid so parent can store it on SQ entry for later use.
                return (False, ssid, 0)
            return (True, ssid, sn)

        s.check_inst = _check_inst
        # Expose _ssit_idx for test/parent access (read SSIT entry by PC).
        s._ssit_idx = _ssit_idx

        # -------------------------------------------------------------------
        # Layer 1: CalleeIfcCL methods (Spec §1.2-§1.4)
        # Each method buffers the request into pending_*. Never touches
        # state_*.
        # -------------------------------------------------------------------

        def _violation_method(store_pc, load_pc):
            """Spec §3.2: train StoreSet. Buffers to pending_violation_*."""
            if not s.pending_violation_valid:
                s.pending_violation_store_pc = store_pc
                s.pending_violation_load_pc = load_pc
                s.pending_violation_valid = True

        def _violation_rdy():
            return not s.pending_violation_valid

        s.violation = CalleeIfcCL(method=_violation_method, rdy=_violation_rdy)  # cl_check: allow=R20

        def _issue_store_method(seqnum, ssid=-1):
            """Spec §3.3: record store issue. Buffers to pending_issue_*.
            ssid is required (parent looks up ssid from SSIT at dispatch via
            check_inst, stores it on the SQ entry, passes it back at issue).
            """
            if not s.pending_issue_valid:
                s.pending_issue_seqnum = seqnum
                s.pending_issue_ssid = ssid
                s.pending_issue_valid = True

        def _issue_store_rdy():
            return not s.pending_issue_valid

        s.issue_store = CalleeIfcCL(method=_issue_store_method, rdy=_issue_store_rdy)  # cl_check: allow=R20

        def _squash_method(squashed_num, tid):
            """Spec §3.4: invalidate younger stores. Buffers to pending_squash_*."""
            if not s.pending_squash_valid:
                s.pending_squash_num = squashed_num
                s.pending_squash_tid = tid
                s.pending_squash_valid = True

        def _squash_rdy():
            return not s.pending_squash_valid

        s.squash = CalleeIfcCL(method=_squash_method, rdy=_squash_rdy)  # cl_check: allow=R20

        # -------------------------------------------------------------------
        # Constraints: CalleeIfcCL methods write pending_* before @update_ff.
        # In CL, @update_ff runs at clock edge and reads pending_* written
        # in the previous update phase. No @update_once blocks exist in
        # StoreSetCL (no CallerIfcCL outputs, no same-cycle forwarding), so
        # no U() < U() constraints are needed.
        # -------------------------------------------------------------------

        # -------------------------------------------------------------------
        # Layer 5: @update_ff up_commit (Spec §3.2-§3.4, §4)
        # Reset: clear all state_*.
        # Normal: commit pending_* → state_*.
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                s.state_SSIT_valid = _make_ssit_valid()
                s.state_SSIT_ssid = _make_ssit_ssid()
                s.state_LFST = _make_lfst()
                s.state_validLFST = _make_lfst_valid()
                s.state_storeList_valid = _make_storeList_valid()
                s.state_storeList_seqnum = _make_storeList_seqnum()
                s.state_storeList_ssid = _make_storeList_ssid()
                s.state_clearCounter = 0
                s.pending_violation_valid = False
                s.pending_violation_store_pc = 0
                s.pending_violation_load_pc = 0
                s.pending_issue_valid = False
                s.pending_issue_seqnum = 0
                s.pending_issue_ssid = 0
                s.pending_squash_valid = False
                s.pending_squash_num = 0
                s.pending_squash_tid = 0
            else:
                # -----------------------------------------------------------
                # 1. Apply violation training (Spec §3.2)
                # -----------------------------------------------------------
                if s.pending_violation_valid:
                    store_pc = s.pending_violation_store_pc
                    load_pc = s.pending_violation_load_pc

                    ld_valid, ld_ssid = _ssit_lookup(load_pc)
                    st_valid, st_ssid = _ssit_lookup(store_pc)

                    if not ld_valid and not st_valid:
                        # Allocate new SSID
                        new_ssid = _calc_ssid(load_pc)
                        ld_idx = _ssit_idx(load_pc)
                        st_idx = _ssit_idx(store_pc)
                        s.state_SSIT_valid[ld_idx] = True
                        s.state_SSIT_ssid[ld_idx] = new_ssid
                        s.state_SSIT_valid[st_idx] = True
                        s.state_SSIT_ssid[st_idx] = new_ssid
                    elif ld_valid and not st_valid:
                        # Copy load's SSID to store
                        st_idx = _ssit_idx(store_pc)
                        s.state_SSIT_valid[st_idx] = True
                        s.state_SSIT_ssid[st_idx] = ld_ssid
                    elif not ld_valid and st_valid:
                        # Copy store's SSID to load
                        ld_idx = _ssit_idx(load_pc)
                        s.state_SSIT_valid[ld_idx] = True
                        s.state_SSIT_ssid[ld_idx] = st_ssid
                    else:
                        # Both valid → merge higher SSID into lower
                        if st_ssid > ld_ssid:
                            st_idx = _ssit_idx(store_pc)
                            s.state_SSIT_ssid[st_idx] = ld_ssid
                        elif ld_ssid > st_ssid:
                            ld_idx = _ssit_idx(load_pc)
                            s.state_SSIT_ssid[ld_idx] = st_ssid
                        # else: same SSID, no write needed

                    # Increment clear counter; clear SSIT if threshold reached
                    s.state_clearCounter = s.state_clearCounter + 1
                    if s.state_clearCounter >= s.cfg_store_set_clear_period:
                        # Clear SSIT (reset all entries to invalid)
                        for i in range(s.cfg_SSITSize):
                            s.state_SSIT_valid[i] = False
                        s.state_clearCounter = 0

                    s.pending_violation_valid = False

                # -----------------------------------------------------------
                # 2. Apply issue_store (Spec §3.3)
                # -----------------------------------------------------------
                if s.pending_issue_valid:
                    seqnum = s.pending_issue_seqnum
                    ssid = s.pending_issue_ssid
                    # Add to storeList: find first empty slot (R24 fix)
                    for i in range(s.cfg_sq_size):
                        if not s.state_storeList_valid[i]:
                            s.state_storeList_valid[i] = True
                            s.state_storeList_seqnum[i] = seqnum
                            s.state_storeList_ssid[i] = ssid
                            break
                    # Update LFST: this store is the latest-issued for ssid
                    if ssid >= 0:
                        s.state_LFST[ssid] = seqnum
                        s.state_validLFST[ssid] = True
                    s.pending_issue_valid = False

                # -----------------------------------------------------------
                # 3. Apply squash (Spec §3.4)
                # Walk storeList, invalidate entries with seqnum > squashed_num.
                # For affected SSIDs, recompute LFST = max surviving seqnum
                # (or invalidate if no survivors).
                # -----------------------------------------------------------
                if s.pending_squash_valid:
                    squashed_num = s.pending_squash_num
                    # R24/R23 fix: pre-allocated tracking array instead of list+append
                    removed_ssids_valid = [False] * s.cfg_LFSTSize
                    # Phase 1: Invalidate younger stores in-place, track affected SSIDs
                    for i in range(s.cfg_sq_size):
                        if s.state_storeList_valid[i]:
                            sn = s.state_storeList_seqnum[i]
                            ssid = s.state_storeList_ssid[i]
                            if sn > squashed_num:
                                removed_ssids_valid[ssid] = True
                                s.state_storeList_valid[i] = False
                    # Phase 2: Recompute LFST for each affected SSID
                    for ssid in range(s.cfg_LFSTSize):
                        if removed_ssids_valid[ssid]:
                            max_sn = 0
                            found = False
                            for j in range(s.cfg_sq_size):
                                if s.state_storeList_valid[j]:
                                    if s.state_storeList_ssid[j] == ssid:
                                        sn = s.state_storeList_seqnum[j]
                                        if (not found) or (sn > max_sn):
                                            max_sn = sn
                                            found = True
                            if found:
                                s.state_LFST[ssid] = max_sn
                                s.state_validLFST[ssid] = True
                            else:
                                s.state_validLFST[ssid] = False
                    s.pending_squash_valid = False

        s.up_commit = up_commit

    def line_trace(s):
        return "StoreSetCL"
