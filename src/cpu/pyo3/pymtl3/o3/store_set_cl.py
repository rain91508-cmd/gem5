"""StoreSetCL — StoreSet predictor sub-block (4th LSQ sub-block).

Spec reference: StoreSetCL_SubBlock_Spec.md (all sections)
ADR 0024 Decision 2: created as a new file containing ONLY the
SSIT/LFST/storeList/clear-counter predictor logic (extracted from the
deleted mem_dep_unit_cl.py). LSQ-private — no CallerIfcCL outputs.

5-Layer Design Pattern (pymtl3-modeling skill):
  Layer 1: CalleeIfcCL methods (violation, populate_lfst, clear_lfst, squash) → pending_*
  Layer 5: @update_ff up_commit — commits pending_* → state_*
  Plain method: check_inst (combinational SSIT+LFST read, returns tuple)

check_inst is a PLAIN METHOD (not CalleeIfcCL).  PyMTL3 CalleeIfcCL methods
CAN return values (see the @non_blocking deq pattern in pymtl3-modeling
SKILL.md), but check_inst is called from inside nested factory-function
CalleeIfcCL method bodies (insert_load/insert_store) where R26 does not
statically traverse.  Leaving it as a plain method avoids the CallerIfcCL
wiring overhead for a call site that R26 doesn't flag.  The parent calls
s.store_set.check_inst(pc) directly.  Spec §1.1: combinational (same-cycle).

ADR 0024 D5 REVERSAL (2026-08-05, plan-set-iq-deadlock-sh):
  LFST is now keyed by `sq_idx` (was `seqnum`), populated at dispatch
  (`populate_lfst`, replaces `issue_store` at fsm='executed'), and cleared
  at store address translation (`clear_lfst`).  Invariant restored:
  *LFST valid ⟺ store dispatched but not yet translated.*  storeList is
  direct-indexed by sq_idx (CAM-free clear).

P5 (plan-set 2026-09-05, seqnum→diagnostic-only): the storeList seqnum
  age tag is DELETED — storeList[sq_idx] carries (valid, ssid) only.
  Squash ordering is POSITIONAL: the SQ is program-ordered, so age = ring
  position.  The parent's squash walk reports the squashed SQ-slot run as
  its youngest→oldest ring-descent offsets within the thread's partition,
  and the LFST recompute picks each affected SSID's youngest survivor
  positionally — the first surviving storeList entry found scanning the
  partition in ring order from the oldest squashed slot downward.  No
  seqnum anywhere.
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

from dataclasses import dataclass

from .params import O3Params as P

from typing import Optional, Tuple


@dataclass(frozen=True)
class StoreSetCfg:
    SSITSize: int = P.SSITSize
    SSITAssoc: int = P.SSITAssoc
    LFSTSize: int = P.LFSTSize
    store_set_clear_period: int = P.store_set_clear_period
    sq_size: int = P.SQSize
    sq_per_thread: int = P.SQSize // P.MaxThreads


class StoreSetCL(Component):
    """StoreSet predictor CL (Spec: StoreSetCL_SubBlock_Spec.md).

    Owns the SSIT (PC→SSID), LFST (SSID→sq_idx), storeList (sq_idx→ssid),
    and clear-counter. Queried at dispatch via check_inst (combinational),
    trained on violation, populated at dispatch, cleared at translation,
    squashed on LSQ squash.

    Layer 1: violation/populate_lfst/clear_lfst/squash CalleeIfcCL → pending_*
    Layer 5: up_commit @update_ff — commits pending_* → state_*
    """

    def construct(s, cfg: StoreSetCfg = StoreSetCfg()):
        # -------------------------------------------------------------------
        # Configuration parameters (Spec §2). Stored as cfg_* (only
        # assigned in construct, never modified in @update_ff).
        # -------------------------------------------------------------------
        s.cfg_SSITSize = cfg.SSITSize
        s.cfg_SSITAssoc = cfg.SSITAssoc
        s.cfg_LFSTSize = cfg.LFSTSize
        s.cfg_store_set_clear_period = cfg.store_set_clear_period
        s.cfg_sq_size = cfg.sq_size
        # P5: per-thread SQ partition width — the squash walk's ring-descent
        # (and the positional LFST recompute) are confined to one partition.
        # Derived from the same params the parent uses (P.SQSize/P.MaxThreads).
        s.cfg_sq_per_thread = cfg.sq_per_thread

        # Derived constants
        s.cfg_SSITNumSets = cfg.SSITSize // cfg.SSITAssoc  # 1024 direct-mapped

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
        def _make_storeList_ssid():
            return [0] * s.cfg_sq_size

        # -------------------------------------------------------------------
        # Layer 5: state_* variables (Spec §2)
        # Written only by @update_ff up_commit.
        # -------------------------------------------------------------------

        # SSIT (Spec §2.1): PC → SSID mapping (direct-mapped)
        s.state_SSIT_valid = _make_ssit_valid()
        s.state_SSIT_ssid = _make_ssit_ssid()

        # LFST (Spec §2.2): SSID → producer SQ entry index (direct-indexed).
        # ADR 0024 D5 REVERSAL: LFST[ssid] now stores the producer's sq_idx
        # (was producer seqnum).  seqnum is retained as a tag on the LQ entry
        # for recycle-guard + squash ordering, NOT in the LFST.
        s.state_LFST = _make_lfst()
        s.state_validLFST = _make_lfst_valid()

        # storeList (Spec §2.3): direct-indexed by sq_idx (CAM-free clear).
        # ADR 0024 D5 REVERSAL: storeList[sq_idx] tracks the ssid of the
        # store allocated at sq_idx.  P5 (plan-set 2026-09-05): the seqnum
        # age tag is DELETED — squash ordering is positional (the SQ is
        # program-ordered).  Invalidated on clear_lfst (store translated)
        # or squash (the positional run reported by the parent's squash
        # walk).  Each sq_idx maps to at most one live entry (SQ slot is
        # unique per in-flight store).
        s.state_storeList_valid = _make_storeList_valid()
        s.state_storeList_ssid = _make_storeList_ssid()

        # Clear counter (Spec §2.4)
        s.state_clearCounter = 0

        # -------------------------------------------------------------------
        # Layer 1: pending_* buffers for CalleeIfcCL methods.
        # -------------------------------------------------------------------

        # pending_violation: buffered violation training request
        # Data vars are None-initialized; rdy() checks `is None` so the
        # consumer must clear them to None after applying (Variant B,
        # decode_cl.py:700/717 precedent).
        s.pending_violation_valid = False
        s.pending_violation_store_pc = None
        s.pending_violation_load_pc = None

        # pending_populate: buffered populate_lfst request (ADR 0024 D5
        # REVERSAL: replaces pending_issue_*).  Fired at dispatch by the
        # parent's up_process (via parent_ss_populate_lfst CallerIfcCL).
        s.pending_populate_valid = False
        s.pending_populate_ssid = None
        s.pending_populate_sq_idx = None

        # pending_clear: buffered clear_lfst request (ADR 0024 D5 REVERSAL).
        # Fired at fsm='translated' by SQStoreCL.up_process (via sq_store's
        # clear_lfst CallerIfcCL wired to this CalleeIfcCL).
        s.pending_clear_valid = False
        s.pending_clear_ssid = None
        s.pending_clear_sq_idx = None

        # pending_squash: buffered squash request (P5 positional — the
        # parent's squash walk reports the squashed SQ-slot run as its
        # youngest→oldest ring-descent offsets [first_off..last_off] within
        # the thread's partition (cfg_sq_per_thread slots at base sq_base,
        # tail pointer tail_local); first_off None = empty run).  No seqnum
        # anywhere.
        s.pending_squash_valid = False
        s.pending_squash_sq_base = None
        s.pending_squash_tail_local = None
        # cl_check: const_func
        def _make_pending_off() -> Optional[int]:
            return None

        s.pending_squash_first_off = _make_pending_off()
        s.pending_squash_last_off = _make_pending_off()
        s.pending_squash_tid = None

        # -------------------------------------------------------------------
        # Helper functions for combinational SSIT/LFST reads.
        # Called from check_inst (plain method) and @update_ff.
        # -------------------------------------------------------------------

        def _ssit_idx(pc):
            """Compute SSIT set index (direct-mapped). Spec §2.1."""
            return (pc >> 2) % s.cfg_SSITNumSets

        def _ssit_lookup(pc) -> Tuple[bool, int]:
            """Combinational SSIT read. Returns (valid, ssid). Spec §2.1."""
            idx = _ssit_idx(pc)
            if s.state_SSIT_valid[idx]:
                return (True, s.state_SSIT_ssid[idx])
            return (False, 0)

        def _lfst_lookup(ssid) -> Tuple[bool, int]:
            """Combinational LFST read. Returns (valid, sq_idx). Spec §2.2.

            ADR 0024 D5 REVERSAL: LFST[ssid] stores the producer's sq_idx
            (was seqnum).  check_inst returns sq_idx as the 3rd tuple element.
            """
            if s.state_validLFST[ssid]:
                # BT2-2: the LFST element is an int whenever
                # the valid flag is set (the populate path's
                # Optional is the idle value of the pending
                # register, consumed under its own valid
                # flag); the narrowing read states that at
                # the producing site.
                # BT3-B: the narrowing is bound under the declared
                # element type -- the annotated binding is the form
                # whose IfExp arm narrows (the Stop E mechanism);
                # the bare tuple-embedded IfExp keeps the Optional.
                _sq = s.state_LFST[ssid]
                _sq_v: int = _sq if _sq is not None else 0
                return (True, _sq_v)
            return (False, 0)

        def _calc_ssid(pc):
            """Compute a fresh SSID for violation training. Spec §2.2."""
            return (pc ^ (pc >> 10)) % s.cfg_LFSTSize

        # -------------------------------------------------------------------
        # Plain method: check_inst (Spec §1.1, §3.1)
        # Combinational SSIT+LFST read. Returns (valid, ssid, producer_sq_idx)
        # 3-tuple (ADR 0024 D5 REVERSAL: 3rd return is now sq_idx, was seqnum).
        #
        # Return value semantics:
        #   - SSIT invalid:                    (False, 0, 0)         — no prediction
        #   - SSIT valid, LFST invalid:        (False, ssid, 0)      — ssid returned so
        #                                                              parent can store on SQ entry
        #   - SSIT valid, LFST valid:          (True, ssid, sq_idx)  — active prediction
        #
        # The ssid is returned even when LFST is invalid so the parent can store
        # it on the SQ entry at insert_store time (for clear_lfst at translation).
        # The producer's seqnum (needed as a recycle-guard tag for set_dependent)
        # is NOT returned here; the parent reads it from sq[sq_idx].seqnum at
        # dispatch time (producer is guaranteed alive: LFST valid ⟺ not translated).
        #
        # Plain method (not CalleeIfcCL): called from inside nested
        # factory-function CalleeIfcCL method bodies (insert_load/
        # insert_store) where R26 does not statically traverse, so no
        # R26 waiver is needed.  The parent calls s.store_set.check_inst(pc)
        # directly to get the prediction same-cycle.
        # -------------------------------------------------------------------
        def _check_inst(pc) -> Tuple[bool, int, int]:
            """Combinational SSIT+LFST read. Spec §3.1, ADR 0024 D5 REVERSAL."""
            valid, ssid = _ssit_lookup(pc)
            if not valid:
                return (False, 0, 0)
            lfst_valid, sq_idx = _lfst_lookup(ssid)
            if not lfst_valid:
                # SSIT valid but LFST not yet populated (no in-flight un-translated
                # store for this SSID).  Return ssid so parent can store it on the
                # SQ entry for clear_lfst at translation.
                return (False, ssid, 0)
            return (True, ssid, sq_idx)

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
            return (
                not s.pending_violation_valid
                and s.pending_violation_store_pc is None
                and s.pending_violation_load_pc is None
            )

        s.violation = CalleeIfcCL(method=_violation_method, rdy=_violation_rdy)

        # ADR 0024 D5 REVERSAL: populate_lfst replaces issue_store.
        # Fired at dispatch (insert_store) by the parent.  Sets LFST[ssid] =
        # sq_idx (youngest store wins — matches gem5 insertStore).  Also adds
        # the ssid to storeList[sq_idx] for squash recompute (P5: no seqnum).
        # Overwrites any prior LFST[ssid] and storeList[sq_idx] (entry reuse
        # safe — a prior store at this sq_idx was either cleared on
        # translation or squashed, invalidating storeList[sq_idx]).
        def _populate_lfst_method(ssid, sq_idx):
            """Spec §3.3 (revised): record store dispatch. Buffers to
            pending_populate_*.  ssid=0 means no SSIT entry — caller skips."""
            if not s.pending_populate_valid:
                s.pending_populate_ssid = ssid
                s.pending_populate_sq_idx = sq_idx
                s.pending_populate_valid = True

        def _populate_lfst_rdy():
            return (
                not s.pending_populate_valid
                and s.pending_populate_ssid is None
                and s.pending_populate_sq_idx is None
            )

        s.populate_lfst = CalleeIfcCL(
            method=_populate_lfst_method, rdy=_populate_lfst_rdy
        )

        # ADR 0024 D5 REVERSAL: clear_lfst — fired at store address translation
        # (fsm='translated').  Invalidates LFST[ssid] (guard: LFST[ssid] ==
        # sq_idx, so a younger same-SSID store's entry isn't wrongly cleared)
        # and removes the storeList[sq_idx] entry (so squash recompute only
        # sees un-translated stores).  Matches gem5's issued() minus the
        # LFST recompute (omitted per plan — a missed prediction is recovered
        # by forward_query + waiting_sq_idx, not a correctness issue).
        def _clear_lfst_method(ssid, sq_idx):
            """Spec §3.3 (revised): record store translation. Buffers to
            pending_clear_*."""
            if not s.pending_clear_valid:
                s.pending_clear_ssid = ssid
                s.pending_clear_sq_idx = sq_idx
                s.pending_clear_valid = True

        def _clear_lfst_rdy():
            return (
                not s.pending_clear_valid
                and s.pending_clear_ssid is None
                and s.pending_clear_sq_idx is None
            )

        s.clear_lfst = CalleeIfcCL(
            method=_clear_lfst_method, rdy=_clear_lfst_rdy
        )

        def _squash_method(sq_base, tail_local, first_off, last_off, tid):
            """Spec §3.4 (P5 positional): invalidate the squashed SQ-slot
            run.  The parent's squash walk reports its youngest→oldest
            ring-descent offsets [first_off..last_off] within the thread's
            SQ partition (cfg_sq_per_thread slots at base sq_base, tail
            pointer tail_local); first_off None = empty run.  Buffers to
            pending_squash_*."""
            if not s.pending_squash_valid:
                s.pending_squash_sq_base = sq_base
                s.pending_squash_tail_local = tail_local
                s.pending_squash_first_off = first_off
                s.pending_squash_last_off = last_off
                s.pending_squash_tid = tid
                s.pending_squash_valid = True

        def _squash_rdy():
            return (
                not s.pending_squash_valid
                and s.pending_squash_sq_base is None
                and s.pending_squash_tail_local is None
                and s.pending_squash_first_off is None
                and s.pending_squash_last_off is None
                and s.pending_squash_tid is None
            )

        s.squash = CalleeIfcCL(method=_squash_method, rdy=_squash_rdy)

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
                s.state_storeList_ssid = _make_storeList_ssid()
                s.state_clearCounter = 0
                s.pending_violation_valid = False
                s.pending_violation_store_pc = None
                s.pending_violation_load_pc = None
                s.pending_populate_valid = False
                s.pending_populate_ssid = None
                s.pending_populate_sq_idx = None
                s.pending_clear_valid = False
                s.pending_clear_ssid = None
                s.pending_clear_sq_idx = None
                s.pending_squash_valid = False
                s.pending_squash_sq_base = None
                s.pending_squash_tail_local = None
                s.pending_squash_first_off = None
                s.pending_squash_last_off = None
                s.pending_squash_tid = None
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

                    # Consumed: clear valid flag AND data vars to None
                    # (rdy() checks `is None` — stale non-None data after
                    # the first drain would deadlock rdy forever).
                    s.pending_violation_valid = False
                    s.pending_violation_store_pc = None
                    s.pending_violation_load_pc = None

                # -----------------------------------------------------------
                # 2. Apply populate_lfst (Spec §3.3 revised — dispatch-time)
                # ADR 0024 D5 REVERSAL: LFST[ssid] = sq_idx (was seqnum).
                # storeList is direct-indexed by sq_idx (no slot search).
                # -----------------------------------------------------------
                if s.pending_populate_valid:
                    ssid = s.pending_populate_ssid
                    # BT2-2: the pending register's None is
                    # its idle value, consumed only under
                    # pending_populate_valid; the narrowing
                    # read states the int at the producing
                    # site so the LFST element stays int.
                    sq_idx = (
                        s.pending_populate_sq_idx
                        if s.pending_populate_sq_idx is not None
                        else 0
                    )
                    # Direct-index storeList by sq_idx (each SQ slot is unique
                    # per in-flight store).  Overwrites prior entry (entry
                    # reuse: prior store was cleared/squashed → valid=False).
                    s.state_storeList_valid[sq_idx] = True
                    s.state_storeList_ssid[sq_idx] = ssid
                    # Update LFST: this store is the youngest in-flight store
                    # for ssid (youngest wins — matches gem5 insertStore).
                    if ssid >= 0:
                        s.state_LFST[ssid] = sq_idx
                        s.state_validLFST[ssid] = True
                    # Consumed: clear valid flag AND data vars to None.
                    s.pending_populate_valid = False
                    s.pending_populate_ssid = None
                    s.pending_populate_sq_idx = None

                # -----------------------------------------------------------
                # 3. Apply clear_lfst (Spec §3.3 revised — translation-time)
                # ADR 0024 D5 REVERSAL: invalidate LFST + remove storeList
                # entry when the store translates (PA known).  Guard prevents
                # wrongly clearing a younger same-SSID store's LFST entry.
                # -----------------------------------------------------------
                if s.pending_clear_valid:
                    ssid = s.pending_clear_ssid
                    sq_idx = s.pending_clear_sq_idx
                    # Remove storeList entry (store translated → no longer a
                    # candidate for squash recompute).  Unconditional: the
                    # store translated regardless of whether it's the current
                    # LFST entry.
                    s.state_storeList_valid[sq_idx] = False
                    # Guard: only invalidate LFST if this sq_idx is still the
                    # current LFST entry (a younger same-SSID store may have
                    # overwritten LFST[ssid] since this store's dispatch).
                    if (
                        s.state_validLFST[ssid]
                        and s.state_LFST[ssid] == sq_idx
                    ):
                        s.state_validLFST[ssid] = False
                    # Consumed: clear valid flag AND data vars to None.
                    s.pending_clear_valid = False
                    s.pending_clear_ssid = None
                    s.pending_clear_sq_idx = None

                # -----------------------------------------------------------
                # 4. Apply squash (Spec §3.4; P5 plan-set 2026-09-05:
                # positional — the SQ is program-ordered, so age = ring
                # position; no seqnum anywhere).
                # The parent's squash walk (up_squash_walk) reports the
                # squashed SQ-slot run as ring-descent offsets
                # [first_off..last_off] of its youngest→oldest scan, i.e.
                # global slots sq_base + ((tail_local - 1 - o) % pt) for
                # o in the run.  Phase 1 invalidates exactly that run's
                # storeList entries (the run is ring-contiguous: everything
                # younger than the squash boundary; holes skipped by the
                # valid guard).  Phase 2 recomputes each affected SSID's
                # LFST positionally: one ring-descending pass over the
                # partition starting at the OLDEST squashed slot — the
                # FIRST surviving storeList entry of an affected SSID is
                # its youngest survivor → LFST[ssid].  Bounded: run ≤ pt,
                # scan ≤ pt (one full partition pass).
                # -----------------------------------------------------------
                if s.pending_squash_valid:
                    sq_base = s.pending_squash_sq_base
                    tail_local = s.pending_squash_tail_local
                    first_off = s.pending_squash_first_off
                    last_off = s.pending_squash_last_off
                    # Track affected SSIDs (pre-allocated array, R24 fix)
                    removed_ssids_valid = [False] * s.cfg_LFSTSize
                    n_removed = 0
                    if first_off is not None:
                        # Phase 1: invalidate the squashed run (ring order,
                        # youngest → oldest).  Constant cfg bound with
                        # in-loop guards (R_FV02): the run is bounded by the
                        # partition width.
                        for o in range(s.cfg_sq_per_thread):
                            if o < first_off:
                                continue
                            if o > last_off:
                                break
                            gidx = sq_base + ((tail_local - 1 - o) % s.cfg_sq_per_thread)
                            if s.state_storeList_valid[gidx]:
                                removed_ssids_valid[
                                    s.state_storeList_ssid[gidx]
                                ] = True
                                s.state_storeList_valid[gidx] = False
                                n_removed = n_removed + 1
                    if n_removed > 0:
                        # Phase 2: positional LFST recompute — single
                        # ring-descending pass over the partition from the
                        # oldest squashed slot downward; the first surviving
                        # entry per affected SSID is its youngest survivor.
                        oldest_local = (tail_local - 1 - last_off) % s.cfg_sq_per_thread
                        for off in range(s.cfg_sq_per_thread):
                            gidx = sq_base + ((oldest_local - off) % s.cfg_sq_per_thread)
                            if s.state_storeList_valid[gidx]:
                                ssid = s.state_storeList_ssid[gidx]
                                if removed_ssids_valid[ssid]:
                                    s.state_LFST[ssid] = gidx
                                    s.state_validLFST[ssid] = True
                                    # Resolved — older same-SSID stores
                                    # must NOT overwrite the youngest.
                                    removed_ssids_valid[ssid] = False
                        # SSIDs with no surviving store → LFST invalid.
                        for ssid in range(s.cfg_LFSTSize):
                            if removed_ssids_valid[ssid]:
                                s.state_validLFST[ssid] = False
                    # Consumed: clear valid flag AND data vars to None.
                    s.pending_squash_valid = False
                    s.pending_squash_sq_base = None
                    s.pending_squash_tail_local = None
                    s.pending_squash_first_off = None
                    s.pending_squash_last_off = None
                    s.pending_squash_tid = None

        s.up_commit = up_commit

    def line_trace(s):
        return "StoreSetCL"
