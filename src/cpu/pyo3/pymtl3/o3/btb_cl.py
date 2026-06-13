"""BTBCL — Branch Target Buffer (CL level).

Set-associative BTB indexed by PC with LRU replacement policy.

Spec reference: Frontend Block Spec Section 4.1 / BPredUnit Block Spec Section 3.8.1

Note: Per Frontend Block Spec Section 4.1, the BTB is updated at commit time
(or at squash time if updateBTBAtSquash is enabled). Mispredict tracking is
handled by the hist_buf in BPredUnitCL, not by the BTB itself.

State invariants:
  - s.entries: list[list[dict]], fixed size num_sets × assoc.
    Each entry has a "valid" flag; invalid entries have valid=False.
    Within a set, at most one valid entry has a given tag.
  - s.lru: list[list[int]], one per set, ordered MRU→LRU.
    s.lru[set][0] is the MRU way, s.lru[set][-1] is the LRU way.
    All ways 0..assoc-1 appear exactly once per set.
  - All state mutation occurs exclusively in the @update_ff block
    (up_btb), which is invoked automatically by sim_tick().
    Interface methods (_access, _lookup, _buffer_*) only read state
    or buffer pending operations via _pending_* variables.
  - num_sets MUST be a power of 2 (enforced by assert).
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
      - access: lookup with MRU update (buffered, processed in @update_ff)
      - lookup: lookup without MRU update (combinational)
      - update: install entry (buffered, processed in @update_ff)
      - flush: invalidate all entries (buffered, processed in @update_ff)

    Per Frontend Block Spec Section 4.1, the BTB is updated at commit time
    (or at squash time if updateBTBAtSquash is enabled). Mispredict tracking
    is handled by the hist_buf in BPredUnitCL, not by the BTB itself.

    All state mutation is deferred to the @update_ff block (up_btb),
    which is invoked automatically by sim_tick(). Interface methods
    only buffer pending operations.
    """

    def construct(s, num_entries, assoc, tag_bits, inst_shift, num_threads):
        s.num_entries = num_entries
        s.assoc = assoc
        s.num_sets = num_entries // assoc
        s.tag_bits = tag_bits
        s.inst_shift = inst_shift
        # num_threads — RESERVED for future multi-threading support; NOT USED in current model
        s.num_threads = num_threads

        # num_sets MUST be a power of 2 (required for % / math.log2 in _index/_tag)
        assert s.num_sets > 0 and (s.num_sets & (s.num_sets - 1)) == 0, (
            f"BTBCL: num_sets={s.num_sets} is not a power of 2"
        )

        # Per-set storage: list of ways, each way is an entry dict
        s.entries = [
            [_make_entry() for _ in range(assoc)] for _ in range(s.num_sets)
        ]

        # LRU counters: one per set, tracks access order of ways
        # lru[set] is a list of way indices ordered from MRU (index 0) to LRU (last)
        s.lru = [list(range(assoc)) for _ in range(s.num_sets)]

        # --- Pending operations (buffered, consumed in up_btb @update_ff) ---
        # NOTE: Each interface method is expected to be called at most once per cycle.
        # If called multiple times, only the last call's pending operation is preserved.
        s._pending_update = None          # BTBUpdateReq — entry installation
        s._pending_flush = False          # bool — invalidate all entries
        s._pending_mru_update = None      # (set_idx, way) — from _access

        # --- Interface methods ---
        s.access_req = CalleeIfcCL(method=s._access, rdy=lambda: True, Type=BTBAccessResp)
        s.lookup_req = CalleeIfcCL(method=s._lookup, rdy=lambda: True, Type=BTBLookupResp)
        s.update_req = CalleeIfcCL(method=s._buffer_update, rdy=lambda: True, Type=BTBUpdateReq)
        s.flush_req = CalleeIfcCL(method=s._buffer_flush, rdy=lambda: True, Type=None)

        # ------------------------------------------------------------------
        # @update_ff — sequential state updates driven by sim_tick()
        # ------------------------------------------------------------------

        @update_ff
        def up_btb():
            """Process all buffered operations (sequential logic).

            Invoked automatically by sim_tick(). Priority: reset > flush >
            update > mru_update.

            - reset: clear all entries, LRU, and pending state.
            - flush: invalidate all entries and LRU; discard all other pending ops.
            - update: install or update a BTB entry; evict LRU way on miss.
              Processed BEFORE MRU update so that eviction reads the pre-access
              LRU order.
            - mru_update: apply MRU promotion from _access, AFTER update so
              that update's eviction logic sees the pre-access LRU order.
            """
            if s.reset:
                # Reset all entries and LRU order
                for set_idx in range(s.num_sets):
                    for way in range(s.assoc):
                        s.entries[set_idx][way] = _make_entry()
                    s.lru[set_idx] = list(range(s.assoc))

                # Clear all pending state
                s._pending_update = None
                s._pending_flush = False
                s._pending_mru_update = None
                return

            # Flush: invalidate everything, discard all other pending ops
            if s._pending_flush:
                for set_idx in range(s.num_sets):
                    for way in range(s.assoc):
                        s.entries[set_idx][way] = _make_entry()
                    s.lru[set_idx] = list(range(s.assoc))

                s._pending_flush = False
                s._pending_update = None
                s._pending_mru_update = None
                return

            # Process buffered entry update BEFORE applying MRU update
            # (update needs to read the pre-access LRU order for eviction)
            if s._pending_update is not None:
                req = s._pending_update
                s._pending_update = None

                set_idx = s._index(req.btb_update_pc)
                tag = s._tag(req.btb_update_pc)

                # Check if entry already exists (hit — update in place)
                way = s._find_way(set_idx, tag)
                if way < 0:
                    # Miss: find LRU way for replacement
                    # Capture eviction target BEFORE MRU promotion (avoids multi-phase dependency)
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

            # Apply MRU update from _access AFTER processing update
            if s._pending_mru_update is not None:
                set_idx, way = s._pending_mru_update
                s._pending_mru_update = None
                s._mru_update(set_idx, way)

        s.up_btb = up_btb

        # ------------------------------------------------------------------

    def _index(s, pc):
        """Compute set index from PC.

        Requires num_sets to be a power of 2 so that % maps to bitwise AND
        in RTL (no hardware divider needed).
        """
        return (pc >> s.inst_shift) % s.num_sets

    def _tag(s, pc):
        """Compute tag from PC.

        Requires num_sets to be a power of 2 (uses log2 for shift amount).
        """
        return (pc >> s.inst_shift) >> int(math.log2(s.num_sets))

    def _find_way(s, set_idx, tag):
        """Find a way in the set matching the tag. Returns way index or -1."""
        # Parallel scan: OK for small assoc (typically 2-4 ways)
        # Iteration order: way 0..assoc-1. Order is irrelevant — at most one valid entry matches a given tag (enforced by invariant).
        for way in range(s.assoc):
            entry = s.entries[set_idx][way]
            if entry["valid"] and entry["tag"] == tag:
                return way
        return -1

    def _mru_update(s, set_idx, way):
        """Move the given way to the MRU position in the LRU list.

        Only called from up_btb (@update_ff) — never mutates
        state outside @update_ff.
        """
        # Parallel scan: OK for small assoc (typically 2-4 ways)
        lru = s.lru[set_idx]
        if way in lru:
            lru.remove(way)
        lru.insert(0, way)

    # ------------------------------------------------------------------
    # Interface methods (combinational — no state mutation)
    # ------------------------------------------------------------------

    def _access(s, req):
        """BTB access: lookup with MRU update (buffered). Returns BTBAccessResp.

        The MRU update is buffered in _pending_mru_update and applied in
        up_btb (@update_ff) for RTL convertibility.
        """
        set_idx = s._index(req.btb_access_pc)
        tag = s._tag(req.btb_access_pc)
        way = s._find_way(set_idx, tag)

        if way >= 0:
            entry = s.entries[set_idx][way]
            # Buffer MRU update — processed in up_btb @update_ff
            s._pending_mru_update = (set_idx, way)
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

    def _lookup(s, req):
        """BTB lookup: lookup without MRU update. Returns BTBLookupResp."""
        set_idx = s._index(req.btb_lookup_pc)
        tag = s._tag(req.btb_lookup_pc)
        way = s._find_way(set_idx, tag)

        if way >= 0:
            return BTBLookupResp(btb_lookup_hit=True)
        return BTBLookupResp(btb_lookup_hit=False)

    # ------------------------------------------------------------------
    # Buffer methods (called via CalleeIfcCL — set pending flags)
    # ------------------------------------------------------------------

    def _buffer_update(s, req):
        """Buffer an update request for up_btb @update_ff processing."""
        s._pending_update = req

    def _buffer_flush(s):
        """Buffer a flush request for up_btb @update_ff processing."""
        s._pending_flush = True

    # ------------------------------------------------------------------
    # Sequential logic — all state mutation happens in up_btb (@update_ff)
    # defined inside construct() above
    # ------------------------------------------------------------------