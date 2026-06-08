"""FTQRTL — Fetch Target Queue RTL implementation.

Converted from FTQCL (CL model) following RTL-designer methodology.
Single shared circular buffer with tid filtering. No compaction —
head advances past invalid entries via parallel tag matching.

Spec reference: FTQ Block Spec Sections 2-3, 9.
"""

from pymtl3 import *

from .interfaces.ftq_rtl_ifc import (
    FTQEntryBits,
    FTQHeadEntryBits,
    FtqHeadEntryBits,
    FTQInsertReqBits,
    PopHeadReqBits,
    PopHeadRespBits,
)


class FTQRTL(Component):
    """Fetch Target Queue RTL — buffers fetch targets from BAC for Fetch stage.

    Design decisions (grilling session):
      - Compaction eliminated: head advances past invalid entries
      - Single tid input port for all read operations
      - SRAM read bubble preserved (1-cycle after popHead)
      - for_all_backward inlined for BPU squash
      - Per-tid count registers for O(1) lookup
      - Combinational chaining for multi-phase @update_ff
    """

    # FTQ status enum (Section 5.3)
    # 0=INVALID, 1=VALID, 2=LOCKED
    STATUS_INVALID = 0
    STATUS_VALID = 1
    STATUS_LOCKED = 2

    def construct(
        s,
        ftq_entries=8,
        max_threads=1,
        entry_addr_bits=0,
        count_bits=0,
        tid_bits=0,
    ):
        # Derived parameters as constructor defaults (Verilog translation req.)
        if entry_addr_bits == 0:
            entry_addr_bits = max(1, (ftq_entries - 1).bit_length())
        if count_bits == 0:
            count_bits = max(1, ftq_entries.bit_length())
        if tid_bits == 0:
            tid_bits = max(1, (max_threads - 1).bit_length())

        s._ftq_entries = ftq_entries
        s._max_threads = max_threads

        # ------------------------------------------------------------------
        # Status constants as bits
        # ------------------------------------------------------------------
        s.INVALID = Bits2(s.STATUS_INVALID)
        s.VALID = Bits2(s.STATUS_VALID)
        s.LOCKED = Bits2(s.STATUS_LOCKED)

        # ------------------------------------------------------------------
        # State registers (@update_ff)
        # ------------------------------------------------------------------

        # Circular buffer storage: register array
        s.entries = [
            Wire(FTQEntryBits) for _ in range(ftq_entries)
        ]  # type: ignore[var-type]

        s.head = Wire(mk_bits(entry_addr_bits))
        s.tail = Wire(mk_bits(entry_addr_bits))
        s.count = Wire(mk_bits(count_bits))

        # Per-tid state
        s.ftq_status = [Wire(Bits2) for _ in range(max_threads)]
        s.head_reg = [Wire(FTQHeadEntryBits) for _ in range(max_threads)]
        s.head_valid = [Wire(Bits1) for _ in range(max_threads)]
        s.sram_read_pending = [Wire(Bits1) for _ in range(max_threads)]
        s.head_seqnum = [Wire(Bits16) for _ in range(max_threads)]
        s.count_per_tid = [
            Wire(mk_bits(count_bits)) for _ in range(max_threads)
        ]

        # ------------------------------------------------------------------
        # Next-state wires (computed in @update, latched in @update_ff)
        # ------------------------------------------------------------------
        s.n_entries = [
            Wire(FTQEntryBits) for _ in range(ftq_entries)
        ]  # type: ignore[var-type]
        s.n_head = Wire(mk_bits(entry_addr_bits))
        s.n_tail = Wire(mk_bits(entry_addr_bits))
        s.n_count = Wire(mk_bits(count_bits))
        s.n_ftq_status = [Wire(Bits2) for _ in range(max_threads)]
        s.n_head_reg = [Wire(FTQHeadEntryBits) for _ in range(max_threads)]
        s.n_head_valid = [Wire(Bits1) for _ in range(max_threads)]
        s.n_sram_read_pending = [Wire(Bits1) for _ in range(max_threads)]
        s.n_head_seqnum = [Wire(Bits16) for _ in range(max_threads)]
        s.n_count_per_tid = [
            Wire(mk_bits(count_bits)) for _ in range(max_threads)
        ]

        # ------------------------------------------------------------------
        # Input ports — write interfaces
        # ------------------------------------------------------------------
        # bac_to_ftq / insert (combined: insert is the same as bac_to_ftq)
        s.insert_val = InPort(Bits1)
        s.insert_msg = InPort(FTQInsertReqBits)

        # pop_head
        s.pop_head_val = InPort(Bits1)
        s.pop_head_msg = InPort(PopHeadReqBits)

        # Control signals
        s.squash_val = InPort(Bits1)
        s.invalidate_val = InPort(Bits1)
        s.lock_val = InPort(Bits1)
        s.unlock_val = InPort(Bits1)
        s.reset_state_val = InPort(Bits1)

        # BPU squash (for_all_backward inlined)
        s.bpu_squash_val = InPort(Bits1)

        # Tid input for control signals and BPU squash
        s.ctrl_tid = InPort(mk_bits(tid_bits))

        # Tid input for read operations
        s.read_tid = InPort(mk_bits(tid_bits))

        # ------------------------------------------------------------------
        # Output ports — combinational responses
        # ------------------------------------------------------------------

        # pop_head response (immediate combinational)
        s.pop_head_resp = OutPort(PopHeadRespBits)

        # read_head response
        s.read_head_valid = OutPort(Bits1)
        s.read_head_entry = OutPort(FTQHeadEntryBits)
        s.read_head_ready = OutPort(Bits1)
        s.read_head_count = OutPort(mk_bits(count_bits))

        # Status outputs
        s.is_full_out = OutPort(Bits1)
        s.is_ready_out = OutPort(Bits1)
        s.is_locked_out = OutPort(Bits1)
        s.is_head_ready_out = OutPort(Bits1)
        s.size_out = OutPort(mk_bits(count_bits))
        s.num_free_entries_out = OutPort(mk_bits(count_bits))
        s.get_status_out = OutPort(Bits2)
        s.get_count_out = OutPort(mk_bits(count_bits))
        s.is_empty_out = OutPort(Bits1)

        # ftq_to_fetch placeholder (simple output ports)
        s.ftq_to_fetch_valid = OutPort(Bits1)
        s.ftq_to_fetch_entry = OutPort(FtqHeadEntryBits)
        s.ftq_to_fetch_ready = OutPort(Bits1)
        s.ftq_to_fetch_count = OutPort(mk_bits(count_bits))

        # ftq_full placeholder (simple output ports, per-tid)
        s.ftq_full = [OutPort(Bits1) for _ in range(max_threads)]

        # ------------------------------------------------------------------
        # Combinational outputs: read interfaces
        # ------------------------------------------------------------------

        @update
        def up_read_outputs():
            # Resolve tid from MUX tree (signal-indexed access)
            tid_idx = s.read_tid

            # MUX tree for per-tid state read
            cur_status = Bits2(0)
            cur_head_reg = FTQHeadEntryBits()
            cur_head_val = Bits1(0)
            cur_count_per_tid = mk_bits(count_bits)(0)
            for t in range(max_threads):
                if tid_idx == mk_bits(tid_bits)(t):
                    cur_status = s.ftq_status[t]
                    cur_head_reg = s.head_reg[t]
                    cur_head_val = s.head_valid[t]
                    cur_count_per_tid = s.count_per_tid[t]

            # read_head
            s.read_head_valid @= cur_head_val & (cur_status != s.INVALID)
            s.read_head_entry @= cur_head_reg
            s.read_head_ready @= (cur_status != s.INVALID) & (
                cur_count_per_tid != 0
            )
            s.read_head_count @= cur_count_per_tid

            # is_full (global)
            s.is_full_out @= s.count >= mk_bits(count_bits)(ftq_entries)

            # is_ready
            s.is_ready_out @= cur_status != s.INVALID

            # is_locked
            s.is_locked_out @= cur_status == s.LOCKED

            # is_head_ready
            s.is_head_ready_out @= (cur_status != s.INVALID) & (
                cur_count_per_tid != 0
            )

            # size
            s.size_out @= cur_count_per_tid

            # num_free_entries (global)
            s.num_free_entries_out @= (
                mk_bits(count_bits)(ftq_entries) - s.count
            )

            # get_status
            s.get_status_out @= cur_status

            # get_count (global)
            s.get_count_out @= s.count

            # is_empty
            s.is_empty_out @= cur_count_per_tid == 0

            # ftq_to_fetch placeholder: mirrors read_head
            s.ftq_to_fetch_valid @= cur_head_val & (cur_status != s.INVALID)
            # Convert FTQHeadEntryBits to FtqHeadEntryBits (identical fields)
            s.ftq_to_fetch_entry @= FtqHeadEntryBits(
                cur_head_reg.ft_seqnum,
                cur_head_reg.start_pc,
                cur_head_reg.end_pc,
                cur_head_reg.pred_target,
                cur_head_reg.is_branch,
                cur_head_reg.branch_taken,
                cur_head_reg.bpred_hist,
                cur_head_reg.bpu_history_valid,
            )
            s.ftq_to_fetch_ready @= (cur_status != s.INVALID) & (
                cur_count_per_tid != 0
            )
            s.ftq_to_fetch_count @= cur_count_per_tid

            # ftq_full placeholder
            for t in range(max_threads):
                s.ftq_full[t] @= s.count_per_tid[t] >= mk_bits(count_bits)(
                    ftq_entries
                )

        # ------------------------------------------------------------------
        # Combinational output: pop_head immediate response
        # ------------------------------------------------------------------

        @update
        def up_pop_head_resp():
            pop_tid = s.pop_head_msg.tid
            pop_tid_idx = pop_tid[:tid_bits]

            # MUX tree for pop target tid state
            pop_status = Bits2(0)
            pop_count_tid = mk_bits(count_bits)(0)
            for t in range(max_threads):
                if pop_tid_idx == mk_bits(tid_bits)(t):
                    pop_status = s.ftq_status[t]
                    pop_count_tid = s.count_per_tid[t]

            # Default response
            resp_valid = Bits1(1)  # always responds when pop_head_val=1
            resp_success = Bits1(0)
            resp_fail_reason = Bits2(0)

            if pop_count_tid == 0:
                resp_success = Bits1(0)
                resp_fail_reason = Bits2(0)
            else:
                # Find head entry for tid
                head_found_val = Bits1(0)
                head_found_entry = FTQEntryBits()
                _idx = s.head
                _valid_seen = mk_bits(count_bits)(0)
                for _i in range(ftq_entries):
                    if head_found_val == Bits1(0):
                        _entry = s.entries[_idx]
                        if _entry.valid:
                            if _entry.tid[:tid_bits] == pop_tid_idx:
                                head_found_val = Bits1(1)
                                head_found_entry = _entry
                            _valid_seen = _valid_seen + mk_bits(count_bits)(1)
                        _idx = (_idx + mk_bits(entry_addr_bits)(1))[
                            :entry_addr_bits
                        ]

                if head_found_val == Bits1(0):
                    resp_success = Bits1(0)
                    resp_fail_reason = Bits2(0)
                elif pop_status == s.LOCKED:
                    resp_success = Bits1(0)
                    resp_fail_reason = Bits2(1)
                elif head_found_entry.bpu_history_valid:
                    resp_success = Bits1(0)
                    resp_fail_reason = Bits2(0)
                else:
                    resp_success = Bits1(1)
                    resp_fail_reason = Bits2(0)

            s.pop_head_resp @= PopHeadRespBits(
                resp_valid, resp_success, resp_fail_reason
            )

        # ------------------------------------------------------------------
        # Combinational chaining: next-state computation
        # All 4 phases chained in a single @update block.
        # Phase 1 result feeds Phase 2, which feeds Phase 3, which feeds Phase 4.
        # ------------------------------------------------------------------

        @update
        def up_next_state():
            # --- Defaults: hold current state ---
            for i in range(ftq_entries):
                s.n_entries[i] @= s.entries[i]
            s.n_head @= s.head
            s.n_tail @= s.tail
            s.n_count @= s.count
            for tid in range(max_threads):
                s.n_ftq_status[tid] @= s.ftq_status[tid]
                s.n_head_reg[tid] @= s.head_reg[tid]
                s.n_head_valid[tid] @= s.head_valid[tid]
                s.n_sram_read_pending[tid] @= s.sram_read_pending[tid]
                s.n_head_seqnum[tid] @= s.head_seqnum[tid]
                s.n_count_per_tid[tid] @= s.count_per_tid[tid]

            # --- Phase 1: Resolve SRAM read bubble ---
            for tid in range(max_threads):
                if s.sram_read_pending[tid]:
                    s.n_sram_read_pending[tid] @= Bits1(0)
                    # Find head entry for tid
                    bubble_found = Bits1(0)
                    bubble_entry = FTQEntryBits()
                    _b_idx = s.head
                    _b_valid_seen = mk_bits(count_bits)(0)
                    for _i in range(ftq_entries):
                        if bubble_found == Bits1(0):
                            _b_ent = s.entries[_b_idx]
                            if _b_ent.valid:
                                if _b_ent.tid[:tid_bits] == mk_bits(tid_bits)(
                                    tid
                                ):
                                    bubble_found = Bits1(1)
                                    bubble_entry = _b_ent
                                _b_valid_seen = _b_valid_seen + mk_bits(
                                    count_bits
                                )(1)
                            _b_idx = (_b_idx + mk_bits(entry_addr_bits)(1))[
                                :entry_addr_bits
                            ]
                    if bubble_found:
                        s.n_head_reg[tid] @= FTQHeadEntryBits(
                            Bits16(0),  # seqnum=0 for SRAM reads
                            bubble_entry.start_pc,
                            bubble_entry.end_pc,
                            bubble_entry.pred_target,
                            bubble_entry.is_branch,
                            bubble_entry.branch_taken,
                            bubble_entry.bpred_hist,
                            bubble_entry.bpu_history_valid,
                        )
                        s.n_head_valid[tid] @= Bits1(1)
                    else:
                        s.n_head_reg[tid] @= FTQHeadEntryBits()
                        s.n_head_valid[tid] @= Bits1(0)

            # --- Phase 2: Process pending insert ---
            if s.insert_val:
                _ins_tid_raw = s.insert_msg.ftq_tid
                _ins_tid = _ins_tid_raw[:tid_bits]

                # MUX to get tid-indexed state (from n_* after Phase 1)
                _ins_status = Bits2(0)
                for t in range(max_threads):
                    if _ins_tid == mk_bits(tid_bits)(t):
                        _ins_status = s.n_ftq_status[t]

                _ins_not_full = s.n_count < mk_bits(count_bits)(ftq_entries)

                if (_ins_status != s.INVALID) & _ins_not_full:
                    # Compute tid index for per-tid state update
                    _ins_tid_int = 0
                    for t in range(max_threads):
                        if _ins_tid == mk_bits(tid_bits)(t):
                            _ins_tid_int = t

                    # Write entry at tail
                    s.n_entries[s.n_tail] @= FTQEntryBits(
                        zext(_ins_tid, 4),
                        s.insert_msg.ftq_start_pc,
                        s.insert_msg.ftq_end_pc,
                        s.insert_msg.ftq_pred_target,
                        s.insert_msg.ftq_is_branch,
                        s.insert_msg.ftq_branch_taken,
                        s.insert_msg.ftq_bpred_hist,
                        Bits1(1),  # bpu_history_valid = True
                        Bits1(1),  # valid = True
                    )

                    # Advance tail (power-of-2 wrap via truncation)
                    s.n_tail @= (s.n_tail + mk_bits(entry_addr_bits)(1))[
                        :entry_addr_bits
                    ]
                    s.n_count @= s.n_count + mk_bits(count_bits)(1)
                    s.n_count_per_tid[_ins_tid_int] @= s.n_count_per_tid[
                        _ins_tid_int
                    ] + mk_bits(count_bits)(1)

                    # If first entry for tid, forward to head_reg
                    if (
                        s.n_count_per_tid[_ins_tid_int]
                        == mk_bits(count_bits)(1)
                    ) & (s.n_head_valid[_ins_tid_int] == Bits1(0)):
                        s.n_head_reg[_ins_tid_int] @= FTQHeadEntryBits(
                            s.insert_msg.ftq_seqnum,
                            s.insert_msg.ftq_start_pc,
                            s.insert_msg.ftq_end_pc,
                            s.insert_msg.ftq_pred_target,
                            s.insert_msg.ftq_is_branch,
                            s.insert_msg.ftq_branch_taken,
                            s.insert_msg.ftq_bpred_hist,
                            Bits1(1),
                        )
                        s.n_head_seqnum[
                            _ins_tid_int
                        ] @= s.insert_msg.ftq_seqnum
                        s.n_head_valid[_ins_tid_int] @= Bits1(1)

            # --- Phase 3: Process pending pop_head ---
            if s.pop_head_val:
                _pop_tid_raw = s.pop_head_msg.tid
                _pop_tid = _pop_tid_raw[:tid_bits]

                # Find head entry for tid (from n_* after Phase 2)
                _pop_found = Bits1(0)
                _pop_found_idx = mk_bits(entry_addr_bits)(0)
                _pop_idx = s.n_head  # use n_head from Phase 2
                _pop_valid_seen = mk_bits(count_bits)(0)
                _pop_found_entry = FTQEntryBits()
                for _i in range(ftq_entries):
                    if _pop_found == Bits1(0):
                        _pop_ent = s.n_entries[_pop_idx]
                        if _pop_ent.valid:
                            if _pop_ent.tid[:tid_bits] == _pop_tid:
                                _pop_found = Bits1(1)
                                _pop_found_idx = _pop_idx
                                _pop_found_entry = _pop_ent
                            _pop_valid_seen = _pop_valid_seen + mk_bits(
                                count_bits
                            )(1)
                        _pop_idx = (_pop_idx + mk_bits(entry_addr_bits)(1))[
                            :entry_addr_bits
                        ]

                if _pop_found:
                    # MUX for per-tid state
                    _pop_tid_int = 0
                    _pop_status = Bits2(0)
                    for t in range(max_threads):
                        if _pop_tid == mk_bits(tid_bits)(t):
                            _pop_tid_int = t
                            _pop_status = s.n_ftq_status[t]

                    if _pop_status == s.LOCKED:
                        # Failure Case 2: LOCKED -> INVALID, entry removed
                        s.n_entries[_pop_found_idx].valid @= Bits1(0)
                        s.n_count @= s.n_count - mk_bits(count_bits)(1)
                        s.n_count_per_tid[_pop_tid_int] @= s.n_count_per_tid[
                            _pop_tid_int
                        ] - mk_bits(count_bits)(1)
                        s.n_ftq_status[_pop_tid_int] @= s.INVALID
                        s.n_head_valid[_pop_tid_int] @= Bits1(0)
                        s.n_sram_read_pending[_pop_tid_int] @= Bits1(1)
                    elif _pop_found_entry.bpu_history_valid:
                        # Failure Case 1: bpu_history_valid -> INVALID, entry NOT removed
                        s.n_ftq_status[_pop_tid_int] @= s.INVALID
                        s.n_head_valid[_pop_tid_int] @= Bits1(0)
                        s.n_sram_read_pending[_pop_tid_int] @= Bits1(0)
                    else:
                        # Success: entry removed
                        s.n_entries[_pop_found_idx].valid @= Bits1(0)
                        s.n_count @= s.n_count - mk_bits(count_bits)(1)
                        s.n_count_per_tid[_pop_tid_int] @= s.n_count_per_tid[
                            _pop_tid_int
                        ] - mk_bits(count_bits)(1)
                        s.n_head_valid[_pop_tid_int] @= Bits1(0)
                        s.n_sram_read_pending[_pop_tid_int] @= Bits1(1)

            # --- Phase 4: Apply pending control signals ---
            # Priority: reset_state > squash > lock > invalidate
            _ctrl_tid_raw = s.ctrl_tid
            _ctrl_tid = _ctrl_tid_raw[:tid_bits]

            # MUX for control tid
            _ctrl_tid_int = 0
            for t in range(max_threads):
                if _ctrl_tid == mk_bits(tid_bits)(t):
                    _ctrl_tid_int = t

            if s.reset_state_val:
                # Clear all entries for tid
                for i in range(ftq_entries):
                    if s.n_entries[i].valid & (
                        s.n_entries[i].tid[:tid_bits] == _ctrl_tid
                    ):
                        s.n_entries[i].valid @= Bits1(0)
                s.n_count @= s.n_count - s.n_count_per_tid[_ctrl_tid_int]
                s.n_count_per_tid[_ctrl_tid_int] @= mk_bits(count_bits)(0)
                s.n_ftq_status[_ctrl_tid_int] @= s.VALID
                s.n_head_valid[_ctrl_tid_int] @= Bits1(0)
                s.n_sram_read_pending[_ctrl_tid_int] @= Bits1(0)

                # Re-find head for tid (from n_entries after clearing)
                _rst_found = Bits1(0)
                _rst_entry = FTQEntryBits()
                _rst_idx = s.n_head
                _rst_valid_seen = mk_bits(count_bits)(0)
                for _i in range(ftq_entries):
                    if _rst_found == Bits1(0):
                        _rst_ent = s.n_entries[_rst_idx]
                        if _rst_ent.valid:
                            if _rst_ent.tid[:tid_bits] == _ctrl_tid:
                                _rst_found = Bits1(1)
                                _rst_entry = _rst_ent
                            _rst_valid_seen = _rst_valid_seen + mk_bits(
                                count_bits
                            )(1)
                        _rst_idx = (_rst_idx + mk_bits(entry_addr_bits)(1))[
                            :entry_addr_bits
                        ]
                if _rst_found:
                    s.n_head_reg[_ctrl_tid_int] @= FTQHeadEntryBits(
                        Bits16(0),
                        _rst_entry.start_pc,
                        _rst_entry.end_pc,
                        _rst_entry.pred_target,
                        _rst_entry.is_branch,
                        _rst_entry.branch_taken,
                        _rst_entry.bpred_hist,
                        _rst_entry.bpu_history_valid,
                    )
                    s.n_head_valid[_ctrl_tid_int] @= Bits1(1)

            elif s.squash_val:
                # Clear all entries for tid
                for i in range(ftq_entries):
                    if s.n_entries[i].valid & (
                        s.n_entries[i].tid[:tid_bits] == _ctrl_tid
                    ):
                        s.n_entries[i].valid @= Bits1(0)
                s.n_count @= s.n_count - s.n_count_per_tid[_ctrl_tid_int]
                s.n_count_per_tid[_ctrl_tid_int] @= mk_bits(count_bits)(0)
                s.n_ftq_status[_ctrl_tid_int] @= s.VALID
                s.n_head_valid[_ctrl_tid_int] @= Bits1(0)
                s.n_sram_read_pending[_ctrl_tid_int] @= Bits1(0)

            elif s.lock_val:
                s.n_ftq_status[_ctrl_tid_int] @= s.LOCKED

            elif s.invalidate_val:
                if s.n_count_per_tid[_ctrl_tid_int] != 0:
                    s.n_ftq_status[_ctrl_tid_int] @= s.INVALID
                    s.n_head_valid[_ctrl_tid_int] @= Bits1(0)

            # unlock is no-op per spec Section 2.6.2
            # Lock resolves through popHead failure path

            # --- Phase 5: BPU squash (for_all_backward inlined) ---
            if s.bpu_squash_val:
                _bpu_tid = _ctrl_tid
                for i in range(ftq_entries):
                    if s.n_entries[i].valid & (
                        s.n_entries[i].tid[:tid_bits] == _bpu_tid
                    ):
                        s.n_entries[i].bpu_history_valid @= Bits1(0)

        # ------------------------------------------------------------------
        # @update_ff — latch next-state into registers
        # ------------------------------------------------------------------

        @update_ff
        def up_seq():
            if s.reset:
                # Reset all state
                for i in range(ftq_entries):
                    s.entries[i] <<= FTQEntryBits()
                s.head <<= mk_bits(entry_addr_bits)(0)
                s.tail <<= mk_bits(entry_addr_bits)(0)
                s.count <<= mk_bits(count_bits)(0)
                for tid in range(max_threads):
                    s.ftq_status[tid] <<= s.VALID
                    s.head_reg[tid] <<= FTQHeadEntryBits()
                    s.head_valid[tid] <<= Bits1(0)
                    s.sram_read_pending[tid] <<= Bits1(0)
                    s.head_seqnum[tid] <<= Bits16(0)
                    s.count_per_tid[tid] <<= mk_bits(count_bits)(0)
            else:
                # Latch next-state into state registers
                for i in range(ftq_entries):
                    s.entries[i] <<= s.n_entries[i]
                s.head <<= s.n_head
                s.tail <<= s.n_tail
                s.count <<= s.n_count
                for tid in range(max_threads):
                    s.ftq_status[tid] <<= s.n_ftq_status[tid]
                    s.head_reg[tid] <<= s.n_head_reg[tid]
                    s.head_valid[tid] <<= s.n_head_valid[tid]
                    s.sram_read_pending[tid] <<= s.n_sram_read_pending[tid]
                    s.head_seqnum[tid] <<= s.n_head_seqnum[tid]
                    s.count_per_tid[tid] <<= s.n_count_per_tid[tid]
