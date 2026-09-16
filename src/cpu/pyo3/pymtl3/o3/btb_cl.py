"""BTBCL — Branch Target Buffer (CL level).

Set-associative BTB indexed by PC with LRU replacement policy, operating
under the unified bb_idx scheme from the Frontend Block Spec.  The BTB
is looked up as part of the unified predict_req pipeline inside
BPredUnitCL.  The BAC also scans the BTB directly during
generateFetchTargets() per the BAC Block Spec Section 2.3.

Spec reference: BPredUnit Block Spec Section 3.8.1

Notes on the checkpoint scheme:
  - Per Frontend Block Spec Section 4.1, the BTB has **no checkpoint SRAM**.
    BTB updates happen at commit time (or at squash time if
    updateBTBAtSquash is enabled), so speculative checkpointing is
    unnecessary.
  - BTB lookup is part of the unified predict_req pipeline within
    BPredUnitCL, which drives BTB, RAS, and direction predictor lookups
    in lockstep.

State invariants:
  - s._state_entries: list[list[BTBEntry]], fixed size num_sets × assoc.
    Each entry has a "valid" flag; invalid entries have valid=False.
    Within a set, at most one valid entry has a given tag.
  - s._state_lru: list[list[int]], one per set, ordered MRU→LRU.
    s._state_lru[set][0] is the MRU way, s._state_lru[set][-1] is the LRU way.
    All ways 0..assoc-1 appear exactly once per set.
  - All state mutation occurs exclusively in the @update_ff block
    (up_btb), which is invoked automatically by sim_tick().
    Interface methods (_access, _buffer_*) only read state
    or buffer pending operations via _pending_* variables.
  - num_sets MUST be a power of 2 (enforced by assert).
"""

import math
from dataclasses import dataclass

from pymtl3 import *

from .interfaces.bpu_btb_ifc import (
    BTBAccessReq,
    BTBAccessResp,
    BTBUpdateReq,
)


@dataclass
class BTBEntry:
    """A BTB entry."""

    valid: bool = False
    tag: int = 0
    target: int = 0
    branch_type: int = 0
    is_call: bool = False
    is_return: bool = False
    is_indirect: bool = False
    is_uncond: bool = False
    inst_size: int = 1  # 1=32-bit (4 bytes), 0=16-bit (2 bytes)
    # Last-2-byte addressing (2026-09-10): the entry is KEYED on the branch's
    # last-2-byte address; this field stores the BRANCH START PC so a hit can
    # recover the true branch address (the FT boundary / branch PC).
    pc: int = 0  # branch start PC


def _make_entry():
    """Factory for an empty BTB entry."""
    return BTBEntry()


class BTBCL(Component):
    """Branch Target Buffer — set-associative with LRU replacement.

    Operations:
      - access: lookup with MRU update (buffered, processed in @update_ff)
      - update: install entry (buffered, processed in @update_ff)
      - flush: invalidate all entries (buffered, processed in @update_ff)

    Per Frontend Block Spec Section 4.1, in the new scheme BTB updates
    happen at commit time (or at squash time if updateBTBAtSquash is
    enabled), and mispredict tracking is handled by the hist_buf in
    BPredUnitCL, not by the BTB itself.  The BTB has no checkpoint SRAM
    because updates are non-speculative.

    All state mutation is deferred to the @update_ff block (up_btb),
    which is invoked automatically by sim_tick(). Interface methods
    only buffer pending operations.
    """

    def construct(
        s,
        cfg_num_entries,
        cfg_assoc,
        cfg_tag_bits,
        cfg_inst_shift,
        cfg_num_threads,
    ):
        s._cfg_num_entries = cfg_num_entries
        s._cfg_assoc = cfg_assoc
        s._cfg_num_sets = cfg_num_entries // cfg_assoc
        s._cfg_tag_bits = cfg_tag_bits
        s._cfg_inst_shift = cfg_inst_shift
        s._cfg_num_threads = cfg_num_threads

        # num_sets MUST be a power of 2 (required for % / math.log2 in _index/_tag)
        assert (
            s._cfg_num_sets > 0
            and (s._cfg_num_sets & (s._cfg_num_sets - 1)) == 0
        ), f"BTBCL: num_sets={s._cfg_num_sets} is not a power of 2"

        # fv-strict R32 @328: _l2b_key moved inside construct() (was a
        # module-level function called from up_process).  Body byte-identical.
        def _l2b_key(pc, inst_size):
            """Last-2-byte addressing key (2026-09-10): I = (pc + size - 1) & ~1.

            Matches the cPred/gshare keying (`bpred_unit_cl._last2byte_key`).
            The BTB is indexed/tagged at this key; the entry stores the branch
            START PC (recovered on a hit via `BTBEntry.pc` / `btb_access_pc`).

            inst_size follows the BTB 0/1 convention (1 = 32-bit/4 bytes,
            0 = 16-bit/2 bytes) and also accepts a raw byte size.
            """
            if inst_size == 1:
                sz = 4
            elif inst_size == 0:
                sz = 2
            else:
                sz = inst_size
            return (pc + sz - 1) & ~1

        # Local factory functions for RTL convertibility (R32 fix)
        # cl_check: const_func
        def _make_empty_entry():
            # inst_size=0 matches BTBRTL reset (all fields zeroed)
            return BTBEntry(inst_size=0)

        # cl_check: const_func
        def _make_lru_initial():
            return list(range(cfg_assoc))

        def _make_entry(
            valid,
            tag,
            target,
            branch_type,
            is_call,
            is_return,
            is_indirect,
            is_uncond,
            inst_size,
            pc=0,
        ):
            return BTBEntry(
                valid=valid,
                tag=tag,
                target=target,
                branch_type=branch_type,
                is_call=is_call,
                is_return=is_return,
                is_indirect=is_indirect,
                is_uncond=is_uncond,
                inst_size=inst_size,
                pc=pc,
            )

        def _make_access_resp_hit(
            target,
            branch_type,
            is_call,
            is_return,
            is_indirect,
            is_uncond,
            inst_size,
            pc=0,
        ):
            return BTBAccessResp(
                btb_access_hit=True,
                btb_access_target=target,
                btb_access_type=branch_type,
                btb_access_is_call=is_call,
                btb_access_is_return=is_return,
                btb_access_is_indirect=is_indirect,
                btb_access_is_uncond=is_uncond,
                btb_access_inst_size=inst_size,
                btb_access_pc=pc,
            )

        def _make_access_resp_miss():
            return BTBAccessResp(btb_access_hit=False)

        # Per-set storage: list of ways, each way is an entry dict
        s._state_entries = [0] * s._cfg_num_sets
        for i in range(s._cfg_num_sets):
            ways = [0] * cfg_assoc
            for j in range(cfg_assoc):
                ways[j] = _make_empty_entry()
            s._state_entries[i] = ways

        # LRU counters: one per set, tracks access order of ways
        # lru[set] is a list of way indices ordered from MRU (index 0) to LRU (last)
        s._state_lru = [_make_lru_initial()] * s._cfg_num_sets
        for i in range(s._cfg_num_sets):
            s._state_lru[i] = _make_lru_initial()

        # Cfg-annotated aliases for the CL checker (fv-strict range bound recognition).
        # Using _cfg_ prefix so the checker registers them as cfg_ variables.
        s._cfg_assoc = cfg_assoc
        s._cfg_num_sets = cfg_num_entries // cfg_assoc

        # --- Pending operations (buffered, consumed in up_process @update_once) ---
        # NOTE: Each interface method is expected to be called at most once per cycle.
        # If called multiple times, only the last call's pending operation is preserved.
        s._pending_update = None  # BTBUpdateReq — entry installation
        s._pending_flush = False  # bool — invalidate all entries
        s._pending_mru_update = None  # (set_idx, way) — from _access

        # --- Next-state wires (written by @update_once, committed by @update_ff) ---
        s._next_entries = [0] * s._cfg_num_sets
        for i in range(s._cfg_num_sets):
            ways = [0] * cfg_assoc
            for j in range(cfg_assoc):
                ways[j] = _make_empty_entry()
            s._next_entries[i] = ways
        s._next_lru = [_make_lru_initial()] * s._cfg_num_sets
        for i in range(s._cfg_num_sets):
            s._next_lru[i] = _make_lru_initial()

        # --- CalleeIfcCL methods (defined as closures inside construct for R34 compliance) ---
        def _access(req):
            """BTB access: lookup with MRU update (buffered). Returns BTBAccessResp.

            Layer 1: reads from committed state_* (s._state_entries, s._state_lru).
            The MRU update is buffered in _pending_mru_update and applied in
            up_process (@update_once) for RTL convertibility.

            Last-2-byte addressing (2026-09-10): the request carries the BRANCH
            START PC (the BAC scan position / the BPU branch PC), but entries
            are keyed on the last-2-byte address.  A branch starting at `addr`
            keys to `addr` (2-byte) or `addr+2` (4-byte), so probe BOTH
            candidate keys and return the first hit.  The hit response carries
            the entry's stored branch START (`btb_access_pc`) so callers use
            the true branch address, not the probe position.
            """
            addr = req.btb_access_pc
            # fv-strict R23: tuple iteration -> constant-bound range(2) loop;
            # probe sequence is byte-identical (addr, addr+2).
            for _probe_i in range(2):
                probe = addr + _probe_i * 2
                set_idx = s._index(probe)
                tag = s._tag(probe)
                way = s._find_way(set_idx, tag)
                if 0 <= way < s._cfg_assoc:
                    entry = s._state_entries[set_idx][way]
                    # Buffer MRU update — processed in up_process @update_once
                    s._pending_mru_update = (set_idx, way)
                    return _make_access_resp_hit(
                        target=entry.target,
                        branch_type=entry.branch_type,
                        is_call=entry.is_call,
                        is_return=entry.is_return,
                        is_indirect=entry.is_indirect,
                        is_uncond=entry.is_uncond,
                        inst_size=entry.inst_size,
                        pc=entry.pc if entry.pc else addr,
                    )
            return _make_access_resp_miss()

        def _buffer_update(req):
            """Buffer an update request for up_process @update_once processing."""
            s._pending_update = req

        def _buffer_flush():
            """Buffer a flush request for up_process @update_once processing."""
            s._pending_flush = True

        s.access_req = CalleeIfcCL(
            method=_access,
            rdy=lambda: s._pending_mru_update is None,
            Type=BTBAccessResp,
        )
        s.update_req = CalleeIfcCL(
            method=_buffer_update,
            rdy=lambda: s._pending_update is None,
            Type=BTBUpdateReq,
        )
        s.flush_req = CalleeIfcCL(
            method=_buffer_flush, rdy=lambda: not s._pending_flush, Type=None
        )

        # ------------------------------------------------------------------
        # @update_once — dispatch logic (Layer 4)
        # ------------------------------------------------------------------

        @update_once
        def up_process():
            """Dispatch pending operations (Layer 4).

            Runs after @update_ff in CL mode.  Initialises _next_* from
            committed state, then processes buffered operations by writing
            to _next_*.  @update_ff commits _next_* → state_* next cycle.
            """
            # 1. Initialise _next_* from committed state
            for set_idx in range(s._cfg_num_sets):
                for way in range(s._cfg_assoc):
                    s._next_entries[set_idx][way] = s._state_entries[set_idx][
                        way
                    ]
                # Copy LRU as a new list (not a reference)
                s._next_lru[set_idx] = list(s._state_lru[set_idx])

            # 2. Process pending operations in priority order.
            #    All writes go to _next_* — state_* is never mutated here.

            # Flush: invalidate everything, discard all other pending ops
            if s._pending_flush:
                for set_idx in range(s._cfg_num_sets):
                    for way in range(s._cfg_assoc):
                        s._next_entries[set_idx][way] = _make_empty_entry()
                    s._next_lru[set_idx] = list(range(s._cfg_assoc))
                s._pending_flush = False
                s._pending_update = None
                s._pending_mru_update = None
                return

            # Entry update BEFORE MRU update (eviction reads pre-access LRU)
            if s._pending_update is not None:
                req = s._pending_update
                s._pending_update = None

                # Last-2-byte addressing (2026-09-10): install at the branch's
                # last-2-byte key (matching cPred/gshare and the access path),
                # while storing the true branch START PC in the payload.
                _upd_key = _l2b_key(
                    req.btb_update_pc, req.btb_update_inst_size
                )
                set_idx = s._index(_upd_key)
                tag = s._tag(_upd_key)

                way = s._find_way_next(set_idx, tag)
                if way >= s._cfg_assoc:
                    way = s._next_lru[set_idx][-1]

                s._next_entries[set_idx][way] = _make_entry(
                    valid=True,
                    tag=tag,
                    target=req.btb_update_target,
                    branch_type=req.btb_update_type,
                    is_call=req.btb_update_is_call,
                    is_return=req.btb_update_is_return,
                    is_indirect=req.btb_update_is_indirect,
                    is_uncond=req.btb_update_is_uncond,
                    inst_size=req.btb_update_inst_size,
                    pc=req.btb_update_pc,
                )
                s._mru_update_next(set_idx, way)

            # MRU update from _access (after update so eviction is correct)
            if s._pending_mru_update is not None:
                set_idx, way = s._pending_mru_update
                s._pending_mru_update = None
                s._mru_update_next(set_idx, way)

        s.up_process = up_process

        # Constraint: up_process runs after callee methods that buffer
        # pending_ requests.
        s.add_constraints(
            M(s.access_req) < U(up_process),
            M(s.update_req) < U(up_process),
            M(s.flush_req) < U(up_process),
            # PendingVarCheckPass: missing constraint (.rdy variants)
            M(s.flush_req.rdy) < U(up_process),
            M(s.access_req.rdy) < U(up_process),
        )

        # ------------------------------------------------------------------
        # @update_ff — state commit (Layer 5)
        # ------------------------------------------------------------------

        @update_ff
        def up_btb():
            """Commit _next_* to state, or reset.

            Layer 5: no interface calls, no complex logic.
            """
            if s.reset:
                # Initialize _state_entries per set (matching construct)
                s._state_entries = [0] * s._cfg_num_sets
                for i in range(s._cfg_num_sets):
                    ways = [0] * s._cfg_assoc
                    for j in range(s._cfg_assoc):
                        ways[j] = _make_empty_entry()
                    s._state_entries[i] = ways

                # Initialize LRU per set (matching construct)
                s._state_lru = [_make_lru_initial()] * s._cfg_num_sets
                for i in range(s._cfg_num_sets):
                    s._state_lru[i] = _make_lru_initial()

                # Initialize _next_entries per set (matching construct)
                s._next_entries = [0] * s._cfg_num_sets
                for i in range(s._cfg_num_sets):
                    ways = [0] * s._cfg_assoc
                    for j in range(s._cfg_assoc):
                        ways[j] = _make_empty_entry()
                    s._next_entries[i] = ways

                # Initialize next LRU per set (matching construct)
                s._next_lru = [_make_lru_initial()] * s._cfg_num_sets
                for i in range(s._cfg_num_sets):
                    s._next_lru[i] = _make_lru_initial()

                s._pending_update = None
                s._pending_flush = False
                s._pending_mru_update = None
                return

            # Commit _next_* → state_*
            for set_idx in range(s._cfg_num_sets):
                for way in range(s._cfg_assoc):
                    s._state_entries[set_idx][way] = s._next_entries[set_idx][
                        way
                    ]
                s._state_lru[set_idx] = list(s._next_lru[set_idx])

            # NOTE: Layer 5 (@update_ff) MUST NOT clear pending_* here.
            # Layer 4 (@update_once) already handles clearing _pending_*
            # after processing.  Clearing here would destroy pending
            # operations set by CalleeIfcCL methods between ticks, since
            # @update_ff runs BEFORE @update_once in the CL schedule.

        s.up_btb = up_btb

        # Constraint: @update_ff (up_btb) commits _next_* before
        # @update_once (up_process) overwrites it with the next cycle's
        # values.
        s.add_constraints(
            U(up_btb) < U(up_process),
        )

        # ------------------------------------------------------------------

    def _index(s, pc):
        """Compute set index from PC.

        Requires num_sets to be a power of 2 so that % maps to bitwise AND
        in RTL (no hardware divider needed).
        """
        return (pc >> s._cfg_inst_shift) % s._cfg_num_sets

    def _tag(s, pc):
        """Compute tag from PC.

        Requires num_sets to be a power of 2 (uses log2 for shift amount).
        """
        return (pc >> s._cfg_inst_shift) >> int(math.log2(s._cfg_num_sets))

    def _find_way(s, set_idx, tag):
        """Find a way in the set matching the tag. Returns way index or cfg_assoc if not found."""
        # Parallel scan: OK for small assoc (typically 2-4 ways)
        # Iteration order: way 0..assoc-1. Order is irrelevant — at most one valid entry matches a given tag (enforced by invariant).
        for way in range(s._cfg_assoc):
            entry = s._state_entries[set_idx][way]
            if entry.valid and entry.tag == tag:
                return way
        return s._cfg_assoc

    def _mru_update(s, set_idx, way):
        """Move the given way to the MRU position in the LRU list.

        Only called from up_btb (@update_ff) — operates on committed state.
        Uses a loop-based shift (no dynamic list insert/remove) for RTL
        convertibility (R24 compliance).
        """
        lru = s._state_lru[set_idx]
        # Find way and shift all elements before it right by 1
        for i in range(s._cfg_assoc):
            if lru[i] == way:
                for j in range(s._cfg_assoc - 1, 0, -1):
                    if j <= i:
                        lru[j] = lru[j - 1]
                lru[0] = way
                break

    def _mru_update_next(s, set_idx, way):
        """Move the given way to MRU in _next_lru (called from @update_once).

        Uses a loop-based shift (no dynamic list insert/remove) for RTL
        convertibility (R24 compliance).
        """
        lru = s._next_lru[set_idx]
        # Find way and shift all elements before it right by 1
        for i in range(s._cfg_assoc):
            if lru[i] == way:
                for j in range(s._cfg_assoc - 1, 0, -1):
                    if j <= i:
                        lru[j] = lru[j - 1]
                lru[0] = way
                break

    def _find_way_next(s, set_idx, tag):
        """Find a way in _next_entries matching the tag. Returns way index or cfg_assoc if not found."""
        for way in range(s._cfg_assoc):
            entry = s._next_entries[set_idx][way]
            if entry.valid and entry.tag == tag:
                return way
        return s._cfg_assoc
