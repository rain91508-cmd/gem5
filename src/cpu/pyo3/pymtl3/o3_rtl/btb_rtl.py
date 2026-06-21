"""BTBRTL — Branch Target Buffer (RTL level).

RTL implementation of the set-associative BTB with LRU replacement,
mirroring the behavior of BTBCL (o3/btb_cl.py).

Design notes:
  - Storage: register array (small BTB, all ways accessible in parallel)
  - Access path: combinational (@update) — parallel tag compare, priority MUX
  - Update/Flush/MRU path: registered (@update_ff) — same timing as CL
  - Set indexing: bitwise AND (num_sets is power of 2)
  - LRU: shift-based update (no dynamic list operations)
  - Way selection: precomputed in @update, used in @update_ff

Timing (matches BTBCL):
  - access: combinational read from registers, MRU update buffered for next cycle
  - update: buffered, committed at clock edge (visible next cycle)
  - flush: buffered, committed at clock edge (visible next cycle)
"""

import math

from pymtl3 import *
from pymtl3.stdlib.stream.ifcs import RecvIfcRTL, SendIfcRTL

from .interfaces.btb_ifc_rtl import (
    mk_btb_entry_bits,
    mk_btb_access_req_bits,
    mk_btb_access_resp_bits,
    mk_btb_update_req_bits,
)


class BTBRTL(Component):
    """Branch Target Buffer — set-associative with LRU replacement (RTL).

    Parameters:
        cfg_num_entries: total BTB entries (must be power-of-2 × assoc)
        cfg_assoc: associativity (number of ways per set)
        cfg_tag_bits: tag field width
        cfg_inst_shift: PC shift for indexing (byte→instruction)
        cfg_num_threads: number of threads (affects tid port width)
        cfg_addr_bits: address width (default 64; use smaller for formal verification)
    """

    def construct(s, cfg_num_entries, cfg_assoc, cfg_tag_bits,
                  cfg_inst_shift, cfg_num_threads, cfg_addr_bits=64):
        s.num_entries = cfg_num_entries
        s.assoc = cfg_assoc
        s.num_sets = cfg_num_entries // cfg_assoc
        s.tag_bits = cfg_tag_bits
        s.inst_shift = cfg_inst_shift
        s.num_threads = cfg_num_threads
        s.addr_bits = cfg_addr_bits

        assert s.num_sets > 0 and (s.num_sets & (s.num_sets - 1)) == 0, \
            f"BTBRTL: num_sets={s.num_sets} must be power of 2"
        assert s.assoc > 0, "BTBRTL: assoc must be > 0"

        s.set_bits = max(1, (s.num_sets - 1).bit_length())
        s.way_bits = max(1, (s.assoc - 1).bit_length())
        s.tid_bits = max(1, (s.num_threads - 1).bit_length())
        s.set_shift = int(math.log2(s.num_sets))

        # --- BitStruct types ---
        EntryBits = mk_btb_entry_bits(s.tag_bits, s.addr_bits)
        AccessReqBits = mk_btb_access_req_bits(s.addr_bits, s.tid_bits)
        AccessRespBits = mk_btb_access_resp_bits(s.addr_bits)
        UpdateReqBits = mk_btb_update_req_bits(s.addr_bits, s.tid_bits)

        s.EntryBits = EntryBits

        # --- Interfaces ---
        s.access_req = RecvIfcRTL(AccessReqBits)
        s.access_resp = SendIfcRTL(AccessRespBits)
        s.update_req = RecvIfcRTL(UpdateReqBits)
        s.flush_val = InPort(Bits1)
        s.flush_rdy = OutPort(Bits1)

        # --- State registers ---
        WayBitsType = mk_bits(s.way_bits)
        SetBitsType = mk_bits(s.set_bits)

        s.entries = [[Wire(EntryBits) for _ in range(s.assoc)]
                     for _ in range(s.num_sets)]
        s.lru = [[Wire(WayBitsType) for _ in range(s.assoc)]
                 for _ in range(s.num_sets)]

        # Pending signal for MRU update (registered — written by @update_ff ONLY)
        s.access_pending = Wire(Bits1)
        s.access_pending_set = Wire(SetBitsType)
        s.access_pending_way = Wire(WayBitsType)

        # Combinational access hit (written by @update ONLY)
        s.access_hit = Wire(Bits1)
        s.access_hit_set = Wire(SetBitsType)
        s.access_hit_way = Wire(WayBitsType)

        # --- Combinational signals (precomputed in @update) ---
        s.access_set_idx = Wire(SetBitsType)
        s.access_tag = Wire(mk_bits(s.tag_bits))
        s.update_set_idx = Wire(SetBitsType)
        s.update_tag = Wire(mk_bits(s.tag_bits))

        # Update target way (precomputed for @update_ff)
        s.update_target_way = Wire(WayBitsType)
        s.update_is_set = [Wire(Bits1) for _ in range(s.num_sets)]

        # Per-way match signals for update
        s.update_way_match = [[Wire(Bits1) for _ in range(s.assoc)]
                              for _ in range(s.num_sets)]
        s.update_any_match = [Wire(Bits1) for _ in range(s.num_sets)]

        # --- @update: index/tag computation ---
        @update
        def up_index():
            # Access index/tag
            if s.access_req.val:
                shifted = s.access_req.msg.pc >> s.inst_shift
                s.access_set_idx @= shifted[0:s.set_bits]
                s.access_tag @= shifted[s.set_bits:s.set_bits + s.tag_bits]
            else:
                s.access_set_idx @= SetBitsType(0)
                s.access_tag @= mk_bits(s.tag_bits)(0)

            # Update index/tag
            if s.update_req.val:
                shifted_u = s.update_req.msg.pc >> s.inst_shift
                s.update_set_idx @= shifted_u[0:s.set_bits]
                s.update_tag @= shifted_u[s.set_bits:s.set_bits + s.tag_bits]
            else:
                s.update_set_idx @= SetBitsType(0)
                s.update_tag @= mk_bits(s.tag_bits)(0)

        # --- @update: compute update target way and match signals ---
        @update
        def up_update_target():
            for set_idx in range(s.num_sets):
                # Is this the target set?
                s.update_is_set[set_idx] @= \
                    (s.update_set_idx == SetBitsType(set_idx)) & s.update_req.val

                # Per-way match
                any_match = Bits1(0)
                for way in range(s.assoc):
                    entry = s.entries[set_idx][way]
                    match = entry.valid & (entry.tag == s.update_tag) & \
                            s.update_is_set[set_idx]
                    s.update_way_match[set_idx][way] @= match
                    if way == 0:
                        any_match = match
                    else:
                        any_match = any_match | match

                s.update_any_match[set_idx] @= any_match

            # Compute target way: priority MUX across sets and ways
            # Default: way 0
            s.update_target_way @= WayBitsType(0)

            for set_idx in range(s.num_sets):
                if s.update_is_set[set_idx]:
                    if s.assoc == 1:
                        s.update_target_way @= WayBitsType(0)
                    elif s.assoc == 2:
                        # Priority: way0 match → 0, way1 match → 1, else LRU
                        if s.update_way_match[set_idx][0]:
                            s.update_target_way @= WayBitsType(0)
                        elif s.update_way_match[set_idx][1]:
                            s.update_target_way @= WayBitsType(1)
                        else:
                            s.update_target_way @= s.lru[set_idx][1]
                    else:
                        s.update_target_way @= s.lru[set_idx][s.assoc - 1]

        # --- @update: access lookup (priority MUX) ---
        @update
        def up_access_resp():
            # Defaults: miss
            s.access_resp.val @= s.access_req.val
            s.access_resp.msg.hit @= Bits1(0)
            s.access_resp.msg.target @= mk_bits(s.addr_bits)(0)
            s.access_resp.msg.branch_type @= Bits3(0)
            s.access_resp.msg.is_call @= Bits1(0)
            s.access_resp.msg.is_return @= Bits1(0)
            s.access_resp.msg.is_indirect @= Bits1(0)
            s.access_resp.msg.is_uncond @= Bits1(0)
            s.access_resp.msg.inst_size @= Bits1(0)

            # Default: no pending access
            s.access_hit @= Bits1(0)
            s.access_hit_set @= s.access_set_idx
            s.access_hit_way @= WayBitsType(0)

            # rdy signals
            s.access_req.rdy @= Bits1(1)
            s.update_req.rdy @= Bits1(1)
            s.flush_rdy @= Bits1(1)

            # Priority MUX: check each set/way for a hit
            for set_idx in range(s.num_sets):
                for way in range(s.assoc):
                    entry = s.entries[set_idx][way]
                    is_this_set = (s.access_set_idx == SetBitsType(set_idx))
                    tag_match = entry.valid & (entry.tag == s.access_tag)
                    is_hit = is_this_set & tag_match & s.access_req.val

                    if is_hit:
                        s.access_resp.msg.hit @= Bits1(1)
                        s.access_resp.msg.target @= entry.target
                        s.access_resp.msg.branch_type @= entry.branch_type
                        s.access_resp.msg.is_call @= entry.is_call
                        s.access_resp.msg.is_return @= entry.is_return
                        s.access_resp.msg.is_indirect @= entry.is_indirect
                        s.access_resp.msg.is_uncond @= entry.is_uncond
                        s.access_resp.msg.inst_size @= entry.inst_size
                        s.access_hit @= Bits1(1)
                        s.access_hit_set @= SetBitsType(set_idx)
                        s.access_hit_way @= WayBitsType(way)

        # --- @update_ff: state update ---
        @update_ff
        def up_state():
            if s.reset:
                # Reset all entries to invalid, LRU to sequential order
                for set_idx in range(s.num_sets):
                    for way in range(s.assoc):
                        s.entries[set_idx][way] <<= EntryBits(
                            Bits1(0), mk_bits(s.tag_bits)(0),
                            mk_bits(s.addr_bits)(0), Bits3(0),
                            Bits1(0), Bits1(0), Bits1(0), Bits1(0), Bits1(0)
                        )
                    for pos in range(s.assoc):
                        s.lru[set_idx][pos] <<= WayBitsType(pos)
                s.access_pending <<= Bits1(0)

            # --- Flush: highest priority ---
            elif s.flush_val & s.flush_rdy:
                for set_idx in range(s.num_sets):
                    for way in range(s.assoc):
                        s.entries[set_idx][way] <<= EntryBits(
                            Bits1(0), mk_bits(s.tag_bits)(0),
                            mk_bits(s.addr_bits)(0), Bits3(0),
                            Bits1(0), Bits1(0), Bits1(0), Bits1(0), Bits1(0)
                        )
                    for pos in range(s.assoc):
                        s.lru[set_idx][pos] <<= WayBitsType(pos)
                s.access_pending <<= Bits1(0)

            else:
                # Buffer new access hit for next cycle
                s.access_pending <<= s.access_hit
                s.access_pending_set <<= s.access_hit_set
                s.access_pending_way <<= s.access_hit_way

                # --- Update: install entry (second priority) ---
                if s.update_req.val & s.update_req.rdy:
                    for set_idx in range(s.num_sets):
                        if s.update_is_set[set_idx]:
                            for way in range(s.assoc):
                                if s.update_target_way == WayBitsType(way):
                                    s.entries[set_idx][way] <<= EntryBits(
                                        Bits1(1), s.update_tag,
                                        s.update_req.msg.target,
                                        s.update_req.msg.branch_type,
                                        s.update_req.msg.is_call,
                                        s.update_req.msg.is_return,
                                        s.update_req.msg.is_indirect,
                                        s.update_req.msg.is_uncond,
                                        s.update_req.msg.inst_size,
                                    )

                            # Update LRU: move target way to MRU
                            if s.assoc > 1:
                                s.lru[set_idx][0] <<= s.update_target_way
                                for pos in range(1, s.assoc):
                                    if s.lru[set_idx][pos] == s.update_target_way:
                                        s.lru[set_idx][pos] <<= s.lru[set_idx][pos - 1]

                # --- Access MRU update (lowest priority, from PREVIOUS cycle) ---
                if s.access_pending:
                    for set_idx in range(s.num_sets):
                        if s.access_pending_set == SetBitsType(set_idx):
                            if s.assoc > 1:
                                s.lru[set_idx][0] <<= s.access_pending_way
                                for pos in range(1, s.assoc):
                                    if s.lru[set_idx][pos] == s.access_pending_way:
                                        s.lru[set_idx][pos] <<= s.lru[set_idx][pos - 1]
