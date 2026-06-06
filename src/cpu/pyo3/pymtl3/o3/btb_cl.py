"""BTBCL — Branch Target Buffer (CL level).

Set-associative BTB indexed by PC with LRU replacement policy.

Spec reference: BPredUnit Block Spec Section 3.8.1
"""

import math
import os
import sys

_pymtl3_dir = os.path.join(os.path.dirname(__file__), "..")
if _pymtl3_dir not in sys.path:
    sys.path.insert(0, _pymtl3_dir)

from pymtl3 import *

from .interfaces.bpu_btb_ifc import (
    BTBAccessReq,
    BTBAccessResp,
    BTBLookupReq,
    BTBLookupResp,
    BTBUpdateReq,
)


def _make_entry():
    """Factory for an empty BTB entry."""
    return {
        "valid": False,
        "tag": 0,
        "target": 0,
        "branch_type": 0,
        "is_call": False,
        "is_return": False,
        "is_indirect": False,
        "is_uncond": False,
        "inst_size": 4,
    }


class BTBCL(Component):
    """Branch Target Buffer — set-associative with LRU replacement.

    Operations:
      - access: lookup with MRU update (combinational, @update_once)
      - lookup: lookup without MRU update (combinational)
      - update: install entry (buffered, processed in @update_ff)
      - flush: invalidate all entries (combinational)
    """

    def construct(s, num_entries, assoc, tag_bits, inst_shift, num_threads):
        s.num_entries = num_entries
        s.assoc = assoc
        s.num_sets = num_entries // assoc
        s.tag_bits = tag_bits
        s.inst_shift = inst_shift
        s.num_threads = num_threads

        # Per-set storage: list of ways, each way is an entry dict
        s.entries = [
            [_make_entry() for _ in range(assoc)] for _ in range(s.num_sets)
        ]

        # LRU counters: one per set, tracks access order of ways
        # lru[set] is a list of way indices ordered from MRU (index 0) to LRU (last)
        s.lru = [list(range(assoc)) for _ in range(s.num_sets)]

        # Buffered update request (processed in @update_ff)
        s._pending_update = None

        # --- Mispredict signals (Spec Section 3.8.1) ---
        s.mispredict_valid = False
        s.mispredict_pc = 0
        s.mispredict_type = 0

        # --- Incorrect target counter (Spec Section 2.11) ---
        s.incorrect_target_count = 0

        # --- Interface methods ---
        s.access_req = CalleeIfcCL(method=s._access, Type=BTBAccessResp)
        s.lookup_req = CalleeIfcCL(method=s._lookup, Type=BTBLookupResp)
        s.update_req = CalleeIfcCL(method=s._buffer_update, Type=None)
        s.flush_req = CalleeIfcCL(method=s._flush, Type=None)

    def _index(s, pc):
        """Compute set index from PC."""
        return (pc >> s.inst_shift) % s.num_sets

    def _tag(s, pc):
        """Compute tag from PC."""
        return (pc >> s.inst_shift) >> int(math.log2(s.num_sets))

    def _find_way(s, set_idx, tag):
        """Find a way in the set matching the tag. Returns way index or -1."""
        for way in range(s.assoc):
            entry = s.entries[set_idx][way]
            if entry["valid"] and entry["tag"] == tag:
                return way
        return -1

    def _mru_update(s, set_idx, way):
        """Move the given way to the MRU position in the LRU list."""
        lru = s.lru[set_idx]
        if way in lru:
            lru.remove(way)
        lru.insert(0, way)

    @update_once
    def _access(s, req):
        """BTB access: lookup with MRU update. Returns BTBAccessResp."""
        set_idx = s._index(req.btb_access_pc)
        tag = s._tag(req.btb_access_pc)
        way = s._find_way(set_idx, tag)

        if way >= 0:
            entry = s.entries[set_idx][way]
            s._mru_update(set_idx, way)
            return BTBAccessResp(
                btb_access_hit=True,
                btb_access_target=entry["target"],
                btb_access_type=entry["branch_type"],
                btb_access_is_call=entry["is_call"],
                btb_access_is_return=entry["is_return"],
                btb_access_is_indirect=entry["is_indirect"],
                btb_access_is_uncond=entry["is_uncond"],
                btb_access_inst_size=entry["inst_size"],
            )
        return BTBAccessResp(btb_access_hit=False)

    @update_once
    def _lookup(s, req):
        """BTB lookup: lookup without MRU update. Returns BTBLookupResp."""
        set_idx = s._index(req.btb_lookup_pc)
        tag = s._tag(req.btb_lookup_pc)
        way = s._find_way(set_idx, tag)

        if way >= 0:
            entry = s.entries[set_idx][way]
            return BTBLookupResp(btb_lookup_hit=True)
        return BTBLookupResp(btb_lookup_hit=False)

    def _buffer_update(s, req):
        """Buffer an update request for @update_ff processing."""
        s._pending_update = req

    @update_ff
    def tick(s):
        """Process buffered update request (sequential logic)."""
        if s._pending_update is not None:
            req = s._pending_update
            s._pending_update = None

            set_idx = s._index(req.btb_update_pc)
            tag = s._tag(req.btb_update_pc)

            # Check if entry already exists (hit — update in place)
            way = s._find_way(set_idx, tag)
            if way < 0:
                # Miss: find LRU way for replacement
                way = s.lru[set_idx][-1]

            # Install the entry
            s.entries[set_idx][way] = {
                "valid": True,
                "tag": tag,
                "target": req.btb_update_target,
                "branch_type": req.btb_update_type,
                "is_call": req.btb_update_is_call,
                "is_return": req.btb_update_is_return,
                "is_indirect": req.btb_update_is_indirect,
                "is_uncond": req.btb_update_is_uncond,
                "inst_size": req.btb_update_inst_size,
            }
            s._mru_update(set_idx, way)

    def _flush(s):
        """Invalidate all BTB entries."""
        for set_idx in range(s.num_sets):
            for way in range(s.assoc):
                s.entries[set_idx][way] = _make_entry()
            s.lru[set_idx] = list(range(s.assoc))

    def record_mispredict(s, pc, br_type):
        """Spec Section 3.8.1: Record a BTB mispredict.

        Sets mispredict_valid, mispredict_pc, and mispredict_type.
        Called from BPredUnitCL at commit time when btbHit=False for
        a taken branch.
        """
        s.mispredict_valid = True
        s.mispredict_pc = pc
        s.mispredict_type = br_type

    def record_incorrect_target(s, pc, br_type):
        """Spec Section 2.11: Record a BTB incorrect target prediction.

        Increments the incorrect_target_count counter. Called from
        BPredUnitCL at commit time when BTB hit but target was wrong.
        """
        s.incorrect_target_count += 1
