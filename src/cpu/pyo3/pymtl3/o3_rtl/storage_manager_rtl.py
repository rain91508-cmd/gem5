"""StorageManagerRTL — Fixed-depth linked-list SRAM manager with per-thread head/tail pointers.

RTL implementation of StorageManagerCL (o3/storage_manager_cl.py).

Provides a fixed-depth SRAM with per-thread singly-linked lists for all
frontend speculative structures: FTQ entries, hist_buf entries, cPred
checkpoints, RAS checkpoints, iPred checkpoints.

Global free list with O(1) operations for alloc, squash, release.

Design:
  - @update blocks compute next-state from current state + input pending buffers
  - @update_ff commits next-state to registers at clock edge
  - All read interfaces are combinational (same-cycle)
  - Write interfaces use RecvIfcRTL val/rdy handshake

Parameters
----------
cfg_depth : int
    Total capacity (must be power of 2).
cfg_num_threads : int
    Number of hardware threads.
entry_nbits : int
    Width of each entry data field (Bits).
cfg_support_squash_at_idx : bool
    If True (BPU mode): insert_after() and squash_to() are available.
    count[] is NOT maintained.
    If False (FTQ mode): count[] is maintained.
    push_back(), pop_front(), peek_front(), clear(), find_oldest_bpu_anchor() available.
cfg_max_allocs_per_cycle : int (default 1)
cfg_max_inserts_per_cycle : int (default 1, BPU mode only)
cfg_max_squashes_per_cycle : int (default 1, BPU mode only)
cfg_max_releases_per_cycle : int (default 1)
cfg_max_pops_per_cycle : int (default 1, FTQ mode only)
cfg_max_clears_per_cycle : int (default 1, FTQ mode only)
cfg_max_resets_per_cycle : int (default 1)
cfg_max_write_entries_per_cycle : int (default 1)

Interface
---------
Read (combinational — OutPort / InPort):
  - get_oldest_data[tid], get_oldest_valid[tid]
  - get_by_index_req/resp (InPort idx, OutPort data), always valid
  - is_full_out
  - is_empty_out[tid]
  - head_out[tid]
  - next_ptr_req/resp (InPort idx, OutPort ptr)
  - tail_out[tid]
  - free_head_out
  - count_out[tid] (FTQ mode only; read as 0 in BPU mode)
  - peek_front_data[tid], peek_front_valid[tid] (FTQ mode)
  - find_oldest_bpu_anchor_out[tid], find_oldest_bpu_anchor_valid[tid] (FTQ mode)
  - count_entries_req/resp (InPort tid, OutPort count, debug — O(N) walk)

Write (RecvIfcRTL val/rdy):
  - alloc_recv[i] + alloc_out_idx[i], alloc_out_valid[i]
  - push_back_recv[i] + push_back_out_idx[i], push_back_out_valid[i] (FTQ mode)
  - insert_after_recv[i] + insert_after_out_idx[i], insert_after_out_valid[i] (BPU mode)
  - release_head_recv[i]
  - squash_to_recv[i] (BPU mode)
  - write_entry_recv[i]
  - pop_front_recv[i] (FTQ mode)
  - clear_recv[i] (FTQ mode)
  - reset_recv[i]
"""

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL

from .interfaces.storage_manager_ifc_rtl import (
    mk_alloc_msg_bits,
    mk_push_back_msg_bits,
    mk_insert_after_msg_bits,
    mk_release_head_msg_bits,
    mk_squash_to_msg_bits,
    mk_write_entry_msg_bits,
    mk_pop_front_msg_bits,
    mk_clear_msg_bits,
    mk_reset_msg_bits,
)


class StorageManagerRTL(Component):
    """Fixed-depth linked-list SRAM manager with per-thread pointers (RTL)."""

    INVALID_SENTINEL = -1  # All-ones in ptr_bits

    def construct(
        s,
        cfg_depth,
        cfg_num_threads=1,
        entry_nbits=32,
        cfg_support_squash_at_idx=True,
        cfg_max_allocs_per_cycle=1,
        cfg_max_inserts_per_cycle=1,
        cfg_max_squashes_per_cycle=1,
        cfg_max_releases_per_cycle=1,
        cfg_max_pops_per_cycle=1,
        cfg_max_clears_per_cycle=1,
        cfg_max_resets_per_cycle=1,
        cfg_max_write_entries_per_cycle=1,
    ):
        # --- Validate parameters ---
        assert cfg_depth & (cfg_depth - 1) == 0, \
            f"StorageManagerRTL: depth={cfg_depth} must be power of 2"

        # Capture the mode flag for use inside @update.  We keep the
        # original cfg_max_* values (do not zero inserts/squashes in FTQ
        # mode) and instead gate their effect with support_squash.
        support_squash = cfg_support_squash_at_idx
        support_squash_bit = Bits1(1) if support_squash else Bits1(0)

        # PyMTL3 drops zero-length arrays during elaboration, which breaks
        # Verilog translation when an @update block indexes them.  Use
        # max(1, count) for the physical array length; the original count
        # still controls how many slots the logic actually processes.
        alloc_n = max(1, cfg_max_allocs_per_cycle)
        insert_n = max(1, cfg_max_inserts_per_cycle)
        squash_n = max(1, cfg_max_squashes_per_cycle)
        release_n = max(1, cfg_max_releases_per_cycle)
        pop_n = max(1, cfg_max_pops_per_cycle)
        clear_n = max(1, cfg_max_clears_per_cycle)
        reset_n = max(1, cfg_max_resets_per_cycle)
        write_n = max(1, cfg_max_write_entries_per_cycle)

        # --- Derived widths ---
        s.depth = cfg_depth
        s.num_threads = cfg_num_threads
        s.entry_nbits = entry_nbits

        # Compute bit widths using Python bit_length().  These assignments
        # live outside @update blocks, so they do not affect Verilog
        # translation; they are only evaluated once during construction.
        # The FV local-variable extractor understands .bit_length(), so this
        # form also gives the RTL-to-Z3 translator the correct widths.
        ptr_bits = max(1, (cfg_depth - 1).bit_length())
        tid_bits = max(1, (cfg_num_threads - 1).bit_length())
        count_bits = max(1, cfg_depth.bit_length())

        PtrType = mk_bits(ptr_bits)
        TidType = mk_bits(tid_bits)
        CountType = mk_bits(count_bits)
        EntryType = mk_bits(entry_nbits)

        # INVALID sentinel = all-ones in ptr_bits (kept as a Python int so
        # the RTL-to-Z3 translator can coerce it to the correct BitVec width)
        INVALID = (1 << ptr_bits) - 1

        # --- Message types ---
        AllocMsgBits = mk_alloc_msg_bits(tid_bits, entry_nbits)
        PushBackMsgBits = mk_push_back_msg_bits(tid_bits)
        InsertAfterMsgBits = mk_insert_after_msg_bits(tid_bits, ptr_bits, entry_nbits)
        ReleaseHeadMsgBits = mk_release_head_msg_bits(tid_bits)
        SquashToMsgBits = mk_squash_to_msg_bits(tid_bits, ptr_bits)
        WriteEntryMsgBits = mk_write_entry_msg_bits(ptr_bits, entry_nbits)
        PopFrontMsgBits = mk_pop_front_msg_bits(tid_bits)
        ClearMsgBits = mk_clear_msg_bits(tid_bits)
        ResetMsgBits = mk_reset_msg_bits(tid_bits)

        # ================================================================
        # Interface Ports
        # ================================================================

        # --- Write interfaces (RecvIfcRTL) ---
        s.alloc_recv = [RecvIfcRTL(AllocMsgBits) for _ in range(alloc_n)]
        s.push_back_recv = [RecvIfcRTL(PushBackMsgBits) for _ in range(alloc_n)]
        s.insert_after_recv = [RecvIfcRTL(InsertAfterMsgBits) for _ in range(insert_n)]
        s.release_head_recv = [RecvIfcRTL(ReleaseHeadMsgBits) for _ in range(release_n)]
        s.squash_to_recv = [RecvIfcRTL(SquashToMsgBits) for _ in range(squash_n)]
        s.write_entry_recv = [RecvIfcRTL(WriteEntryMsgBits) for _ in range(write_n)]
        s.pop_front_recv = [RecvIfcRTL(PopFrontMsgBits) for _ in range(pop_n)]
        s.clear_recv = [RecvIfcRTL(ClearMsgBits) for _ in range(clear_n)]
        s.reset_recv = [RecvIfcRTL(ResetMsgBits) for _ in range(reset_n)]

        # --- Write response ports (combinational) ---
        s.alloc_out_idx = [OutPort(PtrType) for _ in range(alloc_n)]
        s.alloc_out_valid = [OutPort(Bits1) for _ in range(alloc_n)]
        s.push_back_out_idx = [OutPort(PtrType) for _ in range(alloc_n)]
        s.push_back_out_valid = [OutPort(Bits1) for _ in range(alloc_n)]
        s.insert_after_out_idx = [OutPort(PtrType) for _ in range(insert_n)]
        s.insert_after_out_valid = [OutPort(Bits1) for _ in range(insert_n)]

        # --- Combinational read ports ---
        # Per-thread read outputs
        s.get_oldest_data = [OutPort(EntryType) for _ in range(cfg_num_threads)]
        s.get_oldest_valid = [OutPort(Bits1) for _ in range(cfg_num_threads)]
        s.is_empty_out = [OutPort(Bits1) for _ in range(cfg_num_threads)]
        s.head_out = [OutPort(PtrType) for _ in range(cfg_num_threads)]
        s.tail_out = [OutPort(PtrType) for _ in range(cfg_num_threads)]
        s.count_out = [OutPort(CountType) for _ in range(cfg_num_threads)]
        s.peek_front_data = [OutPort(EntryType) for _ in range(cfg_num_threads)]
        s.peek_front_valid = [OutPort(Bits1) for _ in range(cfg_num_threads)]
        s.find_oldest_bpu_anchor_out = [OutPort(EntryType) for _ in range(cfg_num_threads)]
        s.find_oldest_bpu_anchor_valid = [OutPort(Bits1) for _ in range(cfg_num_threads)]

        # Index-parameterized read ports
        s.get_by_index_req = InPort(PtrType)
        s.get_by_index_resp = OutPort(EntryType)
        s.next_ptr_req = InPort(PtrType)
        s.next_ptr_resp = OutPort(PtrType)

        # Global status
        s.is_full_out = OutPort(Bits1)
        s.free_head_out = OutPort(PtrType)

        # Debug / trace
        s.count_entries_req = InPort(TidType)
        s.count_entries_resp = OutPort(CountType)

        # ================================================================
        # Internal State Registers (_state_* — written by @update_ff)
        # ================================================================
        s.state_data = [Wire(EntryType) for _ in range(cfg_depth)]
        s.state_nxt_ptr = [Wire(PtrType) for _ in range(cfg_depth)]
        s.state_head = [Wire(PtrType) for _ in range(cfg_num_threads)]
        s.state_tail = [Wire(PtrType) for _ in range(cfg_num_threads)]
        s.state_count = [Wire(CountType) for _ in range(cfg_num_threads)]
        s.state_free_head = Wire(PtrType)

        # ================================================================
        # Next-State Wires (_next_* — computed by @update)
        # ================================================================
        s.next_data = [Wire(EntryType) for _ in range(cfg_depth)]
        s.next_nxt_ptr = [Wire(PtrType) for _ in range(cfg_depth)]
        s.next_head = [Wire(PtrType) for _ in range(cfg_num_threads)]
        s.next_tail = [Wire(PtrType) for _ in range(cfg_num_threads)]
        s.next_count = [Wire(CountType) for _ in range(cfg_num_threads)]
        s.next_free_head = Wire(PtrType)

        # Helper type for small unsigned counters used only inside @update.
        # PyMTL3 mk_bits produces a BitsN type that is fully synthesizable.
        SmallCountType = mk_bits(count_bits)

        # Per-update scratch arrays (must be declared outside @update so
        # Verilog translation sees them as fixed-size signals).
        s.free_entries = [Wire(PtrType) for _ in range(cfg_depth)]
        s.cancelled_flags = [Wire(Bits1) for _ in range(alloc_n)]

        # Bit-vector cancellation flags used only inside up_combine.
        # Declared as fixed-size Wire arrays outside @update so Verilog
        # translation sees them as assignable signals.
        s.pb_cancelled_bool = [Wire(Bits1) for _ in range(alloc_n)]
        s.alloc_cancelled_bool = [Wire(Bits1) for _ in range(alloc_n)]
        s.insert_cancelled_bool = [Wire(Bits1) for _ in range(insert_n)]

        # ================================================================
        # @update: combined rdy/responses + next-state computation
        # (Merged into one block to avoid cross-update wire bridging issues
        #  in PyMTL3: list[Wire] <-> scalar Wire across @update blocks can
        #  cause _resolve_value_connection errors.)
        #
        # Note: list comprehensions are only used in construct() for port /
        # register declarations; inside @update all collections are declared
        # as component wires below and accessed by index so that Verilog
        # translation succeeds.  Local Python lists of signals are not
        # translatable because the Verilog backend sees them as free
        # variables of Array type.
        # ================================================================
        # Input-pending buffers (component wires, sampled in @update)
        s.ap_val = [Wire(Bits1) for _ in range(alloc_n)]
        s.ap_tid = [Wire(TidType) for _ in range(alloc_n)]
        s.ap_data_valid = [Wire(Bits1) for _ in range(alloc_n)]
        s.ap_data = [Wire(EntryType) for _ in range(alloc_n)]

        s.pb_val = [Wire(Bits1) for _ in range(alloc_n)]
        s.pb_tid = [Wire(TidType) for _ in range(alloc_n)]

        s.ia_val = [Wire(Bits1) for _ in range(insert_n)]
        s.ia_tid = [Wire(TidType) for _ in range(insert_n)]
        s.ia_anchor = [Wire(PtrType) for _ in range(insert_n)]
        s.ia_data_valid = [Wire(Bits1) for _ in range(insert_n)]
        s.ia_data = [Wire(EntryType) for _ in range(insert_n)]

        s.we_val = [Wire(Bits1) for _ in range(write_n)]
        s.we_idx = [Wire(PtrType) for _ in range(write_n)]
        s.we_data = [Wire(EntryType) for _ in range(write_n)]

        s.sq_val = [Wire(Bits1) for _ in range(squash_n)]
        s.sq_tid = [Wire(TidType) for _ in range(squash_n)]
        s.sq_anchor = [Wire(PtrType) for _ in range(squash_n)]

        s.rh_val = [Wire(Bits1) for _ in range(release_n)]
        s.rh_tid = [Wire(TidType) for _ in range(release_n)]

        s.pp_val = [Wire(Bits1) for _ in range(pop_n)]
        s.pp_tid = [Wire(TidType) for _ in range(pop_n)]

        s.pc_val = [Wire(Bits1) for _ in range(clear_n)]
        s.pc_tid = [Wire(TidType) for _ in range(clear_n)]

        s.prst_val = [Wire(Bits1) for _ in range(reset_n)]
        s.prst_reset_all = [Wire(Bits1) for _ in range(reset_n)]
        s.prst_tid = [Wire(TidType) for _ in range(reset_n)]

        # Free-entry assignment results
        s.alloc_idx = [Wire(PtrType) for _ in range(alloc_n)]
        s.pb_idx = [Wire(PtrType) for _ in range(alloc_n)]
        s.ia_idx = [Wire(PtrType) for _ in range(insert_n)]

        # Next-state scratch arrays (separate from the committed s.next_* wires)
        s.tmp_head = [Wire(PtrType) for _ in range(cfg_num_threads)]
        s.tmp_tail = [Wire(PtrType) for _ in range(cfg_num_threads)]
        s.tmp_count = [Wire(CountType) for _ in range(cfg_num_threads)]
        s.tmp_nxt_ptr = [Wire(PtrType) for _ in range(cfg_depth)]
        s.tmp_data = [Wire(EntryType) for _ in range(cfg_depth)]

        @update
        def up_combine():
            # --- Step 0: Read input pending signals ---
            for i in range(cfg_max_allocs_per_cycle):
                s.ap_val[i] @= s.alloc_recv[i].val
                s.ap_tid[i] @= s.alloc_recv[i].msg.tid
                s.ap_data_valid[i] @= s.alloc_recv[i].msg.data_valid
                s.ap_data[i] @= s.alloc_recv[i].msg.data

            for i in range(cfg_max_allocs_per_cycle):
                s.pb_val[i] @= s.push_back_recv[i].val
                s.pb_tid[i] @= s.push_back_recv[i].msg.tid

            for i in range(cfg_max_inserts_per_cycle):
                s.ia_val[i] @= s.insert_after_recv[i].val
                s.ia_tid[i] @= s.insert_after_recv[i].msg.tid
                s.ia_anchor[i] @= s.insert_after_recv[i].msg.anchor_idx
                s.ia_data_valid[i] @= s.insert_after_recv[i].msg.data_valid
                s.ia_data[i] @= s.insert_after_recv[i].msg.data

            for i in range(cfg_max_write_entries_per_cycle):
                s.we_val[i] @= s.write_entry_recv[i].val
                s.we_idx[i] @= s.write_entry_recv[i].msg.idx
                s.we_data[i] @= s.write_entry_recv[i].msg.data

            for i in range(cfg_max_squashes_per_cycle):
                s.sq_val[i] @= s.squash_to_recv[i].val
                s.sq_tid[i] @= s.squash_to_recv[i].msg.tid
                s.sq_anchor[i] @= s.squash_to_recv[i].msg.anchor_idx

            for i in range(cfg_max_releases_per_cycle):
                s.rh_val[i] @= s.release_head_recv[i].val
                s.rh_tid[i] @= s.release_head_recv[i].msg.tid

            for i in range(cfg_max_pops_per_cycle):
                s.pp_val[i] @= s.pop_front_recv[i].val
                s.pp_tid[i] @= s.pop_front_recv[i].msg.tid

            for i in range(cfg_max_clears_per_cycle):
                s.pc_val[i] @= s.clear_recv[i].val
                s.pc_tid[i] @= s.clear_recv[i].msg.tid

            for i in range(cfg_max_resets_per_cycle):
                s.prst_val[i] @= s.reset_recv[i].val
                s.prst_reset_all[i] @= s.reset_recv[i].msg.reset_all
                s.prst_tid[i] @= s.reset_recv[i].msg.tid

            # --- Step 1: Collect free entries from the free list ---
            # Use the pre-allocated scratch array and a SmallCountType counter
            # to avoid list comprehensions / append inside @update.
            total_free = SmallCountType(0)
            curr = s.state_free_head
            for fi in range(cfg_depth):
                s.free_entries[fi] @= INVALID
            for _ in range(cfg_depth):
                if curr != INVALID:
                    s.free_entries[trunc(total_free, ptr_bits)] @= curr
                    total_free = total_free + SmallCountType(1)
                    curr = s.state_nxt_ptr[curr]

            # --- Step 2: Assign free entries to operations ---
            assign_ptr = SmallCountType(0)

            # Per-operation-type assignments
            for i in range(cfg_max_allocs_per_cycle):
                s.alloc_idx[i] @= INVALID
                if assign_ptr < total_free:
                    s.alloc_idx[i] @= s.free_entries[trunc(assign_ptr, ptr_bits)]
                    assign_ptr = assign_ptr + SmallCountType(1)

            for i in range(cfg_max_allocs_per_cycle):
                s.pb_idx[i] @= INVALID
                if assign_ptr < total_free:
                    s.pb_idx[i] @= s.free_entries[trunc(assign_ptr, ptr_bits)]
                    assign_ptr = assign_ptr + SmallCountType(1)

            for i in range(cfg_max_inserts_per_cycle):
                s.ia_idx[i] @= INVALID
                if assign_ptr < total_free:
                    s.ia_idx[i] @= s.free_entries[trunc(assign_ptr, ptr_bits)]
                    assign_ptr = assign_ptr + SmallCountType(1)

            # --- Step 3: Drive rdy signals and response ports ---
            # Loop over the physical array length so unused slots (created
            # when a cfg_max_* is 0) are driven to a safe default.
            for i in range(alloc_n):
                active = Bits1(1) if (i < cfg_max_allocs_per_cycle) else Bits1(0)
                has_entry = active & (s.alloc_idx[i] != INVALID)
                rdy = Bits1(1) if has_entry else Bits1(0)
                s.alloc_recv[i].rdy @= rdy
                s.alloc_out_valid[i] @= rdy
                s.alloc_out_idx[i] @= s.alloc_idx[i]

            for i in range(alloc_n):
                active = Bits1(1) if (i < cfg_max_allocs_per_cycle) else Bits1(0)
                has_entry = active & (s.pb_idx[i] != INVALID)
                rdy = Bits1(1) if has_entry else Bits1(0)
                s.push_back_recv[i].rdy @= rdy
                s.push_back_out_valid[i] @= rdy
                s.push_back_out_idx[i] @= s.pb_idx[i]

            for i in range(insert_n):
                active = support_squash_bit & (Bits1(1) if (i < cfg_max_inserts_per_cycle) else Bits1(0))
                has_entry = active & (s.ia_idx[i] != INVALID)
                rdy = Bits1(1) if has_entry else Bits1(0)
                s.insert_after_recv[i].rdy @= rdy
                s.insert_after_out_valid[i] @= rdy
                s.insert_after_out_idx[i] @= s.ia_idx[i]

            for i in range(release_n):
                active = Bits1(1) if (i < cfg_max_releases_per_cycle) else Bits1(0)
                s.release_head_recv[i].rdy @= active
            for i in range(squash_n):
                active = support_squash_bit & (Bits1(1) if (i < cfg_max_squashes_per_cycle) else Bits1(0))
                s.squash_to_recv[i].rdy @= active
            for i in range(write_n):
                active = Bits1(1) if (i < cfg_max_write_entries_per_cycle) else Bits1(0)
                s.write_entry_recv[i].rdy @= active
            for i in range(pop_n):
                active = Bits1(1) if (i < cfg_max_pops_per_cycle) else Bits1(0)
                s.pop_front_recv[i].rdy @= active
            for i in range(clear_n):
                active = Bits1(1) if (i < cfg_max_clears_per_cycle) else Bits1(0)
                s.clear_recv[i].rdy @= active
            for i in range(reset_n):
                active = Bits1(1) if (i < cfg_max_resets_per_cycle) else Bits1(0)
                s.reset_recv[i].rdy @= active

            s.is_full_out @= Bits1(1) if (total_free == SmallCountType(0)) else Bits1(0)

            # --- Step 4: Initialize next-state from current state ---
            nxt_free_head = s.state_free_head
            for t in range(cfg_num_threads):
                s.tmp_head[t] @= s.state_head[t]
                s.tmp_tail[t] @= s.state_tail[t]
                s.tmp_count[t] @= s.state_count[t]
            for i in range(cfg_depth):
                s.tmp_nxt_ptr[i] @= s.state_nxt_ptr[i]
                s.tmp_data[i] @= s.state_data[i]

            # --- Step 5a/5b: Cancel operations for squashed threads ---
            # Use pre-declared scratch arrays to avoid list comprehensions.
            for bi in range(cfg_max_allocs_per_cycle):
                s.cancelled_flags[bi] @= Bits1(0)
            for si in range(cfg_max_squashes_per_cycle):
                if s.sq_val[si]:
                    sq_thread = s.sq_tid[si]
                    for bi in range(cfg_max_allocs_per_cycle):
                        if s.pb_val[bi] & (s.pb_tid[bi] == sq_thread):
                            s.cancelled_flags[bi] @= Bits1(1)

            for i in range(cfg_max_allocs_per_cycle):
                s.pb_cancelled_bool[i] @= Bits1(1) if (s.cancelled_flags[i] != Bits1(0)) else Bits1(0)

            for ai in range(cfg_max_allocs_per_cycle):
                s.cancelled_flags[ai] @= Bits1(0)
            for si in range(cfg_max_squashes_per_cycle):
                if s.sq_val[si]:
                    sq_thread = s.sq_tid[si]
                    for ai in range(cfg_max_allocs_per_cycle):
                        if s.ap_val[ai] & (s.ap_tid[ai] == sq_thread):
                            s.cancelled_flags[ai] @= Bits1(1)

            for i in range(cfg_max_allocs_per_cycle):
                s.alloc_cancelled_bool[i] @= Bits1(1) if (s.cancelled_flags[i] != Bits1(0)) else Bits1(0)

            for ii in range(cfg_max_inserts_per_cycle):
                s.insert_cancelled_bool[ii] @= Bits1(0)
            for si in range(cfg_max_squashes_per_cycle):
                if s.sq_val[si]:
                    sq_thread = s.sq_tid[si]
                    for ii in range(cfg_max_inserts_per_cycle):
                        if s.ia_val[ii] & (s.ia_tid[ii] == sq_thread):
                            s.insert_cancelled_bool[ii] @= Bits1(1)

            # --- Step 6: Process pending allocs ---
            # CL model does NOT cancel allocs for squashed threads (Step 0b was
            # removed from _compute_next). The squash_to operation (Step 10)
            # already frees entries after the anchor, which includes any
            # newly-allocated entries for the squashed thread.
            for i in range(cfg_max_allocs_per_cycle):
                if s.ap_val[i]:
                    tid = s.ap_tid[i]
                    idx = s.alloc_idx[i]
                    data_v = s.ap_data_valid[i]
                    data = s.ap_data[i]

                    nxt_free_head = s.tmp_nxt_ptr[idx]
                    if data_v:
                        s.tmp_data[idx] @= data
                    s.tmp_nxt_ptr[idx] @= INVALID
                    if s.tmp_head[tid] != INVALID:
                        s.tmp_nxt_ptr[s.tmp_tail[tid]] @= idx
                    else:
                        s.tmp_head[tid] @= idx
                    s.tmp_tail[tid] @= idx
                    if support_squash_bit == Bits1(0):
                        s.tmp_count[tid] @= s.tmp_count[tid] + CountType(1)

            # --- Step 7: Process pending push_backs ---
            # CL model cancels push_backs for squashed threads (Step 0a),
            # then skips cancelled ones. Process only NON-cancelled push_backs.
            for i in range(cfg_max_allocs_per_cycle):
                if s.pb_val[i] & (Bits1(1) if (s.pb_cancelled_bool[i] == Bits1(0)) else Bits1(0)):
                    tid = s.pb_tid[i]
                    idx = s.pb_idx[i]

                    nxt_free_head = s.tmp_nxt_ptr[idx]
                    s.tmp_nxt_ptr[idx] @= INVALID
                    if s.tmp_head[tid] != INVALID:
                        s.tmp_nxt_ptr[s.tmp_tail[tid]] @= idx
                    else:
                        s.tmp_head[tid] @= idx
                    s.tmp_tail[tid] @= idx
                    if support_squash_bit == Bits1(0):
                        s.tmp_count[tid] @= s.tmp_count[tid] + CountType(1)

            # --- Step 8: Process pending inserts ---
            # CL model does NOT cancel inserts for squashed threads (Step 0b was
            # removed from _compute_next). Same reasoning as allocs.
            for i in range(cfg_max_inserts_per_cycle):
                if support_squash_bit & s.ia_val[i]:
                    tid = s.ia_tid[i]
                    anchor_idx = s.ia_anchor[i]
                    new_idx = s.ia_idx[i]
                    data_v = s.ia_data_valid[i]
                    data = s.ia_data[i]

                    nxt_free_head = s.tmp_nxt_ptr[new_idx]
                    if data_v:
                        s.tmp_data[new_idx] @= data
                    if (anchor_idx == INVALID) | (s.tmp_head[tid] == INVALID):
                        old_head = s.tmp_head[tid]
                        s.tmp_nxt_ptr[new_idx] @= old_head
                        s.tmp_head[tid] @= new_idx
                        if s.tmp_tail[tid] == INVALID:
                            s.tmp_tail[tid] @= new_idx
                    else:
                        old_next = s.tmp_nxt_ptr[anchor_idx]
                        s.tmp_nxt_ptr[new_idx] @= old_next
                        s.tmp_nxt_ptr[anchor_idx] @= new_idx
                        if s.tmp_tail[tid] == anchor_idx:
                            s.tmp_tail[tid] @= new_idx
                    if support_squash_bit == Bits1(0):
                        s.tmp_count[tid] @= s.tmp_count[tid] + CountType(1)

            # --- Step 9: Process pending write_entries ---
            for i in range(cfg_max_write_entries_per_cycle):
                if s.we_val[i]:
                    s.tmp_data[s.we_idx[i]] @= s.we_data[i]

            # --- Step 10: Execute pending squashes ---
            for i in range(cfg_max_squashes_per_cycle):
                if support_squash_bit & s.sq_val[i]:
                    tid = s.sq_tid[i]
                    anchor_idx = s.sq_anchor[i]
                    if (s.tmp_head[tid] != INVALID) & (anchor_idx != INVALID):
                        saved_next = s.tmp_nxt_ptr[anchor_idx]
                        if saved_next != INVALID:
                            old_tail = s.tmp_tail[tid]
                            s.tmp_tail[tid] @= anchor_idx
                            s.tmp_nxt_ptr[anchor_idx] @= INVALID
                            s.tmp_nxt_ptr[old_tail] @= nxt_free_head
                            nxt_free_head = saved_next

            # --- Step 11: Execute pending release_heads ---
            for i in range(cfg_max_releases_per_cycle):
                if s.rh_val[i]:
                    tid = s.rh_tid[i]
                    if s.tmp_head[tid] != INVALID:
                        old = s.tmp_head[tid]
                        s.tmp_head[tid] @= s.tmp_nxt_ptr[old]
                        s.tmp_nxt_ptr[old] @= nxt_free_head
                        nxt_free_head = old
                        s.tmp_data[old] @= EntryType(0)
                        if s.tmp_head[tid] == INVALID:
                            s.tmp_tail[tid] @= INVALID
                        if support_squash_bit == Bits1(0):
                            s.tmp_count[tid] @= s.tmp_count[tid] - CountType(1)

            # --- Step 12: Execute pending pop_fronts ---
            for i in range(cfg_max_pops_per_cycle):
                if s.pp_val[i]:
                    tid = s.pp_tid[i]
                    if s.tmp_head[tid] != INVALID:
                        idx = s.tmp_head[tid]
                        s.tmp_head[tid] @= s.tmp_nxt_ptr[idx]
                        if s.tmp_head[tid] == INVALID:
                            s.tmp_tail[tid] @= INVALID
                        s.tmp_nxt_ptr[idx] @= nxt_free_head
                        nxt_free_head = idx
                        s.tmp_data[idx] @= EntryType(0)
                        if support_squash_bit == Bits1(0):
                            s.tmp_count[tid] @= s.tmp_count[tid] - CountType(1)

            # --- Step 13: Execute pending clears ---
            for i in range(cfg_max_clears_per_cycle):
                if s.pc_val[i]:
                    tid = s.pc_tid[i]
                    idx = s.tmp_head[tid]
                    for _ in range(cfg_depth):
                        if idx != INVALID:
                            next_idx = s.tmp_nxt_ptr[idx]
                            s.tmp_nxt_ptr[idx] @= nxt_free_head
                            nxt_free_head = idx
                            s.tmp_data[idx] @= EntryType(0)
                            idx = next_idx
                    s.tmp_head[tid] @= INVALID
                    s.tmp_tail[tid] @= INVALID
                    if support_squash_bit == Bits1(0):
                        s.tmp_count[tid] @= CountType(0)

            # --- Step 14: Execute pending resets ---
            for i in range(cfg_max_resets_per_cycle):
                if s.prst_val[i]:
                    reset_all = s.prst_reset_all[i]
                    rst_tid = s.prst_tid[i]
                    if reset_all:
                        for t in range(cfg_num_threads):
                            curr = s.tmp_head[t]
                            for _ in range(cfg_depth):
                                if curr != INVALID:
                                    next_curr = s.tmp_nxt_ptr[curr]
                                    s.tmp_nxt_ptr[curr] @= nxt_free_head
                                    nxt_free_head = curr
                                    s.tmp_data[curr] @= EntryType(0)
                                    curr = next_curr
                            s.tmp_head[t] @= INVALID
                            s.tmp_tail[t] @= INVALID
                            if support_squash_bit == Bits1(0):
                                s.tmp_count[t] @= CountType(0)
                    else:
                        curr = s.tmp_head[rst_tid]
                        for _ in range(cfg_depth):
                            if curr != INVALID:
                                next_curr = s.tmp_nxt_ptr[curr]
                                s.tmp_nxt_ptr[curr] @= nxt_free_head
                                nxt_free_head = curr
                                s.tmp_data[curr] @= EntryType(0)
                                curr = next_curr
                        s.tmp_head[rst_tid] @= INVALID
                        s.tmp_tail[rst_tid] @= INVALID
                        if support_squash_bit == Bits1(0):
                            s.tmp_count[rst_tid] @= CountType(0)

            # --- Step 15: Write next-state to wires ---
            s.next_free_head @= nxt_free_head
            for t in range(cfg_num_threads):
                s.next_head[t] @= s.tmp_head[t]
                s.next_tail[t] @= s.tmp_tail[t]
                s.next_count[t] @= s.tmp_count[t]
            for i in range(cfg_depth):
                s.next_nxt_ptr[i] @= s.tmp_nxt_ptr[i]
                s.next_data[i] @= s.tmp_data[i]

        # ================================================================
        # @update: combinational read methods (reads from next_* wires)
        # ================================================================
        @update
        def up_reads():
            # --- get_oldest[tid] ---
            for t in range(cfg_num_threads):
                h = s.next_head[t]
                if h != INVALID:
                    s.get_oldest_data[t] @= s.next_data[h]
                    s.get_oldest_valid[t] @= Bits1(1)
                else:
                    s.get_oldest_data[t] @= EntryType(0)
                    s.get_oldest_valid[t] @= Bits1(0)

            # --- get_by_index ---
            s.get_by_index_resp @= s.next_data[s.get_by_index_req]

            # --- is_empty[tid] ---
            for t in range(cfg_num_threads):
                s.is_empty_out[t] @= Bits1(1) if (s.next_head[t] == INVALID) else Bits1(0)

            # --- head[tid] ---
            for t in range(cfg_num_threads):
                s.head_out[t] @= s.next_head[t]

            # --- next_ptr ---
            s.next_ptr_resp @= s.next_nxt_ptr[s.next_ptr_req]

            # --- tail[tid] ---
            for t in range(cfg_num_threads):
                s.tail_out[t] @= s.next_tail[t]

            # --- free_head ---
            s.free_head_out @= s.next_free_head

            # --- count[tid] ---
            for t in range(cfg_num_threads):
                if support_squash_bit == Bits1(1):
                    s.count_out[t] @= CountType(0)
                else:
                    s.count_out[t] @= s.next_count[t]

            # --- peek_front[tid] ---
            for t in range(cfg_num_threads):
                if support_squash_bit == Bits1(1):
                    s.peek_front_data[t] @= EntryType(0)
                    s.peek_front_valid[t] @= Bits1(0)
                else:
                    h = s.next_head[t]
                    if h != INVALID:
                        s.peek_front_data[t] @= s.next_data[h]
                        s.peek_front_valid[t] @= Bits1(1)
                    else:
                        s.peek_front_data[t] @= EntryType(0)
                        s.peek_front_valid[t] @= Bits1(0)

            # --- find_oldest_bpu_anchor[tid] ---
            for t in range(cfg_num_threads):
                if support_squash_bit == Bits1(1):
                    s.find_oldest_bpu_anchor_valid[t] @= Bits1(0)
                    s.find_oldest_bpu_anchor_out[t] @= EntryType(0)
                else:
                    h = s.next_head[t]
                    if h != INVALID:
                        s.find_oldest_bpu_anchor_out[t] @= s.next_data[h]
                        s.find_oldest_bpu_anchor_valid[t] @= Bits1(1)
                    else:
                        s.find_oldest_bpu_anchor_out[t] @= EntryType(0)
                        s.find_oldest_bpu_anchor_valid[t] @= Bits1(0)

            # --- count_entries[tid] (debug, O(N) walk) ---
            tid = s.count_entries_req
            cnt = CountType(0)
            curr = s.next_head[tid]
            for _ in range(cfg_depth):
                if curr != INVALID:
                    cnt = cnt + CountType(1)
                    curr = s.next_nxt_ptr[curr]
            s.count_entries_resp @= cnt

        # ================================================================
        # @update_ff: commit next-state to state registers
        # ================================================================
        @update_ff
        def up_commit():
            if s.reset:
                # Reset: free list = 0->1->2->...->N-1->INVALID
                s.state_free_head <<= PtrType(0)
                for i in range(cfg_depth):
                    s.state_data[i] <<= EntryType(0)
                    if i < cfg_depth - 1:
                        s.state_nxt_ptr[i] <<= PtrType(i + 1)
                    else:
                        s.state_nxt_ptr[i] <<= INVALID
                for t in range(cfg_num_threads):
                    s.state_head[t] <<= INVALID
                    s.state_tail[t] <<= INVALID
                    s.state_count[t] <<= CountType(0)
            else:
                for i in range(cfg_depth):
                    s.state_data[i] <<= s.next_data[i]
                    s.state_nxt_ptr[i] <<= s.next_nxt_ptr[i]
                for t in range(cfg_num_threads):
                    s.state_head[t] <<= s.next_head[t]
                    s.state_tail[t] <<= s.next_tail[t]
                    s.state_count[t] <<= s.next_count[t]
                s.state_free_head <<= s.next_free_head
