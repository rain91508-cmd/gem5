"""LSQParentCL — Top-level LSQ wiring DTLBProbeCL + SQStoreCL + LQCoreCL.

Spec reference: LSQ_Block_Spec.md (top-level)

Instantiates the 3 LSQ sub-blocks and wires them together:
  - DTLBProbeCL: DTLB translation + VIPT speculative L1 probe
  - SQStoreCL: SQ entries + forwarding CAM + store buffer
  - LQCoreCL: LQ entries + violation detector + D-Cache response

External interfaces:
  - execute_load CalleeIfcCL (from ReadOperand)
  - execute_store CalleeIfcCL (from ReadOperand)
  - lsq_execute_resp CallerIfcCL (to WriteBack)
  - commit_stores CalleeIfcCL (from Commit) — ADR 0021 C6: two-stage pipeline
  - violation_signal CallerIfcCL (to IEWControl)

Simplifications (TODO):
  - Skip split/unaligned, SC, barrier, TLBI
  - Single-thread (MaxThreads=1)
"""

import os, sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import (
    CalleeIfcCL, CallerIfcCL, Component, M, U, update_ff, update_once,
)
from .params import O3Params as P
from .dtlb_probe_cl import DTLBProbeCL
from .sq_store_cl import SQStoreCL
from .lq_core_cl import LQCoreCL


class LSQParentCL(Component):
    """LSQ Parent: wires DTLBProbeCL + SQStoreCL + LQCoreCL."""

    def construct(s, cfg_lq_size=P.LQSize, cfg_sq_size=P.SQSize,
                  cfg_max_threads=P.MaxThreads):
        s.cfg_lq_size = cfg_lq_size
        s.cfg_sq_size = cfg_sq_size
        s.cfg_max_threads = cfg_max_threads
        # ADR 0022: bit-field tag encoding [is_sq:1][is_frag1:1][idx:N].
        # N = ceil(log2(max(LQSize, SQSize))) — 5 for size=32.
        s.cfg_tag_n = max(1, (max(cfg_lq_size, cfg_sq_size) - 1).bit_length())
        # Per-thread partition sizes (Spec §2.1)
        if cfg_max_threads > 0:
            s.cfg_lq_per_thread = cfg_lq_size // cfg_max_threads
            s.cfg_sq_per_thread = cfg_sq_size // cfg_max_threads
        else:
            s.cfg_lq_per_thread = cfg_lq_size
            s.cfg_sq_per_thread = cfg_sq_size

        # --- Sub-blocks (real components) ---
        # Not all sub-block CalleeIfcCL ports are exposed at parent level
        # (e.g. dtlb_resp, dcache_resp are wired externally by a future IEW
        # orchestrator).  R30 is suppressed per-instantiation below.
        s.dtlb_probe = DTLBProbeCL(cfg_lq_size, cfg_sq_size, cfg_max_threads)  # cl_check: allow=R30
        s.sq_store = SQStoreCL(cfg_sq_size, cfg_max_threads)  # cl_check: allow=R30
        s.lq_core = LQCoreCL(cfg_lq_size, cfg_max_threads)  # cl_check: allow=R30

        # --- Cross-component //= wiring ---
        # LQ queries SQ for forwarding (LQ CallerIfcCL -> SQ CalleeIfcCL)
        s.lq_core.forward_query //= s.sq_store.forward_query
        # SQ triggers violation scan on LQ (SQ CallerIfcCL -> LQ CalleeIfcCL)
        s.sq_store.violation_check //= s.lq_core.violation_check
        # C1: SQ notifies LQ when a store completes its D-Cache writeback
        # (SQ CallerIfcCL -> LQ CalleeIfcCL).  LQ un-stalls loads waiting
        # on a partial-forwarding store that has now completed (Spec §3.6).
        s.sq_store.store_complete_notify //= s.lq_core.store_complete_notify
        # G4: LL/SC reservation clear on snoop ReExec (Spec §3.7, ADR 0021 C4).
        # LQCoreCL fires ll_sc_clear_reservation on snoop hit of is_lr load;
        # SQStoreCL clears its reservation state via clear_reservation.
        if hasattr(s.sq_store, "clear_reservation"):
            s.lq_core.ll_sc_clear_reservation //= s.sq_store.clear_reservation
        # C3: Sub-blocks re-issue DTLB for stale re-translation (Spec §1.11,
        # ADR 0021 C3).  Both wire to dtlb_probe.translate_req (same target
        # as parent_translate_req for initial translation).  Conditional on
        # sub-block having the port (added in C3 implementation).
        if hasattr(s.lq_core, "translate_req"):
            s.lq_core.translate_req //= s.dtlb_probe.translate_req
        # G7: SQStoreCL C3 re-translation also wires to DTLB probe.
        if hasattr(s.sq_store, "translate_req"):
            s.sq_store.translate_req //= s.dtlb_probe.translate_req

        # --- Parent CallerIfcCL ports //= connected to sub-block CalleeIfcCL ---
        # These let the parent forward requests to sub-blocks without direct
        # method calls (R26 compliant — cl_checker treats //= as connection).
        s.parent_translate_req = CallerIfcCL()
        s.parent_translate_req //= s.dtlb_probe.translate_req

        s.parent_lq_insert = CallerIfcCL()
        s.parent_lq_insert //= s.lq_core.insert

        s.parent_sq_insert = CallerIfcCL()
        s.parent_sq_insert //= s.sq_store.insert

        # ADR 0021 C6: commit_stores is a direct-forward CalleeIfcCL (matching
        # commit_loads pattern) → s.sq_store.commit_stores.  The prior wiring
        # (parent_sq_commit //= s.sq_store.store_writeback) bypassed the canWB
        # gate and TSO serialization (storeInFlight).  Spec §3.5/§3.6.
        # commit_stores is defined below in Layer 1 (direct-forward, no pending).

        # DTLB completion path: translate_result -> set_phys_addr on LQ/SQ
        s.parent_lq_set_phys_addr = CallerIfcCL()
        s.parent_lq_set_phys_addr //= s.lq_core.set_phys_addr

        s.parent_sq_set_phys_addr = CallerIfcCL()
        s.parent_sq_set_phys_addr //= s.sq_store.set_phys_addr

        # --- External CallerIfcCL outputs ---
        # C8: Sub-block-driven outputs are aliased to sub-block ports so
        # external callers connect directly to the source. Parent-driven
        # outputs (mdu_violation, squash_complete, tlbi_sync_comp,
        # violation_signal) remain as parent CallerIfcCLs.
        s.lsq_execute_resp = s.lq_core.lsq_execute_resp  # C8: alias to sub-block
        s.dcache_load_pa_req = s.lq_core.dcache_load_pa_req  # C8: alias to sub-block
        s.dcache_store_pa_req = s.sq_store.dcache_store_pa_req  # C8: alias to sub-block
        # C8: violation_signal is owned by LQCoreCL (the detector). Parent
        # aliases it; LQCoreCL fires directly at lines 282-287 (store-on-load)
        # and 342-347 (load-on-load snoop). Parent no longer re-fires.
        s.violation_signal = s.lq_core.violation_signal
        s.mdu_violation = CallerIfcCL()  # @export  (store_pc, load_pc) — ADR 0017
        s.fu_or_lsq_done_idx = CallerIfcCL(Type=int)  # @export (Spec §1.10)
        s.load_retry = CallerIfcCL()  # @export (Spec §1.4)
        s.load_block = CallerIfcCL()  # @export (Spec §1.4)
        s.cache_unblocked = CallerIfcCL()  # @export (Spec §1.4)
        s.squash_complete = CallerIfcCL(Type=int)  # @export (Spec §1.4, §3.8)
        s.tlbi_sync_comp = CallerIfcCL(Type=int)  # @export (Spec §1.9, ADR 0013)

        # --- Status output signals (Spec §1.4) — per-thread arrays ---
        s.state_drain_done = True  # aggregate: True if all threads drained
        s.state_free_lq_entries = [s.cfg_lq_per_thread] * s.cfg_max_threads
        s.state_free_sq_entries = [s.cfg_sq_per_thread] * s.cfg_max_threads
        s.state_has_stores_to_wb = False  # aggregate: True if any thread has stores

        # --- Squash/drain pending state ---
        s.pending_squash = False
        s.pending_squash_num = 0
        s.pending_squash_tid = 0
        s.state_squash_complete = False
        s.state_draining = False
        s.pending_drain = False
        s.pending_drain_tid = 0

        # --- Pending requests from external callers ---
        s.pending_exec_load = False
        s.pending_exec_load_seqnum = 0
        s.pending_exec_load_vaddr = 0
        s.pending_exec_load_size = 0
        s.pending_exec_load_tid = 0
        s.pending_exec_load_is_lr = False  # G4: LL/SC

        s.pending_exec_store = False
        s.pending_exec_store_seqnum = 0
        s.pending_exec_store_vaddr = 0
        s.pending_exec_store_size = 0
        s.pending_exec_store_data = 0
        s.pending_exec_store_tid = 0

        # C3: pending TLBI invalidation (Spec §1.9, ADR 0013/0021).  Buffered
        # by tlbi_inv CalleeIfcCL; up_process forwards to both sub-blocks.
        s.pending_tlbi_inv = False
        s.pending_tlbi_inv_tid = 0
        s.pending_tlbi_inv_addr = 0
        # G7: Per-tid TLBI sync tracking (Spec §1.9).  Set when tlbi_inv(tid)
        # arrives; cleared when both sub-blocks report has_stale(tid)==False.
        s.pending_tlbi_sync = [False] * s.cfg_max_threads

        # Processed flags
        s.pending_exec_load_processed = False
        s.pending_exec_store_processed = False

        # LQ/SQ allocation (per-thread local index within partition, Spec §2.1)
        # Global tag for DTLB = tid * cfg_lq_per_thread + state_lq_alloc[tid]
        s.state_lq_alloc = [0] * s.cfg_max_threads
        s.state_sq_alloc = [0] * s.cfg_max_threads
        s.pending_lq_alloc_next = 0
        s.pending_sq_alloc_next = 0

        # translate_result from DTLBProbe (sets phys_addr on LQ/SQ entries)
        s.pending_translate_result = False
        s.pending_translate_result_tag = 0
        s.pending_translate_result_paddr = 0
        s.pending_translate_result_fault = 0
        s.pending_translate_result_processed = False

        # --- Layer 1: execute_load CalleeIfcCL ---
        def _exec_load_method():
            def method(seqnum, vaddr, size, tid, is_lr=False):
                s.pending_exec_load = True
                s.pending_exec_load_seqnum = seqnum
                s.pending_exec_load_vaddr = vaddr
                s.pending_exec_load_size = size
                s.pending_exec_load_tid = tid
                s.pending_exec_load_is_lr = is_lr  # G4: LL/SC
                s.pending_exec_load_processed = False
            return method
        s.execute_load = CalleeIfcCL(method=_exec_load_method(), rdy=lambda: True)

        # --- Layer 1: execute_store CalleeIfcCL ---
        def _exec_store_method():
            def method(seqnum, vaddr, size, data, tid):
                s.pending_exec_store = True
                s.pending_exec_store_seqnum = seqnum
                s.pending_exec_store_vaddr = vaddr
                s.pending_exec_store_size = size
                s.pending_exec_store_data = data
                s.pending_exec_store_tid = tid
                s.pending_exec_store_processed = False
            return method
        s.execute_store = CalleeIfcCL(method=_exec_store_method(), rdy=lambda: True)

        # --- Layer 1: commit_stores CalleeIfcCL (Spec §1.6, §3.6, ADR 0021 C6) ---
        # Direct-forward to SQStoreCL.commit_stores (matching commit_loads
        # pattern).  commit_stores is the entry point for the two-stage
        # commit-writeback pipeline:
        #   Stage 1 (commit_stores): sets canWB=True for entries with
        #     seqnum <= youngest_seqnum (Spec §3.6).
        #   Stage 2 (up_once_writeback_stores): autonomously sends canWB
        #     stores to D-Cache in strict SQ program order, serialized by
        #     storeInFlight under TSO (Spec §3.10).
        # The prior wiring (parent_sq_commit //= sq_store.store_writeback)
        # bypassed the canWB gate and TSO serialization — fixed by ADR 0021 C6.
        def _commit_stores_method():
            def method(tid=0, youngest_seqnum=0):
                s.sq_store.commit_stores(tid=tid, youngest_seqnum=youngest_seqnum)
            return method
        s.commit_stores = CalleeIfcCL(method=_commit_stores_method(), rdy=lambda: True)

        # --- Layer 1: commit_loads CalleeIfcCL (Spec §1.3, C2) ---
        # Direct-forward to LQCoreCL.commit_loads (pop LQ head entries at commit).
        def _commit_loads_method():
            def method(tid=0, youngest_seqnum=0):
                s.lq_core.commit_loads(tid=tid, youngest_seqnum=youngest_seqnum)
            return method
        s.commit_loads = CalleeIfcCL(method=_commit_loads_method(), rdy=lambda: True)

        # --- Layer 1: ic_squash CalleeIfcCL (Spec §1.3, §3.8) ---
        def _ic_squash_method():
            def method(squashed_num, tid=0):
                s.pending_squash = True
                s.pending_squash_num = squashed_num
                s.pending_squash_tid = tid
            return method
        s.ic_squash = CalleeIfcCL(method=_ic_squash_method(), rdy=lambda: True)

        # --- Layer 1: ic_drain CalleeIfcCL (Spec §1.3) ---
        def _ic_drain_method():
            def method(tid=0):
                s.pending_drain = True
                s.pending_drain_tid = tid
            return method
        s.ic_drain = CalleeIfcCL(method=_ic_drain_method(), rdy=lambda: True)

        # --- Layer 1: tlbi_inv CalleeIfcCL (Spec §1.9, ADR 0013) ---
        def _tlbi_inv_method():
            def method(tid=0, addr=0):
                s.pending_tlbi_inv = True
                s.pending_tlbi_inv_tid = tid
                s.pending_tlbi_inv_addr = addr
            return method
        s.tlbi_inv = CalleeIfcCL(method=_tlbi_inv_method(), rdy=lambda: True)

        # --- Layer 1: translate_result CalleeIfcCL (from DTLBProbe) ---
        # DTLB completion: set phys_addr on the LQ/SQ entry identified by tag.
        def _translate_result_method():
            def method(tag, paddr, fault, l1_hit, l1_data):
                s.pending_translate_result = True
                s.pending_translate_result_tag = tag
                s.pending_translate_result_paddr = paddr
                s.pending_translate_result_fault = fault
                s.pending_translate_result_processed = False
            return method
        s.translate_result = CalleeIfcCL(
            method=_translate_result_method(), rdy=lambda: True,
        )
        s.dtlb_probe.translate_result //= s.translate_result

        # --- Layer 1: dcache_resp CalleeIfcCL (ADR 0022, ADR 0023 G6) ---
        # D-Cache response routing: decodes the bit-field tag
        # [is_sq:1][is_frag1:1][idx:N] (ADR 0022) and forwards to the
        # appropriate sub-block.
        #   - is_sq=0 (LQ): forward (tag, data, fault) to lq_core.dcache_resp
        #     so LQCoreCL can complete the load (data fill + violation scan).
        #   - is_sq=1 (SQ): call sq_store.store_complete(tid, sq_idx, is_frag1)
        #     — tid is read from sq_store.state_sq[idx]["tid"] so multi-threaded
        #     routing works.  data/fault are ignored for stores (ADR 0023).
        #     The store_complete handler sets completed=True and the pending
        #     flags for batch-pop + storeInFlight clear + store_complete_notify.
        # Direct-forward pattern (no pending state): each sub-block's
        # CalleeIfcCL method buffers to its own pending_*; this router just
        # decodes the tag and dispatches.
        def _dcache_resp_method():
            def method(tag, data, fault):
                N = s.cfg_tag_n
                idx_mask = (1 << N) - 1
                actual_idx = tag & idx_mask
                is_frag1 = (tag >> N) & 1
                is_sq = (tag >> (N + 1)) & 1
                if is_sq:
                    # SQ store response — route to store_complete (ADR 0023).
                    # tid is read from the SQ entry itself (multi-thread safe).
                    if actual_idx < s.cfg_sq_size:
                        entry = s.sq_store.state_sq[actual_idx]
                        if entry["valid"]:
                            s.sq_store.store_complete(
                                entry["tid"], actual_idx, is_frag1
                            )
                else:
                    # LQ load response — forward to lq_core.dcache_resp
                    # unchanged (tag, data, fault).  LQCoreCL decodes the
                    # tag itself for split-load fragment merging.
                    s.lq_core.dcache_resp(tag, data, fault)
            return method
        s.dcache_resp = CalleeIfcCL(
            method=_dcache_resp_method(), rdy=lambda: True,
        )

        # --- Layer 2-4: @update_once — forward to sub-blocks ---
        @update_once
        def up_process():
            # Process execute_load: insert into LQ + request DTLB translation
            # Per-thread partition (Spec §2.1). Split/unaligned per ADR 0005.
            if s.pending_exec_load and not s.pending_exec_load_processed:
                tid = s.pending_exec_load_tid
                vaddr = s.pending_exec_load_vaddr
                size = s.pending_exec_load_size
                tag = tid * s.cfg_lq_per_thread + s.state_lq_alloc[tid]
                idx = tag  # LQ index within global LQ array

                # ADR 0005: split detection — page boundary is 4KB (0x1000)
                page_offset = vaddr & 0xFFF
                is_split = (page_offset + size) > 0x1000

                # Insert into LQ: insert(seqnum, size, sq_head, tid=tid, vaddr=vaddr)
                # G1: pass vaddr so TLBI re-translation can re-issue DTLB (ADR 0021 C3)
                s.parent_lq_insert(
                    s.pending_exec_load_seqnum,
                    size,
                    tid * s.cfg_lq_per_thread + s.state_sq_alloc[tid],
                    tid=tid,
                    vaddr=vaddr,
                    is_lr=s.pending_exec_load_is_lr,  # G4: LL/SC
                )

                # Set split state on the LQ entry (directly, since LQCoreCL's
                # insert handler does not touch the "split" field).
                if is_split:
                    frag0_size = 0x1000 - page_offset
                    frag1_size = size - frag0_size
                    frag1_vaddr = (vaddr & ~0xFFF) + 0x1000
                    s.lq_core.state_lq[idx]["split"] = {
                        "frag0_valid": False,
                        "frag1_valid": False,
                        "frag0_fault": 0,
                        "frag1_fault": 0,
                        "frag0_paddr": 0,
                        "frag1_paddr": 0,
                        "frag0_size": frag0_size,
                        "frag1_size": frag1_size,
                        "frag0_vaddr": vaddr,
                        "frag1_vaddr": frag1_vaddr,
                    }
                    # Issue two DTLB translate_reqs (ADR 0005, ADR 0022):
                    # frag0 uses tag=idx (is_sq=0, is_frag1=0);
                    # frag1 uses tag=(1<<N)|idx (is_sq=0, is_frag1=1).
                    s.parent_translate_req(tag, vaddr, tid, True)
                    frag1_tag = (1 << s.cfg_tag_n) | tag
                    s.parent_translate_req(frag1_tag, frag1_vaddr, tid, True)
                else:
                    # Non-split: clear split field (entry may be reused)
                    s.lq_core.state_lq[idx]["split"] = None
                    # Single DTLB translate_req
                    s.parent_translate_req(tag, vaddr, tid, True)
                s.pending_lq_alloc_next = (s.state_lq_alloc[tid] + 1) % s.cfg_lq_per_thread
                s.pending_exec_load_processed = True

            # Process execute_store: insert into SQ + request DTLB translation
            # Per-thread partition (Spec §2.1). Split/unaligned per ADR 0005.
            if s.pending_exec_store and not s.pending_exec_store_processed:
                tid = s.pending_exec_store_tid
                vaddr = s.pending_exec_store_vaddr
                size = s.pending_exec_store_size
                tag = tid * s.cfg_sq_per_thread + s.state_sq_alloc[tid]
                idx = tag  # SQ index within global SQ array

                # ADR 0005: split detection — page boundary is 4KB (0x1000)
                page_offset = vaddr & 0xFFF
                is_split = (page_offset + size) > 0x1000

                # Insert into SQ: insert(seqnum, size, sq_head, tid=tid, vaddr=vaddr)
                # G1: pass vaddr so TLBI re-translation can re-issue DTLB (ADR 0021 C3)
                s.parent_sq_insert(
                    s.pending_exec_store_seqnum,
                    size,
                    tid * s.cfg_sq_per_thread + s.state_sq_alloc[tid],
                    tid=tid,
                    vaddr=vaddr,
                )

                # Set split state on the SQ entry (SQStoreCL insert handler
                # does not touch the "split" field).
                if is_split:
                    frag0_size = 0x1000 - page_offset
                    frag1_size = size - frag0_size
                    frag1_vaddr = (vaddr & ~0xFFF) + 0x1000
                    s.sq_store.state_sq[idx]["split"] = {
                        "frag0_valid": False,
                        "frag1_valid": False,
                        "frag0_fault": 0,
                        "frag1_fault": 0,
                        "frag0_paddr": 0,
                        "frag1_paddr": 0,
                        "frag0_size": frag0_size,
                        "frag1_size": frag1_size,
                        "frag0_vaddr": vaddr,
                        "frag1_vaddr": frag1_vaddr,
                        # ADR 0023 (G6): per-fragment completion tracking.
                        # Set to True by store_complete handler when each
                        # fragment's D-Cache ack arrives; completed=True
                        # only when both are True.
                        "frag0_done": False,
                        "frag1_done": False,
                    }
                    # Issue two DTLB translate_reqs (ADR 0005, ADR 0022):
                    # frag0 uses tag=(1<<(N+1))|idx (is_sq=1, is_frag1=0);
                    # frag1 uses tag=(1<<(N+1))|(1<<N)|idx (is_sq=1, is_frag1=1).
                    sq_tag = (1 << (s.cfg_tag_n + 1)) | tag
                    s.parent_translate_req(sq_tag, vaddr, tid, False)
                    frag1_tag = sq_tag | (1 << s.cfg_tag_n)
                    s.parent_translate_req(frag1_tag, frag1_vaddr, tid, False)
                else:
                    # Non-split: clear split field (entry may be reused)
                    s.sq_store.state_sq[idx]["split"] = None
                    # Single DTLB translate_req (ADR 0022: is_sq=1, is_frag1=0)
                    sq_tag = (1 << (s.cfg_tag_n + 1)) | tag
                    s.parent_translate_req(sq_tag, vaddr, tid, False)
                s.pending_sq_alloc_next = (s.state_sq_alloc[tid] + 1) % s.cfg_sq_per_thread
                s.pending_exec_store_processed = True

            # ADR 0021 C6: store commit is handled by the commit_stores
            # CalleeIfcCL (direct-forward to sq_store.commit_stores) — no
            # pending state, no up_process handling needed.  The two-stage
            # pipeline (canWB → up_once_writeback_stores) runs autonomously
            # in SQStoreCL.

            # Process translate_result: set phys_addr on LQ and/or SQ entry
            # ADR 0005: handle split fragment translations separately.
            # ADR 0022: bit-field tag decode [is_sq:1][is_frag1:1][idx:N].
            if s.pending_translate_result and not s.pending_translate_result_processed:
                tag = s.pending_translate_result_tag
                paddr = s.pending_translate_result_paddr
                fault = s.pending_translate_result_fault
                N = s.cfg_tag_n
                idx_mask = (1 << N) - 1
                actual_idx = tag & idx_mask
                is_frag1 = (tag >> N) & 1
                is_sq = (tag >> (N + 1)) & 1

                if is_sq:
                    # SQ entry (is_sq=1)
                    sq_entry = s.sq_store.state_sq[actual_idx]
                    if is_frag1:
                        # SQ frag1 translation for a split store.
                        if sq_entry["valid"] and sq_entry["split"] is not None:
                            sq_entry["split"]["frag1_valid"] = True
                            sq_entry["split"]["frag1_paddr"] = paddr
                            sq_entry["split"]["frag1_fault"] = fault
                            if sq_entry["split"]["frag0_valid"]:
                                # C5: Both fragments translated — check fault
                                f0_fault = sq_entry["split"]["frag0_fault"]
                                f1_fault = sq_entry["split"]["frag1_fault"]
                                if f0_fault != 0 or f1_fault != 0:
                                    sq_entry["completed"] = True
                                    sq_entry["committed"] = True
                                    sq_entry["fsm"] = "complete"
                                else:
                                    sq_entry["eff_addr_valid"] = True
                                    sq_entry["phys_addr"] = sq_entry["split"]["frag0_paddr"]
                                    if sq_entry["fsm"] == "idle":
                                        sq_entry["fsm"] = "translated"
                    else:
                        # SQ frag0 or non-split translation.
                        if sq_entry["valid"] and sq_entry["split"] is not None:
                            # Split store frag0
                            sq_entry["split"]["frag0_valid"] = True
                            sq_entry["split"]["frag0_paddr"] = paddr
                            sq_entry["split"]["frag0_fault"] = fault
                            if sq_entry["split"]["frag1_valid"]:
                                # C5: Both fragments translated — check fault
                                f0_fault = sq_entry["split"]["frag0_fault"]
                                f1_fault = sq_entry["split"]["frag1_fault"]
                                if f0_fault != 0 or f1_fault != 0:
                                    sq_entry["completed"] = True
                                    sq_entry["committed"] = True
                                    sq_entry["fsm"] = "complete"
                                else:
                                    sq_entry["eff_addr_valid"] = True
                                    sq_entry["phys_addr"] = paddr  # frag0_paddr
                                    if sq_entry["fsm"] == "idle":
                                        sq_entry["fsm"] = "translated"
                        else:
                            # Non-split SQ entry
                            if fault != 0:
                                # C5: Translation fault — complete the store,
                                # skip D-Cache writeback. Set committed so
                                # the writeback engine skips this entry.
                                sq_entry["completed"] = True
                                sq_entry["committed"] = True
                                sq_entry["fsm"] = "complete"
                            else:
                                s.parent_sq_set_phys_addr(actual_idx, paddr)
                else:
                    # LQ entry (is_sq=0)
                    entry = s.lq_core.state_lq[actual_idx]
                    if is_frag1:
                        # LQ frag1 translation for a split load.
                        if entry["valid"] and entry["split"] is not None:
                            entry["split"]["frag1_valid"] = True
                            entry["split"]["frag1_paddr"] = paddr
                            entry["split"]["frag1_fault"] = fault
                            if entry["split"]["frag0_valid"]:
                                # C5: Both fragments translated — check fault
                                f0_fault = entry["split"]["frag0_fault"]
                                f1_fault = entry["split"]["frag1_fault"]
                                if f0_fault != 0 or f1_fault != 0:
                                    fault_val = f0_fault if f0_fault != 0 else f1_fault
                                    entry["completed"] = True
                                    entry["fsm"] = "complete"
                                    s.lq_core.lsq_execute_resp(entry["seqnum"], 0, fault_val)
                                else:
                                    entry["eff_addr_valid"] = True
                                    entry["phys_addr"] = entry["split"]["frag0_paddr"]
                                    if entry["fsm"] == "idle":
                                        entry["fsm"] = "translated"
                    else:
                        # LQ frag0 or non-split translation.
                        if entry["valid"] and entry["split"] is not None:
                            # Split frag0: update split state, don't call set_phys_addr
                            entry["split"]["frag0_valid"] = True
                            entry["split"]["frag0_paddr"] = paddr
                            entry["split"]["frag0_fault"] = fault
                            if entry["split"]["frag1_valid"]:
                                # C5: Both fragments translated — check fault
                                f0_fault = entry["split"]["frag0_fault"]
                                f1_fault = entry["split"]["frag1_fault"]
                                if f0_fault != 0 or f1_fault != 0:
                                    fault_val = f0_fault if f0_fault != 0 else f1_fault
                                    entry["completed"] = True
                                    entry["fsm"] = "complete"
                                    s.lq_core.lsq_execute_resp(entry["seqnum"], 0, fault_val)
                                else:
                                    entry["eff_addr_valid"] = True
                                    entry["phys_addr"] = paddr  # frag0_paddr
                                    if entry["fsm"] == "idle":
                                        entry["fsm"] = "translated"
                        else:
                            # Non-split LQ entry
                            if fault != 0 and entry["valid"]:
                                # C5: Translation fault — complete the load
                                # with fault, skip D-Cache access.
                                entry["completed"] = True
                                entry["fsm"] = "complete"
                                s.lq_core.lsq_execute_resp(entry["seqnum"], 0, fault)
                            else:
                                s.parent_lq_set_phys_addr(actual_idx, paddr)
                s.pending_translate_result_processed = True

            # Fire squash_complete pulse (Spec §3.8)
            if s.state_squash_complete:
                s.squash_complete(s.pending_squash_tid)

            # ADR 0017: Direct LSQ→MemDepUnit StoreSet training path.
            # When LQCoreCL detects a violation, forward (store_pc, load_pc)
            # directly to MemDepUnit — bypasses IEW Control/IQ routing latency.
            # C8: violation_signal is now owned by LQCoreCL (aliased to parent);
            # LQCoreCL fires it directly, so parent only fires mdu_violation.
            if s.lq_core.pending_violation_detected:
                store_pc = s.lq_core.pending_violation_commit_store_pc
                load_pc = s.lq_core.pending_violation_commit_load_pc
                s.mdu_violation(store_pc, load_pc)

            # C3: Forward TLBI invalidation to both sub-blocks (Spec §1.9,
            # §1.10, ADR 0021 C3).  Each sub-block owns its stale flag and
            # scan logic.  Full flush only (addr ignored).
            # G7: Now that SQStoreCL C3 is implemented, forward to both.
            if s.pending_tlbi_inv:
                tlbi_tid = s.pending_tlbi_inv_tid
                s.lq_core.tlbi_inv(tid=tlbi_tid)
                if hasattr(s.sq_store, "tlbi_inv"):
                    s.sq_store.tlbi_inv(tid=tlbi_tid)
                s.pending_tlbi_inv = False
                # G7: Track per-tid sync state for tlbi_sync_comp
                s.pending_tlbi_sync[tlbi_tid] = True

            # G7: Assert tlbi_sync_comp(tid) when both sub-blocks report
            # has_stale(tid)==False (Spec §1.9, ADR 0021 C3).
            for sync_tid in range(s.cfg_max_threads):
                if s.pending_tlbi_sync[sync_tid]:
                    lq_stale = s.lq_core.has_stale(sync_tid)
                    sq_stale = s.sq_store.has_stale(sync_tid) if hasattr(s.sq_store, "has_stale") else False
                    if not lq_stale and not sq_stale:
                        s.tlbi_sync_comp(sync_tid)
                        s.pending_tlbi_sync[sync_tid] = False

        s.up_process = up_process

        # --- Constraints: CalleeIfcCL methods run before @update_once ---
        # Note: commit_stores is direct-forward (no pending state, no
        # interaction with up_process) — no constraint needed, matching
        # the commit_loads pattern.
        s.add_constraints(
            M(s.execute_load)       < U(up_process),
            M(s.execute_store)      < U(up_process),
            M(s.translate_result)   < U(up_process),
            M(s.ic_squash)          < U(up_process),
            M(s.ic_drain)           < U(up_process),
            M(s.tlbi_inv)           < U(up_process),
            # ADR 0017: LQCoreCL's violation detection must run before
            # LSQParent reads pending_violation_detected.
            U(s.lq_core.up_process) < U(up_process),
        )

        # --- Layer 5: @update_ff ---
        @update_ff
        def up_clear():
            if s.reset:
                s.pending_exec_load = False
                s.pending_exec_load_seqnum = 0
                s.pending_exec_load_vaddr = 0
                s.pending_exec_load_size = 0
                s.pending_exec_load_tid = 0
                s.pending_exec_store = False
                s.pending_exec_store_seqnum = 0
                s.pending_exec_store_vaddr = 0
                s.pending_exec_store_size = 0
                s.pending_exec_store_data = 0
                s.pending_exec_store_tid = 0
                # C3: reset TLBI pending state
                s.pending_tlbi_inv = False
                s.pending_tlbi_inv_tid = 0
                s.pending_tlbi_inv_addr = 0
                s.pending_tlbi_sync = [False] * s.cfg_max_threads  # G7
                s.pending_exec_load_is_lr = False  # G4
                s.pending_exec_load_processed = False
                s.pending_exec_store_processed = False
                s.state_lq_alloc = [0] * s.cfg_max_threads
                s.state_sq_alloc = [0] * s.cfg_max_threads
                s.pending_lq_alloc_next = 0
                s.pending_sq_alloc_next = 0
                s.pending_translate_result = False
                s.pending_translate_result_tag = 0
                s.pending_translate_result_paddr = 0
                s.pending_translate_result_fault = 0
                s.pending_translate_result_processed = False
                s.pending_squash = False
                s.pending_squash_num = 0
                s.pending_squash_tid = 0
                s.state_squash_complete = False
                s.state_draining = False
                s.pending_drain = False
                s.pending_drain_tid = 0
                s.state_drain_done = True
                s.state_free_lq_entries = [s.cfg_lq_per_thread] * s.cfg_max_threads
                s.state_free_sq_entries = [s.cfg_sq_per_thread] * s.cfg_max_threads
                s.state_has_stores_to_wb = False
            else:
                if s.pending_exec_load_processed:
                    tid = s.pending_exec_load_tid
                    s.state_lq_alloc[tid] = s.pending_lq_alloc_next
                    s.pending_exec_load = False
                    s.pending_exec_load_processed = False
                if s.pending_exec_store_processed:
                    tid = s.pending_exec_store_tid
                    s.state_sq_alloc[tid] = s.pending_sq_alloc_next
                    s.pending_exec_store = False
                    s.pending_exec_store_processed = False
                if s.pending_translate_result_processed:
                    s.pending_translate_result = False
                    s.pending_translate_result_processed = False
                # Squash walk (Spec §3.8) — per-thread partition walk
                # Only invalidate entries in the squashed thread's partition
                if s.pending_squash:
                    squashed_num = s.pending_squash_num
                    stid = s.pending_squash_tid
                    # LQ partition walk
                    lq_base = stid * s.cfg_lq_per_thread
                    for offset in range(s.cfg_lq_size // s.cfg_max_threads):
                        local_idx = (s.lq_core.state_lq_tail[stid] - 1 - offset) % s.cfg_lq_per_thread
                        idx = lq_base + local_idx
                        lq_entry = s.lq_core.state_lq[idx]
                        if lq_entry["valid"] and lq_entry["seqnum"] > squashed_num:
                            lq_entry["valid"] = False
                        if local_idx == s.lq_core.state_lq_head[stid]:
                            break
                    # SQ partition walk
                    sq_base = stid * s.cfg_sq_per_thread
                    for offset in range(s.cfg_sq_size // s.cfg_max_threads):
                        local_idx = (s.sq_store.state_store_tail[stid] - 1 - offset) % s.cfg_sq_per_thread
                        idx = sq_base + local_idx
                        sq_entry = s.sq_store.state_sq[idx]
                        if sq_entry["valid"] and sq_entry["seqnum"] > squashed_num and not sq_entry["canWB"]:
                            sq_entry["valid"] = False
                        if local_idx == s.sq_store.state_store_head[stid]:
                            break
                    s.state_squash_complete = True
                    s.pending_squash = False
                else:
                    # Clear pulse after one cycle
                    if s.state_squash_complete:
                        s.state_squash_complete = False
                # Drain handling (Spec §1.3)
                if s.pending_drain:
                    s.state_draining = True
                    s.pending_drain = False
                # Status signal computation (Spec §1.4) — per-thread arrays
                # Aggregate drain_done: True if all threads drained
                all_drained = True
                for tid_idx in range(s.cfg_max_threads):
                    lq_count = s.lq_core.state_lq_count[tid_idx]
                    sq_count = s.sq_store.state_store_count[tid_idx]
                    s.state_free_lq_entries[tid_idx] = s.cfg_lq_per_thread - lq_count
                    s.state_free_sq_entries[tid_idx] = s.cfg_sq_per_thread - sq_count
                    if lq_count > 0 or sq_count > 0:
                        all_drained = False
                s.state_drain_done = all_drained
                # Aggregate has_stores_to_wb: True if any thread has stores
                any_stores = False
                for tid_idx in range(s.cfg_max_threads):
                    if s.sq_store.state_store_count[tid_idx] > 0:
                        any_stores = True
                        break
                s.state_has_stores_to_wb = any_stores

        s.up_clear = up_clear

    def line_trace(s):
        return "LSQParentCL"
