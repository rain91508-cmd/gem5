"""MemDepUnitCL — Memory Dependency Unit CL component.

Spec reference: MemDepUnit_Block_Spec.md (all sections)

Per-thread memory dependency tracking block inside the IQ. Uses a proactive
push model: the IQ notifies the MDU of dispatch / register-readiness /
completion events via CalleeIfcCL methods, and the MDU proactively pushes
wakeups to the IQ via CallerIfcCL.

5-Layer Design Pattern (pymtl3-modeling skill):
  Layer 1: CalleeIfcCL methods (insert, regsReady, completeInst, violation,
           squash) → pending_*
  Layer 2-4: @update_once blocks — read state_*, compute dependency/wakeup
             decisions, write pending_* / call iq_wakeup
  Layer 5: @update_ff up_commit — commits pending_* → state_*

Simplifications (documented as TODO):
  - MaxThreads=1 (skip per-thread isolation)
  - Skip StallTimeout force-wake (StallTimeout=0)
  - Skip barrier SNs (loadBarrierSNs/storeBarrierSNs) — TODO
  - Skip replay/reschedule — TODO
  - Skip insertNonSpec/insertBarrier — TODO
  - Skip issue() — TODO
  - Single-cycle squash (MDU_EntryPoolSize=64 ≤ MDU_SquashWidth×8=64)
  - Use Python dict for memDepHash (simpler than CAM)
  - Use fixed-size array for instList with count

cl_checker --fv-strict compliance:
  - R15: No state outside @update_ff (state_* only written by @update_ff)
  - R16: No interface calls in @update_ff
  - R17: Reset values must match construct init (use const_func helpers)
  - R19: CalleeIfcCL methods only write pending_*
  - R_VAR: Use recognized prefixes (cfg_/state_/pending_)
  - R_FV02: All range() bounds in @update_ff must be cfg_ variables or literals
  - R_FV04: No comprehensions in @update_ff or @update_once
  - R_FV08: No getattr() in @update_ff, no dynamic alloc in helpers
  - R_FV12: Construct init values must be constant expressions (const_func)
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL,
    CallerIfcCL,
    Component,
    M,
    U,
    update_ff,
    update_once,
)

from .interfaces.iq_memdep_ifc import DynInstMemDepInsert
from .params import O3Params as P


class MemDepUnitCL(Component):
    """Memory Dependency Unit CL (Spec: MemDepUnit_Block_Spec.md).

    Per-thread memory dependency predictor with StoreSet (SSIT + LFST),
    MemDepEntry pool, memDepHash, instList, and wakeup push to IQ.

    Layer 1: insert/regsReady/completeInst/violation/squash CalleeIfcCL
    Layer 2-4: @update_once process + push_wakeup blocks
    Layer 5: up_commit @update_ff — commits all pending_* → state_*
    """

    def construct(
        s,
        cfg_SSITSize=P.SSITSize,
        cfg_SSITAssoc=P.SSITAssoc,
        cfg_LFSTSize=P.LFSTSize,
        cfg_store_set_clear_period=P.store_set_clear_period,
        cfg_MDU_EntryPoolSize=P.MDU_EntryPoolSize,
        cfg_MaxMemDependents=P.MaxMemDependents,
        cfg_MDU_SquashWidth=P.MDU_SquashWidth,
        cfg_StallTimeout=P.StallTimeout,
        cfg_MDU_WakeupWidth=P.MDU_WakeupWidth,
    ):
        # -------------------------------------------------------------------
        # Configuration parameters (Spec §7). Stored as cfg_* (only
        # assigned in construct, never modified in @update_ff/@update_once).
        # -------------------------------------------------------------------
        s.cfg_SSITSize = cfg_SSITSize
        s.cfg_SSITAssoc = cfg_SSITAssoc
        s.cfg_LFSTSize = cfg_LFSTSize
        s.cfg_store_set_clear_period = cfg_store_set_clear_period
        s.cfg_MDU_EntryPoolSize = cfg_MDU_EntryPoolSize
        s.cfg_MaxMemDependents = cfg_MaxMemDependents
        s.cfg_MDU_SquashWidth = cfg_MDU_SquashWidth
        s.cfg_StallTimeout = cfg_StallTimeout
        s.cfg_MDU_WakeupWidth = cfg_MDU_WakeupWidth

        # Derived constants
        s.cfg_SSITNumSets = cfg_SSITSize // cfg_SSITAssoc  # 1024 for direct-mapped
        s.cfg_wakeup_depth = cfg_MDU_EntryPoolSize  # FIFO depth for wakeups
        s.cfg_max_wakeup_enqueue = cfg_MaxMemDependents + 2  # max wakeups enqueued per cycle

        # -------------------------------------------------------------------
        # const_func helpers for state/pending initialization.
        # R_FV12: pure functions with # cl_check: const_func annotation.
        # R17: same call expression used in @update_ff reset branch.
        # -------------------------------------------------------------------

        # cl_check: const_func
        def _make_ssit_valid():
            """Init SSIT valid bits (all invalid)."""
            return [False] * s.cfg_SSITSize

        # cl_check: const_func
        def _make_ssit_ssid():
            """Init SSIT SSID array (all zeros)."""
            return [0] * s.cfg_SSITSize

        # cl_check: const_func
        def _make_lfst():
            """Init LFST seqnum array (all zeros)."""
            return [0] * s.cfg_LFSTSize

        # cl_check: const_func
        def _make_lfst_valid():
            """Init LFST valid bits (all invalid)."""
            return [False] * s.cfg_LFSTSize

        # cl_check: const_func
        def _make_entry_array_int():
            """Init per-entry int array (all zeros)."""
            return [0] * s.cfg_MDU_EntryPoolSize

        # cl_check: const_func
        def _make_entry_array_bool():
            """Init per-entry bool array (all False)."""
            return [False] * s.cfg_MDU_EntryPoolSize

        # cl_check: const_func
        def _make_entry_free():
            """Init entry free-list (all True = all free)."""
            return [True] * s.cfg_MDU_EntryPoolSize

        # cl_check: const_func
        def _make_depend_sn():
            """Init 2D dependInsts seqnum array."""
            result = [None] * s.cfg_MDU_EntryPoolSize
            for i in range(s.cfg_MDU_EntryPoolSize):
                result[i] = [0] * s.cfg_MaxMemDependents
            return result

        # cl_check: const_func
        def _make_depend_idx():
            """Init 2D dependInsts entry-idx array."""
            result = [None] * s.cfg_MDU_EntryPoolSize
            for i in range(s.cfg_MDU_EntryPoolSize):
                result[i] = [0] * s.cfg_MaxMemDependents
            return result

        # cl_check: const_func
        def _make_depend_valid():
            """Init 2D dependInsts valid-bit array."""
            result = [None] * s.cfg_MDU_EntryPoolSize
            for i in range(s.cfg_MDU_EntryPoolSize):
                result[i] = [False] * s.cfg_MaxMemDependents
            return result

        # cl_check: const_func
        def _make_memDepHash():
            """Init memDepHash dict (seqnum → entry_idx). Empty."""
            return {}

        # cl_check: const_func
        def _make_storeList():
            """Init storeList dict (seqnum → ssid). Empty."""
            return {}

        # cl_check: const_func
        def _make_instList():
            """Init instList array (fixed-size, all zeros)."""
            return [0] * s.cfg_MDU_EntryPoolSize

        # cl_check: const_func
        def _make_wakeup_buffer():
            """Init wakeup FIFO buffer (all zeros)."""
            return [0] * s.cfg_wakeup_depth

        # cl_check: const_func
        def _make_pending_wakeup_enqueue():
            """Init pending wakeup enqueue array."""
            return [0] * s.cfg_max_wakeup_enqueue

        # cl_check: const_func
        def _make_pending_complete_dep_indices():
            """Init pending complete dependent indices array."""
            return [0] * s.cfg_MaxMemDependents

        # cl_check: const_func
        def _make_pending_complete_dep_seqnums():
            """Init pending complete dependent seqnums array."""
            return [0] * s.cfg_MaxMemDependents

        # cl_check: const_func
        def _make_pending_complete_dep_wakeups():
            """Init pending complete dependent wakeup flags."""
            return [False] * s.cfg_MaxMemDependents

        # cl_check: const_func
        def _make_pending_squash_entry_indices():
            """Init pending squash entry indices array."""
            return [0] * s.cfg_MDU_EntryPoolSize

        # cl_check: const_func
        def _make_pending_squash_entry_seqnums():
            """Init pending squash entry seqnums array."""
            return [0] * s.cfg_MDU_EntryPoolSize

        # cl_check: const_func
        def _make_pending_squash_lfst_ssids():
            """Init pending squash LFST SSIDs array."""
            return [0] * s.cfg_MDU_EntryPoolSize

        # cl_check: const_func
        def _make_pending_violation_ssit_indices():
            """Init pending violation SSIT indices (max 2 writes)."""
            return [0, 0]

        # cl_check: const_func
        def _make_pending_violation_ssit_ssids():
            """Init pending violation SSIT SSIDs (max 2 writes)."""
            return [0, 0]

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

        # MemDepEntry pool (Spec §2.3): per-instruction entries
        s.state_memDeps = _make_entry_array_int()       # count of unresolved store deps
        s.state_regsReady = _make_entry_array_bool()    # register operands ready
        s.state_squashed = _make_entry_array_bool()     # instruction squashed
        s.state_seqnum = _make_entry_array_int()        # stored seqnum per entry
        s.state_dependInsts_sn = _make_depend_sn()      # dependent seqnums (2D)
        s.state_dependInsts_idx = _make_depend_idx()    # dependent entry indices (2D)
        s.state_dependInsts_valid = _make_depend_valid() # per-slot valid bits (2D)
        s.state_dependInsts_count = _make_entry_array_int()  # occupancy count
        s.state_entry_free = _make_entry_free()         # free-list (True = free)

        # memDepHash (Spec §2.4): seqnum → entry_idx (Python dict)
        s.state_memDepHash = _make_memDepHash()

        # storeList (Spec §2.8): seqnum → ssid (Python dict)
        s.state_storeList = _make_storeList()

        # instList (Spec §2.5): ordered seqnums for squash walk
        s.state_instList = _make_instList()
        s.state_instList_count = 0

        # Wakeup FIFO (Spec §2.7): circular buffer
        s.state_wakeup_buffer = _make_wakeup_buffer()
        s.state_wakeup_head = 0
        s.state_wakeup_tail = 0
        s.state_wakeup_count = 0

        # Predictor clear counter (Spec §2.9)
        s.state_memOpsPred = 0

        # -------------------------------------------------------------------
        # Layer 1: pending_* buffers for CalleeIfcCL methods.
        # Each CalleeIfcCL method buffers its request into pending_*.
        # @update_once processes them; @update_ff commits and clears.
        # -------------------------------------------------------------------

        # pending_insert: buffered insert request
        # valid: set by callee, cleared by @update_once after processing
        # processed: set by @update_once after processing, cleared by @update_ff
        s.pending_insert_valid = False
        s.pending_insert_processed = False
        s.pending_insert_seqnum = 0
        s.pending_insert_tid = 0
        s.pending_insert_is_load = False
        s.pending_insert_pc = 0
        s.pending_insert_ready_to_issue = False
        # Computed by @update_once:
        s.pending_insert_entry_idx = 0
        s.pending_insert_has_dep = False
        s.pending_insert_dep_p_idx = 0
        s.pending_insert_dep_sn = 0
        s.pending_insert_lfst_write = False
        s.pending_insert_lfst_ssid = 0

        # pending_regs_ready: buffered regsReady request
        s.pending_regs_ready_valid = False
        s.pending_regs_ready_processed = False
        s.pending_regs_ready_seqnum = 0
        # Computed by @update_once:
        s.pending_regs_ready_entry_idx = 0

        # pending_complete: buffered completeInst request
        s.pending_complete_valid = False
        s.pending_complete_processed = False
        s.pending_complete_seqnum = 0
        s.pending_complete_is_store = False
        # Computed by @update_once:
        s.pending_complete_entry_idx = 0
        s.pending_complete_free_entry = False
        s.pending_complete_dep_count = 0
        s.pending_complete_dep_indices = _make_pending_complete_dep_indices()
        s.pending_complete_dep_seqnums = _make_pending_complete_dep_seqnums()
        s.pending_complete_dep_wakeups = _make_pending_complete_dep_wakeups()

        # pending_violation: buffered violation request
        s.pending_violation_valid = False
        s.pending_violation_processed = False
        s.pending_violation_store_pc = 0
        s.pending_violation_load_pc = 0
        # Computed by @update_once:
        s.pending_violation_ssit_write_count = 0
        s.pending_violation_ssit_indices = _make_pending_violation_ssit_indices()
        s.pending_violation_ssit_ssids = _make_pending_violation_ssit_ssids()

        # pending_squash: buffered squash request
        s.pending_squash_valid = False
        s.pending_squash_processed = False
        s.pending_squash_num = 0
        s.pending_squash_tid = 0
        # Computed by @update_once:
        s.pending_squash_entry_count = 0
        s.pending_squash_entry_indices = _make_pending_squash_entry_indices()
        s.pending_squash_entry_seqnums = _make_pending_squash_entry_seqnums()
        s.pending_squash_lfst_count = 0
        s.pending_squash_lfst_ssids = _make_pending_squash_lfst_ssids()
        s.pending_squash_instlist_new_count = 0

        # pending_wakeup: enqueue/dequeue for wakeup FIFO
        s.pending_wakeup_enqueue = _make_pending_wakeup_enqueue()
        s.pending_wakeup_enqueue_count = 0
        s.pending_wakeup_dequeue_count = 0

        # -------------------------------------------------------------------
        # Layer 1: CalleeIfcCL methods (Spec §1.1)
        # Each method buffers the request into pending_*. Never touches
        # state_* (R19).
        # -------------------------------------------------------------------

        def _insert_method(inst):
            """Spec §3.1: insert a load or store. Buffers to pending_insert_*."""
            if not s.pending_insert_valid and not s.pending_insert_processed:
                s.pending_insert_seqnum = inst.mduii_seqnum
                s.pending_insert_tid = inst.mduii_tid
                s.pending_insert_is_load = bool(inst.mduii_is_load)
                s.pending_insert_pc = inst.mduii_pc
                s.pending_insert_ready_to_issue = bool(inst.mduii_ready_to_issue)
                s.pending_insert_valid = True

        def _insert_rdy():
            return not s.pending_insert_valid and not s.pending_insert_processed

        s.insert = CalleeIfcCL(method=_insert_method, rdy=_insert_rdy)  # cl_check: allow R20

        def _regs_ready_method(seqnum):
            """Spec §3.3: notify register operands ready. Buffers to pending_regs_ready_*."""
            if not s.pending_regs_ready_valid and not s.pending_regs_ready_processed:
                s.pending_regs_ready_seqnum = seqnum
                s.pending_regs_ready_valid = True

        def _regs_ready_rdy():
            return not s.pending_regs_ready_valid and not s.pending_regs_ready_processed

        s.regsReady = CalleeIfcCL(method=_regs_ready_method, rdy=_regs_ready_rdy)  # cl_check: allow R20

        def _complete_inst_method(seqnum, is_store):
            """Spec §3.4: notify inst completed. Buffers to pending_complete_*."""
            if not s.pending_complete_valid and not s.pending_complete_processed:
                s.pending_complete_seqnum = seqnum
                s.pending_complete_is_store = bool(is_store)
                s.pending_complete_valid = True

        def _complete_inst_rdy():
            return not s.pending_complete_valid and not s.pending_complete_processed

        s.completeInst = CalleeIfcCL(  # cl_check: allow R20
            method=_complete_inst_method, rdy=_complete_inst_rdy
        )

        def _violation_method(store_pc, load_pc):
            """Spec §3.6: train StoreSet. Buffers to pending_violation_*."""
            if not s.pending_violation_valid and not s.pending_violation_processed:
                s.pending_violation_store_pc = store_pc
                s.pending_violation_load_pc = load_pc
                s.pending_violation_valid = True

        def _violation_rdy():
            return not s.pending_violation_valid and not s.pending_violation_processed

        s.violation = CalleeIfcCL(method=_violation_method, rdy=_violation_rdy)  # cl_check: allow R20

        def _squash_method(squashed_num, tid):
            """Spec §3.7: squash entries younger than squashed_num. Buffers to pending_squash_*."""
            if not s.pending_squash_valid and not s.pending_squash_processed:
                s.pending_squash_num = squashed_num
                s.pending_squash_tid = tid
                s.pending_squash_valid = True

        def _squash_rdy():
            return not s.pending_squash_valid and not s.pending_squash_processed

        s.squash = CalleeIfcCL(method=_squash_method, rdy=_squash_rdy)  # cl_check: allow R20

        # -------------------------------------------------------------------
        # Layer 4: CallerIfcCL outputs (Spec §1.2)
        # iq_wakeup[i]: push seqnum to IQ for wakeup.
        # Explicit per-port naming (no getattr in @update_once).
        # -------------------------------------------------------------------
        # TODO: support configurable MDU_WakeupWidth with dynamic port creation
        s.iq_wakeup_0 = CallerIfcCL(Type=int)
        s.iq_wakeup_1 = CallerIfcCL(Type=int)
        s.iq_wakeup_2 = CallerIfcCL(Type=int)
        s.iq_wakeup_3 = CallerIfcCL(Type=int)

        # -------------------------------------------------------------------
        # Status signals (Spec §1.3)
        # mdu_drain_done: True when all tracking structures are empty.
        # mdu_insert_full: True when entry pool is exhausted.
        # Modeled as CalleeIfcCL (queryable, like fu_drained in FUPool).
        # -------------------------------------------------------------------

        def _mdu_drain_done_method():
            """Spec §1.3: True when all tracking structures empty."""
            # Check entry pool — any non-free entry means not drained
            for i in range(s.cfg_MDU_EntryPoolSize):
                if not s.state_entry_free[i]:
                    return 0
            if s.state_wakeup_count != 0:
                return 0
            if s.state_instList_count != 0:
                return 0
            return 1

        s.mdu_drain_done = CalleeIfcCL(
            method=_mdu_drain_done_method, rdy=lambda: True
        )

        def _mdu_insert_full_method():
            """Spec §1.3: True when MemDepEntry free-list is empty."""
            for i in range(s.cfg_MDU_EntryPoolSize):
                if s.state_entry_free[i]:
                    return 0
            return 1

        s.mdu_insert_full = CalleeIfcCL(
            method=_mdu_insert_full_method, rdy=lambda: True
        )

        # -------------------------------------------------------------------
        # Helper functions for combinational SSIT/LFST reads.
        # Called from @update_once blocks (not @update_ff).
        # -------------------------------------------------------------------

        def _ssit_index(pc):
            """Compute SSIT set index (direct-mapped). Spec §2.1."""
            return (pc >> 2) % s.cfg_SSITNumSets

        def _ssit_lookup(pc):
            """Combinational SSIT read. Returns (valid, ssid). Spec §2.1."""
            idx = _ssit_index(pc)
            if s.state_SSIT_valid[idx]:
                return (True, s.state_SSIT_ssid[idx])
            return (False, 0)

        def _lfst_lookup(ssid):
            """Combinational LFST read. Returns (valid, sn). Spec §2.2."""
            if s.state_validLFST[ssid]:
                return (True, s.state_LFST[ssid])
            return (False, 0)

        def _check_inst(pc):
            """Combinational SSIT+LFST read. Returns producer seqnum or 0. Spec §3.1."""
            valid, ssid = _ssit_lookup(pc)
            if not valid:
                return 0
            lfst_valid, sn = _lfst_lookup(ssid)
            if not lfst_valid:
                return 0
            return sn

        def _calc_ssid(pc):
            """Compute a fresh SSID for violation training. Spec §2.2."""
            return ((pc ^ (pc >> 10)) % s.cfg_LFSTSize)

        def _find_free_entry():
            """Scan free-list for a free entry. Returns entry_idx or -1."""
            for i in range(s.cfg_MDU_EntryPoolSize):
                if s.state_entry_free[i]:
                    return i
            return -1

        def _push_wakeup(seqnum):
            """Enqueue a wakeup to pending_wakeup_enqueue. Spec §3.10."""
            if s.pending_wakeup_enqueue_count < s.cfg_max_wakeup_enqueue:
                s.pending_wakeup_enqueue[s.pending_wakeup_enqueue_count] = seqnum
                s.pending_wakeup_enqueue_count += 1

        # -------------------------------------------------------------------
        # Layer 2-4: @update_once blocks
        # Read state_*, compute decisions, write pending_* / call iq_wakeup.
        # -------------------------------------------------------------------

        @update_once
        def up_process_insert():
            """Spec §3.1: Process pending insert request.
            Reads state_* (SSIT, LFST, memDepHash, entry_free), computes
            dependency decisions and wakeup, writes pending_insert_*.
            """
            if s.pending_insert_valid:
                seqnum = s.pending_insert_seqnum
                pc = s.pending_insert_pc
                is_load = s.pending_insert_is_load
                ready_to_issue = s.pending_insert_ready_to_issue

                # Find free entry
                entry_idx = _find_free_entry()
                s.pending_insert_entry_idx = entry_idx

                if entry_idx >= 0:
                    tracked = 0
                    has_dep = False
                    dep_p_idx = 0

                    # Check for predicted dependency (loads only)
                    # TODO: handle barrier SNs (loadBarrierSNs/storeBarrierSNs)
                    if is_load:
                        dep_sn = _check_inst(pc)
                        if dep_sn != 0:
                            # Producer still in-flight? (check valid entry_idx >= 0)
                            if dep_sn in s.state_memDepHash:
                                p_idx = s.state_memDepHash[dep_sn]
                                if p_idx >= 0 and s.state_dependInsts_count[p_idx] < s.cfg_MaxMemDependents:
                                    has_dep = True
                                    dep_p_idx = p_idx
                                    tracked = 1

                    s.pending_insert_has_dep = has_dep
                    s.pending_insert_dep_p_idx = dep_p_idx
                    s.pending_insert_dep_sn = seqnum

                    # Store: SSIT lookup + buffer LFST write
                    lfst_write = False
                    lfst_ssid = 0
                    if not is_load:
                        # insertStore: SSIT lookup, LFST update
                        ssit_valid, ssit_ssid = _ssit_lookup(pc)
                        if ssit_valid:
                            lfst_write = True
                            lfst_ssid = ssit_ssid
                    s.pending_insert_lfst_write = lfst_write
                    s.pending_insert_lfst_ssid = lfst_ssid

                    # Wakeup at insert (no dep + regs ready)
                    if tracked == 0 and ready_to_issue:
                        _push_wakeup(seqnum)

                # Mark as processed and clear valid for next request
                s.pending_insert_processed = True
                s.pending_insert_valid = False

        s.up_process_insert = up_process_insert

        @update_once
        def up_process_regs_ready():
            """Spec §3.3: Process pending regsReady request.
            Looks up entry in memDepHash, sets pending_regs_ready_entry_idx.
            If memDeps==0 and not squashed: pushes wakeup.
            """
            if s.pending_regs_ready_valid:
                seqnum = s.pending_regs_ready_seqnum
                if seqnum in s.state_memDepHash:
                    idx = s.state_memDepHash[seqnum]
                    if idx >= 0:
                        s.pending_regs_ready_entry_idx = idx
                        if s.state_memDeps[idx] == 0 and not s.state_squashed[idx]:
                            _push_wakeup(seqnum)
                    else:
                        s.pending_regs_ready_entry_idx = -1
                else:
                    s.pending_regs_ready_entry_idx = -1

                # Mark as processed and clear valid
                s.pending_regs_ready_processed = True
                s.pending_regs_ready_valid = False

        s.up_process_regs_ready = up_process_regs_ready

        @update_once
        def up_process_complete():
            """Spec §3.4: Process pending completeInst request.
            Wakes dependents (decrement memDeps, push wakeup if 0).
            Marks entry for freeing.
            """
            if s.pending_complete_valid:
                seqnum = s.pending_complete_seqnum
                is_store = s.pending_complete_is_store

                if seqnum in s.state_memDepHash:
                    idx = s.state_memDepHash[seqnum]
                    if idx >= 0:
                        s.pending_complete_entry_idx = idx
                        s.pending_complete_free_entry = True

                        # Wake dependents (only stores/atomics/barriers wake deps)
                        # TODO: handle is_atomic, is_read_barrier, is_write_barrier, is_htm_cmd
                        if is_store:
                            dep_count = 0
                            for j in range(s.cfg_MaxMemDependents):
                                if s.state_dependInsts_valid[idx][j]:
                                    dep_sn = s.state_dependInsts_sn[idx][j]
                                    dep_idx = s.state_dependInsts_idx[idx][j]
                                    # Stale-reference guard (Spec §2.4): verify
                                    # entry at dep_idx still holds dep_sn
                                    if s.state_seqnum[dep_idx] == dep_sn and not s.state_squashed[dep_idx]:
                                        # Buffer decrement
                                        s.pending_complete_dep_indices[dep_count] = dep_idx
                                        s.pending_complete_dep_seqnums[dep_count] = dep_sn
                                        # Check if wakeup needed and push directly
                                        if s.state_memDeps[dep_idx] > 0:
                                            new_deps = s.state_memDeps[dep_idx] - 1
                                            if new_deps == 0 and s.state_regsReady[dep_idx]:
                                                _push_wakeup(dep_sn)
                                        dep_count += 1
                            s.pending_complete_dep_count = dep_count
                        else:
                            s.pending_complete_dep_count = 0
                    else:
                        s.pending_complete_free_entry = False
                        s.pending_complete_dep_count = 0
                else:
                    s.pending_complete_free_entry = False
                    s.pending_complete_dep_count = 0

                # Mark as processed and clear valid
                s.pending_complete_processed = True
                s.pending_complete_valid = False

        s.up_process_complete = up_process_complete

        @update_once
        def up_process_violation():
            """Spec §3.6: Process pending violation request.
            SSIT lookup for both PCs, compute SSID allocation/merge,
            buffer SSIT writes.
            """
            if s.pending_violation_valid:
                store_pc = s.pending_violation_store_pc
                load_pc = s.pending_violation_load_pc

                ld_valid, ld_ssid = _ssit_lookup(load_pc)
                st_valid, st_ssid = _ssit_lookup(store_pc)

                write_count = 0

                if not ld_valid and not st_valid:
                    # Allocate new SSID
                    new_ssid = _calc_ssid(load_pc)
                    s.pending_violation_ssit_indices[0] = _ssit_index(load_pc)
                    s.pending_violation_ssit_ssids[0] = new_ssid
                    s.pending_violation_ssit_indices[1] = _ssit_index(store_pc)
                    s.pending_violation_ssit_ssids[1] = new_ssid
                    write_count = 2
                elif ld_valid and not st_valid:
                    # Copy load's SSID to store
                    s.pending_violation_ssit_indices[0] = _ssit_index(store_pc)
                    s.pending_violation_ssit_ssids[0] = ld_ssid
                    write_count = 1
                elif not ld_valid and st_valid:
                    # Copy store's SSID to load
                    s.pending_violation_ssit_indices[0] = _ssit_index(load_pc)
                    s.pending_violation_ssit_ssids[0] = st_ssid
                    write_count = 1
                else:
                    # Both valid → merge higher SSID into lower
                    if st_ssid > ld_ssid:
                        s.pending_violation_ssit_indices[0] = _ssit_index(store_pc)
                        s.pending_violation_ssit_ssids[0] = ld_ssid
                        write_count = 1
                    elif ld_ssid > st_ssid:
                        s.pending_violation_ssit_indices[0] = _ssit_index(load_pc)
                        s.pending_violation_ssit_ssids[0] = st_ssid
                        write_count = 1
                    # else: same SSID, no write needed

                s.pending_violation_ssit_write_count = write_count

                # Mark as processed and clear valid
                s.pending_violation_processed = True
                s.pending_violation_valid = False

        s.up_process_violation = up_process_violation

        @update_once
        def up_process_squash():
            """Spec §3.7: Process pending squash request.
            Walk instList from tail, find entries with seqnum > squashed_num.
            Buffer entry indices for removal and LFST invalidations.
            """
            if s.pending_squash_valid:
                squashed_num = s.pending_squash_num
                entry_count = 0
                lfst_count = 0
                new_instlist_count = s.state_instList_count

                # Walk instList from tail (entries are sorted by seqnum)
                for i in range(s.cfg_MDU_EntryPoolSize):
                    idx = s.state_instList_count - 1 - i
                    if idx >= 0:
                        sn = s.state_instList[idx]
                        if sn > squashed_num:
                            # This entry needs to be squashed
                            if sn in s.state_memDepHash:
                                entry_idx = s.state_memDepHash[sn]
                                if entry_idx >= 0:
                                    s.pending_squash_entry_indices[entry_count] = entry_idx
                                    s.pending_squash_entry_seqnums[entry_count] = sn
                                    entry_count += 1
                            # Check if store with LFST entry
                            if sn in s.state_storeList:
                                ssid = s.state_storeList[sn]
                                if ssid >= 0 and s.state_validLFST[ssid] and s.state_LFST[ssid] > squashed_num:
                                    s.pending_squash_lfst_ssids[lfst_count] = ssid
                                    lfst_count += 1
                            new_instlist_count = idx
                        # else: entries are sorted, stop processing
                    # else: idx < 0, no more entries

                s.pending_squash_entry_count = entry_count
                s.pending_squash_lfst_count = lfst_count
                s.pending_squash_instlist_new_count = new_instlist_count

                # Mark as processed and clear valid
                s.pending_squash_processed = True
                s.pending_squash_valid = False

        s.up_process_squash = up_process_squash

        @update_once
        def up_push_wakeup():
            """Spec §3.10, §4.3: Drain state_wakeup_buffer to iq_wakeup.
            Up to MDU_WakeupWidth wakeups per cycle. Sets
            pending_wakeup_dequeue_count for @update_ff to apply.
            """
            count = s.state_wakeup_count
            # Limit to MDU_WakeupWidth
            if count > s.cfg_MDU_WakeupWidth:
                count = s.cfg_MDU_WakeupWidth

            # Explicit per-port calls (no getattr in @update_once)
            if count > 0:
                idx = s.state_wakeup_head
                if idx >= s.cfg_wakeup_depth:
                    idx = 0
                s.iq_wakeup_0(s.state_wakeup_buffer[idx])
            if count > 1:
                idx = s.state_wakeup_head + 1
                if idx >= s.cfg_wakeup_depth:
                    idx = 0
                s.iq_wakeup_1(s.state_wakeup_buffer[idx])
            if count > 2:
                idx = s.state_wakeup_head + 2
                if idx >= s.cfg_wakeup_depth:
                    idx = 0
                s.iq_wakeup_2(s.state_wakeup_buffer[idx])
            if count > 3:
                idx = s.state_wakeup_head + 3
                if idx >= s.cfg_wakeup_depth:
                    idx = 0
                s.iq_wakeup_3(s.state_wakeup_buffer[idx])

            s.pending_wakeup_dequeue_count = count

        s.up_push_wakeup = up_push_wakeup

        # -------------------------------------------------------------------
        # Constraints (Spec §4.1)
        # Callee methods store before @update_once processes.
        # Process blocks run before push_wakeup (wakeups buffered first).
        # -------------------------------------------------------------------
        s.add_constraints(
            M(s.insert) < U(up_process_insert),
            M(s.insert.rdy) < U(up_process_insert),
            M(s.regsReady) < U(up_process_regs_ready),
            M(s.regsReady.rdy) < U(up_process_regs_ready),
            M(s.completeInst) < U(up_process_complete),
            M(s.completeInst.rdy) < U(up_process_complete),
            M(s.violation) < U(up_process_violation),
            M(s.violation.rdy) < U(up_process_violation),
            M(s.squash) < U(up_process_squash),
            M(s.squash.rdy) < U(up_process_squash),
            U(up_process_insert) < U(up_push_wakeup),
            U(up_process_regs_ready) < U(up_push_wakeup),
            U(up_process_complete) < U(up_push_wakeup),
            U(up_process_squash) < U(up_push_wakeup),
        )

        # -------------------------------------------------------------------
        # Layer 5: @update_ff up_commit (Spec §4.1, §6.2)
        # Reset: clear all state_*.
        # Normal: commit pending_* → state_*, clear pending_*.
        #
        # R16: no interface calls inside @update_ff.
        # R23/R_FV02: all loops use range(s.cfg_*) with compile-time bounds.
        # R_FV08: no getattr(), no .append/.pop, no comprehensions.
        # R17: reset values match construct init via same const_func calls.
        # -------------------------------------------------------------------
        @update_ff
        def up_commit():
            if s.reset:
                # Spec §6.2: clear all tracking structures.
                # R17: reset values must match construct init — use the
                # same const_func calls.
                s.state_SSIT_valid = _make_ssit_valid()
                s.state_SSIT_ssid = _make_ssit_ssid()
                s.state_LFST = _make_lfst()
                s.state_validLFST = _make_lfst_valid()
                s.state_memDeps = _make_entry_array_int()
                s.state_regsReady = _make_entry_array_bool()
                s.state_squashed = _make_entry_array_bool()
                s.state_seqnum = _make_entry_array_int()
                s.state_dependInsts_sn = _make_depend_sn()
                s.state_dependInsts_idx = _make_depend_idx()
                s.state_dependInsts_valid = _make_depend_valid()
                s.state_dependInsts_count = _make_entry_array_int()
                s.state_entry_free = _make_entry_free()
                s.state_memDepHash = _make_memDepHash()
                s.state_storeList = _make_storeList()
                s.state_instList = _make_instList()
                s.state_instList_count = 0
                s.state_wakeup_buffer = _make_wakeup_buffer()
                s.state_wakeup_head = 0
                s.state_wakeup_tail = 0
                s.state_wakeup_count = 0
                s.state_memOpsPred = 0
                # Clear pending_* (reset to initial values — R17 requires ALL)
                s.pending_insert_valid = False
                s.pending_insert_processed = False
                s.pending_insert_seqnum = 0
                s.pending_insert_tid = 0
                s.pending_insert_is_load = False
                s.pending_insert_pc = 0
                s.pending_insert_ready_to_issue = False
                s.pending_insert_entry_idx = 0
                s.pending_insert_has_dep = False
                s.pending_insert_dep_p_idx = 0
                s.pending_insert_dep_sn = 0
                s.pending_insert_lfst_write = False
                s.pending_insert_lfst_ssid = 0
                s.pending_regs_ready_valid = False
                s.pending_regs_ready_processed = False
                s.pending_regs_ready_seqnum = 0
                s.pending_regs_ready_entry_idx = 0
                s.pending_complete_valid = False
                s.pending_complete_processed = False
                s.pending_complete_seqnum = 0
                s.pending_complete_is_store = False
                s.pending_complete_entry_idx = 0
                s.pending_complete_free_entry = False
                s.pending_complete_dep_count = 0
                s.pending_complete_dep_indices = _make_pending_complete_dep_indices()
                s.pending_complete_dep_seqnums = _make_pending_complete_dep_seqnums()
                s.pending_complete_dep_wakeups = _make_pending_complete_dep_wakeups()
                s.pending_violation_valid = False
                s.pending_violation_processed = False
                s.pending_violation_store_pc = 0
                s.pending_violation_load_pc = 0
                s.pending_violation_ssit_write_count = 0
                s.pending_violation_ssit_indices = _make_pending_violation_ssit_indices()
                s.pending_violation_ssit_ssids = _make_pending_violation_ssit_ssids()
                s.pending_squash_valid = False
                s.pending_squash_processed = False
                s.pending_squash_num = 0
                s.pending_squash_tid = 0
                s.pending_squash_entry_count = 0
                s.pending_squash_entry_indices = _make_pending_squash_entry_indices()
                s.pending_squash_entry_seqnums = _make_pending_squash_entry_seqnums()
                s.pending_squash_lfst_count = 0
                s.pending_squash_lfst_ssids = _make_pending_squash_lfst_ssids()
                s.pending_squash_instlist_new_count = 0
                s.pending_wakeup_enqueue = _make_pending_wakeup_enqueue()
                s.pending_wakeup_enqueue_count = 0
                s.pending_wakeup_dequeue_count = 0
            else:
                # -----------------------------------------------------------
                # 1. Apply squash (free entries first)
                # -----------------------------------------------------------
                if s.pending_squash_processed:
                    # Free squashed entries
                    for i in range(s.cfg_MDU_EntryPoolSize):
                        if i < s.pending_squash_entry_count:
                            entry_idx = s.pending_squash_entry_indices[i]
                            sn = s.pending_squash_entry_seqnums[i]
                            s.state_squashed[entry_idx] = True
                            s.state_entry_free[entry_idx] = True
                            # Invalidate in memDepHash (mark -1, not del — PyMTL3 AstHelper limitation)
                            s.state_memDepHash[sn] = -1
                            # Invalidate in storeList
                            s.state_storeList[sn] = -1
                    # Invalidate LFST entries
                    for i in range(s.cfg_MDU_EntryPoolSize):
                        if i < s.pending_squash_lfst_count:
                            ssid = s.pending_squash_lfst_ssids[i]
                            s.state_validLFST[ssid] = False
                    # Truncate instList
                    s.state_instList_count = s.pending_squash_instlist_new_count
                    s.pending_squash_processed = False

                # -----------------------------------------------------------
                # 2. Apply completeInst (free entry, decrement deps)
                # -----------------------------------------------------------
                if s.pending_complete_processed:
                    idx = s.pending_complete_entry_idx
                    sn = s.pending_complete_seqnum

                    if s.pending_complete_free_entry:
                        # Decrement memDeps for each dependent
                        for j in range(s.cfg_MaxMemDependents):
                            if j < s.pending_complete_dep_count:
                                dep_idx = s.pending_complete_dep_indices[j]
                                if s.state_memDeps[dep_idx] > 0:
                                    s.state_memDeps[dep_idx] = s.state_memDeps[dep_idx] - 1
                        # Clear dependInsts for this entry
                        for j in range(s.cfg_MaxMemDependents):
                            s.state_dependInsts_valid[idx][j] = False
                        s.state_dependInsts_count[idx] = 0
                        # Free entry
                        s.state_entry_free[idx] = True
                        # Invalidate in memDepHash (mark -1)
                        s.state_memDepHash[sn] = -1
                        # Remove from instList (shift entries)
                        # Since instList is ordered and we're removing one
                        # entry, scan and shift. Use fixed-size loop.
                        found = False
                        for i in range(s.cfg_MDU_EntryPoolSize):
                            if i < s.state_instList_count:
                                if found:
                                    s.state_instList[i - 1] = s.state_instList[i]
                                elif s.state_instList[i] == sn:
                                    found = True
                        if found:
                            s.state_instList_count = s.state_instList_count - 1
                        # Invalidate in storeList (mark -1)
                        s.state_storeList[sn] = -1

                    s.pending_complete_processed = False

                # -----------------------------------------------------------
                # 3. Apply insert (allocate entry, set fields)
                # -----------------------------------------------------------
                if s.pending_insert_processed:
                    entry_idx = s.pending_insert_entry_idx
                    sn = s.pending_insert_seqnum
                    is_load = s.pending_insert_is_load

                    if entry_idx >= 0:
                        # Allocate entry
                        s.state_entry_free[entry_idx] = False
                        s.state_seqnum[entry_idx] = sn
                        s.state_memDeps[entry_idx] = s.pending_insert_has_dep
                        s.state_regsReady[entry_idx] = s.pending_insert_ready_to_issue
                        s.state_squashed[entry_idx] = False
                        s.state_dependInsts_count[entry_idx] = 0
                        # Clear dependInsts valid bits
                        for j in range(s.cfg_MaxMemDependents):
                            s.state_dependInsts_valid[entry_idx][j] = False
                        # Insert into memDepHash
                        s.state_memDepHash[sn] = entry_idx
                        # Append to instList
                        s.state_instList[s.state_instList_count] = sn
                        s.state_instList_count = s.state_instList_count + 1

                        # Chain to producer's dependInsts
                        if s.pending_insert_has_dep:
                            p_idx = s.pending_insert_dep_p_idx
                            slot = s.state_dependInsts_count[p_idx]
                            if slot < s.cfg_MaxMemDependents:
                                s.state_dependInsts_sn[p_idx][slot] = s.pending_insert_dep_sn
                                s.state_dependInsts_idx[p_idx][slot] = entry_idx
                                s.state_dependInsts_valid[p_idx][slot] = True
                                s.state_dependInsts_count[p_idx] = slot + 1

                        # Store: LFST update + storeList insert
                        if not is_load and s.pending_insert_lfst_write:
                            ssid = s.pending_insert_lfst_ssid
                            s.state_LFST[ssid] = sn
                            s.state_validLFST[ssid] = True
                            s.state_storeList[sn] = ssid
                            # Tick memOpsPred counter
                            s.state_memOpsPred = s.state_memOpsPred + 1

                    s.pending_insert_processed = False

                # -----------------------------------------------------------
                # 4. Apply regsReady
                # -----------------------------------------------------------
                if s.pending_regs_ready_processed:
                    idx = s.pending_regs_ready_entry_idx
                    if idx >= 0:
                        s.state_regsReady[idx] = True
                    s.pending_regs_ready_processed = False

                # -----------------------------------------------------------
                # 5. Apply violation (SSIT writes)
                # -----------------------------------------------------------
                if s.pending_violation_processed:
                    for i in range(2):
                        if i < s.pending_violation_ssit_write_count:
                            ssit_idx = s.pending_violation_ssit_indices[i]
                            ssid = s.pending_violation_ssit_ssids[i]
                            s.state_SSIT_valid[ssit_idx] = True
                            s.state_SSIT_ssid[ssit_idx] = ssid
                    s.pending_violation_processed = False

                # -----------------------------------------------------------
                # 6. Apply wakeup enqueue/dequeue
                # -----------------------------------------------------------
                # Apply dequeue (from up_push_wakeup)
                for i in range(s.cfg_MDU_WakeupWidth):
                    if i < s.pending_wakeup_dequeue_count and s.state_wakeup_count > 0:
                        s.state_wakeup_head = s.state_wakeup_head + 1
                        if s.state_wakeup_head >= s.cfg_wakeup_depth:
                            s.state_wakeup_head = 0
                        s.state_wakeup_count = s.state_wakeup_count - 1
                # Apply enqueue (from process blocks)
                for i in range(s.cfg_max_wakeup_enqueue):
                    if i < s.pending_wakeup_enqueue_count and s.state_wakeup_count < s.cfg_wakeup_depth:
                        s.state_wakeup_buffer[s.state_wakeup_tail] = s.pending_wakeup_enqueue[i]
                        s.state_wakeup_tail = s.state_wakeup_tail + 1
                        if s.state_wakeup_tail >= s.cfg_wakeup_depth:
                            s.state_wakeup_tail = 0
                        s.state_wakeup_count = s.state_wakeup_count + 1
                # Clear pending wakeup buffers
                s.pending_wakeup_enqueue_count = 0
                s.pending_wakeup_dequeue_count = 0

        s.up_commit = up_commit

    # ------------------------------------------------------------------
    # line_trace (debug aid — not part of spec)
    # ------------------------------------------------------------------
    def line_trace(s):
        return "MemDepUnitCL"
