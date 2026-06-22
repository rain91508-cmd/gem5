"""StorageManagerRTL — Simplified RTL model for formal verification.

RTL implementation of a simplified StorageManager, mirroring the core
behavior of StorageManagerCL (o3/storage_manager_cl.py) for alloc,
release_head, write_entry, get_oldest, is_full, and is_empty.

Simplifications from CL:
  - Single thread (scalar head/tail, no tid arrays)
  - No squash/insert_after (FTQ-like mode)
  - No count register (derivable from list walk)
  - INVALID = depth (out-of-range index) instead of -1
  - No _find_free() walk (free_head is always next available)
  - No pending-buffer compaction (max_allocs=1, trivial cancellation)
  - Small parameters (depth=4) suitable for Z3 verification

Timing (matches CL):
  - alloc: buffered, committed at clock edge
  - release_head: buffered, committed at clock edge
  - write_entry: buffered, committed at clock edge
  - get_oldest: combinational read from registers
"""

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL


# --------------------------------------------------
# BitStruct types
# --------------------------------------------------

@bitstruct
class StorageEntryBits:
    valid: Bits1
    data:  Bits8


@bitstruct
class AllocReqBits:
    data: Bits8


@bitstruct
class WriteReqBits:
    idx:  Bits3   # 3 bits for depth=4 (0..4, where 4=INVALID)
    data: Bits8


def mk_storage_entry_bits():
    """Factory for StorageEntryBits — used so the FV type extractor
    (which looks for mk_*entry* calls) recognizes this as a BitStruct."""
    return StorageEntryBits


class StorageManagerRTL(Component):
    """Simplified Storage Manager — RTL level.

    Parameters:
        cfg_depth: total entries (default 4, must be power of 2)
        cfg_num_threads: number of threads (default 1, only 1 supported)
        cfg_max_allocs_per_cycle: max allocs per cycle (default 1)
        cfg_max_releases_per_cycle: max releases per cycle (default 1)
        cfg_max_write_entries_per_cycle: max writes per cycle (default 1)
    """

    def construct(s, cfg_depth=4, cfg_num_threads=1,
                  cfg_entry_factory=None,           # Ignored in RTL
                  cfg_support_squash_at_idx=False,  # Ignored in RTL
                  cfg_max_allocs_per_cycle=1,
                  cfg_max_releases_per_cycle=1,
                  cfg_max_write_entries_per_cycle=1,
                  # CL-specific _cfg_* params (ignored in RTL, needed so
                  # the FV config can pass them without TypeError)
                  _cfg_depth=4,
                  _cfg_num_threads=1,
                  _cfg_support_squash_at_idx=False,
                  _cfg_max_allocs=1,
                  _cfg_max_releases=1,
                  _cfg_max_write_entries=1,
                  _cfg_max_inserts=0,
                  _cfg_max_squashes=0,
                  _cfg_max_pops=1,
                  _cfg_max_clears=1,
                  _cfg_max_resets=1):
        s._cfg_depth = cfg_depth
        idx_bits = max(1, cfg_depth.bit_length())  # 3 bits for depth=4
        s._idx_bits = idx_bits
        IdxBits = mk_bits(idx_bits)
        s._INVALID = cfg_depth  # INVALID sentinel value

        # Use factory so FV type extractor recognizes the BitStruct
        EntryBits = mk_storage_entry_bits()

        # --- State registers ---
        # 2D arrays (dim2=1) for FV translator compatibility
        s.entries = [[Wire(EntryBits) for _ in range(1)]
                     for _ in range(cfg_depth)]
        s.next_ptr = [[Wire(IdxBits) for _ in range(1)]
                      for _ in range(cfg_depth)]
        s.free_head = Wire(IdxBits)
        s.head = Wire(IdxBits)
        s.tail = Wire(IdxBits)

        # --- Interfaces ---
        s.alloc_req = RecvIfcRTL(AllocReqBits)
        s.release_req = RecvIfcRTL(Bits1)       # val/rdy only
        s.write_req = RecvIfcRTL(WriteReqBits)
        s.get_oldest_req = RecvIfcRTL(Bits1)    # val/rdy only
        s.get_oldest_resp = SendIfcRTL(EntryBits)

        # --- Combinational outputs ---
        s.is_full_out = Wire(Bits1)
        s.is_empty_out = Wire(Bits1)

        # Internal wires for MUXed reads
        s.free_head_next = Wire(IdxBits)  # next_ptr[free_head][0]
        s.head_next = Wire(IdxBits)       # next_ptr[head][0]

        # --------------------------------------------------
        # @update: combinational logic
        # --------------------------------------------------
        @update
        def up_comb():
            # is_full: free_head == INVALID
            s.is_full_out @= (s.free_head == IdxBits(cfg_depth))
            # is_empty: head == INVALID
            s.is_empty_out @= (s.head == IdxBits(cfg_depth))

            # Ready signals
            s.alloc_req.rdy @= ~(s.free_head == IdxBits(cfg_depth))
            s.release_req.rdy @= ~(s.head == IdxBits(cfg_depth))
            s.write_req.rdy @= Bits1(1)
            s.get_oldest_req.rdy @= Bits1(1)

            # MUX: free_head_next = next_ptr[free_head][0]
            s.free_head_next @= IdxBits(cfg_depth)  # default INVALID
            for i in range(cfg_depth):
                if s.free_head == IdxBits(i):
                    s.free_head_next @= s.next_ptr[i][0]

            # MUX: head_next = next_ptr[head][0]
            s.head_next @= IdxBits(cfg_depth)  # default INVALID
            for i in range(cfg_depth):
                if s.head == IdxBits(i):
                    s.head_next @= s.next_ptr[i][0]

            # get_oldest_resp: read entries[head][0] if head valid
            if s.head != IdxBits(cfg_depth):
                s.get_oldest_resp.val @= s.get_oldest_req.val
                # Default
                s.get_oldest_resp.msg.valid @= Bits1(0)
                s.get_oldest_resp.msg.data @= Bits8(0)
                for i in range(cfg_depth):
                    if s.head == IdxBits(i):
                        s.get_oldest_resp.msg.valid @= s.entries[i][0].valid
                        s.get_oldest_resp.msg.data @= s.entries[i][0].data
            else:
                s.get_oldest_resp.val @= Bits1(0)
                s.get_oldest_resp.msg.valid @= Bits1(0)
                s.get_oldest_resp.msg.data @= Bits8(0)

        # --------------------------------------------------
        # @update_ff: sequential state update
        # --------------------------------------------------
        @update_ff
        def up_state():
            if s.reset:
                # Initialize: all entries invalid, free list 0->1->2->3->INVALID
                for i in range(cfg_depth):
                    s.entries[i][0] <<= EntryBits(Bits1(0), Bits8(0))
                    if i < cfg_depth - 1:
                        s.next_ptr[i][0] <<= IdxBits(i + 1)
                    else:
                        s.next_ptr[i][0] <<= IdxBits(cfg_depth)  # INVALID
                s.free_head <<= IdxBits(0)
                s.head <<= IdxBits(cfg_depth)  # INVALID (empty)
                s.tail <<= IdxBits(cfg_depth)  # INVALID (empty)

            else:
                # --- Process alloc (if alloc_req valid and not full) ---
                if s.alloc_req.val & s.alloc_req.rdy:
                    # free_head is the entry to allocate
                    for i in range(cfg_depth):
                        if s.free_head == IdxBits(i):
                            # Write entry
                            s.entries[i][0] <<= EntryBits(
                                Bits1(1), s.alloc_req.msg.data
                            )
                            # Pop from free list: free_head = next_ptr[i][0]
                            # (non-blocking: reads old next_ptr value)
                            s.free_head <<= s.next_ptr[i][0]
                            # Set new entry's next_ptr to INVALID
                            s.next_ptr[i][0] <<= IdxBits(cfg_depth)
                            # Link into thread's list
                            if s.head == IdxBits(cfg_depth):
                                # Empty list: new entry is both head and tail
                                s.head <<= IdxBits(i)
                                s.tail <<= IdxBits(i)
                            else:
                                # Non-empty: append at tail
                                for t in range(cfg_depth):
                                    if s.tail == IdxBits(t):
                                        s.next_ptr[t][0] <<= IdxBits(i)
                                s.tail <<= IdxBits(i)

                # --- Process release (if release_req valid and not empty) ---
                if s.release_req.val & s.release_req.rdy:
                    if s.head != IdxBits(cfg_depth):
                        for h in range(cfg_depth):
                            if s.head == IdxBits(h):
                                # Advance head to next_ptr[head][0]
                                # (non-blocking: reads old value)
                                s.head <<= s.next_ptr[h][0]
                                # Push freed entry to free list head
                                s.next_ptr[h][0] <<= s.free_head
                                s.free_head <<= IdxBits(h)
                                # Clear entry
                                s.entries[h][0] <<= EntryBits(
                                    Bits1(0), Bits8(0)
                                )
                                # If new head is INVALID, clear tail
                                # (head_next was computed in @update)
                                if s.head_next == IdxBits(cfg_depth):
                                    s.tail <<= IdxBits(cfg_depth)

                # --- Process write (if write_req valid) ---
                if s.write_req.val & s.write_req.rdy:
                    for i in range(cfg_depth):
                        if s.write_req.msg.idx == IdxBits(i):
                            # Preserve valid bit, update data
                            s.entries[i][0] <<= EntryBits(
                                s.entries[i][0].valid,
                                s.write_req.msg.data
                            )
