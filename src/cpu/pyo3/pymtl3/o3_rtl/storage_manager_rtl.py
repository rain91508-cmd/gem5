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
        if not cfg_support_squash_at_idx:
            cfg_max_inserts_per_cycle = 0
            cfg_max_squashes_per_cycle = 0

        # --- Derived widths ---
        s.depth = cfg_depth
        s.num_threads = cfg_num_threads
        s.entry_nbits = entry_nbits

        ptr_bits = max(1, (cfg_depth - 1).bit_length())
        tid_bits = max(1, (cfg_num_threads - 1).bit_length())
        count_bits = max(1, (cfg_depth).bit_length())

        PtrType = mk_bits(ptr_bits)
        TidType = mk_bits(tid_bits)
        CountType = mk_bits(count_bits)
        EntryType = mk_bits(entry_nbits)

        # INVALID sentinel = all-ones in ptr_bits
        INVALID = PtrType(s.INVALID_SENTINEL)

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
        s.alloc_recv = [RecvIfcRTL(AllocMsgBits) for _ in range(cfg_max_allocs_per_cycle)]
        s.push_back_recv = [RecvIfcRTL(PushBackMsgBits) for _ in range(cfg_max_allocs_per_cycle)]
        s.insert_after_recv = [RecvIfcRTL(InsertAfterMsgBits) for _ in range(cfg_max_inserts_per_cycle)]
        s.release_head_recv = [RecvIfcRTL(ReleaseHeadMsgBits) for _ in range(cfg_max_releases_per_cycle)]
        s.squash_to_recv = [RecvIfcRTL(SquashToMsgBits) for _ in range(cfg_max_squashes_per_cycle)]
        s.write_entry_recv = [RecvIfcRTL(WriteEntryMsgBits) for _ in range(cfg_max_write_entries_per_cycle)]
        s.pop_front_recv = [RecvIfcRTL(PopFrontMsgBits) for _ in range(cfg_max_pops_per_cycle)]
        s.clear_recv = [RecvIfcRTL(ClearMsgBits) for _ in range(cfg_max_clears_per_cycle)]
        s.reset_recv = [RecvIfcRTL(ResetMsgBits) for _ in range(cfg_max_resets_per_cycle)]

        # --- Write response ports (combinational) ---
        s.alloc_out_idx = [OutPort(PtrType) for _ in range(cfg_max_allocs_per_cycle)]
        s.alloc_out_valid = [OutPort(Bits1) for _ in range(cfg_max_allocs_per_cycle)]
        s.push_back_out_idx = [OutPort(PtrType) for _ in range(cfg_max_allocs_per_cycle)]
        s.push_back_out_valid = [OutPort(Bits1) for _ in range(cfg_max_allocs_per_cycle)]
        s.insert_after_out_idx = [OutPort(PtrType) for _ in range(cfg_max_inserts_per_cycle)]
        s.insert_after_out_valid = [OutPort(Bits1) for _ in range(cfg_max_inserts_per_cycle)]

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

        # ================================================================
        # @update: combined rdy/responses + next-state computation
        # (Merged into one block to avoid cross-update wire bridging issues
        #  in PyMTL3: list[Wire] <-> scalar Wire across @update blocks can
        #  cause _resolve_value_connection errors.)
        # ================================================================
        @update
        def up_combine():
            # --- Step 0: Read input pending signals ---
            ap_val = [s.alloc_recv[i].val for i in range(cfg_max_allocs_per_cycle)]
            ap_tid = [s.alloc_recv[i].msg.tid for i in range(cfg_max_allocs_per_cycle)]
            ap_data_valid = [s.alloc_recv[i].msg.data_valid for i in range(cfg_max_allocs_per_cycle)]
            ap_data = [s.alloc_recv[i].msg.data for i in range(cfg_max_allocs_per_cycle)]

            pb_val = [s.push_back_recv[i].val for i in range(cfg_max_allocs_per_cycle)]
            pb_tid = [s.push_back_recv[i].msg.tid for i in range(cfg_max_allocs_per_cycle)]

            ia_val = [s.insert_after_recv[i].val for i in range(cfg_max_inserts_per_cycle)]
            ia_tid = [s.insert_after_recv[i].msg.tid for i in range(cfg_max_inserts_per_cycle)]
            ia_anchor = [s.insert_after_recv[i].msg.anchor_idx for i in range(cfg_max_inserts_per_cycle)]
            ia_data_valid = [s.insert_after_recv[i].msg.data_valid for i in range(cfg_max_inserts_per_cycle)]
            ia_data = [s.insert_after_recv[i].msg.data for i in range(cfg_max_inserts_per_cycle)]

            we_val = [s.write_entry_recv[i].val for i in range(cfg_max_write_entries_per_cycle)]
            we_idx = [s.write_entry_recv[i].msg.idx for i in range(cfg_max_write_entries_per_cycle)]
            we_data = [s.write_entry_recv[i].msg.data for i in range(cfg_max_write_entries_per_cycle)]

            sq_val = [s.squash_to_recv[i].val for i in range(cfg_max_squashes_per_cycle)]
            sq_tid = [s.squash_to_recv[i].msg.tid for i in range(cfg_max_squashes_per_cycle)]
            sq_anchor = [s.squash_to_recv[i].msg.anchor_idx for i in range(cfg_max_squashes_per_cycle)]

            rh_val = [s.release_head_recv[i].val for i in range(cfg_max_releases_per_cycle)]
            rh_tid = [s.release_head_recv[i].msg.tid for i in range(cfg_max_releases_per_cycle)]

            pp_val = [s.pop_front_recv[i].val for i in range(cfg_max_pops_per_cycle)]
            pp_tid = [s.pop_front_recv[i].msg.tid for i in range(cfg_max_pops_per_cycle)]

            pc_val = [s.clear_recv[i].val for i in range(cfg_max_clears_per_cycle)]
            pc_tid = [s.clear_recv[i].msg.tid for i in range(cfg_max_clears_per_cycle)]

            prst_val = [s.reset_recv[i].val for i in range(cfg_max_resets_per_cycle)]
            prst_reset_all = [s.reset_recv[i].msg.reset_all for i in range(cfg_max_resets_per_cycle)]
            prst_tid = [s.reset_recv[i].msg.tid for i in range(cfg_max_resets_per_cycle)]

            # --- Step 1: Collect free entries from the free list ---
            free_entries = []
            curr = s.state_free_head
            for _ in range(cfg_depth):
                if curr == INVALID:
                    break
                free_entries.append(curr)
                curr = s.state_nxt_ptr[curr]

            # --- Step 2: Assign free entries to operations ---
            assign_ptr = 0
            total_free = len(free_entries)

            # Per-operation-type assignments
            alloc_idx = [INVALID] * cfg_max_allocs_per_cycle
            for i in range(cfg_max_allocs_per_cycle):
                if assign_ptr < total_free:
                    alloc_idx[i] = free_entries[assign_ptr]
                    assign_ptr += 1

            pb_idx = [INVALID] * cfg_max_allocs_per_cycle
            for i in range(cfg_max_allocs_per_cycle):
                if assign_ptr < total_free:
                    pb_idx[i] = free_entries[assign_ptr]
                    assign_ptr += 1

            ia_idx = [INVALID] * cfg_max_inserts_per_cycle
            for i in range(cfg_max_inserts_per_cycle):
                if assign_ptr < total_free:
                    ia_idx[i] = free_entries[assign_ptr]
                    assign_ptr += 1

            # --- Step 3: Drive rdy signals and response ports ---
            for i in range(cfg_max_allocs_per_cycle):
                has_entry = (alloc_idx[i] != INVALID)
                rdy = Bits1(1) if has_entry else Bits1(0)
                s.alloc_recv[i].rdy @= rdy
                s.alloc_out_valid[i] @= rdy
                s.alloc_out_idx[i] @= alloc_idx[i]

            for i in range(cfg_max_allocs_per_cycle):
                has_entry = (pb_idx[i] != INVALID)
                rdy = Bits1(1) if has_entry else Bits1(0)
                s.push_back_recv[i].rdy @= rdy
                s.push_back_out_valid[i] @= rdy
                s.push_back_out_idx[i] @= pb_idx[i]

            for i in range(cfg_max_inserts_per_cycle):
                has_entry = (ia_idx[i] != INVALID)
                rdy = Bits1(1) if has_entry else Bits1(0)
                s.insert_after_recv[i].rdy @= rdy
                s.insert_after_out_valid[i] @= rdy
                s.insert_after_out_idx[i] @= ia_idx[i]

            for i in range(cfg_max_releases_per_cycle):
                s.release_head_recv[i].rdy @= Bits1(1)
            for i in range(cfg_max_squashes_per_cycle):
                s.squash_to_recv[i].rdy @= Bits1(1)
            for i in range(cfg_max_write_entries_per_cycle):
                s.write_entry_recv[i].rdy @= Bits1(1)
            for i in range(cfg_max_pops_per_cycle):
                s.pop_front_recv[i].rdy @= Bits1(1)
            for i in range(cfg_max_clears_per_cycle):
                s.clear_recv[i].rdy @= Bits1(1)
            for i in range(cfg_max_resets_per_cycle):
                s.reset_recv[i].rdy @= Bits1(1)

            s.is_full_out @= Bits1(1) if (total_free == 0) else Bits1(0)

            # --- Step 4: Initialize next-state from current state ---
            nxt_head = [s.state_head[t] for t in range(cfg_num_threads)]
            nxt_tail = [s.state_tail[t] for t in range(cfg_num_threads)]
            nxt_count = [s.state_count[t] for t in range(cfg_num_threads)]
            nxt_free_head = s.state_free_head
            nxt_nxt_ptr = [s.state_nxt_ptr[i] for i in range(cfg_depth)]
            nxt_data = [s.state_data[i] for i in range(cfg_depth)]

            # --- Step 5a: Cancel push_backs for squashed threads ---
            pb_cancelled = [False] * cfg_max_allocs_per_cycle
            for si in range(cfg_max_squashes_per_cycle):
                if sq_val[si]:
                    sq_thread = sq_tid[si]
                    for bi in range(cfg_max_allocs_per_cycle):
                        if pb_val[bi] and (pb_tid[bi] == sq_thread):
                            pb_cancelled[bi] = True

            # --- Step 5b: Cancel allocs/inserts for squashed threads ---
            alloc_cancelled = [False] * cfg_max_allocs_per_cycle
            for si in range(cfg_max_squashes_per_cycle):
                if sq_val[si]:
                    sq_thread = sq_tid[si]
                    for ai in range(cfg_max_allocs_per_cycle):
                        if ap_val[ai] and (ap_tid[ai] == sq_thread):
                            alloc_cancelled[ai] = True

            insert_cancelled = [False] * cfg_max_inserts_per_cycle
            for si in range(cfg_max_squashes_per_cycle):
                if sq_val[si]:
                    sq_thread = sq_tid[si]
                    for ii in range(cfg_max_inserts_per_cycle):
                        if ia_val[ii] and (ia_tid[ii] == sq_thread):
                            insert_cancelled[ii] = True

            # --- Step 6: Process pending allocs ---
            for i in range(cfg_max_allocs_per_cycle):
                if ap_val[i] and not alloc_cancelled[i]:
                    tid = ap_tid[i]
                    idx = alloc_idx[i]
                    data_v = ap_data_valid[i]
                    data = ap_data[i]

                    nxt_free_head = nxt_nxt_ptr[idx]
                    if data_v:
                        nxt_data[idx] = data
                    nxt_nxt_ptr[idx] = INVALID
                    if nxt_head[tid] != INVALID:
                        nxt_nxt_ptr[nxt_tail[tid]] = idx
                    else:
                        nxt_head[tid] = idx
                    nxt_tail[tid] = idx
                    if not cfg_support_squash_at_idx:
                        nxt_count[tid] = nxt_count[tid] + CountType(1)

            # --- Step 7: Process pending push_backs ---
            for i in range(cfg_max_allocs_per_cycle):
                if pb_val[i] and not pb_cancelled[i]:
                    tid = pb_tid[i]
                    idx = pb_idx[i]

                    nxt_free_head = nxt_nxt_ptr[idx]
                    nxt_nxt_ptr[idx] = INVALID
                    if nxt_head[tid] != INVALID:
                        nxt_nxt_ptr[nxt_tail[tid]] = idx
                    else:
                        nxt_head[tid] = idx
                    nxt_tail[tid] = idx
                    if not cfg_support_squash_at_idx:
                        nxt_count[tid] = nxt_count[tid] + CountType(1)

            # --- Step 8: Process pending inserts ---
            for i in range(cfg_max_inserts_per_cycle):
                if ia_val[i] and not insert_cancelled[i]:
                    tid = ia_tid[i]
                    anchor_idx = ia_anchor[i]
                    new_idx = ia_idx[i]
                    data_v = ia_data_valid[i]
                    data = ia_data[i]

                    nxt_free_head = nxt_nxt_ptr[new_idx]
                    if data_v:
                        nxt_data[new_idx] = data
                    if anchor_idx == INVALID or nxt_head[tid] == INVALID:
                        old_head = nxt_head[tid]
                        nxt_nxt_ptr[new_idx] = old_head
                        nxt_head[tid] = new_idx
                        if nxt_tail[tid] == INVALID:
                            nxt_tail[tid] = new_idx
                    else:
                        old_next = nxt_nxt_ptr[anchor_idx]
                        nxt_nxt_ptr[new_idx] = old_next
                        nxt_nxt_ptr[anchor_idx] = new_idx
                        if nxt_tail[tid] == anchor_idx:
                            nxt_tail[tid] = new_idx
                    if not cfg_support_squash_at_idx:
                        nxt_count[tid] = nxt_count[tid] + CountType(1)

            # --- Step 9: Process pending write_entries ---
            for i in range(cfg_max_write_entries_per_cycle):
                if we_val[i]:
                    nxt_data[we_idx[i]] = we_data[i]

            # --- Step 10: Execute pending squashes ---
            for i in range(cfg_max_squashes_per_cycle):
                if sq_val[i]:
                    tid = sq_tid[i]
                    anchor_idx = sq_anchor[i]
                    if nxt_head[tid] == INVALID or anchor_idx == INVALID:
                        continue
                    saved_next = nxt_nxt_ptr[anchor_idx]
                    if saved_next == INVALID:
                        continue
                    old_tail = nxt_tail[tid]
                    nxt_tail[tid] = anchor_idx
                    nxt_nxt_ptr[anchor_idx] = INVALID
                    nxt_nxt_ptr[old_tail] = nxt_free_head
                    nxt_free_head = saved_next

            # --- Step 11: Execute pending release_heads ---
            for i in range(cfg_max_releases_per_cycle):
                if rh_val[i]:
                    tid = rh_tid[i]
                    if nxt_head[tid] == INVALID:
                        continue
                    old = nxt_head[tid]
                    nxt_head[tid] = nxt_nxt_ptr[old]
                    nxt_nxt_ptr[old] = nxt_free_head
                    nxt_free_head = old
                    nxt_data[old] = EntryType(0)
                    if nxt_head[tid] == INVALID:
                        nxt_tail[tid] = INVALID
                    if not cfg_support_squash_at_idx:
                        nxt_count[tid] = nxt_count[tid] - CountType(1)

            # --- Step 12: Execute pending pop_fronts ---
            for i in range(cfg_max_pops_per_cycle):
                if pp_val[i]:
                    tid = pp_tid[i]
                    if nxt_head[tid] == INVALID:
                        continue
                    idx = nxt_head[tid]
                    nxt_head[tid] = nxt_nxt_ptr[idx]
                    if nxt_head[tid] == INVALID:
                        nxt_tail[tid] = INVALID
                    nxt_nxt_ptr[idx] = nxt_free_head
                    nxt_free_head = idx
                    nxt_data[idx] = EntryType(0)
                    if not cfg_support_squash_at_idx:
                        nxt_count[tid] = nxt_count[tid] - CountType(1)

            # --- Step 13: Execute pending clears ---
            for i in range(cfg_max_clears_per_cycle):
                if pc_val[i]:
                    tid = pc_tid[i]
                    idx = nxt_head[tid]
                    for _ in range(cfg_depth):
                        if idx == INVALID:
                            break
                        next_idx = nxt_nxt_ptr[idx]
                        nxt_nxt_ptr[idx] = nxt_free_head
                        nxt_free_head = idx
                        nxt_data[idx] = EntryType(0)
                        idx = next_idx
                    nxt_head[tid] = INVALID
                    nxt_tail[tid] = INVALID
                    if not cfg_support_squash_at_idx:
                        nxt_count[tid] = CountType(0)

            # --- Step 14: Execute pending resets ---
            for i in range(cfg_max_resets_per_cycle):
                if prst_val[i]:
                    reset_all = prst_reset_all[i]
                    rst_tid = prst_tid[i]
                    if reset_all:
                        for t in range(cfg_num_threads):
                            curr = nxt_head[t]
                            for _ in range(cfg_depth):
                                if curr == INVALID:
                                    break
                                next_curr = nxt_nxt_ptr[curr]
                                nxt_nxt_ptr[curr] = nxt_free_head
                                nxt_free_head = curr
                                nxt_data[curr] = EntryType(0)
                                curr = next_curr
                            nxt_head[t] = INVALID
                            nxt_tail[t] = INVALID
                            if not cfg_support_squash_at_idx:
                                nxt_count[t] = CountType(0)
                    else:
                        curr = nxt_head[rst_tid]
                        for _ in range(cfg_depth):
                            if curr == INVALID:
                                break
                            next_curr = nxt_nxt_ptr[curr]
                            nxt_nxt_ptr[curr] = nxt_free_head
                            nxt_free_head = curr
                            nxt_data[curr] = EntryType(0)
                            curr = next_curr
                        nxt_head[rst_tid] = INVALID
                        nxt_tail[rst_tid] = INVALID
                        if not cfg_support_squash_at_idx:
                            nxt_count[rst_tid] = CountType(0)

            # --- Step 15: Write next-state to wires ---
            s.next_free_head @= nxt_free_head
            for t in range(cfg_num_threads):
                s.next_head[t] @= nxt_head[t]
                s.next_tail[t] @= nxt_tail[t]
                s.next_count[t] @= nxt_count[t]
            for i in range(cfg_depth):
                s.next_nxt_ptr[i] @= nxt_nxt_ptr[i]
                s.next_data[i] @= nxt_data[i]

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
                if cfg_support_squash_at_idx:
                    s.count_out[t] @= CountType(0)
                else:
                    s.count_out[t] @= s.next_count[t]

            # --- peek_front[tid] ---
            for t in range(cfg_num_threads):
                if cfg_support_squash_at_idx:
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
                if cfg_support_squash_at_idx:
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
            cnt = 0
            curr = s.next_head[tid]
            for _ in range(cfg_depth):
                if curr == INVALID:
                    break
                cnt += 1
                curr = s.next_nxt_ptr[curr]
            s.count_entries_resp @= CountType(cnt)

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
