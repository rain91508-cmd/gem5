"""FTQRTL — Fetch Target Queue (RTL level).

RTL conversion from FTQCL. Key design decisions (see grilling session):

  G1:  Parallel comparator tree for per-tid filtering (O(N) comparators,
       1 cycle). Does not scale for large FTQ — confirm with user if
       FTQEntries > 16.
  G2:  Compaction ELIMINATED. Invalid entries are marked invalid and
       skipped by the parallel comparator tree. No defragmentation.
  G3:  Per-tid output ports for status signals.  NOTE: CL model uses
       @update_once methods called externally — this violates PyMTL3 CL
       modeling rules (should use CalleeIfcCL). Flagged.
  G4:  Combinational chaining — all 4 phases of _process_update_ff
       merged into a single @update block with dependency-ordered
       combinational logic.
  G5:  Callback eliminated — for_all_backward inlined per-caller
       (e.g., squash_bpu_histories).
  G6:  Separate combinational response + deferred commit for pop_head.
       Higher-priority operations (squash) override pending pops.
  G7:  reset_state() converted to buffered operation (pending_reset).
       NOTE: CL model violates the rule that all sequential state updates
       must be in a single @update_ff method. Flagged.
  G8:  Valid bits stored in a separate array (not in entry BitStruct),
       since entries go to register file and valid is checked every
       cycle for filtering.  __slots__ treated equivalently to
       @dataclass for BitStruct conversion.
  G9:  SRAM read bubble (_sram_read_pending) preserved for SRAM
       scalability, even though register file reads are combinational.
  G10: Seqnum bypass kept per spec Section 9.2.  seqnum=0 after
       SRAM bubble re-read is intended behavior.
  G11: Parameterized for MaxThreads from the start (per-tid output
       ports).
  G12: CallerIfcCL(Type=None) → trace call sites to determine actual
       type.  If truly no data → handshake-only (val/rdy, no msg).
  G13: Logic duplicated for FTQEntries=8.  If a complex method has
       many call sites, confirm with user before duplicating.

Spec reference: FTQ Block Spec Sections 2-3, 9.
"""

import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from o3.params import O3Params as P
from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import (
    RecvIfcRTL,
    SendIfcRTL,
)

# ---------------------------------------------------------------------------
# BitStruct definitions
# ---------------------------------------------------------------------------


@bitstruct
class FTQEntryBS:
    """FTQ entry stored in register file (no valid bit — that's separate).

    Field widths from params.py:
      tid:           ThreadIdWidth  = 4
      start_pc:     PCStateWidth   = 64
      end_pc:       PCStateWidth   = 64
      pred_target:  AddrWidth      = 64
      is_branch:    1
      branch_taken: 1
      bpred_hist:   HistPtrWidth   = 8
      bpu_history_valid: 1
    Note: ft_seqnum is NOT stored here (bypass per spec Section 9.2).
    """

    tid: mk_bits(P.ThreadIdWidth)
    start_pc: mk_bits(P.PCStateWidth)
    end_pc: mk_bits(P.PCStateWidth)
    pred_target: mk_bits(P.AddrWidth)
    is_branch: Bits1
    branch_taken: Bits1
    bpred_hist: mk_bits(P.HistPtrWidth)
    bpu_history_valid: Bits1


@bitstruct
class FTQHeadEntryBS:
    """FTQ head entry for Fetch consumption (includes bypassed seqnum).

    Field widths:
      ft_seqnum:     FTSeqNumWidth  = 16
      start_pc:      PCStateWidth   = 64
      end_pc:        PCStateWidth   = 64
      pred_target:   AddrWidth      = 64
      is_branch:     1
      branch_taken:  1
      bpred_hist:    HistPtrWidth   = 8
      bpu_history_valid: 1
    """

    ft_seqnum: mk_bits(P.FTSeqNumWidth)
    start_pc: mk_bits(P.PCStateWidth)
    end_pc: mk_bits(P.PCStateWidth)
    pred_target: mk_bits(P.AddrWidth)
    is_branch: Bits1
    branch_taken: Bits1
    bpred_hist: mk_bits(P.HistPtrWidth)
    bpu_history_valid: Bits1


@bitstruct
class FTQInsertReqBS:
    """FTQ insert request from BAC.

    Field widths:
      ftq_seqnum:    FTSeqNumWidth  = 16
      ftq_tid:       ThreadIdWidth  = 4
      ftq_start_pc:  PCStateWidth   = 64
      ftq_end_pc:    PCStateWidth   = 64
      ftq_pred_target: AddrWidth    = 64
      ftq_is_branch: 1
      ftq_branch_taken: 1
      ftq_bpred_hist: HistPtrWidth  = 8
    """

    ftq_seqnum: mk_bits(P.FTSeqNumWidth)
    ftq_tid: mk_bits(P.ThreadIdWidth)
    ftq_start_pc: mk_bits(P.PCStateWidth)
    ftq_end_pc: mk_bits(P.PCStateWidth)
    ftq_pred_target: mk_bits(P.AddrWidth)
    ftq_is_branch: Bits1
    ftq_branch_taken: Bits1
    ftq_bpred_hist: mk_bits(P.HistPtrWidth)


@bitstruct
class PopHeadReqBS:
    """Pop head request from Fetch."""

    tid: mk_bits(P.ThreadIdWidth)


@bitstruct
class PopHeadRespBS:
    """Pop head response from FTQ.

    fail_reason: 0 = bpu_history_valid still set (Case 1)
                 1 = FTQ in Locked state (Case 2)
    """

    valid: Bits1
    success: Bits1
    fail_reason: mk_bits(2)


@bitstruct
class ReadHeadRespBS:
    """Read head response from FTQ."""

    head_valid: Bits1
    head_entry: FTQHeadEntryBS
    head_ready: Bits1
    entry_count: mk_bits(max(1, (P.FTQEntries - 1).bit_length() + 1))


# ---------------------------------------------------------------------------
# FTQRTL — Fetch Target Queue Component
# ---------------------------------------------------------------------------


class FTQRTL(Component):
    """Fetch Target Queue — RTL model.

    Single shared circular buffer with per-tid filtering via parallel
    comparator tree.  No compaction (invalid entries are skipped).

    Spec reference: Sections 2-3, 9.
    """

    # FTQ status enum per thread (Section 5.3)
    STATUS_INVALID = Bits2(0)
    STATUS_VALID = Bits2(1)
    STATUS_LOCKED = Bits2(2)

    def construct(s, ftq_entries=P.FTQEntries, max_threads=2**P.ThreadIdWidth):
        s._ftq_entries = ftq_entries
        s._max_threads = max_threads

        # --- Derived widths ---
        entry_addr_bits = max(1, (ftq_entries - 1).bit_length())
        count_bits = max(1, (ftq_entries).bit_length())
        tid_bits = P.ThreadIdWidth

        # ==================================================================
        # External interfaces
        # ==================================================================

        # BAC → FTQ insert (CalleeIfcCL → RecvIfcRTL)
        s.bac_to_ftq = RecvIfcRTL(FTQInsertReqBS)

        # FTQ → Fetch head data (CallerIfcCL(Type=None) → SendIfcRTL)
        # Traced from CL: sends FtqToFetchReq → use ReadHeadRespBS
        s.ftq_to_fetch = SendIfcRTL(ReadHeadRespBS)

        # FTQ full notification (CallerIfcCL(Type=None) → handshake only)
        s.ftq_full_val = OutPort(Bits1)
        s.ftq_full_rdy = InPort(Bits1)

        # Pop head request (CalleeIfcCL → RecvIfcRTL)
        s.pop_head_req = RecvIfcRTL(PopHeadReqBS)
        s.pop_head_resp = OutPort(PopHeadRespBS)

        # Read head request (CalleeIfcCL → RecvIfcRTL)
        s.read_head_req = RecvIfcRTL(mk_bits(tid_bits))
        s.read_head_resp = OutPort(ReadHeadRespBS)

        # Control signals (buffered, processed in @update_ff)
        s.squash_tid = InPort(mk_bits(tid_bits))
        s.squash_val = InPort(Bits1)
        s.lock_tid = InPort(mk_bits(tid_bits))
        s.lock_val = InPort(Bits1)
        s.invalidate_tid = InPort(mk_bits(tid_bits))
        s.invalidate_val = InPort(Bits1)
        s.reset_tid = InPort(mk_bits(tid_bits))
        s.reset_val = InPort(Bits1)

        # --- Per-tid status output ports ---
        s.status = [OutPort(Bits2) for _ in range(max_threads)]
        s.is_full = [OutPort(Bits1) for _ in range(max_threads)]
        s.is_ready = [OutPort(Bits1) for _ in range(max_threads)]
        s.is_locked = [OutPort(Bits1) for _ in range(max_threads)]
        s.is_head_ready = [OutPort(Bits1) for _ in range(max_threads)]
        s.is_empty = [OutPort(Bits1) for _ in range(max_threads)]
        s.size_out = [OutPort(mk_bits(count_bits)) for _ in range(max_threads)]
        s.num_free = OutPort(mk_bits(count_bits))
        s.get_count = OutPort(mk_bits(count_bits))

        # ==================================================================
        # Internal state (sequential — written in @update_ff)
        # ==================================================================

        # Circular buffer: register file + separate valid bits
        s.entries = [Wire(FTQEntryBS) for _ in range(ftq_entries)]
        s.valid = [Wire(Bits1) for _ in range(ftq_entries)]

        # Head/tail/count pointers
        s.head = Wire(mk_bits(entry_addr_bits))
        s.tail = Wire(mk_bits(entry_addr_bits))
        s.count = Wire(mk_bits(count_bits))

        # Per-tid FTQ status register
        s.ftq_status = [Wire(Bits2) for _ in range(max_threads)]

        # Per-tid head register (includes bypassed seqnum)
        s.head_reg = [Wire(FTQHeadEntryBS) for _ in range(max_threads)]
        s.head_valid = [Wire(Bits1) for _ in range(max_threads)]
        s.head_seqnum = [
            Wire(mk_bits(P.FTSeqNumWidth)) for _ in range(max_threads)
        ]

        # Per-tid SRAM read bubble flag (preserved for SRAM scalability)
        s.sram_read_pending = [Wire(Bits1) for _ in range(max_threads)]

        # Pending operation registers (buffered from inputs)
        s.pending_insert_val = Wire(Bits1)
        s.pending_insert_data = Wire(FTQInsertReqBS)

        s.pending_pop_val = Wire(Bits1)
        s.pending_pop_tid = Wire(mk_bits(tid_bits))

        s.pending_squash_val = Wire(Bits1)
        s.pending_squash_tid = Wire(mk_bits(tid_bits))
        s.pending_lock_val = Wire(Bits1)
        s.pending_lock_tid = Wire(mk_bits(tid_bits))
        s.pending_invalidate_val = Wire(Bits1)
        s.pending_invalidate_tid = Wire(mk_bits(tid_bits))
        s.pending_reset_val = Wire(Bits1)
        s.pending_reset_tid = Wire(mk_bits(tid_bits))

        # ==================================================================
        # Combinational helpers (parallel comparator tree)
        # ==================================================================

        # Per-entry tid match signals (parallel comparator tree — G1)
        s.tid_match = [Wire(Bits1) for _ in range(ftq_entries)]

        @update
        def up_tid_match():
            # For each entry, check if valid AND tid matches a requested tid.
            # This is the parallel comparator tree — all entries compared
            # simultaneously.  With FTQEntries=8 this is 8 comparators.
            for i in range(ftq_entries):
                # Default: match against the read_head/pop tid
                s.tid_match[i] @= s.valid[i] & (
                    s.entries[i].tid == s.read_head_req.msg
                )

        # Per-tid count (parallel OR-reduction of tid_match signals)
        # G1: parallel comparator tree output → popcount
        s.tid_count = [Wire(mk_bits(count_bits)) for _ in range(max_threads)]

        @update
        def up_tid_count():
            # Count valid entries matching each tid.
            # This is a popcount over the tid_match signals per thread.
            # With MaxThreads=1 this is trivial.
            for t in range(max_threads):
                cnt = mk_bits(count_bits)(0)
                for i in range(ftq_entries):
                    match_t = s.valid[i] & (
                        s.entries[i].tid == mk_bits(tid_bits)(t)
                    )
                    cnt = cnt + zext(match_t, count_bits)
                s.tid_count[t] @= cnt

        # Find head entry index for a given tid (parallel priority encode)
        s.head_idx_for_tid = Wire(mk_bits(entry_addr_bits))
        s.head_found_for_tid = Wire(Bits1)

        @update
        def up_find_head():
            # Walk from head pointer, find first valid entry matching tid.
            # Parallel comparator tree: check all entries, then priority
            # encode based on circular order starting from head.
            found = Bits1(0)
            idx = mk_bits(entry_addr_bits)(0)
            for i in range(ftq_entries):
                # Circular index starting from head
                circ_idx = (s.head + mk_bits(entry_addr_bits)(i))[
                    :entry_addr_bits
                ]
                match = s.valid[circ_idx] & (
                    s.entries[circ_idx].tid == s.read_head_req.msg
                )
                if match & ~found:
                    idx = circ_idx
                    found = Bits1(1)
            s.head_idx_for_tid @= idx
            s.head_found_for_tid @= found

        # ==================================================================
        # Combinational output logic (@update)
        # ==================================================================

        @update
        def up_outputs():
            # --- Per-tid status outputs ---
            for t in range(max_threads):
                s.status[t] @= s.ftq_status[t]
                s.is_full[t] @= s.count >= mk_bits(count_bits)(ftq_entries)
                s.is_ready[t] @= s.ftq_status[t] != s.STATUS_INVALID
                s.is_locked[t] @= s.ftq_status[t] == s.STATUS_LOCKED
                s.is_head_ready[t] @= (s.ftq_status[t] != s.STATUS_INVALID) & (
                    s.tid_count[t] != mk_bits(count_bits)(0)
                )
                s.is_empty[t] @= s.tid_count[t] == mk_bits(count_bits)(0)
                s.size_out[t] @= s.tid_count[t]

            s.num_free @= mk_bits(count_bits)(ftq_entries) - s.count
            s.get_count @= s.count

            # --- FTQ full notification ---
            s.ftq_full_val @= s.count >= mk_bits(count_bits)(ftq_entries)

            # --- Read head response ---
            # Uses the tid from read_head_req.msg
            tid = s.read_head_req.msg
            head_v = s.head_valid[tid] & (
                s.ftq_status[tid] != s.STATUS_INVALID
            )
            head_rdy = (s.ftq_status[tid] != s.STATUS_INVALID) & (
                s.tid_count[tid] != mk_bits(count_bits)(0)
            )
            s.read_head_resp @= ReadHeadRespBS(
                head_valid=head_v,
                head_entry=s.head_reg[tid],
                head_ready=head_rdy,
                entry_count=s.tid_count[tid],
            )

            # --- FTQ → Fetch (sends head data for tid=0 by default) ---
            # TODO: determine which tid to send; currently tid=0
            s.ftq_to_fetch.val @= s.head_valid[0] & (
                s.ftq_status[0] != s.STATUS_INVALID
            )
            s.ftq_to_fetch.msg @= ReadHeadRespBS(
                head_valid=s.head_valid[0],
                head_entry=s.head_reg[0],
                head_ready=(
                    (s.ftq_status[0] != s.STATUS_INVALID)
                    & (s.tid_count[0] != mk_bits(count_bits)(0))
                ),
                entry_count=s.tid_count[0],
            )

            # --- Pop head combinational response (G6) ---
            pop_tid = s.pop_head_req.msg.tid
            pop_count = s.tid_count[pop_tid]
            pop_status = s.ftq_status[pop_tid]
            # Find head entry for pop tid — use parallel find
            # (duplicated from up_find_head for pop_tid specifically)
            pop_found = Bits1(0)
            pop_head_bpu_hist_valid = Bits1(0)
            for i in range(ftq_entries):
                circ_idx = (s.head + mk_bits(entry_addr_bits)(i))[
                    :entry_addr_bits
                ]
                match = s.valid[circ_idx] & (
                    s.entries[circ_idx].tid == pop_tid
                )
                if match & ~pop_found:
                    pop_head_bpu_hist_valid = s.entries[
                        circ_idx
                    ].bpu_history_valid
                    pop_found = Bits1(1)

            if pop_count == mk_bits(count_bits)(0):
                s.pop_head_resp @= PopHeadRespBS(
                    valid=Bits1(1),
                    success=Bits1(0),
                    fail_reason=mk_bits(2)(0),
                )
            elif pop_status == s.STATUS_LOCKED:
                # Failure Case 2: LOCKED → set INVALID, entry IS removed
                s.pop_head_resp @= PopHeadRespBS(
                    valid=Bits1(1),
                    success=Bits1(0),
                    fail_reason=mk_bits(2)(1),
                )
            elif pop_head_bpu_hist_valid:
                # Failure Case 1: bpu_history_valid=1 → set INVALID,
                # entry NOT removed
                s.pop_head_resp @= PopHeadRespBS(
                    valid=Bits1(1),
                    success=Bits1(0),
                    fail_reason=mk_bits(2)(0),
                )
            else:
                # Success
                s.pop_head_resp @= PopHeadRespBS(
                    valid=Bits1(1),
                    success=Bits1(1),
                    fail_reason=mk_bits(2)(0),
                )

            # --- bac_to_ftq ready ---
            s.bac_to_ftq.rdy @= s.count < mk_bits(count_bits)(ftq_entries)

            # --- pop_head_req ready ---
            s.pop_head_req.rdy @= Bits1(1)

            # --- read_head_req ready ---
            s.read_head_req.rdy @= Bits1(1)

        # ==================================================================
        # Combinational next-state logic (G4: all phases merged)
        # ==================================================================

        # Next-state wires for all sequential state
        s.next_entries = [Wire(FTQEntryBS) for _ in range(ftq_entries)]
        s.next_valid = [Wire(Bits1) for _ in range(ftq_entries)]
        s.next_head = Wire(mk_bits(entry_addr_bits))
        s.next_tail = Wire(mk_bits(entry_addr_bits))
        s.next_count = Wire(mk_bits(count_bits))
        s.next_ftq_status = [Wire(Bits2) for _ in range(max_threads)]
        s.next_head_reg = [Wire(FTQHeadEntryBS) for _ in range(max_threads)]
        s.next_head_valid = [Wire(Bits1) for _ in range(max_threads)]
        s.next_head_seqnum = [
            Wire(mk_bits(P.FTSeqNumWidth)) for _ in range(max_threads)
        ]
        s.next_sram_read_pending = [Wire(Bits1) for _ in range(max_threads)]

        @update
        def up_next_state():
            # --- Default: hold current state ---
            for i in range(ftq_entries):
                s.next_entries[i] @= s.entries[i]
                s.next_valid[i] @= s.valid[i]
            s.next_head @= s.head
            s.next_tail @= s.tail
            s.next_count @= s.count
            for t in range(max_threads):
                s.next_ftq_status[t] @= s.ftq_status[t]
                s.next_head_reg[t] @= s.head_reg[t]
                s.next_head_valid[t] @= s.head_valid[t]
                s.next_head_seqnum[t] @= s.head_seqnum[t]
                s.next_sram_read_pending[t] @= s.sram_read_pending[t]

            # ==============================================================
            # Phase 1: Resolve SRAM read bubble (G9)
            # ==============================================================
            for t in range(max_threads):
                if s.sram_read_pending[t]:
                    s.next_sram_read_pending[t] @= Bits1(0)
                    # Find head entry for this tid using parallel compare
                    found = Bits1(0)
                    for i in range(ftq_entries):
                        circ_idx = (s.head + mk_bits(entry_addr_bits)(i))[
                            :entry_addr_bits
                        ]
                        match = s.valid[circ_idx] & (
                            s.entries[circ_idx].tid == mk_bits(tid_bits)(t)
                        )
                        if match & ~found:
                            # Seqnum=0 for entries read from SRAM (G10)
                            s.next_head_reg[t] @= FTQHeadEntryBS(
                                ft_seqnum=mk_bits(P.FTSeqNumWidth)(0),
                                start_pc=s.entries[circ_idx].start_pc,
                                end_pc=s.entries[circ_idx].end_pc,
                                pred_target=s.entries[circ_idx].pred_target,
                                is_branch=s.entries[circ_idx].is_branch,
                                branch_taken=s.entries[circ_idx].branch_taken,
                                bpred_hist=s.entries[circ_idx].bpred_hist,
                                bpu_history_valid=s.entries[
                                    circ_idx
                                ].bpu_history_valid,
                            )
                            s.next_head_valid[t] @= Bits1(1)
                            found = Bits1(1)
                    if ~found:
                        s.next_head_valid[t] @= Bits1(0)

            # ==============================================================
            # Phase 2: Process pending insert
            # ==============================================================
            do_insert = (
                s.pending_insert_val
                & (
                    s.next_ftq_status[s.pending_insert_data.ftq_tid]
                    != s.STATUS_INVALID
                )
                & (s.next_count < mk_bits(count_bits)(ftq_entries))
            )

            if do_insert:
                tid = s.pending_insert_data.ftq_tid
                # Write entry at tail
                s.next_entries[s.next_tail] @= FTQEntryBS(
                    tid=s.pending_insert_data.ftq_tid,
                    start_pc=s.pending_insert_data.ftq_start_pc,
                    end_pc=s.pending_insert_data.ftq_end_pc,
                    pred_target=s.pending_insert_data.ftq_pred_target,
                    is_branch=s.pending_insert_data.ftq_is_branch,
                    branch_taken=s.pending_insert_data.ftq_branch_taken,
                    bpred_hist=s.pending_insert_data.ftq_bpred_hist,
                    bpu_history_valid=Bits1(1),  # implicit True at insert
                )
                s.next_valid[s.next_tail] @= Bits1(1)
                s.next_tail @= (s.next_tail + mk_bits(entry_addr_bits)(1))[
                    :entry_addr_bits
                ]
                s.next_count @= s.next_count + mk_bits(count_bits)(1)

                # If inserting into empty queue for this tid,
                # forward data to head_reg immediately (no SRAM read)
                tid_was_empty = (
                    s.tid_count[tid] == mk_bits(count_bits)(0)
                ) & ~s.head_valid[tid]
                if tid_was_empty:
                    s.next_head_reg[tid] @= FTQHeadEntryBS(
                        ft_seqnum=s.pending_insert_data.ftq_seqnum,
                        start_pc=s.pending_insert_data.ftq_start_pc,
                        end_pc=s.pending_insert_data.ftq_end_pc,
                        pred_target=s.pending_insert_data.ftq_pred_target,
                        is_branch=s.pending_insert_data.ftq_is_branch,
                        branch_taken=s.pending_insert_data.ftq_branch_taken,
                        bpred_hist=s.pending_insert_data.ftq_bpred_hist,
                        bpu_history_valid=Bits1(1),
                    )
                    s.next_head_seqnum[tid] @= s.pending_insert_data.ftq_seqnum
                    s.next_head_valid[tid] @= Bits1(1)

            # ==============================================================
            # Phase 3: Process pending pop_head (G6: deferred commit)
            # ==============================================================
            if s.pending_pop_val:
                pop_tid = s.pending_pop_tid
                # Find head entry for pop tid
                pop_found = Bits1(0)
                pop_idx = mk_bits(entry_addr_bits)(0)
                pop_bpu_hist_valid = Bits1(0)
                for i in range(ftq_entries):
                    circ_idx = (s.next_head + mk_bits(entry_addr_bits)(i))[
                        :entry_addr_bits
                    ]
                    match = s.next_valid[circ_idx] & (
                        s.next_entries[circ_idx].tid == pop_tid
                    )
                    if match & ~pop_found:
                        pop_idx = circ_idx
                        pop_bpu_hist_valid = s.next_entries[
                            circ_idx
                        ].bpu_history_valid
                        pop_found = Bits1(1)

                if pop_found:
                    if s.next_ftq_status[pop_tid] == s.STATUS_LOCKED:
                        # Failure Case 2: LOCKED → set INVALID,
                        # entry IS removed (no compact — G2: just mark invalid)
                        s.next_valid[pop_idx] @= Bits1(0)
                        s.next_ftq_status[pop_tid] @= s.STATUS_INVALID
                        s.next_head_valid[pop_tid] @= Bits1(0)
                        s.next_sram_read_pending[pop_tid] @= Bits1(1)
                    elif pop_bpu_hist_valid:
                        # Failure Case 1: bpu_history_valid=1 → set INVALID,
                        # entry NOT removed
                        s.next_ftq_status[pop_tid] @= s.STATUS_INVALID
                        s.next_head_valid[pop_tid] @= Bits1(0)
                        s.next_sram_read_pending[pop_tid] @= Bits1(0)
                    else:
                        # Success: remove entry (mark invalid — G2: no compact)
                        s.next_valid[pop_idx] @= Bits1(0)
                        s.next_head_valid[pop_tid] @= Bits1(0)
                        s.next_sram_read_pending[pop_tid] @= Bits1(1)

            # ==============================================================
            # Phase 4: Apply pending control signals
            # Arbitration priority: squash > lock > invalidate > reset
            # ==============================================================
            for t in range(max_threads):
                is_squash = s.pending_squash_val & (
                    s.pending_squash_tid == mk_bits(tid_bits)(t)
                )
                is_lock = s.pending_lock_val & (
                    s.pending_lock_tid == mk_bits(tid_bits)(t)
                )
                is_invalidate = s.pending_invalidate_val & (
                    s.pending_invalidate_tid == mk_bits(tid_bits)(t)
                )
                is_reset = s.pending_reset_val & (
                    s.pending_reset_tid == mk_bits(tid_bits)(t)
                )

                if is_squash:
                    # Clear all entries for tid (mark invalid — G2: no compact)
                    for i in range(ftq_entries):
                        if s.next_valid[i] & (
                            s.next_entries[i].tid == mk_bits(tid_bits)(t)
                        ):
                            s.next_valid[i] @= Bits1(0)
                    s.next_ftq_status[t] @= s.STATUS_VALID
                    s.next_head_valid[t] @= Bits1(0)
                    s.next_sram_read_pending[t] @= Bits1(0)
                elif is_lock:
                    s.next_ftq_status[t] @= s.STATUS_LOCKED
                elif is_invalidate:
                    # Only set INVALID if non-empty for that tid
                    if s.tid_count[t] > mk_bits(count_bits)(0):
                        s.next_ftq_status[t] @= s.STATUS_INVALID
                        s.next_head_valid[t] @= Bits1(0)
                elif is_reset:
                    # G7: reset_state now buffered
                    for i in range(ftq_entries):
                        if s.next_valid[i] & (
                            s.next_entries[i].tid == mk_bits(tid_bits)(t)
                        ):
                            s.next_valid[i] @= Bits1(0)
                    s.next_ftq_status[t] @= s.STATUS_VALID
                    s.next_head_valid[t] @= Bits1(0)
                    s.next_sram_read_pending[t] @= Bits1(0)
                    # Re-read head for this tid if entries remain
                    # (will be resolved by SRAM read bubble next cycle)

        # ==================================================================
        # Sequential state update (@update_ff)
        # ==================================================================

        @update_ff
        def up_seq():
            if s.reset:
                # Reset all state
                for i in range(ftq_entries):
                    s.valid[i] <<= Bits1(0)
                s.head <<= mk_bits(entry_addr_bits)(0)
                s.tail <<= mk_bits(entry_addr_bits)(0)
                s.count <<= mk_bits(count_bits)(0)
                for t in range(max_threads):
                    s.ftq_status[t] <<= s.STATUS_VALID
                    s.head_valid[t] <<= Bits1(0)
                    s.sram_read_pending[t] <<= Bits1(0)
                    s.head_seqnum[t] <<= mk_bits(P.FTSeqNumWidth)(0)
                s.pending_insert_val <<= Bits1(0)
                s.pending_pop_val <<= Bits1(0)
                s.pending_squash_val <<= Bits1(0)
                s.pending_lock_val <<= Bits1(0)
                s.pending_invalidate_val <<= Bits1(0)
                s.pending_reset_val <<= Bits1(0)
            else:
                # --- Latch next-state into registers ---
                for i in range(ftq_entries):
                    s.entries[i] <<= s.next_entries[i]
                    s.valid[i] <<= s.next_valid[i]
                s.head <<= s.next_head
                s.tail <<= s.next_tail
                s.count <<= s.next_count
                for t in range(max_threads):
                    s.ftq_status[t] <<= s.next_ftq_status[t]
                    s.head_reg[t] <<= s.next_head_reg[t]
                    s.head_valid[t] <<= s.next_head_valid[t]
                    s.head_seqnum[t] <<= s.next_head_seqnum[t]
                    s.sram_read_pending[t] <<= s.next_sram_read_pending[t]

                # --- Buffer new input requests into pending registers ---
                if s.bac_to_ftq.val & s.bac_to_ftq.rdy:
                    s.pending_insert_val <<= Bits1(1)
                    s.pending_insert_data <<= s.bac_to_ftq.msg
                else:
                    s.pending_insert_val <<= Bits1(0)

                if s.pop_head_req.val & s.pop_head_req.rdy:
                    s.pending_pop_val <<= Bits1(1)
                    s.pending_pop_tid <<= s.pop_head_req.msg.tid
                else:
                    s.pending_pop_val <<= Bits1(0)

                # Control signals: one-cycle pulse → buffer
                s.pending_squash_val <<= s.squash_val
                s.pending_squash_tid <<= s.squash_tid
                s.pending_lock_val <<= s.lock_val
                s.pending_lock_tid <<= s.lock_tid
                s.pending_invalidate_val <<= s.invalidate_val
                s.pending_invalidate_tid <<= s.invalidate_tid
                s.pending_reset_val <<= s.reset_val
                s.pending_reset_tid <<= s.reset_tid
